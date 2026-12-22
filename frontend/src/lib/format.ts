import type {
  BatteryChemistry,
  EventSeverity,
  InverterMode,
  SoCMethod,
} from '../api/types'
import type { AlertLocale } from './locale'

const numberFormatterCache = new Map<number, Intl.NumberFormat>()

function numberFormatter(digits: number): Intl.NumberFormat {
  const cached = numberFormatterCache.get(digits)
  if (cached) {
    return cached
  }
  const formatter = new Intl.NumberFormat(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
  numberFormatterCache.set(digits, formatter)
  return formatter
}

export function formatNumber(
  value: number | null | undefined,
  digits = 1,
  fallback = '—',
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return fallback
  }
  return numberFormatter(digits).format(value)
}

export function formatSigned(
  value: number | null | undefined,
  digits = 1,
  suffix = '',
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—'
  }
  const sign = value > 0 ? '+' : ''
  return `${sign}${formatNumber(value, digits)}${suffix}`
}

export function formatRuntime(hours: number | null | undefined): string {
  if (hours === null || hours === undefined || !Number.isFinite(hours)) {
    return 'Charging / Idle'
  }
  if (hours <= 0) {
    return '0m'
  }
  const totalMinutes = Math.max(1, Math.round(hours * 60))
  const wholeHours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (wholeHours === 0) {
    return `${minutes}m`
  }
  if (minutes === 0) {
    return `${wholeHours}h`
  }
  return `${wholeHours}h ${minutes}m`
}

export function formatDurationMinutes(minutes: number, locale: AlertLocale): string {
  if (locale === 'en') {
    return formatRuntime(minutes / 60)
  }
  const total = minutes > 0 ? Math.max(1, Math.round(minutes)) : 0
  const hours = Math.floor(total / 60)
  const remainder = total % 60
  if (hours === 0) return `${remainder} хв`
  if (remainder === 0) return `${hours} год`
  return `${hours} год ${remainder} хв`
}

export function parseTimestamp(value: string): Date | null {
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return null
  }
  return parsed
}

export function formatTimestamp(value: string): string {
  const date = parseTimestamp(value)
  if (!date) {
    return value
  }
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date)
}

export function formatShortTime(date: Date): string {
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date)
}

export function formatChartTick(value: string | number, multiDay: boolean): string {
  const date = new Date(typeof value === 'number' ? value : Number(value))
  if (Number.isNaN(date.getTime())) {
    return String(value)
  }
  if (!multiDay) {
    return new Intl.DateTimeFormat(undefined, {
      hour: '2-digit',
      minute: '2-digit',
    }).format(date)
  }
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

export function modeLabel(mode: InverterMode): string {
  switch (mode) {
    case 'grid':
      return 'GRID'
    case 'battery':
      return 'BATTERY'
    case 'bypass':
      return 'BYPASS'
    case 'fault':
      return 'FAULT'
    case 'unknown':
      return 'UNKNOWN'
  }
}

export type CurrentDirection = 'charging' | 'discharging' | 'idle'

export function currentDirection(current: number): CurrentDirection {
  if (current > 0.05) {
    return 'charging'
  }
  if (current < -0.05) {
    return 'discharging'
  }
  return 'idle'
}

export function socMethodLabel(method: SoCMethod | null): string {
  switch (method) {
    case 'ocv_init':
      return 'OCV Init'
    case 'coulomb':
      return 'Coulomb'
    case 'full_calibration':
      return 'Full Calibration'
    case 'manual_calibration':
      return 'Manual Calibration'
    default:
      return 'Unknown'
  }
}

export function chemistryLabel(chemistry: BatteryChemistry): string {
  switch (chemistry) {
    case 'auto':
      return 'Auto-detect'
    case 'lifepo4':
      return 'LiFePO4'
    case 'agm':
      return 'AGM'
    case 'gel':
      return 'Gel'
    case 'li_ion':
      return 'Li-ion'
  }
}

export function eventTypeLabel(eventType: string): string {
  switch (eventType) {
    case 'grid_lost':
      return 'Grid Lost'
    case 'grid_restored':
      return 'Grid Restored'
    case 'soc_calibrated':
      return 'SoC Calibrated'
    case 'low_battery':
      return 'Low Battery'
    default:
      return eventType
        .split('_')
        .filter(Boolean)
        .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
        .join(' ')
  }
}

export function severityLabel(severity: EventSeverity): string {
  switch (severity) {
    case 'info':
      return 'Info'
    case 'warning':
      return 'Warning'
    case 'critical':
      return 'Critical'
  }
}

export type SocTone = 'good' | 'medium' | 'low' | 'critical' | 'unknown'

export function socTone(soc: number | null | undefined): SocTone {
  if (soc === null || soc === undefined || Number.isNaN(soc)) {
    return 'unknown'
  }
  if (soc <= 20) {
    return 'critical'
  }
  if (soc <= 40) {
    return 'low'
  }
  if (soc <= 60) {
    return 'medium'
  }
  return 'good'
}
