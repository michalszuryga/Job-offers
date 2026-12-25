import { formatNumber, type Lang } from '../i18n/intl'
import { messagesFor } from '../i18n/messages'
import { matchRank, type CvState } from './fit'
import type { Filters, PublishedWindow, SortKey } from './prefs'
import { hourlyRangePln, isPlnPerHour, isPlnPerMonth, monthlySalaryPln, salaryPeriod, type SalaryConfig, type SalaryFields } from './salary'
import { wasSent } from './status'
import type { Offer } from './types'

export { formatNumber }
export type { SortKey }

const WINDOW_HOURS: Record<Exclude<PublishedWindow, 'any'>, number> = { '24h': 24, '3d': 72, '7d': 168 }

interface FilterContext {
  now?: number
  // The last day's new ids: the New view shows exactly those, whatever their dates say.
  newIds?: ReadonlySet<string>
}

const NONE: ReadonlySet<string> = new Set()

// Narrows only; the order is orderOffers' job. Each view uses only its own filters
// (lib/prefs.ts VIEW_FILTERS).
export function applyFilters(offers: readonly Offer[], filters: Filters, { now = Date.now(), newIds = NONE }: FilterContext = {}): Offer[] {
  const query = filters.query.trim().toLowerCase()
  return offers.filter((offer) => {
    if (filters.source !== 'ALL' && offer.source !== filters.source) return false
    if (query && !`${offer.title ?? ''} ${offer.company ?? ''}`.toLowerCase().includes(query)) return false
    if (filters.view === 'sent') return wasSent(offer.application_status)
    if (filters.view === 'cv') return cvWaiting(offer)
    if ((offer.score ?? 0) < filters.minScore) return false
    if (filters.work !== 'all' && Boolean(offer.remote_hint) !== (filters.work === 'maybe')) return false
    if (filters.view === 'new') return newIds.has(offer.external_id)
    if (filters.status !== 'ALL' && (offer.application_status ?? 'TO_REVIEW') !== filters.status) return false
    if (filters.window !== 'any') {
      // No reliable date means we can't say it's recent, so it's hidden here.
      const published = publishedTime(offer)
      if (published == null || now - published > WINDOW_HOURS[filters.window] * 3_600_000) return false
    }
    return true
  })
}

// Nobody makes CVs for dismissed offers, so on one of those an old request counts for nothing.
export function cvStateOf(offer: Offer): CvState | null {
  return offer.cv_state === 'requested' && offer.application_status === 'DISMISSED' ? null : (offer.cv_state ?? null)
}

// A tailored CV, asked for or made, for an offer still to be answered.
export function cvWaiting(offer: Offer): boolean {
  return offer.cv_state != null && !wasSent(offer.application_status) && offer.application_status !== 'DISMISSED'
}

// "20 000–25 000 PLN/month"; empty when no amount is listed.
export function formatSalary(offer: SalaryFields, lang: Lang): string {
  const values = [offer.salary_min, offer.salary_max].filter((v): v is number => v != null)
  if (values.length === 0) return ''
  const amounts = [...new Set(values.map((v) => formatNumber(v, lang)))].join('–')
  const period = salaryPeriod(offer.salary_period)
  const suffix = `${offer.salary_currency ?? ''}${period ? messagesFor(lang).salary.periods[period] : ''}`
  return suffix ? `${amounts} ${suffix}` : amounts
}

// "≈ 29 568 PLN/month", or null when the offer is already PLN/month or can't be converted.
export function formatApproxMonthly(offer: SalaryFields, lang: Lang, salaryCfg: SalaryConfig = {}): string | null {
  if (isPlnPerMonth(offer)) return null
  const monthly = monthlySalaryPln(offer, salaryCfg)
  return monthly == null ? null : messagesFor(lang).salary.approxMonthly(formatNumber(monthly, lang))
}

// "125–156 PLN/h", so offers paid by the hour, the month or in euros compare at a glance; null
// when it can't be converted. `exact` is false for a converted amount.
export function formatHourly(offer: SalaryFields, lang: Lang, salaryCfg: SalaryConfig = {}): { text: string; exact: boolean } | null {
  const range = hourlyRangePln(offer, salaryCfg)
  if (!range) return null
  const amounts = [...new Set(range.map((value) => formatNumber(value, lang)))].join('–')
  return { text: `${amounts} PLN${messagesFor(lang).salary.periods.hour}`, exact: isPlnPerHour(offer) }
}

// Breakdown points with their sign: "+20", "−15" (a real minus), "0". Halves survive rounding.
export function formatPoints(points: number, lang: Lang): string {
  const text = formatNumber(Math.abs(points), lang, 1)
  return points > 0 ? `+${text}` : points < 0 ? `\u2212${text}` : text
}

// Milliseconds since the epoch, or null for a missing or unparseable date. Callers
// branch on null before building a sentence around formatAgo's stand-alone fallback.
export function timeOf(iso: string | null | undefined): number | null {
  const time = iso ? Date.parse(iso) : NaN
  return Number.isNaN(time) ? null : time
}

