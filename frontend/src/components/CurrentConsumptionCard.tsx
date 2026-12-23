import { Activity, House } from 'lucide-react'

import { formatNumber } from '../lib/format'
import { useI18n } from '../lib/i18nContext'

export interface CurrentConsumptionCardProps {
  /** Home load power in watts (API field `load_watts`). */
  loadPowerW: number | null
  /** Home load percentage of inverter rating (API field `load_percent`). */
  loadPct: number | null
}

export function CurrentConsumptionCard({ loadPowerW, loadPct }: CurrentConsumptionCardProps) {
  const { t, locale } = useI18n()
  const hasWatts = loadPowerW !== null && Number.isFinite(loadPowerW)
  const hasPct = loadPct !== null && Number.isFinite(loadPct)
  const pctText = hasPct ? formatNumber(loadPct, 1, '—', locale) : ''

  let note = t('overview.consumption.subtitleNoPct')
  if (hasWatts) {
    note = hasPct
      ? t('overview.consumption.subtitleWithPct', { value: pctText })
      : t('overview.consumption.subtitleNoPct')
  } else if (hasPct) {
    note = t('overview.consumption.pctOnly', { value: pctText })
  } else {
    note = t('overview.consumption.unavailable')
  }

  return (
    <article
      className={`panel consumption-card ${hasWatts ? '' : 'consumption-card-fallback'}`}
      aria-label={t('overview.consumption.aria')}
    >
      <header className="consumption-head">
        <div className="panel-title-group">
          <span className="panel-icon consumption-icon" aria-hidden="true">
            <House size={18} />
          </span>
          <div>
            <h2 className="panel-title">{t('overview.consumption.title')}</h2>
            <p className="panel-subtitle">{note}</p>
          </div>
        </div>
        <span className="consumption-badge" aria-hidden="true">
          <Activity size={14} />
        </span>
      </header>
      <div className="consumption-body">
        <div className="consumption-value-row">
          <span className="consumption-value">
            {formatNumber(loadPowerW, 0, '—', locale)}
          </span>
          <span className="consumption-unit">{t('unit.w')}</span>
        </div>
        {!hasWatts ? (
          <p className="consumption-note">{note}</p>
        ) : null}
      </div>
    </article>
  )
}
