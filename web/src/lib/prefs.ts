import { BAND_THRESHOLDS } from './score'
import { STATUSES, type Status } from './types'

// Filters stay in localStorage, saved with a version so the migration below can tell what an
// older value meant.
export const FILTERS_KEY = 'joffers-filters'
const VERSION = 3

// The tabs over the list. 'new' is the last day's new offers whatever their dates say, 'cv' the
// ones with a tailored CV still to send, 'sent' the applications, 'all' everything.
export const VIEWS = ['new', 'cv', 'sent', 'all'] as const
export type View = (typeof VIEWS)[number]

// By publication date; only the All view has it.
export const PUBLISHED_WINDOWS = ['any', '24h', '3d', '7d'] as const
export type PublishedWindow = (typeof PUBLISHED_WINDOWS)[number]

// Min score presets: the score bands' lower edges (§4.6).
export const MIN_SCORES = [0, BAND_THRESHOLDS.fair, BAND_THRESHOLDS.strong, BAND_THRESHOLDS.top] as const
export type MinScore = (typeof MIN_SCORES)[number]

export const SORT_KEYS = ['score', 'newest', 'salary'] as const
export type SortKey = (typeof SORT_KEYS)[number]

// Work mode: plainly remote offers, the "potentially remote" ones (hybrid or office, but the
// text says full remote is possible — Offer.remote_hint), or both. Remote by default, so the
// potentially remote ones don't crowd the main list.
export const WORK_MODES = ['remote', 'maybe', 'all'] as const
export type WorkMode = (typeof WORK_MODES)[number]

export interface Filters {
  view: View
  window: PublishedWindow
  minScore: MinScore
  status: Status | 'ALL'
  source: string
  query: string
  sort: SortKey
  work: WorkMode
}

export const DEFAULT_FILTERS: Readonly<Filters> = {
  view: 'new',
  window: 'any',
  minScore: 0,
  status: 'ALL',
  source: 'ALL',
  query: '',
  sort: 'score',
  work: 'remote',
}

// What can narrow the list: the chips, the Filters badge and "Clear all".
export const FILTER_FIELDS = ['window', 'minScore', 'status', 'source', 'query', 'work'] as const
export type FilterField = (typeof FILTER_FIELDS)[number]

// Which of them each view uses. The CVs and the applications are few and already chosen, so
// only looking one up makes sense there.
export const VIEW_FILTERS: Readonly<Record<View, readonly FilterField[]>> = {
  new: ['minScore', 'source', 'query', 'work'],
  cv: ['source', 'query'],
  sent: ['source', 'query'],
  all: FILTER_FIELDS,
}

export function activeFilters(filters: Filters): FilterField[] {
  return VIEW_FILTERS[filters.view].filter((field) => filters[field] !== DEFAULT_FILTERS[field])
}

// The view and the sort stay: neither is a filter you clear.
export function clearFilters(filters: Filters): Filters {
  return { ...DEFAULT_FILTERS, view: filters.view, sort: filters.sort }
}

// The highest preset at or below `score`: a v1 free-typed 70 becomes 65, never 80.
export function snapMinScore(score: number): MinScore {
  return [...MIN_SCORES].reverse().find((preset) => score >= preset) ?? 0
}

export type Store = Pick<Storage, 'getItem' | 'setItem'>

// Reading localStorage itself throws when storage is blocked, not just its methods.
export function browserStorage(): Storage | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const oneOf = <T extends string>(list: readonly T[], value: unknown): value is T => list.includes(value as T)

// Field by field, so one bad value (a hand edit, an older build) doesn't reset the rest.
// Until v3 the window held 'new' beside the dates; a date window there meant every offer of
// those days, which is the All view. In v1 (no version) the default '24h' meant "what's new".
export function parseFilters(raw: string | null): Filters {
  let stored: unknown = null
  try {
    stored = raw ? JSON.parse(raw) : null
  } catch {
    // Corrupt JSON: same as nothing stored.
  }
  if (!isRecord(stored)) return { ...DEFAULT_FILTERS }
  const { window, minScore, status, source, query, sort, work } = stored
  const older = typeof stored.v !== 'number' || stored.v < 3
  const dated = oneOf(PUBLISHED_WINDOWS, window) && !(window === '24h' && !('v' in stored))
  const view = older && dated ? 'all' : stored.view
  return {
    view: oneOf(VIEWS, view) ? view : DEFAULT_FILTERS.view,
    window: dated ? window : DEFAULT_FILTERS.window,
    minScore: typeof minScore === 'number' && Number.isFinite(minScore) ? snapMinScore(minScore) : DEFAULT_FILTERS.minScore,
    status: status === 'ALL' || oneOf(STATUSES, status) ? status : DEFAULT_FILTERS.status,
    source: typeof source === 'string' ? source : DEFAULT_FILTERS.source,
    query: typeof query === 'string' ? query : DEFAULT_FILTERS.query,
    sort: oneOf(SORT_KEYS, sort) ? sort : DEFAULT_FILTERS.sort,
    work: oneOf(WORK_MODES, work) ? work : DEFAULT_FILTERS.work,
  }
}

export function loadFilters(storage: Store | null = browserStorage()): Filters {
  try {
    return parseFilters(storage?.getItem(FILTERS_KEY) ?? null)
  } catch {
    return { ...DEFAULT_FILTERS }
  }
}

export function saveFilters(filters: Filters, storage: Store | null = browserStorage()): void {
  const { view, window, minScore, status, source, query, sort, work } = filters
  try {
    storage?.setItem(FILTERS_KEY, JSON.stringify({ v: VERSION, view, window, minScore, status, source, query, sort, work }))
  } catch {
    // Private mode, quota or blocked storage: filters just won't be remembered.
  }
}
