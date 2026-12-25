import { Copy, TriangleAlert } from 'lucide-react'
import { Button, Icon, useToast } from '../../components/ui'
import { useI18n } from '../../i18n'
import './MessageCard.css'

// The draft written with the analysis, to paste into the form or a chat. In the offer's language.
// `check`: names in it that the owner's facts don't have, so maybe not true.
export function MessageCard({ text, check }: { text: string; check: readonly string[] }) {
  const { t } = useI18n()
  const toast = useToast()
  const copy = () =>
    navigator.clipboard.writeText(text).then(
      () => toast.show({ message: t.message.copied }),
      () => toast.show({ message: t.message.copyFailed }),
    )
  return (
    <section className="message">
      <div className="message__head">
        <h3 className="message__heading">{t.message.heading}</h3>
        <Button variant="secondary" size="sm" icon={Copy} onClick={() => void copy()}>
          {t.message.copy}
        </Button>
      </div>
      {check.length > 0 && (
        <p className="message__check">
          <Icon icon={TriangleAlert} className="message__check-icon" />
          {t.message.check(check.join(', '))}
        </p>
      )}
      <p className="message__text">{text}</p>
    </section>
  )
}
