import type { DailyPoint, DailyReport, GridState } from '../api/types'
import { type Locale, type MessageKey, translate } from './i18n'

export const DAILY_TZ = 'Europe/Kyiv'
// Mirrors MAX_SEGMENT_GAP_SECONDS in backend/app/domain/daily.py.
export const DAILY_MAX_GAP_MS = 3_600_000

export interface DailyChartPoint {
  time: number
  hour: string
  measuredWatts: number | null
  estimatedWatts: number | null
  loadPercent: number | null
  gridVoltage: number | null
  gridState: GridState
  gridPresent: boolean | null
  isGap: boolean
}

export interface GridBand {
  start: number
  end: number
  state: 'on' | 'off'
}

export type ConsumptionMode = 'none' | 'watts' | 'percent' | 'mixed'

export interface ConsumptionInfo {
  mode: ConsumptionMode
  hasMeasured: boolean
  hasEstimated: boolean
  hasPercent: boolean
  badge: string
  subtitle: string
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

/** Return today's YYYY-MM-DD date in ``timeZone`` (not the browser's local zone). */
export function todayInTimeZone(timeZone: string = DAILY_TZ, now: Date = new Date()): string {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(now)
    const year = parts.find((part) => part.type === 'year')?.value
    const month = parts.find((part) => part.type === 'month')?.value
    const day = parts.find((part) => part.type === 'day')?.value
    if (year && month && day) {
      return `${year}-${month}-${day}`
    }
  } catch {
    // Fall through to the browser-local date for an invalid timezone.
  }
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

export function localHourLabel(timestamp: string | number, timeZone: string): string {
  const date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) {
    return typeof timestamp === 'string' ? timestamp.slice(11, 16) : ''
  }
  try {
    return new Intl.DateTimeFormat('en-GB', {
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
      timeZone,
    }).format(date)
  } catch {
    return `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}`
  }
}

/**
 * Build evenly spaced axis ticks in elapsed time. On a DST transition day the
 * window can be 23 or 25 hours long, so ticks are derived from the actual UTC
 * span instead of assuming wall-clock hours.
 */
export function buildTimeTicks(
  windowStart: string | number,
  windowEnd: string | number,
  count = 7,
): number[] {
  const start = new Date(windowStart).getTime()
  const end = new Date(windowEnd).getTime()
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start || count < 2) {
    return []
  }
  const ticks: number[] = []
  for (let step = 0; step < count; step += 1) {
    ticks.push(Math.round(start + ((end - start) * step) / (count - 1)))
  }
  return ticks
}

export function toChartPoints(points: DailyPoint[], timeZone: string): DailyChartPoint[] {
  return points.map((point) => {
    const date = new Date(point.timestamp)
    const time = Number.isNaN(date.getTime()) ? 0 : date.getTime()
    const source = point.consumption_source
    return {
      time,
      hour: localHourLabel(time, timeZone),
      measuredWatts: source === 'measured' ? point.consumption_watts : null,
      estimatedWatts:
        source === 'estimated_battery_power' ? point.consumption_watts : null,
      loadPercent: source === 'load_percent' ? point.load_percent : null,
      gridVoltage: point.grid_voltage,
      gridState: point.grid_state,
      gridPresent: point.grid_present,
      isGap: false,
    }
  })
}

/** Insert null rows between observations separated by a telemetry gap. */
export function withGapMarkers(
  points: DailyChartPoint[],
  maxGapMs: number = DAILY_MAX_GAP_MS,
): DailyChartPoint[] {
  if (points.length < 2) {
    return points
  }
  const chartPoints: DailyChartPoint[] = []
  let previous: DailyChartPoint | null = null
  for (const point of points) {
    if (previous && point.time > previous.time && point.time - previous.time > maxGapMs) {
      chartPoints.push({
        time: Math.round(previous.time + (point.time - previous.time) / 2),
        hour: '',
        measuredWatts: null,
        estimatedWatts: null,
        loadPercent: null,
        gridVoltage: null,
        gridState: 'unknown',
        gridPresent: null,
        isGap: true,
      })
    }
    chartPoints.push(point)
    previous = point
  }
  return chartPoints
}

export function consumptionInfo(
  points: DailyChartPoint[],
  locale: Locale = 'en',
): ConsumptionInfo {
  const hasMeasured = points.some((point) => point.measuredWatts !== null)
  const hasEstimated = points.some((point) => point.estimatedWatts !== null)
  const hasPercent = points.some((point) => point.loadPercent !== null)
  const hasWatts = hasMeasured || hasEstimated
  const mode: ConsumptionMode =
    hasWatts && hasPercent ? 'mixed' : hasWatts ? 'watts' : hasPercent ? 'percent' : 'none'

  let badgeKey: MessageKey = 'daily.badge.none'
  if (hasWatts && hasPercent) {
    badgeKey = 'daily.badge.mixed'
  } else if (hasMeasured && hasEstimated) {
    badgeKey = 'daily.badge.mixedWatts'
  } else if (hasMeasured) {
    badgeKey = 'daily.badge.measured'
  } else if (hasEstimated) {
    badgeKey = 'daily.badge.estimated'
  } else if (hasPercent) {
    badgeKey = 'daily.badge.percent'
  }

  let subtitleKey: MessageKey = 'daily.subtitle.watts'
  if (mode === 'percent') {
    subtitleKey = 'daily.subtitle.percent'
  } else if (mode === 'mixed') {
    subtitleKey = 'daily.subtitle.mixed'
  } else if (hasMeasured && hasEstimated) {
    subtitleKey = 'daily.subtitle.measuredEstimated'
  } else if (hasEstimated) {
    subtitleKey = 'daily.subtitle.estimated'
  } else if (mode === 'none') {
    subtitleKey = 'daily.subtitle.none'
  }
  return {
    mode,
    hasMeasured,
    hasEstimated,
    hasPercent,
    badge: translate(locale, badgeKey),
    subtitle: translate(locale, subtitleKey),
  }
}

/** Return contiguous ON/OFF bands covering every interval between known states. */
export function buildGridBands(
  points: DailyChartPoint[],
  maxGapMs: number = DAILY_MAX_GAP_MS,
): GridBand[] {
  const bands: GridBand[] = []
  for (let index = 1; index < points.length; index += 1) {
    const previous = points[index - 1]
    const current = points[index]
    if (previous.isGap || current.isGap) {
      continue
    }
    const elapsed = current.time - previous.time
    if (elapsed <= 0 || elapsed > maxGapMs) {
      continue
    }
    if (
      (previous.gridState !== 'on' && previous.gridState !== 'off') ||
      (current.gridState !== 'on' && current.gridState !== 'off')
    ) {
      continue
    }
    const state = previous.gridState
    const lastBand = bands[bands.length - 1]
    if (lastBand && lastBand.end === previous.time && lastBand.state === state) {
      lastBand.end = current.time
    } else {
      bands.push({ start: previous.time, end: current.time, state })
    }
  }
  return bands
}

export function hasSinglePoint(points: DailyChartPoint[]): boolean {
  return points.filter((point) => !point.isGap).length === 1
}

export function strokeDasharrayForSource(source: 'measured' | 'estimated'): string | undefined {
  return source === 'estimated' ? '5 4' : undefined
}

export function dailyBounds(report: DailyReport | null): [number, number] | null {
  if (!report) {
    return null
  }
  const start = new Date(report.window_start).getTime()
  const end = new Date(report.window_end).getTime()
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) {
    return null
  }
  return [start, end]
}
