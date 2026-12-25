import { TriangleAlert } from 'lucide-react'
import type { MouseEvent } from 'react'
import { cx, Icon, StatusPill, VisuallyHidden } from '../../components/ui'
import { useI18n } from '../../i18n'
import { reasonsAgainst } from '../../lib/fit'
import { cvWaiting, formatAgeShort, formatHourly, formatSalary, timeOf } from '../../lib/format'
import { openOffer, withOffer } from '../../lib/router'
import type { SalaryConfig } from '../../lib/salary'
import { wasSent } from '../../lib/status'
import type { Offer } from '../../lib/types'
import { reasonLabel } from './reasons'
import './OfferCard.css'

interface Props {
  offer: Offer
  // In the last day's New set.
  isNew: boolean
  // Still To review, and not opened on this device either.
  unread: boolean
  // Desktop only: the offer open in the pane beside the list.
  selected: boolean
  salaryCfg: SalaryConfig
  // The landing's phone preview: the same row as plain, static markup. Not a link, and
  // without the .offer / .offer-title hooks, so specs never take it for the list.
  preview?: boolean
}

// A plain left click opens in place; with a modifier (or the middle button, which fires no
// click) the browser opens the ?offer= link in a new tab, as any link would.
const plainClick = (event: MouseEvent) =>
  event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey

// The far column: requirements met once the offer is analysed, its score until then.
function Match({ offer }: { offer: Offer }) {
  const { t } = useI18n()
  const { fit, score } = offer
  if (fit && fit.total > 0) {
    return (
      <span className={cx('offer__match', `offer__match--${fit.verdict}`)}>
        <span aria-hidden="true" className="offer__match-value">{`${fit.met}/${fit.total}`}</span>
        <span aria-hidden="true" className="offer__match-unit">{t.fit.metShort}</span>
        <VisuallyHidden>{t.fit.met(fit.met, fit.total)}</VisuallyHidden>
      </span>
    )
  }
  if (score == null) return null
  return (
    <span className="offer__match offer__match--score">
      <span className="offer__match-value">{Math.round(score)}</span>{' '}
      <span className="offer__match-unit">{t.fit.scoreShort}</span>
    </span>
  )
}

// One offer as a line of a departures poster: how old it is, what and where, for how much, and
// how it fits. A real link to its ?offer= URL. The title comes first in the DOM, so the link's
// name starts with it.
export function OfferCard({ offer, isNew, unread, selected, salaryCfg, preview = false }: Props) {
  const { t, lang } = useI18n()
  const status = offer.application_status ?? 'TO_REVIEW'
  const sent = wasSent(status)
  const salary = formatSalary(offer, lang)
  const hourly = formatHourly(offer, lang, salaryCfg)
  const date = sent ? offer.applied_at : offer.published_at
  const meta = [offer.company, offer.contract, offer.source].filter(Boolean).join(' · ')
  const reasons = sent ? [] : reasonsAgainst(offer)
  // Reviewed needs no word: the row has simply lost its yellow tag and its weight.
  const flagged = status !== 'TO_REVIEW' && status !== 'REVIEW'
  const cv = cvWaiting(offer) ? offer.cv_state : null

  const content = (
    <>
      <span className={preview ? 'offer-preview__title' : 'offer-title'}>{offer.title}</span>
      {/* Once it is sent, this is when it was sent. */}
      <span className={cx('offer__age', unread && isNew && 'offer__age--new')}>
        {/* The word for what the yellow tag shows. */}
        {unread && isNew && <VisuallyHidden>{t.offers.newBadge} </VisuallyHidden>}
        {timeOf(date) != null ? formatAgeShort(date, lang) : <span aria-hidden="true">–</span>}
      </span>
      {meta && <span className="offer__meta">{meta}</span>}
      <span className="offer__pay">
        {hourly ? (
          <span className="offer__amount">{hourly.exact ? hourly.text : `≈ ${hourly.text}`}</span>
        ) : (
          !salary && <span className="offer__none">{t.salary.notListed}</span>
        )}
        {salary && !hourly?.exact && <span className="offer__listed">{salary}</span>}
      </span>
      {(reasons.length > 0 || offer.remote_hint || cv || flagged) && (
        <span className="offer__flags">
          {flagged && <StatusPill status={status} />}
          {cv && <span className={cx('offer__cv', cv === 'ready' && 'offer__cv--ready')}>{t.cv.states[cv]}</span>}
          {reasons.length > 0 && (
            <span className="offer__against">
              <Icon icon={TriangleAlert} className="offer__against-icon" />
              {reasons.map((reason) => reasonLabel(reason, t, lang)).join(' · ')}
            </span>
          )}
          {offer.remote_hint && <span className="offer__maybe">{t.offers.maybeBadge}</span>}
        </span>
      )}
      {/* Once it is sent, only the answer matters. */}
      {!sent && <Match offer={offer} />}
    </>
  )

  if (preview) return <div className={cx('offer-preview', unread && 'offer--unread')}>{content}</div>
  return (
    <a
      className={cx(
        'offer',
        unread && 'offer--unread',
        selected && 'offer--selected',
        status === 'DISMISSED' && 'offer--dismissed',
      )}
      href={withOffer(location.href, offer.external_id)}
      // Closing the details finds the row again by this, to hand focus back (OffersPage).
      data-offer={offer.external_id}
      aria-current={selected ? 'true' : undefined}
      onClick={(event) => {
        if (!plainClick(event)) return
        event.preventDefault()
        openOffer(offer.external_id)
      }}
    >
      {content}
    </a>
  )
}
