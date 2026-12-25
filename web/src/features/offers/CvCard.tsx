import { ChevronRight, Download, FileText, RotateCw } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Button, Icon } from '../../components/ui'
import { useI18n } from '../../i18n'
import { hasNewSentences, parseNotes, savePdf } from '../../lib/cvFile'
import { useDataSource } from '../../lib/dataSource'
import { cvStateOf } from '../../lib/format'
import type { Offer, OfferCv } from '../../lib/types'
import './CvCard.css'

interface Props {
  offer: Offer
  // Which load of the list the offer is from (useDashboard).
  version: number
  // Why the last attempt failed, from the offer's analysis; empty when it didn't, or unknown.
  error: string
  onRequest: (offer: Offer) => void
}

// The CV made for this offer: ask for one, wait, then save the PDF. `prepare` on the owner's own
// computer makes it (job_finder/prepare.py), so asking only leaves a request.
export function CvCard({ offer, version, error, onRequest }: Props) {
  const { t } = useI18n()
  const { loadCv } = useDataSource()
  const [loaded, setLoaded] = useState<{ version: number; cv: OfferCv | 'error' } | null>(null)
  const [attempt, setAttempt] = useState(0)
  const id = offer.external_id
  const state = cvStateOf(offer)

  // Loaded before it is asked for: the phone's share sheet opens only straight from a tap. Again
  // with every refresh, as another one may have been made since.
  useEffect(() => {
    if (state !== 'ready' || !loadCv) return
    let current = true
    loadCv(id).then(
      (cv) => current && setLoaded({ version, cv }),
      () => current && setLoaded({ version, cv: 'error' }),
    )
    return () => {
      current = false
    }
  }, [state, id, loadCv, attempt, version])

  // A file read with an earlier load of the list may be the one since replaced: not to be sent.
  const cv = loaded?.version === version ? loaded.cv : null
  const ready = cv && cv !== 'error' ? cv : null
  const read = loaded && loaded.cv !== 'error' ? loaded.cv : null
  const notes = read ? parseNotes(read.notes) : []

  // What was pressed here goes away with the state it belongs to. Whatever stands in its place
  // takes the focus, so the keyboard stays in the card.
  const cardRef = useRef<HTMLElement>(null)
  const focused = useRef(false)
  useLayoutEffect(() => {
    const active = document.activeElement
    if (!focused.current || (active != null && active !== document.body)) return
    cardRef.current?.querySelector<HTMLElement>('button, [tabindex]')?.focus()
  }, [state, cv])
  const ask = () => {
    // Also where a tap doesn't focus a button (Safari).
    focused.current = true
    onRequest(offer)
  }

  return (
    <section
      ref={cardRef}
      className="cv"
      onFocus={() => {
        focused.current = true
      }}
      onBlur={() => {
        focused.current = false
      }}
    >
      <h3 className="cv__heading">{t.cv.heading}</h3>
      {state === null && (
        <div className="cv__row">
          <Button variant="signal" icon={FileText} onClick={ask}>
            {t.cv.make}
          </Button>
          <p className="cv__hint">{t.cv.hint}</p>
        </div>
      )}
      {state === 'requested' && (
        <p tabIndex={-1} className="cv__waiting">
          <Icon icon={RotateCw} className="cv__icon" />
          {t.cv.requested}
        </p>
      )}
      {state === 'failed' && (
        <div className="cv__row">
          <Button variant="secondary" icon={RotateCw} onClick={ask}>
            {t.common.tryAgain}
          </Button>
          <p className="cv__hint">
            {t.cv.failed} {error}
          </p>
        </div>
      )}
      {state === 'ready' && cv === 'error' && (
        <div className="cv__row">
          <Button
            variant="secondary"
            icon={RotateCw}
            onClick={() => {
              focused.current = true
              setLoaded(null)
              setAttempt((n) => n + 1)
            }}
          >
            {t.common.tryAgain}
          </Button>
          <p className="cv__hint">{t.cv.loadFailed}</p>
        </div>
      )}
      {state === 'ready' && cv !== 'error' && (
        <>
          <div className="cv__row">
            <Button variant="signal" icon={Download} loading={!ready} onClick={() => ready && void savePdf(ready)}>
              {t.cv.save}
            </Button>
            {read && <p className="cv__hint">{hasNewSentences(notes) ? t.cv.readFirst : t.cv.ready}</p>}
          </div>
          {error && <p className="cv__hint">{t.cv.againFailed(error)}</p>}
          {notes.length > 0 && (
            <details className="cv__notes">
              <summary className="cv__notes-summary">
                <Icon icon={ChevronRight} className="cv__chevron" />
                {t.cv.notes}
              </summary>
              {/* Written by the Python side, in Polish whatever the page's language. */}
              <div lang="pl" className="cv__sections">
                {notes.map((section) => (
                  <div key={section.heading}>
                    <h4>{section.heading}</h4>
                    <ul>
                      {section.items.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
              <Button variant="ghost" size="sm" icon={RotateCw} onClick={ask}>
                {t.cv.again}
              </Button>
            </details>
          )}
        </>
      )}
    </section>
  )
}
