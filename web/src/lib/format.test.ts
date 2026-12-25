import { describe, expect, test } from 'vitest'
import {
  applyFilters, cvStateOf, cvWaiting, formatAgeShort, formatAgo, formatApproxMonthly, formatHourly, formatNumber, formatPoints, formatSalary,
  orderOffers, sortOffers, timeOf,
} from './format'
import { DEFAULT_FILTERS, type Filters } from './prefs'
import type { Offer } from './types'

const NOW = Date.parse('2026-05-04T16:00:00Z')
const HOUR = 3_600_000
const ago = (ms: number) => new Date(NOW - ms).toISOString()
// Digit groups are joined by U+00A0 so an amount never wraps; the tests spell it out.
const nbsp = (text: string) => text.replace(/(?<=\d) (?=\d{3})/g, '\u00a0')

function offer(id: string, extra: Partial<Offer> = {}): Offer {
  return {
    external_id: id, title: id, company: null, url: `https://board.test/${id}`, source: 'Board', location: null,
    contract: null, salary_min: null, salary_max: null, salary_currency: null, salary_period: null,
    published_at: null, score: null, application_status: 'TO_REVIEW', applied_rate: '', notice_period: '',
    applied_at: null, ...extra,
  }
}

describe('formatAgo', () => {
  test.each([
    [0, 'just now', 'przed chwilą'],
    [5 * 60_000, '5 min ago', '5 min temu'],
    [2 * HOUR, '2 h ago', '2 godz. temu'],
    [47 * HOUR, '47 h ago', '47 godz. temu'],
    [48 * HOUR, '2 days ago', '2 dni temu'],
    [22 * 24 * HOUR, '22 days ago', '22 dni temu'],
  ])('%i ms → "%s" / "%s"', (ms, en, pl) => {
    expect(formatAgo(ago(ms), 'en', NOW)).toBe(en)
    expect(formatAgo(ago(ms), 'pl', NOW)).toBe(pl)
  })

  test('a future date reads as now, a missing or broken one as unknown', () => {
    expect(formatAgo(ago(-HOUR), 'en', NOW)).toBe('just now')
    expect(formatAgo(null, 'en', NOW)).toBe('date unknown')
    expect(formatAgo('not a date', 'pl', NOW)).toBe('brak daty')
  })

  test('timeOf tells a usable date from a missing or broken one', () => {
    expect(timeOf(ago(HOUR))).toBe(NOW - HOUR)
    expect([timeOf(null), timeOf(undefined), timeOf(''), timeOf('not a date')]).toEqual([null, null, null, null])
  })
})

describe('formatAgeShort', () => {
  test.each([
    [20_000, 'now', 'teraz'],
    [5 * 60_000, '5 min', '5 min'],
    [3 * HOUR, '3 h', '3 h'],
    [3 * 24 * HOUR, '3 d', '3 dni'],
  ])('%i ms → "%s" / "%s"', (ms, en, pl) => {
    expect(formatAgeShort(ago(ms), 'en', NOW)).toBe(en)
    expect(formatAgeShort(ago(ms), 'pl', NOW)).toBe(pl)
  })
})

