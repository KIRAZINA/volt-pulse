import { Timer } from 'lucide-react'

import type { LatestTelemetryResponse } from '../api/types'
import { currentDirection, formatDurationMinutes, formatSigned } from '../lib/format'
import type { AlertLocale } from '../lib/locale'

// Keep charging boundaries aligned with the backend estimator.
const FULL_CHARGE_SOC_THRESHOLD = 99.5
const MIN_CHARGE_CURRENT_AMPS = 1

const labels = {
  en: {
    runtime: 'Estimated Runtime',
    fullTime: 'Time to Full',
    discharge: 'Until reserve at current discharge load',
    charging: 'Charging at {current} · ETA to 100%',
    noEta: 'Charging · ETA unavailable',
    noLoad: 'Load too small for a meaningful estimate',
    idle: 'Idle',
    full: 'Fully charged',
    noDischarge: 'No active discharge load',
  },
  uk: {
    runtime: 'Орієнтовний час роботи',
    fullTime: 'Час до повного заряду',
    discharge: 'До резерву за поточного навантаження',
    charging: 'Заряджання {current} · до 100%',
    noEta: 'Заряджання · час невідомий',
    noLoad: 'Навантаження замале для оцінки',
    idle: 'Без навантаження',
    full: 'Повністю заряджена',
    noDischarge: 'Немає активного розряду',
  },
} satisfies Record<AlertLocale, Record<string, string>>

interface RuntimeCardProps {
  latest: LatestTelemetryResponse
  locale: AlertLocale
}

export function RuntimeCard({ latest, locale }: RuntimeCardProps) {
  const { sample, runtime_hours: runtimeHours, estimated_charge_minutes: chargeMinutes } = latest
  const direction = currentDirection(sample.battery_current)
  const full =
    direction !== 'discharging' &&
    sample.calc_soc !== null && sample.calc_soc >= FULL_CHARGE_SOC_THRESHOLD
  const chargingEta =
    sample.battery_current >= MIN_CHARGE_CURRENT_AMPS &&
    !full &&
    sample.calc_soc !== null &&
    chargeMinutes != null &&
    Number.isFinite(chargeMinutes) &&
    chargeMinutes > 0
  const strings = labels[locale]
  let value: string
  let caption: string
  let textValue = false

  if (chargingEta) {
    value = formatDurationMinutes(chargeMinutes, locale)
    caption = strings.charging.replace('{current}', formatSigned(sample.battery_current, 1, ' A'))
  } else if (full) {
    value = strings.full
    caption = ''
    textValue = true
  } else if (direction === 'discharging' && runtimeHours !== null && Number.isFinite(runtimeHours)) {
    value = formatDurationMinutes(runtimeHours * 60, locale)
    caption = strings.discharge
  } else {
    value = direction === 'idle' ? strings.idle : '—'
    caption =
      direction === 'charging' ? strings.noEta : direction === 'discharging' ? strings.noLoad : strings.noDischarge
    textValue = true
  }

  return (
    <article className="kpi-card">
      <header className="kpi-head">
        <div className="kpi-label-group">
          <span className="kpi-icon tone-sky" aria-hidden="true">
            <Timer size={17} />
          </span>
          <span className="kpi-label">{chargingEta ? strings.fullTime : strings.runtime}</span>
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
