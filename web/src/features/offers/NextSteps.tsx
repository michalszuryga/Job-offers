import { useId, type ReactNode } from 'react'
import { Button, Kbd } from '../../components/ui'
import { useI18n } from '../../i18n'
import { nextFetch, type SentCount } from '../../lib/batch'
import type { View } from '../../lib/prefs'
import { setShortcutsHelp, useShortcutsEnabled } from '../../lib/shortcuts'
import './NextSteps.css'

interface Props {
  // New offers still to review, and the way to the best of them.
  toReview: number
  onStart: () => void
  cvsReady: number
  sent: SentCount
  onView: (view: View) => void
}

function Step({ title, action, children }: { title: string; action?: ReactNode; children?: ReactNode }) {
  return (
    <li className="next__step">
      <div className="next__text">
        <p className="next__title">{title}</p>
        {children && <p className="next__detail">{children}</p>}
      </div>
      {action}
    </li>
  )
}

// The triage keys in short, and the way to the full list, which is also where shortcuts come
// back on once turned off.
function KeyHints() {
  const { t } = useI18n()
  const enabled = useShortcutsEnabled()
  const hints = [
    { keys: ['j', 'k'], label: t.shortcuts.hintNext },
    { keys: ['x'], label: t.shortcuts.hintDismiss },
    { keys: ['o'], label: t.shortcuts.hintOriginal },
  ]
  return (
    <div className="next__keys">
      {enabled ? (
        <ul className="next__key-list" aria-label={t.shortcuts.hintsLabel}>
          {hints.map(({ keys, label }) => (
            <li key={label} className="next__key">
              {keys.map((key) => (
                <Kbd key={key}>{key}</Kbd>
              ))}
              {label}
            </li>
          ))}
        </ul>
      ) : (
        <p className="next__key-list">{t.shortcuts.off}</p>
      )}
      <Button variant="ghost" size="sm" aria-keyshortcuts={enabled ? '?' : undefined} onClick={() => setShortcutsHelp(true)}>
        {enabled ? t.shortcuts.hintAll : t.shortcuts.title}
      </Button>
    </div>
  )
}

// Desktop with no offer open (§4.7): the right pane says what to do now, most useful first.
export function NextSteps({ toReview, onStart, cvsReady, sent, onView }: Props) {
  const { t } = useI18n()
  const headingId = useId()
  const next = nextFetch()

  return (
    <section className="next" aria-labelledby={headingId}>
      <h2 id={headingId} className="next__heading">
        {t.next.heading}
      </h2>
      <ul className="next__list">
        {toReview > 0 ? (
          <Step title={t.next.toReview(toReview)} action={<Button onClick={onStart}>{t.next.start}</Button>} />
        ) : (
          <Step title={t.next.nothingNew}>{t.offers.nextFetch(next.today, next.time)}</Step>
        )}
        {cvsReady > 0 && (
          <Step
            title={t.next.cvReady(cvsReady)}
            action={
              <Button variant="signal" onClick={() => onView('cv')}>
                {t.next.showCvs}
              </Button>
            }
          />
        )}
        {sent.sent > 0 && (
          <Step
            title={t.next.sent(sent.sent)}
            action={
              <Button variant="secondary" onClick={() => onView('sent')}>
                {t.next.showSent}
              </Button>
            }
          >
            {t.next.answered(sent.answered, sent.quiet)}
          </Step>
        )}
      </ul>
      <KeyHints />
    </section>
  )
}
