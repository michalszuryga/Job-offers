import { X } from 'lucide-react'
import { Button, Icon } from '../../components/ui'
import { useI18n, type Messages } from '../../i18n'
import { clearFilters, DEFAULT_FILTERS, type FilterField, type Filters } from '../../lib/prefs'
import type { FilterChange } from './FilterPanel'
import './ActiveFilterChips.css'

function chipLabel(field: FilterField, filters: Filters, t: Messages): string {
  switch (field) {
    case 'window': return t.filters.windows[filters.window]
    case 'minScore': return t.filters.scoreChip(filters.minScore)
    case 'status': return filters.status === 'ALL' ? '' : t.status[filters.status]
    case 'source': return filters.source
    case 'query': return t.filters.queryChip(filters.query.trim())
    case 'work': return t.filters.works[filters.work]
  }
}

interface Props {
  filters: Filters
  // The filters to show: on, and not in sight elsewhere (OffersPage).
  fields: readonly FilterField[]
  onChange: FilterChange
}

// What the Filters sheet is hiding (§4.5), one chip each, each removing its own filter, then
// "Clear all". Nothing at all when no filter is on.
export function ActiveFilterChips({ filters, fields, onChange }: Props) {
  const { t } = useI18n()
  if (fields.length === 0) return null

  return (
    <div className="filter-chips" role="group" aria-label={t.filters.active}>
      <ul className="filter-chips__list">
        {fields.map((field) => {
          const label = chipLabel(field, filters, t)
          return (
            <li key={field}>
              <button
                type="button"
                className="filter-chips__chip"
                aria-label={t.filters.remove(label)}
                onClick={() => onChange({ [field]: DEFAULT_FILTERS[field] })}
              >
                <span className="filter-chips__label">{label}</span>
                <Icon icon={X} className="filter-chips__x" />
              </button>
            </li>
          )
        })}
      </ul>
      <Button variant="ghost" size="sm" className="filter-chips__clear" onClick={() => onChange(clearFilters(filters))}>
        {t.filters.clearAll}
      </Button>
    </div>
  )
}
