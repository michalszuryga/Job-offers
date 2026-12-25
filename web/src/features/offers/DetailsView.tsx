import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useCoverPage } from '../../components/shell/pageCover'
import { Button, Callout, cx, VisuallyHidden } from '../../components/ui'
import { useI18n } from '../../i18n'
import { formatAgo, formatDateTime, timeOf } from '../../lib/format'
import { useDataSource } from '../../lib/dataSource'
import { closeOffer, openOffer, useKeyShortcut } from '../../lib/router'
import type { SalaryConfig } from '../../lib/salary'
import { parseBreakdown, scoringFrom } from '../../lib/score'
import { statusAtLeast, wasSent } from '../../lib/status'
import type { Offer, OfferDetails, ScoringProfile, Status } from '../../lib/types'
import { ActionBar } from './ActionBar'
import { CvCard } from './CvCard'
import { DetailsHeader } from './DetailsHeader'
import { Description } from './Description'
import { FitCard } from './FitCard'
import { candidateCasing, salaryThreshold } from './match'
import { MatchCard } from './MatchCard'
import { MessageCard } from './MessageCard'
import { Outcome } from './Outcome'
import type { ListPosition } from './position'
import { SalaryBlock } from './SalaryBlock'
import { TrackingForm } from './TrackingForm'
import { useTracking, type GetOffer, type UpdateOffer } from './useTracking'
import './DetailsView.css'

interface Props {
  // The open offer as the list has it (status changes show there at once).
  offer: Offer
  // Which load of the list that is (useDashboard): the rest is read again with every new one.
  version: number
  // ≥ 1024 px: the sticky pane beside the list. Below: a full-screen view over it.
  wide: boolean
  position: ListPosition | null
  scoringProfile: ScoringProfile | null
  scoresRefreshedOn: string | null
  salaryCfg: SalaryConfig
  getOffer: GetOffer
  updateOffer: UpdateOffer
  // Null where CVs aren't made (the demo).
  onRequestCv: ((offer: Offer) => void) | null
}

type Loaded = { id: string; attempt: number; version: number; details: OfferDetails | 'error' }

function Fact({ label, children }: { label?: string; children: ReactNode }) {
  return (
    <li className="details__fact">
      {label && <VisuallyHidden>{label}: </VisuallyHidden>}
      {children}
    </li>
  )
}

