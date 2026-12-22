import type {
  BatteryChemistry,
  EventSeverity,
  InverterMode,
  SoCMethod,
} from '../api/types'
import { type Locale, localeTag } from './i18n'

const numberFormatterCache = new Map<string, Intl.NumberFormat>()

function numberFormatter(digits: number, locale: Locale): Intl.NumberFormat {
  const key = `${locale}:${digits}`
  const cached = numberFormatterCache.get(key)
  if (cached) {
    return cached
  }
  const formatter = new Intl.NumberFormat(localeTag(locale), {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
  numberFormatterCache.set(key, formatter)
  return formatter
}

export function formatNumber(
  value: number | null | undefined,
  digits = 1,
  fallback = '—',
  locale: Locale = 'en',
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return fallback
  }
  return numberFormatter(digits, locale).format(value)
}

export function formatSigned(
  value: number | null | undefined,
  digits = 1,
  suffix = '',
  locale: Locale = 'en',
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—'
  }
  const sign = value > 0 ? '+' : ''
  return `${sign}${formatNumber(value, digits, '—', locale)}${suffix}`
}

/** Format a duration in hours as `1h 55m` (en) or `1 год 55 хв` (uk). */
export function formatRuntime(hours: number | null | undefined, locale: Locale = 'en'): string {
  if (hours === null || hours === undefined || !Number.isFinite(hours)) {
    return locale === 'uk' ? 'Заряджання / очікування' : 'Charging / Idle'
  }
  if (hours <= 0) {
    return locale === 'uk' ? '0 хв' : '0m'
  }
  const totalMinutes = Math.max(1, Math.round(hours * 60))
  const wholeHours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  const hourUnit = locale === 'uk' ? 'год' : 'h'
  const minuteUnit = locale === 'uk' ? 'хв' : 'm'
  if (wholeHours === 0) {
    return `${minutes}${minuteUnit}`
  }
  if (minutes === 0) {
    return `${wholeHours}${hourUnit}`
  }
  return `${wholeHours}${hourUnit} ${minutes}${minuteUnit}`
}

export function parseTimestamp(value: string): Date | null {
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return null
  }
  return parsed
}

export function formatTimestamp(value: string, locale: Locale = 'en'): string {
  const date = parseTimestamp(value)
  if (!date) {
    return value
  }
  return new Intl.DateTimeFormat(localeTag(locale), {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date)
}

export function formatShortTime(date: Date, locale: Locale = 'en'): string {
  return new Intl.DateTimeFormat(localeTag(locale), {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date)
}

export function formatChartTick(
  value: string | number,
  multiDay: boolean,
  locale: Locale = 'en',
): string {
  const date = new Date(typeof value === 'number' ? value : Number(value))
  if (Number.isNaN(date.getTime())) {
    return String(value)
  }
  if (!multiDay) {
    return new Intl.DateTimeFormat(localeTag(locale), {
      hour: '2-digit',
      minute: '2-digit',
    }).format(date)
  }
  return new Intl.DateTimeFormat(localeTag(locale), {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

export function modeLabel(mode: InverterMode, locale: Locale = 'en'): string {
  switch (mode) {
    case 'grid':
      return locale === 'uk' ? 'МЕРЕЖА' : 'GRID'
    case 'battery':
      return locale === 'uk' ? 'БАТАРЕЯ' : 'BATTERY'
    case 'bypass':
      return locale === 'uk' ? 'ОБХІД' : 'BYPASS'
    case 'fault':
      return locale === 'uk' ? 'АВАРІЯ' : 'FAULT'
    case 'unknown':
      return locale === 'uk' ? 'НЕВІДОМО' : 'UNKNOWN'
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

export function socMethodLabel(method: SoCMethod | null, locale: Locale = 'en'): string {
  switch (method) {
    case 'ocv_init':
      return locale === 'uk' ? 'OCV старт' : 'OCV Init'
    case 'coulomb':
      return locale === 'uk' ? 'Кулонів' : 'Coulomb'
    case 'full_calibration':
      return locale === 'uk' ? 'Повний заряд' : 'Full Calibration'
    case 'manual_calibration':
      return locale === 'uk' ? 'Ручне калібр.' : 'Manual Calibration'
    default:
      return locale === 'uk' ? 'Невідомо' : 'Unknown'
  }
}

export function chemistryLabel(chemistry: BatteryChemistry, locale: Locale = 'en'): string {
  switch (chemistry) {
    case 'auto':
      return locale === 'uk' ? 'Автовизначення' : 'Auto-detect'
    case 'lifepo4':
      return 'LiFePO4'
    case 'agm':
      return 'AGM'
    case 'gel':
      return locale === 'uk' ? 'Гелева' : 'Gel'
    case 'li_ion':
      return 'Li-ion'
  }
}

export function eventTypeLabel(eventType: string, locale: Locale = 'en'): string {
  switch (eventType) {
    case 'grid_lost':
      return locale === 'uk' ? 'Мережу втрачено' : 'Grid Lost'
    case 'grid_restored':
      return locale === 'uk' ? 'Мережу відновлено' : 'Grid Restored'
    case 'soc_calibrated':
      return locale === 'uk' ? 'SoC відкалібровано' : 'SoC Calibrated'
    case 'low_battery':
      return locale === 'uk' ? 'Низький заряд' : 'Low Battery'
    default:
      return eventType
        .split('_')
        .filter(Boolean)
        .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
        .join(' ')
  }
}

export function severityLabel(severity: EventSeverity, locale: Locale = 'en'): string {
  switch (severity) {
    case 'info':
      return locale === 'uk' ? 'Інфо' : 'Info'
    case 'warning':
      return locale === 'uk' ? 'Попередження' : 'Warning'
    case 'critical':
      return locale === 'uk' ? 'Критично' : 'Critical'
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
