import { useCallback, useEffect, useRef, useState } from 'react'
import { trackingQueueOf, useDataSource } from '../../lib/dataSource'
import { cvWaiting } from '../../lib/format'
import { loadSeen, saveSeen } from '../../lib/seen'
import type { Dashboard, Offer } from '../../lib/types'
import type { UpdateOffer } from './useTracking'

// Data older than this is refreshed when the tab comes back into view (§4.5): sooner while a CV
// is being made, since that is what one comes back for.
const STALE_MS = 10 * 60_000
const CV_STALE_MS = 2 * 60_000

export type Load =
  | { kind: 'loading' }
  | { kind: 'error'; detail: string }
  // A refresh keeps the list on screen: no skeleton, and a failure leaves the old data up. Each
  // load has its own `version`, for what the open offer reads besides its row.
  | { kind: 'ready'; dashboard: Dashboard; version: number; refreshing: boolean; refreshError: string | null }

// Supabase errors are plain objects, not Error instances; either way the text is for <details> only.
const detailOf = (error: unknown) => (error as { message?: string } | null)?.message ?? String(error)

// The fields a change set, with their new values.
const changedIn = (before: Offer, after: Offer): Partial<Offer> =>
  Object.fromEntries(Object.entries(after).filter(([key, value]) => value !== before[key as keyof Offer]))

// A change made on screen, and whether the write behind it (if any) has settled.
interface Edit {
  id: string
  fields: Partial<Offer>
  settled: boolean
}

const toReview = (offer: Offer) => (offer.application_status ?? 'TO_REVIEW') === 'TO_REVIEW'

// The list's data and every write the list itself makes: the load and refreshes, and the
// silent promotion of an opened offer from To review to Reviewed. Details change offers
// through updateOffer (optimistic, then confirmed or rolled back by the caller).
export function useDashboard() {
  const source = useDataSource()
  const { loadDashboard, persistent } = source
  // The demo keeps what it opened to itself (null storage: nothing read or written).
  const storage = persistent ? undefined : null
  const [load, setLoad] = useState<Load>({ kind: 'loading' })
  const [seen, setSeen] = useState<ReadonlySet<string>>(() => loadSeen(storage))
  // Mirrors for callbacks that must read the latest value without being recreated.
  const seenRef = useRef(seen)
  const loadRef = useRef(load)
  const loadedAt = useRef(0)
  const version = useRef(0)
  const fetching = useRef(false)
  const promoting = useRef(new Set<string>())
  // What a refresh must not undo, as it may have read the database before these were saved: the
  // changes made here since it started, and those still being saved when it did.
  const edits = useRef<Edit[]>([])

  const show = useCallback((next: Load) => {
    loadRef.current = next
    setLoad(next)
  }, [])

  // The offer as the list has it now, for writes that outlive the details that started them
  // (a toast's Undo after the details closed or moved on).
  const getOffer = useCallback((id: string) => {
    const current = loadRef.current
    return (current.kind === 'ready' && current.dashboard.offers.find((o) => o.external_id === id)) || null
  }, [])

  const patch = useCallback<UpdateOffer>((id, change, write) => {
    const current = loadRef.current
    const before = getOffer(id)
    if (current.kind !== 'ready' || !before) return
    const after = change(before)
    const edit: Edit = { id, fields: changedIn(before, after), settled: !write }
    const settle = () => {
      edit.settled = true
    }
    write?.then(settle, settle)
    edits.current.push(edit)
    const offers = current.dashboard.offers.map((o) => (o === before ? after : o))
    show({ ...current, dashboard: { ...current.dashboard, offers } })
  }, [getOffer, show])

  const markSeen = useCallback((id: string, on: boolean) => {
    if (seenRef.current.has(id) === on) return
    const next = new Set(seenRef.current)
    if (on) next.add(id)
    else next.delete(id)
    seenRef.current = next
    saveSeen(next, storage)
    setSeen(next)
  }, [storage])

  // Opening an offer that is still To review marks it Reviewed (§4.5): silently, optimistic,
  // through the queue every write uses. If it can't be saved (offline), it counts as reviewed
  // on this device (joffers-seen) and the write is retried on the next load.
  const promote = useCallback(
    (offer: Offer) => {
      const id = offer.external_id
      if (promoting.current.has(id)) return
      promoting.current.add(id)
      const confirmed = { status: 'TO_REVIEW', rate: offer.applied_rate ?? '', notice: offer.notice_period ?? '' } as const
      const write = trackingQueueOf(source).enqueue(id, { status: 'REVIEW' }, confirmed)
      patch(id, (o) => ({ ...o, application_status: 'REVIEW' }), write)
      write
        .then(
          () => markSeen(id, false),
          () => {
            // Back to what is saved, unless a later change (a Save in details) already moved it on.
            patch(id, (o) => (o.application_status === 'REVIEW' ? { ...o, application_status: 'TO_REVIEW' } : o))
            markSeen(id, true)
          },
        )
        .finally(() => promoting.current.delete(id))
    },
    [patch, markSeen, source],
  )

  const fetchDashboard = useCallback(
    (refresh: boolean) => {
      if (fetching.current) return
      fetching.current = true
      edits.current = edits.current.filter((edit) => !edit.settled)
      const before = loadRef.current
      show(refresh && before.kind === 'ready' ? { ...before, refreshing: true, refreshError: null } : { kind: 'loading' })
      loadDashboard()
        .then(
          (loaded) => {
            loadedAt.current = Date.now()
            const changed = new Map<string, Partial<Offer>>()
            for (const { id, fields } of edits.current) changed.set(id, { ...changed.get(id), ...fields })
            const offers = loaded.offers.map((o) => ({ ...o, ...changed.get(o.external_id) }))
            version.current += 1
            show({
              kind: 'ready', dashboard: { ...loaded, offers }, version: version.current, refreshing: false, refreshError: null,
            })
            // Seen here but never saved: retry, or forget the ones saved elsewhere or gone.
            for (const id of seenRef.current) {
              const offer = offers.find((o) => o.external_id === id)
              if (offer && toReview(offer)) promote(offer)
              else if (!promoting.current.has(id)) markSeen(id, false)
            }
          },
          (error: unknown) => {
            const current = loadRef.current
            show(
              refresh && current.kind === 'ready'
                ? { ...current, refreshing: false, refreshError: detailOf(error) }
                : { kind: 'error', detail: detailOf(error) },
            )
          },
        )
        .finally(() => {
          fetching.current = false
        })
    },
    [promote, markSeen, show, loadDashboard],
  )

  useEffect(() => fetchDashboard(false), [fetchDashboard])

  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState !== 'visible' || loadedAt.current === 0) return
      const current = loadRef.current
      const waiting = current.kind === 'ready' && current.dashboard.offers.some((offer) => cvWaiting(offer) && offer.cv_state === 'requested')
      if (Date.now() - loadedAt.current > (waiting ? CV_STALE_MS : STALE_MS)) fetchDashboard(true)
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [fetchDashboard])

  const retry = useCallback(() => fetchDashboard(false), [fetchDashboard])
  const refresh = useCallback(() => fetchDashboard(true), [fetchDashboard])

  return { load, seen, retry, refresh, promote, updateOffer: patch, getOffer }
}