// The offer details (§4.8). One component in two containers: on phones a fixed full-screen
// view (not a dialog) over the list, which stays mounted but inert, slides in, and hands
// focus back to the card on close (OffersPage); on desktop the sticky right pane. Either way
// the aside is its own scroller, so it carries its own scroll padding (DetailsView.css).
export function DetailsView({
  offer,
  version,
  wide,
  position,
  scoringProfile,
  scoresRefreshedOn,
  salaryCfg,
  getOffer,
  updateOffer,
  onRequestCv,
}: Props) {
  const { t, lang } = useI18n()
  const id = offer.external_id
  const asideRef = useRef<HTMLElement>(null)
  const titleRef = useRef<HTMLHeadingElement>(null)
  const [attempt, setAttempt] = useState(0)
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  const { changeStatus, saveNotes } = useTracking(getOffer, updateOffer)
  const { loadOfferDetails } = useDataSource()

  // Again with every refresh: the requirements, the message and the reason a CV failed are only
  // here. What is on screen stays until then, or if that fails.
  useEffect(() => {
    let current = true
    loadOfferDetails(id).then(
      (details) => current && setLoaded({ id, attempt, version, details }),
      () =>
        current &&
        setLoaded((last) => (last?.id === id && last.attempt === attempt ? last : { id, attempt, version, details: 'error' })),
    )
    return () => {
      current = false
    }
  }, [id, attempt, version, loadOfferDetails])

  // Phone: the page behind goes inert and stops scrolling; its scroll position comes back on
  // close, whatever the browser did meanwhile.
  useCoverPage(!wide)
  useLayoutEffect(() => {
    if (wide) return
    const root = document.documentElement
    const scrollY = window.scrollY
    root.classList.add('details-open')
    return () => {
      root.classList.remove('details-open')
      window.scrollTo(0, scrollY)
    }
  }, [wide])

  // Focus starts on the title when the view covers the list, or when whatever opened it is
  // gone (desktop's "Open best match"). A card clicked beside the pane keeps it.
  useLayoutEffect(() => {
    const active = document.activeElement
    if (!wide || active == null || active === document.body) titleRef.current?.focus({ preventScroll: true })
  }, [wide])

  // Another offer (previous/next, or a card beside the pane) starts at its top.
  useLayoutEffect(() => {
    asideRef.current?.scrollTo({ top: 0 })
  }, [id])

  const current = loaded && loaded.id === id && loaded.attempt === attempt ? loaded.details : null
  const details = current === 'error' ? null : current
  const breakdown = useMemo(() => (details ? parseBreakdown(details.score_breakdown) : null), [details])
  const scoring = useMemo(() => scoringFrom(scoringProfile), [scoringProfile])
  const casing = useMemo(() => candidateCasing(scoringProfile), [scoringProfile])
  const onStatus = (status: Status) => changeStatus(id, status)

  // "Not for me" (§4.9), button or x: the one status change that moves on, to the next offer
  // in the list as it is now, replacing this history entry so back still lands on the list.
  // After the last offer it closes. Undo puts the status back and stays where it is.
  const nextId = position?.nextId ?? null
  const dismiss = useCallback(() => {
    changeStatus(id, 'DISMISSED')
    if (nextId != null) openOffer(nextId)
    else closeOffer()
  }, [changeStatus, id, nextId])
  const sent = wasSent(offer.application_status)
  // Only once the details are as new as the row: an earlier attempt's reason says nothing now.
  const cvError = loaded?.version === version ? (details?.analysis?.cvError ?? '') : ''
  const dismissable = !sent && offer.application_status !== 'DISMISSED'
  useKeyShortcut('x', dismissable, dismiss)
  const onDismiss = dismissable ? dismiss : null
  const onApplied = sent ? null : () => onStatus('APPLIED')
  // Desktop keys for the open offer (§4.7): o opens the original in a new tab, i marks it
  // Interested, and never moves an offer back from a later stage.
  const url = offer.url
  const openOriginal = useCallback(() => {
    window.open(url, '_blank', 'noopener,noreferrer')
  }, [url])
  const markInterested = useCallback(() => changeStatus(id, 'INTERESTED'), [changeStatus, id])
  useKeyShortcut('o', wide, openOriginal)
  useKeyShortcut('i', wide && !statusAtLeast(offer.application_status, 'INTERESTED'), markInterested)
  const published = timeOf(offer.published_at) != null

  const aside = (
    <aside
      ref={asideRef}
      className={cx('details', wide ? 'details--pane' : 'details--view')}
      aria-label={t.details.label}
    >
      <DetailsHeader
        wide={wide}
        position={position}
        onDismiss={onDismiss}
        onApplied={onApplied}
        url={offer.url}
      />
      {/* Keyed: what one offer loaded, typed or unfolded never shows on the next. */}
      <div key={id} className="details__body">
        <div className="details__hero">
          {/* Focused programmatically only; the heading itself is not a control. */}
          <h2 ref={titleRef} tabIndex={-1} className="details__title">
            {offer.title}
          </h2>
          <ul className="details__facts">
            {offer.company && (
              <Fact label={t.details.company}>
                <strong className="details__company">{offer.company}</strong>
              </Fact>
            )}
            {offer.location && <Fact label={t.details.location}>{offer.location}</Fact>}
            {offer.contract && <Fact label={t.details.contract}>{offer.contract}</Fact>}
            {offer.source && <Fact label={t.details.source}>{offer.source}</Fact>}
            <Fact>
              {published ? (
                <time dateTime={offer.published_at ?? undefined} title={formatDateTime(offer.published_at, lang)}>
                  {t.details.published(formatAgo(offer.published_at, lang))}
                </time>
              ) : (
                t.details.publishedUnknown
              )}
            </Fact>
          </ul>
          {offer.remote_hint && (
            <p className="details__remote-hint">
              <VisuallyHidden>{t.details.remoteHint}: </VisuallyHidden>
              <strong>{t.offers.maybeBadge}:</strong> „{offer.remote_hint}”
            </p>
          )}
          <SalaryBlock offer={offer} salaryCfg={salaryCfg} threshold={breakdown ? salaryThreshold(breakdown) : null} />
        </div>

        {current === 'error' && (
          <Callout
            tone="danger"
            actions={
              <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
                {t.common.tryAgain}
              </Button>
            }
          >
            {t.details.loadError}
          </Callout>
        )}

        <FitCard offer={offer} analysis={details?.analysis ?? null} loading={current == null} />
        <Outcome offer={offer} onStatus={onStatus} />
        {onRequestCv && !sent && <CvCard offer={offer} version={version} error={cvError} onRequest={onRequestCv} />}
        {details?.analysis?.message && !sent && (
          <MessageCard text={details.analysis.message} check={details.analysis.messageCheck} />
        )}
        <TrackingForm offer={offer} onStatus={onStatus} onSave={(notes) => saveNotes(id, notes)} />
        {current !== 'error' && <Description text={details ? (details.description ?? '') : null} clamp={!wide} />}
        <MatchCard
          score={offer.score}
          breakdown={current === 'error' ? {} : breakdown}
          scoring={scoring}
          casing={casing}
          scoresRefreshedOn={scoresRefreshedOn}
          // The requirements say more than the points once they are known.
          folded={offer.fit != null}
        />
      </div>
      {!wide && <ActionBar onDismiss={onDismiss} onApplied={onApplied} url={offer.url} />}
    </aside>
  )

  // The phone view renders outside the page, which goes inert under it (useCoverPage).
  return wide ? aside : createPortal(aside, document.body)
}
