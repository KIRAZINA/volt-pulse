import type { TelemetryRangeKey } from '../api/types'
import type { MessageKey } from './i18n'

export const TELEMETRY_RANGES: ReadonlyArray<{
  key: TelemetryRangeKey
  labelKey: MessageKey
  hours: number
  limit: number
}> = [
  { key: '1h', labelKey: 'charts.range.1h', hours: 1, limit: 500 },
  { key: '6h', labelKey: 'charts.range.6h', hours: 6, limit: 500 },
  { key: '24h', labelKey: 'charts.range.24h', hours: 24, limit: 1000 },
  { key: '7d', labelKey: 'charts.range.7d', hours: 168, limit: 1000 },
]

export function rangeOption(range: TelemetryRangeKey) {
  return TELEMETRY_RANGES.find((option) => option.key === range) ?? TELEMETRY_RANGES[2]
}

export function rangeFromTs(range: TelemetryRangeKey, now: number = Date.now()): string {
  const option = rangeOption(range)
  return new Date(now - option.hours * 3600 * 1000).toISOString()
}
