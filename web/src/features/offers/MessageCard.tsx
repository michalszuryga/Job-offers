import { Copy } from 'lucide-react'
import { Button, useToast } from '../../components/ui'
import { useI18n } from '../../i18n'
import './MessageCard.css'

// The draft that came with the analysis, to paste into the form or a chat: the owner's approved sentences
// in the offer's language.
export function MessageCard({ text }: { text: string }) {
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
      <p className="message__text">{text}</p>
    </section>
  )
}
