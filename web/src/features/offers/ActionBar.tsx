import { ExternalLink, ThumbsDown } from 'lucide-react'
import { useLayoutEffect, useRef } from 'react'
import { Button, VisuallyHidden } from '../../components/ui'
import { useI18n } from '../../i18n'
import { AppliedButton } from './DetailsHeader'
import './ActionBar.css'

interface Props {
  // Null hides or disables each, where it no longer applies (DetailsView).
  onDismiss: (() => void) | null
  onApplied: (() => void) | null
  url: string
}

// The phone's details actions (§4.8), pinned to the bottom: 64 px plus the home indicator.
// Skip it, open it, say you sent it: one tap each, saved at once. To fit 360 px the first two
// stack their label under the icon.
export function ActionBar({ onDismiss, onApplied, url }: Props) {
  const { t } = useI18n()
  const barRef = useRef<HTMLDivElement>(null)

  // The Toaster's contract (Toaster.css): while mounted, publish the bar's full rendered
  // height, safe area included, so a toast sits above it and not over it.
  useLayoutEffect(() => {
    const bar = barRef.current
    if (!bar) return
    const root = document.documentElement
    const measure = () => root.style.setProperty('--actionbar-h', `${bar.offsetHeight}px`)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(bar)
    return () => {
      observer.disconnect()
      root.style.removeProperty('--actionbar-h')
    }
  }, [])

  return (
    <div ref={barRef} className="action-bar">
      {onDismiss && (
        <Button variant="secondary" icon={ThumbsDown} aria-keyshortcuts="x" className="action-bar__small" onClick={onDismiss}>
          {t.details.dismiss}
        </Button>
      )}
      <AppliedButton onApplied={onApplied} className="action-bar__small" />
      <Button href={url} target="_blank" rel="noopener noreferrer" trailingIcon={ExternalLink} className="action-bar__open">
        {t.details.openOffer}
        <VisuallyHidden> {t.details.newTab}</VisuallyHidden>
      </Button>
    </div>
  )
}
