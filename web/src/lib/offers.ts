import type { DataSource } from './dataSource'
import { parseAnalysis, parseBlockers, parseCvState, parseFit } from './fit'
import { sortOffers } from './format'
import { supabase } from './supabase'
import type { Dashboard, FetchRun, Offer, OfferCv, OfferDetails, ScoringProfile } from './types'
import type { Tracking } from './writeQueue'

// Pulls in supabase-js: import only from the AppRoot chunk, never from the entry, a public
// page or the demo (features/auth/AppRoot.tsx, check-bundle). The offers screens get these
// through lib/dataSource.ts.

// score_breakdown stays out: it is only needed in details, which load it per offer.
const LIST_COLUMNS = [
  'external_id', 'title', 'company', 'url', 'source', 'location', 'contract',
  'salary_min', 'salary_max', 'salary_currency', 'salary_period', 'published_at',
  'score', 'application_status', 'applied_rate', 'notice_period', 'applied_at', 'remote_hint',
]
// Added by the Python side or db/web_access.sql, whichever reaches the database first.
const ANALYSIS_COLUMNS = ['fit', 'blockers', 'cv_state']
const UNDEFINED_COLUMN = '42703'

// One request, best scores first; the page says so when there are more (plan §3).
export const LIST_LIMIT = 2000

const META_KEYS = ['last_fetch_new_ids', 'scoring_profile', 'scores_refreshed_on']

// Meta and run results are JSON text written by the Python side; a bad value
// degrades to "nothing recorded" instead of failing the whole page.
function parseJson(text: string | null | undefined): unknown {
  try {
    return text ? JSON.parse(text) : null
  } catch {
    return null
  }
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

// The analysis columns hold JSON text; the screens get it parsed (lib/fit.ts).
function toOffer<T extends Offer>(row: T): T {
  return { ...row, fit: parseFit(row.fit), blockers: parseBlockers(row.blockers), cv_state: parseCvState(row.cv_state) }
}

export async function isMember(userId: string): Promise<boolean> {
  const { data, error } = await supabase.from('app_members').select('user_id').eq('user_id', userId)
  if (error) throw error
  return (data ?? []).length > 0
}

const selectOffers = (columns: readonly string[]) =>
  supabase
    .from('jobs')
    .select(columns.join(','), { count: 'exact' })
    // Hard-rejected offers are kept only so they aren't re-fetched.
    .or('rejected.is.null,rejected.eq.0')
    // Postgres puts NULLs first in a descending sort; unscored offers shouldn't take the limited slots.
    .order('score', { ascending: false, nullsFirst: false })
    .range(0, LIST_LIMIT - 1)

async function loadOffers() {
  const loaded = await selectOffers([...LIST_COLUMNS, ...ANALYSIS_COLUMNS])
  return loaded.error?.code === UNDEFINED_COLUMN ? selectOffers(LIST_COLUMNS) : loaded
}

async function loadDashboard(): Promise<Dashboard> {
  const [offers, meta, runs] = await Promise.all([
    loadOffers(),
    supabase.from('meta').select('meta_key,meta_value').in('meta_key', META_KEYS),
    supabase.from('fetch_runs').select('*').order('started_at', { ascending: false }).limit(1),
  ])
  for (const result of [offers, meta, runs]) {
    if (result.error) throw result.error
  }
  const metaValue = (key: string): string | null =>
    meta.data?.find((row) => row.meta_key === key)?.meta_value ?? null
  const newIds = parseJson(metaValue('last_fetch_new_ids'))
  const profile = parseJson(metaValue('scoring_profile'))
  const scoringProfile = isRecord(profile) ? (profile as ScoringProfile) : null
  const run = runs.data?.[0]
  const results = parseJson(run?.results)
  const rows = ((offers.data ?? []) as unknown as Offer[]).map(toOffer)
  return {
    // Sorted here too: same order as the server, and unscored offers last whatever the backend does.
    offers: sortOffers(rows, 'score'),
    total: offers.count ?? rows.length,
    newIds: new Set<string>(Array.isArray(newIds) ? newIds.filter((id) => typeof id === 'string') : []),
    lastRun: run ? ({ ...run, results: Array.isArray(results) ? results : [] } as FetchRun) : null,
    scoringProfile,
    scoresRefreshedOn: metaValue('scores_refreshed_on'),
  }
}

async function loadOfferDetails(externalId: string): Promise<OfferDetails> {
  const { data, error } = await supabase.from('jobs').select('*').eq('external_id', externalId).single()
  if (error) throw error
  return { ...toOffer(data as OfferDetails), analysis: parseAnalysis((data as Record<string, unknown>).ai_analysis) }
}

// Overwrites all three fields. Like every write, it goes through an rpc function (db/web_access.sql).
async function saveTracking(externalId: string, { status, rate, notice }: Tracking) {
  const { error } = await supabase.rpc('save_offer_tracking', {
    p_external_id: externalId,
    p_status: status,
    p_rate: rate,
    p_notice: notice,
  })
  if (error) throw error
}

async function decideCompany(ats: string, slug: string, approve: boolean): Promise<string> {
  const { data, error } = await supabase.rpc('decide_ats_company', { p_ats: ats, p_slug: slug, p_approve: approve })
  if (error) throw error
  return typeof data === 'string' ? data : slug
}

async function saveSkipReason(externalId: string, reason: string) {
  const { error } = await supabase.rpc('save_skip_reason', { p_external_id: externalId, p_reason: reason })
  if (error) throw error
}

async function requestCv(externalId: string) {
  const { error } = await supabase.rpc('request_cv', { p_external_id: externalId })
  if (error) throw error
}

async function loadCv(externalId: string): Promise<OfferCv> {
  const { data, error } = await supabase
    .from('offer_cvs').select('file_name,pdf_base64,notes').eq('external_id', externalId).single()
  if (error) throw error
  const row = data as { file_name: string | null; pdf_base64: string | null; notes: string | null }
  const bytes = Uint8Array.from(atob(row.pdf_base64 ?? ''), (char) => char.charCodeAt(0))
  return { fileName: row.file_name || 'CV.pdf', pdf: new Blob([bytes], { type: 'application/pdf' }), notes: row.notes ?? '' }
}

// The members' data, provided by AppRoot.
export const supabaseSource: DataSource = {
  loadDashboard, loadOfferDetails, saveTracking, decideCompany, saveSkipReason, requestCv, loadCv, persistent: true,
}
