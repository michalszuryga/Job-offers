import { Search, SlidersHorizontal } from 'lucide-react'
import { createPortal } from 'react-dom'
import { useAppBarSlot } from '../../components/shell/appBarSlot'
import { IconButton, TextField } from '../../components/ui'
import { useI18n } from '../../i18n'
import type { Filters, View } from '../../lib/prefs'
import type { FilterChange } from './FilterPanel'
import { ViewTabs } from './ViewTabs'
import './Toolbar.css'

interface Props {
  // ≥ 1024 px: inside the app bar, with the search. Below: its own row under it.
  wide: boolean
  filters: Filters
  onChange: FilterChange
  counts: Partial<Record<View, number>>
  hidden?: readonly View[]
  // How many filters are on, not counting a search that is in sight.
  active: number
  onOpenFilters: () => void
}

// Which list, and the way to narrow it. Everything else is behind Filters.
export function Toolbar({ wide, filters, onChange, counts, hidden, active, onOpenFilters }: Props) {
  const { t } = useI18n()
  const slot = useAppBarSlot()
  const tabs = <ViewTabs value={filters.view} onChange={(view) => onChange({ view })} counts={counts} hidden={hidden} />
  const filterButton = (
    <IconButton
      icon={SlidersHorizontal}
      aria-label={t.filters.label}
      badge={active}
      aria-haspopup="dialog"
      className="toolbar__filters"
      onClick={onOpenFilters}
    />
  )
  if (wide) {
    return slot && createPortal(
      <>
        {tabs}
        <TextField
          label={t.filters.search}
          hideLabel
          placeholder={t.filters.search}
          type="search"
          icon={Search}
          value={filters.query}
          onChange={(event) => onChange({ query: event.target.value })}
          onClear={() => onChange({ query: '' })}
          clearLabel={t.filters.clearSearch}
          className="toolbar__search"
        />
        {filterButton}
      </>,
      slot,
    )
  }
  return (
    <div className="toolbar">
      {tabs}
      {filterButton}
    </div>
  )
}
