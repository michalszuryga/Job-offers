import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { ListSkeleton } from '../../components/shell/BootSkeleton'
import { cx, useToast } from '../../components/ui'
import { useI18n } from '../../i18n'
import { isReviewed, newOffers, sentCount } from '../../lib/batch'
import { useDataSource } from '../../lib/dataSource'
import type { CvState } from '../../lib/fit'
import { applyFilters, cvStateOf, cvWaiting, formatAgo, orderOffers, sortOffers, timeOf } from '../../lib/format'
import { activeFilters, DEFAULT_FILTERS, loadFilters, saveFilters, type Filters, type View } from '../../lib/prefs'
import {
  clearCompanyDecision,
  clearMark,
  companyDecisionFrom,
  clearView,
  closeOffer,
  dropOffer,
  markFrom,
  offerIdFrom,
  openOffer,
  useEscapeToClose,
  useKeyShortcut,
  useOfferParam,
  viewFrom,
  type Mark,
} from '../../lib/router'
import { scoringFrom } from '../../lib/score'
import { setShortcutsHelp, useShortcutsHelp } from '../../lib/shortcuts'
import { sourceHealth } from '../../lib/sources'
import { wasSent } from '../../lib/status'
import { useMediaQuery } from '../../lib/useMediaQuery'
import { ActiveFilterChips } from './ActiveFilterChips'
import { BatchHeader } from './BatchHeader'
import { EmptyList, LoadError } from './ListStates'
import { NextSteps } from './NextSteps'
import { OfferList } from './OfferList'
import { listPosition } from './position'
import { Toolbar } from './Toolbar'
import { useDashboard } from './useDashboard'
import { useCvRequest } from './useCvRequest'
import { useTracking } from './useTracking'
import './OffersPage.css'

// From here up the tabs and the search are in the app bar, and details open beside the list
// (§4.7). Layouts that differ are mounted per breakpoint, never just hidden with CSS.
const WIDE = '(min-width: 1024px)'

// Not needed for the list's first paint, so each is its own chunk (check-bundle budget).
// Details are fetched right after the list shows, so opening one doesn't wait.
const loadDetails = () => import('./DetailsView')
const DetailsView = lazy(() => loadDetails().then((m) => ({ default: m.DetailsView })))
const FilterSheet = lazy(() => import('./FilterSheet').then((m) => ({ default: m.FilterSheet })))
const SourcesSheet = lazy(() =>
  import('../../components/shell/SourcesSheet').then((m) => ({ default: m.SourcesSheet })),
)
const ShortcutsDialog = lazy(() => import('./ShortcutsDialog').then((m) => ({ default: m.ShortcutsDialog })))

type SheetName = 'filters' | 'sources'

// Without anyone to make them (the demo), CVs have no tab.
const NO_CVS: readonly View[] = ['cv']

// The card of an offer, if the list shows it (OfferCard's data-offer).
function cardOf(id: string): HTMLElement | null {
  return [...document.querySelectorAll<HTMLElement>('.offer[data-offer]')].find((card) => card.dataset.offer === id) ?? null
}

// / puts the cursor in the bar's search (Toolbar), with what is there selected.
function focusSearch() {
  const search = document.querySelector<HTMLInputElement>('.toolbar__search input')
  search?.focus()
  search?.select()
}

const openHelp = () => setShortcutsHelp(true)

// The demo starts from the defaults and remembers nothing (DataSource.persistent).
function initialFilters(persistent: boolean): Filters {
  const saved = persistent ? loadFilters() : { ...DEFAULT_FILTERS }
  // ?view=new, the e-mail's link, opens the New view; the param is dropped once read.
  return viewFrom(location.search) === 'new' ? { ...saved, view: 'new' } : saved
}

