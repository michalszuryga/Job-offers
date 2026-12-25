import { useId } from 'react'
import { cx } from '../../components/ui'
import { useI18n } from '../../i18n'
import { VIEWS, type View } from '../../lib/prefs'
import './ViewTabs.css'

interface Props {
  value: View
  onChange: (view: View) => void
  // How many wait in a view: new offers to review, CVs to send. Zero shows no number.
  counts: Partial<Record<View, number>>
  // Views to leave out: the demo makes no CVs.
  hidden?: readonly View[]
  className?: string
}

// The four lists, as tabs on the bar. Native radios, so arrow keys and form semantics work.
export function ViewTabs({ value, onChange, counts, hidden = [], className }: Props) {
  const { t } = useI18n()
  const name = useId()
  return (
    <fieldset className={cx('views', className)}>
      <legend className="visually-hidden">{t.views.label}</legend>
      {VIEWS.filter((view) => !hidden.includes(view)).map((view) => (
        <label key={view} className="views__tab">
          <input
            type="radio"
            className="views__input"
            name={name}
            value={view}
            checked={view === value}
            onChange={() => onChange(view)}
          />
          <span className="views__label">
            {t.views.names[view]}
            {(counts[view] ?? 0) > 0 && <span className="views__count"> {counts[view]}</span>}
          </span>
        </label>
      ))}
    </fieldset>
  )
}
