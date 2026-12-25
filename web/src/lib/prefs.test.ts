import { describe, expect, test } from 'vitest'
import {
  activeFilters, clearFilters, DEFAULT_FILTERS, FILTERS_KEY, loadFilters, MIN_SCORES, parseFilters, saveFilters,
  snapMinScore, type Filters,
} from './prefs'
import { BAND_THRESHOLDS } from './score'

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial))
  return {
    data,
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
  }
}

const v2 = (value: Record<string, unknown>) => JSON.stringify({ v: 2, ...value })
const v3 = (value: Record<string, unknown>) => JSON.stringify({ v: 3, ...value })

describe('parseFilters', () => {
  test('defaults when nothing usable is stored', () => {
    for (const raw of [null, '', '{', 'null', '[]', '42', '"24h"']) expect(parseFilters(raw), String(raw)).toEqual(DEFAULT_FILTERS)
  })

  test('keeps valid values', () => {
    const stored = { view: 'all', window: '24h', minScore: 65, status: 'APPLIED', source: 'No Fluff Jobs', query: 'gamma', sort: 'salary', work: 'maybe' }
    expect(parseFilters(v3(stored))).toEqual(stored)
  })

  test('replaces only the invalid fields', () => {
    const stored = { view: 'mine', window: 'week', minScore: '70', status: 'ARCHIVED', source: 3, query: null, sort: 'random' }
    expect(parseFilters(v3(stored))).toEqual(DEFAULT_FILTERS)
    expect(parseFilters(v3({ view: 'sent', window: '3d', status: 'WEIRD' }))).toEqual({ ...DEFAULT_FILTERS, view: 'sent', window: '3d' })
  })

  test('the defaults: the New view, best match first', () => {
    expect(DEFAULT_FILTERS).toEqual({ view: 'new', window: 'any', minScore: 0, status: 'ALL', source: 'ALL', query: '', sort: 'score', work: 'remote' })
  })
})

describe('older saved filters', () => {
  const place = (raw: string) => {
    const { view, window } = parseFilters(raw)
    return [view, window]
  }

  test("v2's New stays New, and its date windows open in All", () => {
    expect(place(v2({ window: 'new' }))).toEqual(['new', 'any'])
    for (const window of ['any', '24h', '3d', '7d']) expect(place(v2({ window }))).toEqual(['all', window])
  })

  test("v1's default 24 h meant what's new", () => {
    expect(place(JSON.stringify({ window: '24h' }))).toEqual(['new', 'any'])
    for (const window of ['any', '3d', '7d']) expect(place(JSON.stringify({ window }))).toEqual(['all', window])
  })

  test('the migrated value is saved as v3, so the next load keeps a later choice', () => {
    const storage = memoryStorage({ [FILTERS_KEY]: JSON.stringify({ window: '24h', minScore: 70, hideReviewed: true }) })
    const migrated = loadFilters(storage)
    expect(migrated).toEqual({ ...DEFAULT_FILTERS, minScore: 65 })
    saveFilters({ ...migrated, view: 'new', window: '24h' }, storage)
    expect(loadFilters(storage)).toEqual({ ...DEFAULT_FILTERS, minScore: 65, window: '24h' })
  })

  test('min score snaps down to a preset', () => {
    expect([-5, 0, 49, 50, 64, 65, 70, 79, 80, 100, 250].map(snapMinScore)).toEqual([0, 0, 0, 50, 50, 65, 65, 65, 80, 80, 80])
    expect(parseFilters(JSON.stringify({ minScore: 70 })).minScore).toBe(65)
    expect(parseFilters(v2({ minScore: 55 })).minScore).toBe(50)
  })

  test('hideReviewed and unknown keys are dropped', () => {
    const parsed = parseFilters(JSON.stringify({ hideReviewed: true, extra: 1 }))
    expect(parsed).toEqual(DEFAULT_FILTERS)
    expect(Object.keys(parsed)).not.toContain('hideReviewed')
  })

  test('the presets are the band thresholds', () => {
    expect(MIN_SCORES).toEqual([0, BAND_THRESHOLDS.fair, BAND_THRESHOLDS.strong, BAND_THRESHOLDS.top])
  })
})

describe('active filters', () => {
  test('the view and the sort are not filters', () => {
    expect(activeFilters({ ...DEFAULT_FILTERS, view: 'all', sort: 'newest' })).toEqual([])
  })

  test('each view counts only the filters it uses', () => {
    const busy: Filters = { ...DEFAULT_FILTERS, window: '3d', minScore: 65, status: 'REVIEW', source: 'Board', query: 'qa', work: 'maybe' }
    expect(activeFilters({ ...busy, view: 'all' })).toEqual(['window', 'minScore', 'status', 'source', 'query', 'work'])
    expect(activeFilters(busy)).toEqual(['minScore', 'source', 'query', 'work'])
    expect(activeFilters({ ...busy, view: 'sent' })).toEqual(['source', 'query'])
  })

  test('the work mode defaults to remote, also for filters saved before it existed', () => {
    expect(DEFAULT_FILTERS.work).toBe('remote')
    expect(parseFilters(JSON.stringify({ v: 2, window: '24h' })).work).toBe('remote')
    expect(parseFilters(JSON.stringify({ v: 2, work: 'nonsense' })).work).toBe('remote')
  })

  test('clearing keeps the view and the sort', () => {
    const busy: Filters = { view: 'all', window: '7d', minScore: 80, status: 'APPLIED', source: 'Board', query: 'qa', sort: 'salary', work: 'maybe' }
    expect(clearFilters(busy)).toEqual({ ...DEFAULT_FILTERS, view: 'all', sort: 'salary' })
  })
})

describe('loadFilters / saveFilters', () => {
  test('round-trip through joffers-filters, versioned', () => {
    const storage = memoryStorage()
    const filters = { view: 'all', window: '7d', minScore: 50, status: 'REVIEW', source: 'ALL', query: 'qa', sort: 'newest', work: 'all' } as const
    saveFilters({ ...filters }, storage)
    expect(JSON.parse(storage.data.get(FILTERS_KEY)!)).toEqual({ v: 3, ...filters })
    expect(loadFilters(storage)).toEqual(filters)
  })

  test('survive storage that throws or is missing', () => {
    const broken = {
      getItem: () => {
        throw new Error('SecurityError')
      },
      setItem: () => {
        throw new Error('QuotaExceededError')
      },
    }
    expect(loadFilters(broken)).toEqual(DEFAULT_FILTERS)
    expect(() => saveFilters({ ...DEFAULT_FILTERS }, broken)).not.toThrow()
    expect(loadFilters(null)).toEqual(DEFAULT_FILTERS)
  })

  test('a load returns a fresh object, so callers can never mutate the defaults', () => {
    const loaded = loadFilters(memoryStorage())
    loaded.query = 'changed'
    expect(DEFAULT_FILTERS.query).toBe('')
  })
})