export function OffersPage() {
  const { t, lang } = useI18n()
  const wide = useMediaQuery(WIDE)
  const { persistent } = useDataSource()
  const { load, seen, retry, refresh, promote, updateOffer, getOffer } = useDashboard()
  const { changeStatus } = useTracking(getOffer, updateOffer)
  const requestCv = useCvRequest(getOffer, updateOffer)
  // The link this page was opened with, until the list has loaded. ?mark=… from an e-mail gives
  // the offer in ?offer= that status, or asks for its CV; it is never for any other offer.
  const link = useRef<{ id: string | null; mark: Mark | null } | null>({
    id: offerIdFrom(location.search),
    mark: markFrom(location.search),
  })
  const [filters, setFilters] = useState<Filters>(() => initialFilters(persistent))
  const [sheet, setSheet] = useState<SheetName | null>(null)
  // A sheet's chunk loads on its first open; it then stays mounted, so closing can animate.
  const [sheetsUsed, setSheetsUsed] = useState<ReadonlySet<SheetName>>(() => new Set())
  // The open offer is ?offer= in the URL (§4.1), so back and Esc close it through history.
  const { offerId: selectedId } = useOfferParam()
  useEscapeToClose(selectedId != null, closeOffer)

  useEffect(clearView, [])
  // ?company=…&decision=… from the Monday e-mail: approve or skip a found company, once.
  const { decideCompany, saveSkipReason } = useDataSource()
  const toast = useToast()
  useEffect(() => {
    const decision = companyDecisionFrom(location.search)
    if (!decision || !decideCompany) return
    clearCompanyDecision()
    decideCompany(decision.ats, decision.slug, decision.approve).then(
      (name) => toast.show({ message: decision.approve ? t.toast.companyAdded(name) : t.toast.companySkipped(name) }),
      () => toast.show({ message: t.toast.companyFailed }),
    )
    // Once per page load: the params are gone after the first run.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  useEffect(() => {
    if (persistent) saveFilters(filters)
  }, [filters, persistent])

  const update = useCallback((patch: Partial<Filters>) => setFilters((current) => ({ ...current, ...patch })), [])
  const openSheet = (name: SheetName) => {
    setSheetsUsed((used) => (used.has(name) ? used : new Set(used).add(name)))
    setSheet(name)
  }
  const closeSheet = useCallback(() => setSheet(null), [])
  // The shortcuts dialog (?, the account menu, the key hints): loaded on first open.
  const helpOpen = useShortcutsHelp()
  const [helpUsed, setHelpUsed] = useState(false)
  if (helpOpen && !helpUsed) setHelpUsed(true)
  const closeHelp = useCallback(() => setShortcutsHelp(false), [])

  const dashboard = load.kind === 'ready' ? load.dashboard : null
  const batch = useMemo(() => (dashboard ? newOffers(dashboard.offers, dashboard.newIds) : []), [dashboard])
  const unread = useMemo(() => batch.filter((offer) => !isReviewed(offer, seen)), [batch, seen])
  const scoringProfile = dashboard?.scoringProfile ?? null
  const salaryCfg = useMemo(() => scoringFrom(scoringProfile).salary_bonus ?? {}, [scoringProfile])
  const visible = useMemo(
    () =>
      dashboard
        ? orderOffers(applyFilters(dashboard.offers, filters, { newIds: dashboard.newIds }), filters, salaryCfg)
        : [],
    [dashboard, filters, salaryCfg],
  )
  const sources = useMemo(
    () => [...new Set((dashboard?.offers ?? []).map((o) => o.source ?? ''))].filter(Boolean).sort(),
    [dashboard],
  )
  const selected = dashboard?.offers.find((o) => o.external_id === selectedId) ?? null
  // How many potentially remote offers the Remote work mode is hiding right now.
  const hiddenMaybe = useMemo(
    () =>
      dashboard && filters.work === 'remote' && (filters.view === 'new' || filters.view === 'all')
        ? applyFilters(dashboard.offers, { ...filters, work: 'maybe' }, { newIds: dashboard.newIds }).length
        : 0,
    [dashboard, filters],
  )

  // "3 / 12", previous/next and "Not for me" walk the list as filtered and sorted now.
  const position = useMemo(
    () => selected && listPosition(visible, selected, (offers) => orderOffers(offers, filters, salaryCfg)),
    [visible, selected, filters, salaryCfg],
  )

  // Keyboard triage on desktop (§4.7). j/k walk the list as it is now, starting with its first
  // offer when none is open; openOffer pushes that first one and replaces after it, so back
  // still lands on the list. Enter is the focused card's own link, Esc useEscapeToClose, and
  // o, i and x belong to the open offer (DetailsView).
  const firstId = visible[0]?.external_id ?? null
  const step = useCallback(
    (id: string | null | undefined) => {
      const target = selectedId == null ? firstId : id
      if (target == null) return
      openOffer(target)
      // The pane is sticky; the card it belongs to should stay in sight beside it.
      cardOf(target)?.scrollIntoView({ block: 'nearest' })
    },
    [selectedId, firstId],
  )
  const triage = wide && dashboard != null
  useKeyShortcut('j', triage, useCallback(() => step(position?.nextId), [step, position]))
  useKeyShortcut('k', triage, useCallback(() => step(position?.previousId), [step, position]))
  useKeyShortcut('/', triage, focusSearch)
  useKeyShortcut('?', triage, openHelp)

  // Closing hands focus back to the card of the offer that was open (§4.8), when it was
  // inside the details: a click elsewhere (the logo) keeps its own. On phones the details
  // view has restored the scroll position by now, and the list is no longer inert.
  const shownId = useRef<string | null>(null)
  useLayoutEffect(() => {
    const previous = shownId.current
    shownId.current = selectedId
    if (previous == null || selectedId != null) return
    const active = document.activeElement
    if (active == null || active === document.body) cardOf(previous)?.focus()
  }, [selectedId])

  // "(2) JOffers": the New set still to review (§4.5).
  const unreadCount = unread.length
  useEffect(() => {
    document.title = unreadCount > 0 ? `(${unreadCount}) JOffers` : 'JOffers'
  }, [unreadCount])
  useEffect(
    () => () => {
      document.title = 'JOffers'
    },
    [],
  )

  // Opening an offer that is still To review marks it Reviewed, once per opening (§4.5).
  const promotedFor = useRef<string | null>(null)
  useEffect(() => {
    if (!dashboard) return
    const opened = link.current
    link.current = null
    if (opened?.mark) clearMark()
    if (opened?.id != null && !dashboard.offers.some((offer) => offer.external_id === opened.id)) {
      if (selectedId === opened.id) dropOffer()
      toast.show({ message: opened.mark ? t.toast.offerGoneUnsaved : t.toast.offerGone })
    }
    if (selectedId == null) {
      promotedFor.current = null
      return
    }
    if (!selected || promotedFor.current === selectedId) return
    promotedFor.current = selectedId
    const mark = opened?.id === selectedId ? opened.mark : null
    if (mark?.status != null) {
      // Optimistic with "Status: Applied · Undo", like choosing it in the details.
      changeStatus(selected.external_id, mark.status)
      if (mark.reason) {
        saveSkipReason?.(selected.external_id, mark.reason).catch(() => toast.show({ message: t.toast.reasonFailed }))
      }
      return
    }
    // The CV link: one that is ready or in the queue is only shown.
    const status = selected.application_status
    const cv = cvStateOf(selected)
    if (mark && (cv === null || cv === 'failed') && !wasSent(status)) requestCv?.(selected)
    if ((status ?? 'TO_REVIEW') === 'TO_REVIEW') promote(selected)
  }, [dashboard, selectedId, selected, promote, changeStatus, requestCv, saveSkipReason, toast, t])

  const ready = dashboard != null
  useEffect(() => {
    if (ready) void loadDetails()
  }, [ready])

  if (load.kind === 'error') {
    return (
      <div className="offers-error">
        <LoadError detail={load.detail} onRetry={retry} />
      </div>
    )
  }
  if (load.kind !== 'ready' || !dashboard) return <ListSkeleton label={t.offers.loading} />

  const health = sourceHealth(dashboard.lastRun)
  const openSources = () => openSheet('sources')

  // On desktop the search is in sight, so it needs no chip and no place in the count.
  const fields = activeFilters(filters).filter((field) => !(wide && field === 'query'))
  const cvs = dashboard.offers.filter(cvWaiting)
  const cvCount = (state: CvState) => cvs.filter((offer) => offer.cv_state === state).length
  const cvsReady = cvCount('ready')
  const sent = sentCount(dashboard.offers)

  // Narrowed by filters, a view says how much of it shows; whole, what is in it.
  const summary = () => {
    const { lastRun } = dashboard
    if (filters.view === 'all') return t.offers.count(visible.length, dashboard.offers.length)
    const total = { new: batch.length, cv: cvs.length, sent: sent.sent }[filters.view]
    if (visible.length < total) return t.offers.count(visible.length, total)
    if (filters.view === 'cv') return t.cv.count(cvsReady, cvCount('requested'), cvCount('failed'))
    if (filters.view === 'sent') return t.next.answered(sent.answered, sent.quiet)
    if (!lastRun) return t.batch.noFetch
    if (timeOf(lastRun.finished_at) == null) return t.batch.summaryUndated(total)
    return t.batch.summary(total, formatAgo(lastRun.finished_at, lang))
  }

  // From what the list shows, where it shows any: the best one may be filtered out.
  const openBest = () => {
    const shown = filters.view === 'new' ? visible.filter((offer) => !isReviewed(offer, seen)) : []
    openOffer(sortOffers(shown.length > 0 ? shown : unread, 'score', salaryCfg)[0].external_id)
  }

  const list = (
    <>
      <BatchHeader
        summary={summary()}
        hiddenMaybe={hiddenMaybe}
        onShowMaybe={() => update({ work: 'all' })}
        health={filters.view === 'new' || filters.view === 'all' ? health : null}
        refreshing={load.refreshing}
        onRefresh={refresh}
        onSources={openSources}
      />
      <ActiveFilterChips filters={filters} fields={fields} onChange={update} />
      {load.refreshError && <LoadError detail={load.refreshError} onRetry={refresh} />}
      {dashboard.total > dashboard.offers.length && (
        <p className="offers-limit">{t.offers.showingFirst(dashboard.offers.length)}</p>
      )}
      {visible.length > 0 ? (
        <OfferList
          offers={visible}
          newIds={dashboard.newIds}
          seen={seen}
          selectedId={wide ? selectedId : null}
          salaryCfg={salaryCfg}
        />
      ) : (
        <EmptyList filters={filters} batchSize={batch.length} onChange={update} />
      )}
    </>
  )
  const details = selected && (
    <Suspense fallback={null}>
      <DetailsView
        offer={selected}
        version={load.version}
        wide={wide}
        position={position}
        scoringProfile={dashboard.scoringProfile}
        scoresRefreshedOn={dashboard.scoresRefreshedOn}
        salaryCfg={salaryCfg}
        getOffer={getOffer}
        updateOffer={updateOffer}
        onRequestCv={requestCv}
      />
    </Suspense>
  )

  return (
    <div className={cx('offers-page', wide && 'offers-page--wide')}>
      <Toolbar
        wide={wide}
        filters={filters}
        onChange={update}
        counts={{ new: unread.length, cv: cvsReady }}
        hidden={requestCv ? undefined : NO_CVS}
        active={fields.length}
        onOpenFilters={() => openSheet('filters')}
      />
      <div className="offers-grid">
        <div className="offers-pane">{list}</div>
        {details ||
          (wide && (
            <NextSteps
              toReview={unread.length}
              onStart={openBest}
              cvsReady={cvsReady}
              sent={sent}
              onView={(view) => update({ view })}
            />
          ))}
      </div>

      {sheetsUsed.has('filters') && (
        <Suspense fallback={null}>
          <FilterSheet
            open={sheet === 'filters'}
            onClose={closeSheet}
            filters={filters}
            onChange={update}
            sources={sources}
            withSearch={!wide}
            count={visible.length}
          />
        </Suspense>
      )}
      {sheetsUsed.has('sources') && (
        <Suspense fallback={null}>
          <SourcesSheet open={sheet === 'sources'} onClose={closeSheet} run={dashboard.lastRun} />
        </Suspense>
      )}
      {wide && helpUsed && (
        <Suspense fallback={null}>
          <ShortcutsDialog open={helpOpen} onClose={closeHelp} />
        </Suspense>
      )}
    </div>
  )
}
