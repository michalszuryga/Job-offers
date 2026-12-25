import { Check, CircleMinus, TriangleAlert, X, type LucideIcon } from 'lucide-react'
import { Badge, Icon, Skeleton, VisuallyHidden, type BadgeTone } from '../../components/ui'
import { useI18n } from '../../i18n'
import { reasonsAgainst, type Analysis, type Covered, type Verdict } from '../../lib/fit'
import type { Offer } from '../../lib/types'
import { reasonLabel } from './reasons'
import './FitCard.css'

interface Props {
  offer: Offer
  // Null while the details load, or when the offer has none.
  analysis: Analysis | null
  loading: boolean
}

const TONES: Record<Verdict, BadgeTone> = { strong: 'success', medium: 'warning', weak: 'neutral' }
const ICONS: Record<Covered, LucideIcon> = { yes: Check, partial: CircleMinus, no: X }
// What is missing first: that is what decides.
const ORDER: Record<Covered, number> = { no: 0, partial: 1, yes: 2 }

// Whether to apply at all: what speaks against the offer, then each requirement beside the CV.
// Nothing known yet (not analysed, nothing suspicious in the text): no card.
export function FitCard({ offer, analysis, loading }: Props) {
  const { t, lang } = useI18n()
  const reasons = reasonsAgainst(offer)
  const { fit } = offer
  const counted = fit != null && fit.total > 0
  if (!counted && reasons.length === 0) return null
  const requirements = [...(analysis?.requirements ?? [])].sort((a, b) => ORDER[a.covered] - ORDER[b.covered])

  return (
    <section className="fit">
      {reasons.length > 0 && (
        <div className="fit__against">
          <h3 className="fit__heading">
            <Icon icon={TriangleAlert} size={20} className="fit__against-icon" />
            {t.fit.against}
          </h3>
          <ul className="fit__reasons">
            {reasons.map((reason) => (
              <li key={reason.what}>
                <strong>{reasonLabel(reason, t, lang)}</strong>
                {reason.phrase && <q className="fit__phrase">{reason.phrase}</q>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {counted && (
        <>
          <h3 className="fit__heading">
            {t.fit.met(fit.met, fit.total)}
            <Badge tone={TONES[fit.verdict]}>{t.fit.verdicts[fit.verdict]}</Badge>
          </h3>
          {analysis?.sameAs && <p className="fit__same">{t.fit.sameAs(analysis.sameAs)}</p>}
          {loading ? (
            <div className="fit__list" aria-hidden="true">
              {[74, 62, 80].map((width) => (
                <Skeleton key={width} width={`${width}%`} />
              ))}
            </div>
          ) : (
            <ul className="fit__list">
              {requirements.map((requirement) => (
                <li key={requirement.text} className={`fit__item fit__item--${requirement.covered}`}>
                  <Icon icon={ICONS[requirement.covered]} className="fit__icon" />
                  <span>
                    <VisuallyHidden>{t.fit.covered[requirement.covered]}: </VisuallyHidden>
                    {requirement.text}
                    {requirement.core && requirement.covered !== 'yes' && <span className="fit__core"> · {t.fit.core}</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {analysis && analysis.nice.length > 0 && <p className="fit__nice">{t.fit.nice(analysis.nice.join(', '))}</p>}
        </>
      )}
    </section>
  )
}
