import { useCallback } from 'react'
import { useToast } from '../../components/ui'
import { useI18n } from '../../i18n'
import { trackingQueueOf, useDataSource } from '../../lib/dataSource'
import type { Offer, Status } from '../../lib/types'
import type { Tracking } from '../../lib/writeQueue'

// The list's offers (useDashboard): changed optimistically, read back when a write settles. With
// `write`, the save behind the change, no refresh undoes it until that settles.
export type UpdateOffer = (id: string, change: (offer: Offer) => Offer, write?: Promise<unknown>) => void
export type GetOffer = (id: string) => Offer | null

export interface Notes {
  rate?: string
  notice?: string
}

// The status each offer was last asked to take, so a failed write rolls back (and says so)
// only while nothing newer was asked for. Module-wide: an Undo can outlive the details.
const requested = new Map<string, Status>()

export const trackingOf = (offer: Offer): Tracking => ({
  status: offer.application_status ?? 'TO_REVIEW',
  rate: offer.applied_rate ?? '',
  notice: offer.notice_period ?? '',
})

// Every tracking write the details make, through the source's one queue (lib/dataSource.ts).
// Each touches only its own fields in the list, so a Save landing after a status change
// can't put the old status back (and the other way round).
export function useTracking(getOffer: GetOffer, updateOffer: UpdateOffer) {
  const { t } = useI18n()
  const toast = useToast()
  const queue = trackingQueueOf(useDataSource())

  // §4.9: optimistic, queued, then "Status: Applied · Undo" for 6 s. Undo writes the previous
  // status back (applied_at stays: it records the first time). A failure rolls back, unless a
  // later change already moved on, and offers Retry. Never moves to another offer.
  const changeStatus = useCallback(
    (id: string, next: Status) => {
      const change = (to: Status, undoable: boolean) => {
        const offer = getOffer(id)
        if (!offer) return
        // Seeds the offer's lane only when nothing is in flight, and then it is what's saved.
        const confirmed = trackingOf(offer)
        const previous = confirmed.status
        if (to === previous) return
        requested.set(id, to)
        const write = queue.enqueue(id, { status: to }, confirmed)
        // Like save_offer_tracking: the first time it is marked as applied counts.
        const appliedAt = to === 'APPLIED' ? (offer.applied_at ?? new Date().toISOString()) : offer.applied_at
        updateOffer(id, (o) => ({ ...o, application_status: to, applied_at: appliedAt }), write)
        toast.show({
          message: t.toast.status(t.status[to]),
          ...(undoable ? { actionLabel: t.common.undo, onAction: () => change(previous, false) } : {}),
        })
        write.catch(() => {
          if (requested.get(id) !== to) return
          requested.set(id, previous)
          updateOffer(id, (o) => (o.application_status === to ? { ...o, application_status: previous, applied_at: offer.applied_at } : o))
          toast.show({ message: t.toast.statusFailed, actionLabel: t.common.retry, onAction: () => change(to, undoable) })
        })
      }
      change(next, true)
    },
    [getOffer, updateOffer, toast, t, queue],
  )

  // The tracking form's Save: only the fields it changed, merged by the queue onto whatever
  // was confirmed last. Rejects on failure; the form says so and offers Retry.
  const saveNotes = useCallback(
    async (id: string, notes: Notes) => {
      const offer = getOffer(id)
      if (!offer) throw new Error('offer not loaded')
      const saved = await queue.enqueue(id, notes, trackingOf(offer))
      updateOffer(id, (o) => ({ ...o, applied_rate: saved.rate, notice_period: saved.notice }))
    },
    [getOffer, updateOffer, queue],
  )

  return { changeStatus, saveNotes }
}
