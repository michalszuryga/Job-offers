import type { Lang, Messages } from '../../i18n'
import { blockerKind, type Blocker } from '../../lib/fit'

// "wymagany niemiecki", as the database has it, in Polish; the kind's name in other languages.
export function reasonLabel({ what }: Blocker, t: Messages, lang: Lang): string {
  const kind = blockerKind(what)
  return lang === 'pl' || kind === 'other' ? what : t.fit.reasons[kind]
}
