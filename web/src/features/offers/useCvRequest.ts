import { useCallback } from 'react'
import { useToast } from '../../components/ui'
import { useI18n } from '../../i18n'
import { trackingQueueOf, useDataSource } from '../../lib/dataSource'
import type { Offer } from '../../lib/types'
import { trackingOf, type GetOffer, type UpdateOffer } from './useTracking'

// Asks for a CV made for this offer, from the details or the e-mail's link: shown as asked for at
// once, put back if that couldn't be saved. An offer marked Not for me is back among the reviewed
// ones, as request_cv does in the database: `prepare` makes no CVs for dismissed offers. Null
// where CVs aren't made (the demo).
export function useCvRequest(getOffer: GetOffer, updateOffer: UpdateOffer): ((offer: Offer) => void) | null {
  const { t } = useI18n()
  const toast = useToast()
  const source = useDataSource()
  const { requestCv } = source
  const queue = trackingQueueOf(source)

  const request = useCallback(
    (offer: Offer) => {
      const id = offer.external_id
      const send = () => {
        if (!requestCv) return
        const now = getOffer(id) ?? offer
        const { cv_state: before = null, application_status: status } = now
        const dismissed = status === 'DISMISSED'
        // In turn with the status changes: which of the two is saved last decides where the offer ends up.
        const write = queue.enqueue(id, dismissed ? { status: 'REVIEW' } : {}, trackingOf(now), () => requestCv(id))
        updateOffer(id, (o) => ({ ...o, cv_state: 'requested', ...(dismissed && { application_status: 'REVIEW' }) }), write)
        write.then(
          () => toast.show({ message: t.toast.cvRequested }),
          () => {
            updateOffer(id, (o) => ({
              ...o,
              cv_state: o.cv_state === 'requested' ? before : o.cv_state,
              application_status: dismissed && o.application_status === 'REVIEW' ? status : o.application_status,
            }))
            toast.show({ message: t.toast.cvFailed, actionLabel: t.common.retry, onAction: send })
          },
        )
      }
      send()
    },
    [requestCv, queue, getOffer, updateOffer, toast, t],
  )
  return requestCv ? request : null
}
