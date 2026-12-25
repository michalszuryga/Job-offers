// What is known about an offer beyond its score: how it fits the owner's CV (job_finder/prepare.py
// judge, storage.py save_ai_analysis), what in the text speaks against it (blockers.py), and the
// CV made for it. All of it is JSON text written by the Python side, so a bad value reads as
// "nothing known" instead of failing the page.

export const VERDICTS = ['strong', 'medium', 'weak'] as const
export type Verdict = (typeof VERDICTS)[number]

export interface Fit {
  verdict: Verdict
  met: number
  total: number
  missing: string[]
  // Why the offer is out whatever else fits, e.g. a language; empty for none.
  blocker: string
}

export interface Blocker {
  what: string
  // The words in the offer that say so; empty when the numbers do (a low rate).
  phrase: string
}

export type Covered = 'yes' | 'partial' | 'no'

export interface Requirement {
  text: string
  core: boolean
  covered: Covered
}

export interface Analysis {
  requirements: Requirement[]
  nice: string[]
  // An earlier application this offer repeats: "QA Engineer — Acme".
  sameAs: string
  // A draft for the recruiter.
  message: string
  // Names the draft mentions but the owner's facts don't, to check before sending.
  messageCheck: string[]
  cvError: string
}

export const CV_STATES = ['requested', 'ready', 'failed'] as const
export type CvState = (typeof CV_STATES)[number]

function parse(text: unknown): unknown {
  if (typeof text !== 'string' || !text) return null
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
const text = (value: unknown) => (typeof value === 'string' ? value.trim() : '')
const count = (value: unknown) => (typeof value === 'number' && Number.isFinite(value) ? Math.max(0, value) : 0)
const texts = (value: unknown) => (Array.isArray(value) ? value.filter((v): v is string => typeof v === 'string' && v !== '') : [])

export function parseFit(raw: unknown): Fit | null {
  const fit = parse(raw)
  if (!isRecord(fit) || !VERDICTS.includes(fit.verdict as Verdict)) return null
  return {
    verdict: fit.verdict as Verdict,
    met: count(fit.met),
    total: count(fit.total),
    missing: texts(fit.missing),
    blocker: text(fit.blocker),
  }
}

export function parseBlockers(raw: unknown): Blocker[] {
  const list = parse(raw)
  if (!Array.isArray(list)) return []
  return list.flatMap((item) =>
    Array.isArray(item) && text(item[0]) ? [{ what: text(item[0]), phrase: text(item[1]) }] : [],
  )
}

export function parseCvState(raw: unknown): CvState | null {
  return CV_STATES.includes(raw as CvState) ? (raw as CvState) : null
}

export function parseAnalysis(raw: unknown): Analysis | null {
  const found = parse(raw)
  if (!isRecord(found)) return null
  const requirements = Array.isArray(found.requirements) ? found.requirements : []
  return {
    requirements: requirements.flatMap((item): Requirement[] =>
      isRecord(item) && text(item.text)
        ? [{
            text: text(item.text),
            core: item.core === true,
            covered: item.covered === 'yes' || item.covered === 'partial' ? item.covered : 'no',
          }]
        : [],
    ),
    nice: texts(found.nice),
    sameAs: text(found.same_as),
    message: text(found.message),
    messageCheck: texts(found.message_check),
    cvError: text(found.cv_error),
  }
}

export type BlockerKind = 'language' | 'office' | 'hybrid' | 'country' | 'rate' | 'other'

// The kinds blockers.py names, by how each label starts, so both languages can say them.
const KINDS: readonly [start: string, kind: BlockerKind][] = [
  ['wymagany ', 'language'],
  ['dni w biurze', 'office'],
  ['hybryda', 'hybrid'],
  ['kraj spoza', 'country'],
  ['stawka', 'rate'],
]

export function blockerKind(what: string): BlockerKind {
  return KINDS.find(([start]) => what.startsWith(start))?.[1] ?? 'other'
}

// Every reason against the offer, once: the analysis' own, then the ones found in the text.
export function reasonsAgainst(offer: { fit?: Fit | null; blockers?: readonly Blocker[] }): Blocker[] {
  const found = offer.blockers ?? []
  const own = offer.fit?.blocker
  return own && !found.some((blocker) => blocker.what === own) ? [{ what: own, phrase: '' }, ...found] : [...found]
}

// How far up "Best match" an offer goes before its score counts: analysed and fitting first,
// not analysed yet in the middle, a weak fit or anything with a reason against it last.
export function matchRank(offer: { fit?: Fit | null; blockers?: readonly Blocker[] }): number {
  if (reasonsAgainst(offer).length > 0) return 0
  switch (offer.fit?.verdict) {
    case 'strong': return 4
    case 'medium': return 3
    case 'weak': return 1
    default: return 2
  }
}
