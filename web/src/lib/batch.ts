import { wasSent } from './status'
import type { Offer } from './types'

// The last fetch's batch (§4.5). "New" is one set, newIds ∩ the loaded (visible) offers,
// and it drives the "N new" line, the tab title and the default view.
export function newOffers<T extends Offer>(offers: readonly T[], newIds: ReadonlySet<string>): T[] {
  return offers.filter((offer) => newIds.has(offer.external_id))
}

// Reviewed: past To review in the database, or opened on this device while that write
// couldn't be saved (lib/seen.ts).
export function isReviewed(offer: Offer, seen: ReadonlySet<string>): boolean {
  return (offer.application_status ?? 'TO_REVIEW') !== 'TO_REVIEW' || seen.has(offer.external_id)
}

// Applications with no answer recorded for this long are worth a reminder.
export const FOLLOW_UP_DAYS = 7

export interface SentCount {
  sent: number
  answered: number
  // Still Applied after FOLLOW_UP_DAYS.
  quiet: number
}

export function sentCount(offers: readonly Offer[], now: number = Date.now()): SentCount {
  const count = { sent: 0, answered: 0, quiet: 0 }
  for (const offer of offers) {
    if (!wasSent(offer.application_status)) continue
    count.sent += 1
    if (offer.application_status === 'INTERVIEW' || offer.application_status === 'REJECTED') count.answered += 1
    const appliedAt = Date.parse(offer.applied_at ?? '')
    if (offer.application_status === 'APPLIED' && now - appliedAt > FOLLOW_UP_DAYS * 86_400_000) count.quiet += 1
  }
  return count
}

// Full fetches start at 11:00 and 18:00 in Warsaw (cron-job.org → daily-fetch.yml, job_finder/schedule.py
// SLOT_HOURS) and take a few minutes, so a slot's fetch counts as "next" until its hour. The light ones between them, on
// workdays, are not counted: they read only some of the boards.
export const FETCH_HOURS = [11, 18] as const
export const FETCH_TIME_ZONE = 'Europe/Warsaw'

const warsawHour = new Intl.DateTimeFormat('en-GB', { timeZone: FETCH_TIME_ZONE, hour: 'numeric', hourCycle: 'h23' })

export interface NextFetch {
  today: boolean
  time: string
}

// The next fetch in Warsaw time ("Next full fetch today around 18:00"); after the last one, tomorrow's first.
export function nextFetch(now: number = Date.now()): NextFetch {
  const hour = Number(warsawHour.formatToParts(now).find((part) => part.type === 'hour')?.value)
  const next = FETCH_HOURS.find((slot) => hour < slot)
  return { today: next !== undefined, time: `${next ?? FETCH_HOURS[0]}:00` }
}
