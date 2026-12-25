import { Search } from 'lucide-react'
import { RadioChips, Select, TextField } from '../../components/ui'
import { useI18n } from '../../i18n'
import { VIEW_FILTERS, WORK_MODES, type FilterField, type Filters, type SortKey, type WorkMode } from '../../lib/prefs'
import { isStatus } from '../../lib/status'
import { minScoreOptions, sortOptions, sourceOptions, statusOptions, windowOptions, workOptions } from './filterOptions'
import './FilterPanel.css'

export type FilterChange = (patch: Partial<Filters>) => void

interface Props {
  filters: Filters
  onChange: FilterChange
  // Board names in the loaded offers.
  sources: readonly string[]
  // Not where the search is on the page already (the desktop's bar).
  withSearch: boolean
}

// The filter controls of the current view (§4.6). Every change applies at once; the sheet's
// "Show N offers" only closes it.
export function FilterPanel({ filters, onChange, sources, withSearch }: Props) {
  const { t } = useI18n()
  const has = (field: FilterField) => VIEW_FILTERS[filters.view].includes(field)
  // The CVs and the applications come in an order of their own (lib/format.ts orderOffers).
  const sorted = filters.view === 'new' || filters.view === 'all'

  return (
    <div className="filter-panel">
      {withSearch && (
        <TextField
          label={t.filters.search}
          type="search"
          icon={Search}
          value={filters.query}
          onChange={(event) => onChange({ query: event.target.value })}
          onClear={() => onChange({ query: '' })}
          clearLabel={t.filters.clearSearch}
        />
      )}
      {has('window') && (
        <RadioChips
          legend={t.filters.published}
          options={windowOptions(t)}
          value={filters.window}
          onChange={(window) => onChange({ window })}
        />
      )}
      {has('minScore') && (
        <RadioChips
          legend={t.filters.minScore}
          options={minScoreOptions(t)}
          value={filters.minScore}
          onChange={(minScore) => onChange({ minScore })}
        />
      )}
      {has('status') && (
        <Select
          label={t.filters.status}
          options={statusOptions(t)}
          value={filters.status}
          onChange={(event) => {
            const value = event.target.value
            onChange({ status: isStatus(value) ? value : 'ALL' })
          }}
        />
      )}
      {has('source') && (
        <Select
          label={t.filters.source}
          options={sourceOptions(t, sources, filters.source)}
          value={filters.source}
          onChange={(event) => onChange({ source: event.target.value })}
        />
      )}
      {has('work') && (
        <Select
          label={t.filters.work}
          options={workOptions(t)}
          value={filters.work}
          onChange={(event) => {
            const value = event.target.value as WorkMode
            onChange({ work: WORK_MODES.includes(value) ? value : 'remote' })
          }}
        />
      )}
      {sorted && (
        <Select
          label={t.filters.sortLabel}
          options={sortOptions(t)}
          value={filters.sort}
          onChange={(event) => onChange({ sort: event.target.value as SortKey })}
        />
      )}
    </div>
  )
}
