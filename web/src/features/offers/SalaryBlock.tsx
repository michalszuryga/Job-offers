import { CircleCheck, CircleMinus } from 'lucide-react'
import { Icon } from '../../components/ui'
import { useI18n } from '../../i18n'
import { formatApproxMonthly, formatHourly, formatNumber, formatSalary } from '../../lib/format'
import type { SalaryConfig } from '../../lib/salary'
import type { Offer } from '../../lib/types'
import type { Threshold } from './match'
import './SalaryBlock.css'

interface Props {
  offer: Offer
  salaryCfg: SalaryConfig
  // From the offer's salary_assessment, once the details have loaded; null meanwhile or when
  // the salary couldn't be compared.
  threshold: Threshold | null
}

// The rate per hour first, as on the list, then the range as listed, the monthly PLN estimate
// unless it is already PLN a month, and how it compares with the threshold the score used (§4.8).
export function SalaryBlock({ offer, salaryCfg, threshold }: Props) {
  const { t, lang } = useI18n()
  const salary = formatSalary(offer, lang)
  const hourly = formatHourly(offer, lang, salaryCfg)
  const approx = salary ? formatApproxMonthly(offer, lang, salaryCfg) : null
  const amount = threshold ? formatNumber(threshold.threshold, lang) : ''
  const listed = [
    salary && hourly && !hourly.exact ? salary : null,
    approx ? t.salary.estimated(approx) : null,
  ].filter(Boolean)

  return (
    <div className="salary-block">
      {hourly ? (
        <p className="salary-block__amount">{hourly.exact ? hourly.text : `≈ ${hourly.text}`}</p>
      ) : (
        <p className={salary ? 'salary-block__amount' : 'salary-block__none'}>{salary || t.salary.notListed}</p>
      )}
      {listed.map((line) => (
        <p key={line} className="salary-block__line">
          {line}
        </p>
      ))}
      {threshold && (
        <p className={threshold.above ? 'salary-block__threshold salary-block__threshold--above' : 'salary-block__threshold'}>
          {/* The words carry it; the icon only repeats them. */}
          <Icon icon={threshold.above ? CircleCheck : CircleMinus} className="salary-block__icon" />
          {threshold.above ? t.salary.above(amount) : t.salary.below(amount)}
        </p>
      )}
    </div>
  )
}