describe('formatSalary', () => {
  const salary = (min: number | null, max: number | null, currency: string | null, period: string | null) => ({
    salary_min: min, salary_max: max, salary_currency: currency, salary_period: period,
  })

  test('keeps the exact text the list e2e expects', () => {
    expect(formatSalary(salary(20000, 25000, 'PLN', 'month'), 'en')).toBe(nbsp('20 000–25 000 PLN/month'))
  })

  test.each([
    ['hour', '140–160 PLN/h', '140–160 PLN/h'],
    ['day', '140–160 PLN/day', '140–160 PLN/dzień'],
    ['month', '140–160 PLN/month', '140–160 PLN/mies.'],
    ['year', '140–160 PLN/year', '140–160 PLN/rok'],
    ['monthly', '140–160 PLN/month', '140–160 PLN/mies.'],
    ['', '140–160 PLN', '140–160 PLN'],
  ])('period %j', (period, en, pl) => {
    expect(formatSalary(salary(140, 160, 'PLN', period), 'en')).toBe(en)
    expect(formatSalary(salary(140, 160, 'PLN', period), 'pl')).toBe(pl)
  })

  test('numbers always use pl-PL grouping, even 4 digits', () => {
    expect(formatSalary(salary(4000, 12000.4, 'EUR', 'month'), 'en')).toBe(nbsp('4 000–12 000 EUR/month'))
  })

  test('one amount, or a range that rounds to one, shows once', () => {
    expect(formatSalary(salary(null, 9000, 'PLN', 'month'), 'pl')).toBe(nbsp('9 000 PLN/mies.'))
    expect(formatSalary(salary(150, 150.2, 'PLN', 'hour'), 'en')).toBe('150 PLN/h')
  })

  test('no amount, no text', () => {
    expect(formatSalary(salary(null, null, 'PLN', 'month'), 'en')).toBe('')
  })
})

test('formatApproxMonthly: only when the offer is not already PLN per month', () => {
  const hourly = { salary_min: 40, salary_max: 50, salary_currency: 'EUR', salary_period: 'hour' }
  expect(formatApproxMonthly(hourly, 'en')).toBe(nbsp('≈ 29 568 PLN/month'))
  expect(formatApproxMonthly(hourly, 'pl', { hours_per_month: 160 })).toBe(nbsp('≈ 28 160 PLN/mies.'))
  expect(formatApproxMonthly({ ...hourly, salary_currency: 'PLN', salary_period: 'month' }, 'en')).toBeNull()
  expect(formatApproxMonthly({ ...hourly, salary_currency: 'SEK' }, 'en')).toBeNull()
})

describe('formatHourly', () => {
  const pay = (min: number | null, max: number | null, currency: string, period: string) => ({
    salary_min: min, salary_max: max, salary_currency: currency, salary_period: period,
  })

  test.each([
    ['by the hour in PLN, as listed', pay(140, 170, 'PLN', 'hour'), '140–170 PLN/h', true],
    ['by the month', pay(20000, 25000, 'PLN', 'month'), '119–149 PLN/h', false],
    ['by the year in euros', pay(45000, 60000, 'EUR', 'year'), '98–131 PLN/h', false],
    ['one amount', pay(null, 16800, 'PLN', 'month'), '100 PLN/h', false],
    ['by the day: eight hours', pay(800, 1200, 'PLN', 'day'), '100–150 PLN/h', false],
  ])('%s', (_name, offer, text, exact) => {
    expect(formatHourly(offer, 'en')).toEqual({ text, exact })
  })

  test('follows the hours a month in the profile, and says nothing it cannot know', () => {
    expect(formatHourly(pay(16000, null, 'PLN', 'month'), 'pl', { hours_per_month: 160 })?.text).toBe('100 PLN/h')
    expect(formatHourly(pay(null, null, 'PLN', 'month'), 'en')).toBeNull()
    expect(formatHourly(pay(100, 200, 'SEK', 'hour'), 'en')).toBeNull()
    expect(formatHourly(pay(100, 200, 'PLN', ''), 'en')).toBeNull()
  })
})

test('formatNumber: pl-PL grouping, the decimal mark follows the language', () => {
  expect(formatNumber(1234567, 'en')).toBe(nbsp('1 234 567'))
  expect(formatNumber(4.25, 'en', 1)).toBe('4.3')
  expect(formatNumber(4.25, 'pl', 1)).toBe('4,3')
  expect(formatNumber(0.4)).toBe('0')
})

describe('formatPoints', () => {
  test.each([
    [20, 'en', '+20'],
    [-15, 'en', '\u221215'],
    [0, 'en', '0'],
    [2.5, 'en', '+2.5'],
    [2.5, 'pl', '+2,5'],
  ] as const)('%d (%s) → %s', (points, lang, text) => {
    expect(formatPoints(points, lang)).toBe(text)
  })
})