type Age = { unit: 'now' | 'minutes' | 'hours' | 'days'; n: number }

function age(iso: string | null, now: number): Age | null {
  const then = timeOf(iso)
  if (then == null) return null
  const minutes = Math.max(0, Math.round((now - then) / 60_000))
  if (minutes < 1) return { unit: 'now', n: 0 }
  if (minutes < 60) return { unit: 'minutes', n: minutes }
  if (minutes < 48 * 60) return { unit: 'hours', n: Math.round(minutes / 60) }
  return { unit: 'days', n: Math.round(minutes / (24 * 60)) }
}

// "3 h ago" / "3 godz. temu".
export function formatAgo(iso: string | null, lang: Lang, now = Date.now()): string {
  const time = messagesFor(lang).time
  const value = age(iso, now)
  if (!value) return time.unknown
  switch (value.unit) {
    case 'now': return time.justNow
    case 'minutes': return time.minutesAgo(value.n)
    case 'hours': return time.hoursAgo(value.n)
    case 'days': return time.daysAgo(value.n)
  }
}

// "3 h" / "3 godz.", for tight spots like the card's age.
export function formatAgeShort(iso: string | null, lang: Lang, now = Date.now()): string {
  const time = messagesFor(lang).time
  const value = age(iso, now)
  if (!value) return time.unknown
  switch (value.unit) {
    case 'now': return time.now
    case 'minutes': return time.minutes(value.n)
    case 'hours': return time.hours(value.n)
    case 'days': return time.days(value.n)
  }
}

// Day-first in both languages, like the rest of the UI: "8 Oct 2026, 10:00" / "8 paź 2026, 10:00".
const LOCALES: Record<Lang, string> = { en: 'en-GB', pl: 'pl-PL' }
const dateTimeFormats = new Map<string, Intl.DateTimeFormat>()

function dateTimeFormat(lang: Lang, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const key = `${lang}:${JSON.stringify(options)}`
  let format = dateTimeFormats.get(key)
  if (!format) {
    format = new Intl.DateTimeFormat(LOCALES[lang], options)
    dateTimeFormats.set(key, format)
  }
  return format
}

// The absolute date behind "3 h ago", e.g. for a title attribute. Empty for a missing date.
export function formatDateTime(iso: string | null | undefined, lang: Lang): string {
  const time = timeOf(iso)
  return time == null ? '' : dateTimeFormat(lang, { dateStyle: 'medium', timeStyle: 'short' }).format(time)
}

// A calendar day written as 'YYYY-MM-DD' (no time, no zone): "8 Oct" / "8 paź". Empty when unreadable.
export function formatDay(day: string, lang: Lang): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day)
  if (!match) return ''
  const utc = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  return dateTimeFormat(lang, { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(utc)
}

function publishedTime(offer: Pick<Offer, 'published_at'>): number | null {
  return timeOf(offer.published_at)
}

// Descending, with missing values last whichever way the rest sorts.
function descending(a: number | null, b: number | null): number {
  if (a == null || b == null) return a == null ? (b == null ? 0 : 1) : -1
  return b - a
}

const score = (offer: Offer) => (offer.score != null && Number.isFinite(offer.score) ? offer.score : null)

// Client-side order: unscored, undated or unconvertible offers go last. Ties fall back to
// score (or recency for the score sort) and then keep the server order (the sort is stable).
// "Best match" looks at the verdict and the reasons against an offer before its score.
export function sortOffers<T extends Offer>(offers: readonly T[], sort: SortKey, salaryCfg: SalaryConfig = {}): T[] {
  const primary =
    sort === 'newest' ? publishedTime : sort === 'salary' ? (offer: T) => monthlySalaryPln(offer, salaryCfg) : score
  const secondary = sort === 'score' ? publishedTime : score
  return offers
    .map((offer) => ({ offer, rank: sort === 'score' ? matchRank(offer) : 0, primary: primary(offer), secondary: secondary(offer) }))
    .sort((a, b) => b.rank - a.rank || descending(a.primary, b.primary) || descending(a.secondary, b.secondary))
    .map(({ offer }) => offer)
}

const CV_ORDER: Record<CvState, number> = { ready: 0, failed: 1, requested: 2 }

// The order each view is worked through in: CVs ready to send first, applications newest first,
// the rest by the chosen sort, with what was turned down at the end.
export function orderOffers<T extends Offer>(offers: readonly T[], filters: Filters, salaryCfg: SalaryConfig = {}): T[] {
  if (filters.view === 'cv') {
    const place = (offer: T) => (offer.cv_state ? CV_ORDER[offer.cv_state] : CV_ORDER.requested)
    return sortOffers(offers, 'newest').sort((a, b) => place(a) - place(b))
  }
  if (filters.view === 'sent') return [...offers].sort((a, b) => descending(timeOf(a.applied_at), timeOf(b.applied_at)))
  const out = (offer: T) => Number(offer.application_status === 'DISMISSED')
  return sortOffers(offers, filters.sort, salaryCfg).sort((a, b) => out(a) - out(b))
}
