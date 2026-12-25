import { useRef } from 'react'
import { CircleAlert, RefreshCw, TriangleAlert } from 'lucide-react'
import { cx, Icon, IconButton } from '../../components/ui'
import { useI18n, type Messages } from '../../i18n'
import type { SourceHealth } from '../../lib/sources'
import './BatchHeader.css'

interface Props {
  // What the list holds, in the view's own terms (OffersPage).
  summary: string
  // Potentially remote offers the Remote work mode is leaving out.
  hiddenMaybe: number
  onShowMaybe: () => void
  // How the last fetch went; null in views it has no part in.
  health: SourceHealth | null
  refreshing: boolean
  onRefresh: () => void
  onSources: () => void
}

// "Pracuj.pl failed" or "2 sources failed" (warning); partial alone is neutral (§4.5).
// Nothing to report: no chip.
function chipLabel(health: SourceHealth | null, t: Messages): string | null {
  if (!health) return null
  if (health.failed.length === 1) return t.sources.failedOne(health.failed[0].name)
  if (health.failed.length > 1) return t.sources.failedMany(health.failed.length)
  if (health.partial.length > 0) return t.sources.partialCount(health.partial.length)
  return null
}

// One line over the list: what is in it, how fresh it is, and which boards had trouble.
export function BatchHeader({ summary, hiddenMaybe, onShowMaybe, health, refreshing, onRefresh, onSources }: Props) {
  const { t } = useI18n()
  const chip = chipLabel(health, t)
  const failed = health?.state === 'failed'
  const summaryRef = useRef<HTMLParagraphElement>(null)
  const showMaybe = () => {
    // The button goes once its offers show, so the line it was in keeps the focus.
    summaryRef.current?.focus()
    onShowMaybe()
  }

  return (
    <div className="batch">
      <p ref={summaryRef} tabIndex={-1} className="batch__summary" aria-live="polite">
        {summary}
        {hiddenMaybe > 0 && (
          <>
            {' · '}
            <button type="button" className="batch__maybe" onClick={showMaybe}>
              {t.offers.showMaybe(hiddenMaybe)}
            </button>
          </>
        )}
      </p>
      {chip && (
        <button type="button" className={cx('batch__chip', failed && 'batch__chip--failed')} onClick={onSources}>
          <Icon icon={failed ? TriangleAlert : CircleAlert} className="batch__chip-icon" />
          <span className="batch__chip-label">{chip}</span>
        </button>
      )}
      <IconButton
        icon={RefreshCw}
        aria-label={t.batch.refresh}
        className={cx('batch__refresh', refreshing && 'batch__refresh--busy')}
        aria-busy={refreshing || undefined}
        // Already loading: a second press would only queue the same request.
        onClick={refreshing ? undefined : onRefresh}
      />
    </div>
  )
}