describe('sortOffers', () => {
  const offers = [
    offer('unscored', { score: null, published_at: ago(HOUR) }),
    offer('low', { score: 40, published_at: ago(5 * HOUR), salary_min: 100, salary_currency: 'PLN', salary_period: 'hour' }),
    offer('high', { score: 90, published_at: null }),
    offer('mid', { score: 60, published_at: ago(2 * HOUR), salary_min: 20000, salary_currency: 'PLN', salary_period: 'month' }),
    offer('mid-newer', { score: 60, published_at: ago(HOUR) }),
  ]
  const ids = (list: Offer[]) => list.map((o) => o.external_id)

  test('score: best first, ties newest first, unscored last', () => {
    expect(ids(sortOffers(offers, 'score'))).toEqual(['high', 'mid-newer', 'mid', 'low', 'unscored'])
  })

  test('newest: undated last, ties by score', () => {
    expect(ids(sortOffers(offers, 'newest'))).toEqual(['mid-newer', 'unscored', 'mid', 'low', 'high'])
  })

  test('salary: by PLN per month using the profile, unknown last', () => {
    // 100 PLN/h × 168 h = 16 800 < 20 000/month; with 220 h it is 22 000 and moves up.
    expect(ids(sortOffers(offers, 'salary', {}))).toEqual(['mid', 'low', 'high', 'mid-newer', 'unscored'])
    expect(ids(sortOffers(offers, 'salary', { hours_per_month: 220 }))).toEqual(['low', 'mid', 'high', 'mid-newer', 'unscored'])
  })

  test('best match: the verdict first, reasons against last, whatever the score', () => {
    const fit = (verdict: 'strong' | 'medium' | 'weak') => ({ verdict, met: 1, total: 2, missing: [], blocker: '' })
    const list = [
      offer('blocked', { score: 95, blockers: [{ what: 'wymagany niemiecki', phrase: '' }] }),
      offer('weak', { score: 90, fit: fit('weak') }),
      offer('unread', { score: 85 }),
      offer('medium', { score: 30, fit: fit('medium') }),
      offer('strong', { score: 20, fit: fit('strong') }),
    ]
    expect(ids(sortOffers(list, 'score'))).toEqual(['strong', 'medium', 'unread', 'weak', 'blocked'])
    // The other orders stay what they say.
    expect(ids(sortOffers(list, 'newest'))[0]).toBe('blocked')
  })

  test('returns a new array and leaves the input alone', () => {
    const before = ids(offers)
    expect(sortOffers(offers, 'score')).not.toBe(offers)
    expect(ids(offers)).toEqual(before)
  })
})

describe('applyFilters', () => {
  const offers = [
    offer('fresh', { score: 75, published_at: ago(3 * HOUR), company: 'Acme' }),
    offer('old', { score: 82, published_at: ago(120 * HOUR), company: 'Gamma' }),
    offer('undated', { score: 40, published_at: null, application_status: 'APPLIED' }),
  ]
  const ids = (list: Offer[]) => list.map((o) => o.external_id)
  const any = { ...DEFAULT_FILTERS, view: 'all' as const }

  test('New shows exactly the new ids, whatever their dates say', () => {
    const newIds = new Set(['old', 'undated'])
    expect(ids(applyFilters(offers, DEFAULT_FILTERS, { now: NOW, newIds }))).toEqual(['old', 'undated'])
    expect(applyFilters(offers, DEFAULT_FILTERS, { now: NOW })).toEqual([])
    // Other filters still narrow it.
    expect(ids(applyFilters(offers, { ...DEFAULT_FILTERS, minScore: 50 }, { now: NOW, newIds }))).toEqual(['old'])
  })

  test('the work mode keeps potentially remote offers apart', () => {
    const mixed = [...offers, offer('maybe', { score: 60, remote_hint: 'Hybrid in Gdańsk, fully remote work also possible' })]
    expect(ids(applyFilters(mixed, any, { now: NOW }))).toEqual(['fresh', 'old', 'undated'])
    expect(ids(applyFilters(mixed, { ...any, work: 'maybe' }, { now: NOW }))).toEqual(['maybe'])
    expect(ids(applyFilters(mixed, { ...any, work: 'all' }, { now: NOW }))).toEqual(['fresh', 'old', 'undated', 'maybe'])
  })

  test('the date windows hide old and undated offers', () => {
    expect(ids(applyFilters(offers, { ...any, window: '24h' }, { now: NOW }))).toEqual(['fresh'])
    expect(ids(applyFilters(offers, { ...any, window: '7d' }, { now: NOW }))).toEqual(['fresh', 'old'])
    expect(ids(applyFilters(offers, any, { now: NOW }))).toEqual(['fresh', 'old', 'undated'])
  })

  test('score, status, source and text', () => {
    expect(ids(applyFilters(offers, { ...any, minScore: 65 }, { now: NOW }))).toEqual(['fresh', 'old'])
    expect(ids(applyFilters(offers, { ...any, status: 'APPLIED' }, { now: NOW }))).toEqual(['undated'])
    expect(ids(applyFilters(offers, { ...any, status: 'TO_REVIEW' }, { now: NOW }))).toEqual(['fresh', 'old'])
    expect(ids(applyFilters(offers, { ...any, source: 'Other' }, { now: NOW }))).toEqual([])
    expect(ids(applyFilters(offers, { ...any, query: 'gam' }, { now: NOW }))).toEqual(['old'])
  })
})

