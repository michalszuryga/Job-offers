import { describe, expect, test } from 'vitest'
import { isReviewed, newOffers, nextFetch, sentCount } from './batch'
import type { Offer, Status } from './types'

function offer(id: string, score: number | null, status: Status | null = 'TO_REVIEW'): Offer {
  return {
    external_id: id, title: id, company: null, url: `https://board.test/${id}`, source: 'Board', location: null,
    contract: null, salary_min: null, salary_max: null, salary_currency: null, salary_period: null,
    published_at: null, score, application_status: status, applied_rate: '', notice_period: '', applied_at: null,
  }
}

const offers = [offer('a', 82), offer('b', 75, 'REVIEW'), offer('c', null), offer('d', 60, 'APPLIED'), offer('e', 90, null)]

describe('the New batch', () => {
  test('is the new ids among the loaded offers, in list order', () => {
    const batch = newOffers(offers, new Set(['c', 'a', 'gone', 'b']))
    expect(batch.map((o) => o.external_id)).toEqual(['a', 'b', 'c'])
  })

  test('reviewed: past To review, or seen on this device', () => {
    expect(isReviewed(offers[0], new Set())).toBe(false)
    expect(isReviewed(offers[1], new Set())).toBe(true)
    expect(isReviewed(offers[4], new Set())).toBe(false)
    expect(isReviewed(offers[0], new Set(['a']))).toBe(true)
  })
})

test('applications: sent, answered, and quiet for over a week', () => {
  const NOW = Date.parse('2026-12-24T12:00:00Z')
  const sent = (id: string, status: Status, days: number) => ({
    ...offer(id, 1, status), applied_at: new Date(NOW - days * 86_400_000).toISOString(),
  })
  expect(sentCount([
    sent('fresh', 'APPLIED', 2), sent('quiet', 'APPLIED', 12), sent('talk', 'INTERVIEW', 20), sent('no', 'REJECTED', 20),
    // Marked Applied by mistake and undone: applied_at stays, the status doesn't.
    sent('undone', 'REVIEW', 20), offer('undated', 1, 'APPLIED'),
  ], NOW)).toEqual({ sent: 5, answered: 2, quiet: 1 })
})

describe('nextFetch (11:00 and 18:00 Europe/Warsaw)', () => {
  test.each([
    // CEST (UTC+2) and CET (UTC+1): the cut-offs follow Warsaw time, not UTC.
    ['2026-10-08T08:59:00Z', true, '11:00'],
    ['2026-10-08T09:00:00Z', true, '18:00'],
    ['2026-10-08T15:59:00Z', true, '18:00'],
    ['2026-10-08T16:00:00Z', false, '11:00'],
    ['2026-12-08T16:59:00Z', true, '18:00'],
    ['2026-12-08T17:00:00Z', false, '11:00'],
    ['2026-12-08T23:30:00Z', true, '11:00'],
  ])('%s → today %s at %s', (iso, today, time) => {
    expect(nextFetch(Date.parse(iso))).toEqual({ today, time })
  })
})
