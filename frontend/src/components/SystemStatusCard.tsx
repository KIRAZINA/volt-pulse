import { Activity, BatteryCharging, Plug } from 'lucide-react'

import type {
  InverterMode,
  LatestTelemetryResponse,
  TelemetrySample,
} from '../api/types'
import { formatNumber, formatSigned } from '../lib/format'
import { useI18n } from '../lib/i18nContext'

const GRID_PRESENT_VOLTAGE = 50
const BATTERY_CURRENT_EPSILON = 0.05

export type SystemStatus =
  | 'running-on-battery'
  | 'charging-from-grid'
  | 'powered-by-grid'
  | 'no-recent-data'

export interface SystemStatusCardProps {
  latest?: LatestTelemetryResponse
  sample?: TelemetrySample
  isOnline?: boolean
  mode?: InverterMode | null
  gridVoltage?: number | null
  batteryCurrent?: number | null
  batteryPower?: number | null
  timestamp?: string | null
  provider?: string | null
}

function isFiniteNumber(value: number | null | undefined): value is number {
  return value !== null && value !== undefined && Number.isFinite(value)
}

function hasValidTimestamp(value: string | null | undefined): boolean {
  if (value === undefined) {
    return true
  }
  if (value === null || value.trim() === '') {
    return false
  }
  return !Number.isNaN(Date.parse(value))
}

export function SystemStatusCard({
  latest,
  sample,
  isOnline,
  mode,
  gridVoltage,
  batteryCurrent,
  batteryPower,
  timestamp,
  provider,
}: SystemStatusCardProps) {
  const { t, locale } = useI18n()
  const isSmartEss = provider?.trim().toLowerCase() === 'smartess'
  const data = sample ?? latest?.sample
  const hasAnyInput =
    data !== undefined ||
    isOnline !== undefined ||
    mode !== undefined ||
    gridVoltage !== undefined ||
    batteryCurrent !== undefined ||
    batteryPower !== undefined ||
    timestamp !== undefined

  const online = isOnline ?? data?.is_online ?? false
  const resolvedMode = mode ?? data?.mode ?? null
  const resolvedGridVoltage = gridVoltage ?? data?.grid_voltage ?? null
  const resolvedBatteryCurrent = batteryCurrent ?? data?.battery_current ?? null
  const resolvedBatteryPower = batteryPower ?? data?.battery_power ?? null
  const resolvedTimestamp = timestamp !== undefined ? timestamp : data?.timestamp

  const fresh = hasAnyInput && online && hasValidTimestamp(resolvedTimestamp)
  const gridPresent =
    (isFiniteNumber(resolvedGridVoltage) && resolvedGridVoltage > GRID_PRESENT_VOLTAGE) ||
    resolvedMode === 'grid' ||
    resolvedMode === 'bypass'
  const charging =
    isFiniteNumber(resolvedBatteryCurrent) &&
    resolvedBatteryCurrent > BATTERY_CURRENT_EPSILON
  const discharging =
    isFiniteNumber(resolvedBatteryCurrent) &&
    resolvedBatteryCurrent < -BATTERY_CURRENT_EPSILON

  let status: SystemStatus = 'no-recent-data'
  if (fresh) {
    if (charging) {
      status = 'charging-from-grid'
    } else if (discharging || resolvedMode === 'battery') {
      status = 'running-on-battery'
    } else if (gridPresent) {
      status = 'powered-by-grid'
    }
  }

  const labelKey = {
    'running-on-battery': 'overview.systemStatus.runningOnBattery',
    'charging-from-grid': 'overview.systemStatus.chargingFromGrid',
    'powered-by-grid': 'overview.systemStatus.poweredByGrid',
    'no-recent-data': 'overview.systemStatus.noRecentData',
  } as const
  const detailKey = {
    'running-on-battery': 'overview.systemStatus.runningOnBatteryDetail',
    'charging-from-grid': 'overview.systemStatus.chargingFromGridDetail',
    'powered-by-grid': 'overview.systemStatus.poweredByGridDetail',
    'no-recent-data': 'overview.systemStatus.noRecentDataDetail',
  } as const

  const Icon = status === 'charging-from-grid'
    ? BatteryCharging
    : status === 'powered-by-grid'
      ? Plug
      : status === 'running-on-battery'
        ? BatteryCharging
        : Activity

  const batteryPowerText = isFiniteNumber(resolvedBatteryPower)
    ? formatSigned(resolvedBatteryPower, 0, '', locale)
    : '—'
  const gridVoltageText = isFiniteNumber(resolvedGridVoltage)
    ? formatNumber(resolvedGridVoltage, 1, '—', locale)
    : '—'

  return (
    <article
      className={`panel system-status-card system-status-${status}`}
      data-status={status}
      aria-label={t('overview.systemStatus.aria')}
    >
      <header className="consumption-head system-status-head">
        <div className="panel-title-group">
          <span className="panel-icon system-status-icon" aria-hidden="true">
            <Icon size={18} />
          </span>
          <div>
            <h2 className="panel-title">{t('overview.systemStatus.title')}</h2>
            <p className="panel-subtitle">{t(detailKey[status])}</p>
          </div>
        </div>
      </header>
      <div className="system-status-body">
        <div className="system-status-state-row">
          <span className="system-status-dot" aria-hidden="true" />
          <span className="system-status-state">{t(labelKey[status])}</span>
        </div>
        <div className="system-status-metrics">
          <div className="power-reading">
            <span className="reading-value">{batteryPowerText}</span>
            <span className="reading-unit">{t('unit.w')}</span>
            <span className="reading-caption">{t('kpi.battery.power')}</span>
          </div>
          <div className="power-reading">
            <span className="reading-value">{gridVoltageText}</span>
            <span className="reading-unit">{t('unit.v')}</span>
            <span className="reading-caption">{t('kpi.gridLoad.gridVoltage')}</span>
          </div>
        </div>
        {isSmartEss ? (
          <p className="system-status-freshness">
            {t('overview.systemStatus.smartessFreshness')}
          </p>
        ) : null}
      </div>
    </article>
  )
}
