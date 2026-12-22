import { Timer } from 'lucide-react'

import type { LatestTelemetryResponse } from '../api/types'
import { currentDirection, formatRuntime, formatSigned } from '../lib/format'
import { useI18n } from '../lib/i18nContext'

// Keep charging boundaries aligned with the backend estimator.
const FULL_CHARGE_SOC_THRESHOLD = 99.5
const MIN_CHARGE_CURRENT_AMPS = 1

interface RuntimeCardProps {
  latest: LatestTelemetryResponse
}

export function RuntimeCard({ latest }: RuntimeCardProps) {
  const { t, locale } = useI18n()
  const { sample, runtime_hours: runtimeHours, estimated_charge_minutes: chargeMinutes } = latest
  const direction = currentDirection(sample.battery_current)
  const full =
    direction !== 'discharging' &&
    sample.calc_soc !== null &&
    sample.calc_soc >= FULL_CHARGE_SOC_THRESHOLD
  const chargingEta =
    sample.battery_current >= MIN_CHARGE_CURRENT_AMPS &&
    !full &&
    sample.calc_soc !== null &&
    chargeMinutes != null &&
    Number.isFinite(chargeMinutes) &&
    chargeMinutes > 0
  let value: string
  let caption: string
  let textValue = false

  if (chargingEta) {
    value = formatRuntime(chargeMinutes / 60, locale)
    caption = t('runtime.charging', {
      current: formatSigned(sample.battery_current, 1, locale === 'uk' ? ' А' : ' A', locale),
    })
  } else if (full) {
    value = t('runtime.full')
    caption = ''
    textValue = true
  } else if (
    direction === 'discharging' &&
    runtimeHours !== null &&
    Number.isFinite(runtimeHours)
  ) {
    value = formatRuntime(runtimeHours, locale)
    caption = t('runtime.discharge')
  } else {
    value = direction === 'idle' ? t('runtime.idle') : '—'
    caption =
      direction === 'charging'
        ? t('runtime.noEta')
        : direction === 'discharging'
          ? t('runtime.noLoad')
          : t('runtime.noDischarge')
    textValue = true
  }

  return (
    <article className="kpi-card">
      <header className="kpi-head">
        <div className="kpi-label-group">
          <span className="kpi-icon tone-sky" aria-hidden="true">
            <Timer size={17} />
          </span>
          <span className="kpi-label">
            {chargingEta ? t('runtime.fullTime') : t('runtime.runtime')}
          </span>
        </div>
      </header>
      <div className="kpi-value-row kpi-runtime-row">
        <span className={textValue ? 'kpi-value kpi-value-text' : 'kpi-value'}>{value}</span>
      </div>
      {caption && (
        <div className="kpi-foot">
          <span>{caption}</span>
        </div>
      )}
    </article>
  )
}
