import { Activity, House } from 'lucide-react'

import type { InverterMode } from '../api/types'
import { formatNumber } from '../lib/format'
import { useI18n } from '../lib/i18nContext'

const GRID_PRESENT_VOLTAGE = 50
const LOW_PV_WATTS = 50

export interface CurrentConsumptionCardProps {
  /** Home load power in watts (API field `load_watts`). */
  loadPowerW: number | null
  /** Home load percentage of inverter rating (API field `load_percent`). */
  loadPct: number | null
  /** Battery voltage used to estimate load when the inverter runs on battery. */
  batteryVoltage?: number | null
  /** Signed battery current: negative means discharge. */
  batteryCurrent?: number | null
  /** Grid voltage in volts; at or below the threshold means no grid. */
  gridVoltage?: number | null
  /** PV power in watts; near zero means the load is battery-supported. */
  pvWatts?: number | null
  mode?: InverterMode | null
}

function isFiniteNumber(value: number | null | undefined): value is number {
  return value !== null && value !== undefined && Number.isFinite(value)
}

export function CurrentConsumptionCard({
  loadPowerW,
  loadPct,
  batteryVoltage,
  batteryCurrent,
  gridVoltage,
  pvWatts,
  mode,
}: CurrentConsumptionCardProps) {
  const { t, locale } = useI18n()
  const hasWatts = isFiniteNumber(loadPowerW)
  const hasPct = isFiniteNumber(loadPct)
  const pctText = hasPct ? formatNumber(loadPct, 1, '—', locale) : ''

  const voltage = isFiniteNumber(batteryVoltage) ? batteryVoltage : null
  const current = isFiniteNumber(batteryCurrent) ? batteryCurrent : null
  const discharging = voltage !== null && current !== null && current < 0
  const gridPresent =
    (isFiniteNumber(gridVoltage) && gridVoltage > GRID_PRESENT_VOLTAGE) ||
    mode === 'grid' ||
    mode === 'bypass'
  const pvLow = !isFiniteNumber(pvWatts) || pvWatts <= LOW_PV_WATTS
  const estimateWatts =
    !hasWatts && discharging && !gridPresent && pvLow && voltage !== null && current !== null
      ? Math.abs(voltage * current)
      : null
  const hasEstimate = estimateWatts !== null && Number.isFinite(estimateWatts)
  const showPctProminent = !hasWatts && !hasEstimate && hasPct

  let note = t('overview.consumption.subtitleNoPct')
  if (hasWatts) {
    note = hasPct
      ? t('overview.consumption.subtitleWithPct', { value: pctText })
      : t('overview.consumption.subtitleNoPct')
  } else if (hasEstimate) {
    note = t('overview.consumption.estimated')
  } else if (showPctProminent) {
    note = t('overview.consumption.pctOnly', { value: pctText })
  } else {
    note = t('overview.consumption.unavailable')
  }

  const value = hasWatts
    ? formatNumber(loadPowerW, 0, '—', locale)
    : hasEstimate
      ? formatNumber(estimateWatts, 0, '—', locale)
      : showPctProminent
        ? formatNumber(loadPct, 1, '—', locale)
        : '—'
  const unit = showPctProminent ? '%' : t('unit.w')

  const cardClasses = [
    'panel',
    'consumption-card',
    !hasWatts && !hasEstimate ? 'consumption-card-fallback' : '',
    hasEstimate ? 'consumption-card-estimated' : '',
    showPctProminent ? 'consumption-card-pct' : '',
  ]
    .filter(Boolean)
    .join(' ')

  return (
    <article className={cardClasses} aria-label={t('overview.consumption.aria')}>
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
        <div className="consumption-badges">
          {hasEstimate ? (
            <span className="consumption-estimate-badge">
              {t('overview.consumption.estimatedBadge')}
            </span>
          ) : null}
          <span className="consumption-badge" aria-hidden="true">
            <Activity size={14} />
          </span>
        </div>
      </header>
      <div className="consumption-body">
        <div className="consumption-value-row">
          <span className="consumption-value">{value}</span>
          <span className="consumption-unit">{unit}</span>
        </div>
      </div>
    </article>
  )
}
