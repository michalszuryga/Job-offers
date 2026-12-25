import { createContext, useContext } from 'react'
import type { Dashboard, OfferCv, OfferDetails } from './types'
import { createWriteQueue, type SaveTracking, type WriteQueue } from './writeQueue'

// Where the offers screens get their data (plan §3, data change 4): Supabase for members
// (lib/offers.ts supabaseSource, AppRoot only) or the demo's fixtures (features/demo). The
// screens read it from context and never import supabase-js themselves, so /demo can reuse
// them without shipping it.
export interface DataSource {
  loadDashboard(): Promise<Dashboard>
  loadOfferDetails(externalId: string): Promise<OfferDetails>
  // rpc save_offer_tracking for members: overwrites status, rate and notice together.
  saveTracking: SaveTracking
  // rpc decide_ats_company: the Monday e-mail's "add / skip this company" links. Members
  // only; the demo has none. Resolves to the company's name.
  decideCompany?: (ats: string, slug: string, approve: boolean) => Promise<string>
  // rpc save_skip_reason: why an offer was skipped, from the e-mail's links. Members only.
  saveSkipReason?: (externalId: string, reason: string) => Promise<void>
  // rpc request_cv: a CV for this offer, made by `prepare` on the owner's computer within
  // minutes. Members only; without it the screens leave out everything about CVs.
  requestCv?: (externalId: string) => Promise<void>
  // The finished file (table offer_cvs), once cv_state says it is ready.
  loadCv?: (externalId: string) => Promise<OfferCv>
  // Whether the screens remember filters and locally seen offers in localStorage. The demo
  // doesn't, so trying it never changes what a member's own list shows.
  persistent: boolean
}

export const DataSourceContext = createContext<DataSource | null>(null)

export function useDataSource(): DataSource {
  const source = useContext(DataSourceContext)
  if (!source) throw new Error('useDataSource() needs a <DataSourceContext> above it')
  return source
}

// One write queue per source, for the life of the page: every tracking write of that source
// goes through it, serialised per offer (lib/writeQueue.ts).
const queues = new WeakMap<DataSource, WriteQueue>()

export function trackingQueueOf(source: DataSource): WriteQueue {
  let queue = queues.get(source)
  if (!queue) {
    queue = createWriteQueue(source.saveTracking)
    queues.set(source, queue)
  }
  return queue
}
