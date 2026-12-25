import { FileText, Inbox, RotateCw, SearchX, Send } from 'lucide-react'
import { Button, Callout, EmptyState } from '../../components/ui'
import { useI18n } from '../../i18n'
import { nextFetch } from '../../lib/batch'
import { activeFilters, clearFilters, type Filters } from '../../lib/prefs'
import type { FilterChange } from './FilterPanel'
import './ListStates.css'

interface EmptyProps {
  filters: Filters
  // Size of the New set: an empty New view says so, whatever else is set.
  batchSize: number
  onChange: FilterChange
}

// Nothing to list (§4.10), with one way out each. A view with nothing in it says what fills it;
// otherwise the filters are cleared, or the potentially remote offers shown, which only the work
// mode was hiding.
export function EmptyList({ filters, batchSize, onChange }: EmptyProps) {
  const { t } = useI18n()
  const { view } = filters
  if (view === 'new' && batchSize === 0) {
    const next = nextFetch()
    return (
      <EmptyState
        icon={Inbox}
        title={t.offers.emptyNew}
        actions={
          <Button variant="secondary" onClick={() => onChange({ ...clearFilters(filters), view: 'all', window: '3d' })}>
            {t.offers.showRecent}
          </Button>
        }
      >
        {t.offers.nextFetch(next.today, next.time)}
      </EmptyState>
    )
  }
  const filtered = activeFilters(filters).length > 0
  if (!filtered && (view === 'cv' || view === 'sent')) {
    return (
      <EmptyState
        icon={view === 'cv' ? FileText : Send}
        title={view === 'cv' ? t.offers.emptyCv : t.offers.emptySent}
        actions={
          <Button variant="secondary" onClick={() => onChange({ view: 'new' })}>
            {t.offers.showNew}
          </Button>
        }
      >
        {view === 'cv' ? t.offers.emptyCvHint : t.offers.emptySentHint}
      </EmptyState>
    )
  }
  return (
    <EmptyState
      icon={SearchX}
      title={t.offers.empty}
      actions={
        <Button variant="secondary" onClick={() => onChange(filtered ? clearFilters(filters) : { work: 'all' })}>
          {filtered ? t.offers.clearFilters : t.offers.showAll}
        </Button>
      }
    />
  )
}

interface ErrorProps {
  // The raw Supabase text, for "Technical details" only.
  detail: string
  onRetry: () => void
}

// "Couldn't load offers" (§4.10): friendly words, Try again, the raw error folded away. Also
// above a list whose refresh failed, which keeps the offers it had.
export function LoadError({ detail, onRetry }: ErrorProps) {
  const { t } = useI18n()
  return (
    <Callout
      tone="danger"
      className="list-error"
      title={<span role="alert">{t.offers.loadError}</span>}
      actions={
        <Button variant="secondary" size="sm" icon={RotateCw} onClick={onRetry}>
          {t.common.tryAgain}
        </Button>
      }
      details={detail}
    />
  )
}