describe('the views', () => {
  const offers = [
    offer('new', { score: 75 }),
    offer('asked', { score: 40, cv_state: 'requested', published_at: ago(HOUR) }),
    offer('ready', { score: 20, cv_state: 'ready', published_at: ago(9 * HOUR), remote_hint: 'hybrid or remote' }),
    offer('used', { cv_state: 'ready', application_status: 'APPLIED', applied_at: ago(30 * HOUR) }),
    offer('no', { cv_state: 'ready', application_status: 'DISMISSED' }),
    offer('talk', { application_status: 'INTERVIEW', applied_at: ago(2 * HOUR), company: 'Acme' }),
  ]
  const show = (filters: Partial<Filters>) => {
    const all = { ...DEFAULT_FILTERS, ...filters }
    return orderOffers(applyFilters(offers, all, { now: NOW, newIds: new Set(['new']) }), all).map((o) => o.external_id)
  }

  test('CVs: asked for or made, not sent yet; the ready ones first', () => {
    expect(show({ view: 'cv' })).toEqual(['ready', 'asked'])
    expect(offers.filter(cvWaiting).map((o) => o.external_id)).toEqual(['asked', 'ready'])
  })

  test('a CV asked for before Not for me is asked for no more', () => {
    const state = (cv_state: Offer['cv_state'], application_status: Offer['application_status']) =>
      cvStateOf(offer('o', { cv_state, application_status }))
    expect(state('requested', 'DISMISSED')).toBeNull()
    expect(state('requested', 'REVIEW')).toBe('requested')
    expect(state('ready', 'DISMISSED')).toBe('ready')
    expect(state(undefined, 'REVIEW')).toBeNull()
  })

  test('applications: everything sent, the latest first', () => {
    expect(show({ view: 'sent' })).toEqual(['talk', 'used'])
    expect(show({ view: 'sent', query: 'acme' })).toEqual(['talk'])
  })

  test('what was turned down goes last, whatever the sort', () => {
    const list = [offer('no', { score: 90, application_status: 'DISMISSED' }), offer('low', { score: 10 }), offer('high', { score: 50 })]
    for (const sort of ['score', 'newest'] as const) {
      expect(orderOffers(list, { ...DEFAULT_FILTERS, sort }).map((o) => o.external_id)).toEqual(['high', 'low', 'no'])
    }
  })

  test("a view ignores the filters it doesn't show", () => {
    expect(show({ view: 'cv', minScore: 80, window: '24h', status: 'REJECTED' })).toEqual(['ready', 'asked'])
    expect(show({ view: 'new', window: '24h', status: 'REJECTED' })).toEqual(['new'])
  })
})
