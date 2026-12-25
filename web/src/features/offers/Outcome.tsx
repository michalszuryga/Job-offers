import { Button } from '../../components/ui'
import { useI18n } from '../../i18n'
import { formatAgo, timeOf } from '../../lib/format'
import type { Offer, Status } from '../../lib/types'
import './Outcome.css'

interface Props {
  offer: Offer
  onStatus: (status: Status) => void
}

// Once an application is sent: what came of it, in one tap. Pressing the chosen answer again
// takes it back. Withdrawn is rare, so it stays in the status list (TrackingForm).
export function Outcome({ offer, onStatus }: Props) {
  const { t, lang } = useI18n()
  const status = offer.application_status
  if (status !== 'APPLIED' && status !== 'INTERVIEW' && status !== 'REJECTED') return null
  const answer = (value: 'INTERVIEW' | 'REJECTED', label: string) => (
    <Button
      variant="secondary"
      aria-pressed={status === value}
      className="outcome__answer"
      onClick={() => onStatus(status === value ? 'APPLIED' : value)}
    >
      {label}
    </Button>
  )
  return (
    <section className="outcome">
      <h3 className="outcome__heading">{t.outcome.question}</h3>
      <div className="outcome__answers">
        {answer('INTERVIEW', t.outcome.interview)}
        {answer('REJECTED', t.outcome.rejected)}
      </div>
      {timeOf(offer.applied_at) != null && <p className="outcome__sent">{t.outcome.applied(formatAgo(offer.applied_at, lang))}</p>}
    </section>
  )
}
