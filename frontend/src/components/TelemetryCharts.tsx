import type { ReactNode } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Activity, BatteryCharging, Download, Loader2, TrendingUp } from 'lucide-react'
import { useMemo } from 'react'

import type { TelemetryRangeKey, TelemetrySample } from '../api/types'
import { formatChartTick, formatNumber, formatRuntime, formatTimestamp } from '../lib/format'
import { type Locale, type MessageKey } from '../lib/i18n'
import { useI18n } from '../lib/i18nContext'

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

interface ChartPoint {
  id: number
  ts: number
  timeLabel: string
  fullTime: string
  calcSoc: number | null
  rawSoc: number | null
  batteryVoltage: number
  batteryCurrent: number
}

const CHART_COLORS = {
  calcSoc: '#38bdf8',
  rawSoc: '#a78bfa',
  voltage: '#2dd4bf',
  current: '#fbbf24',
  grid: '#1b2940',
  axis: '#263a55',
  tick: '#8fa3bf',
  tooltipBg: '#0c1422',
  tooltipBorder: '#2a3c56',
  tooltipText: '#e6edf7',
  cursor: '#48668d',
} as const

const TOOLTIP_STYLE = {
  backgroundColor: CHART_COLORS.tooltipBg,
  border: `1px solid ${CHART_COLORS.tooltipBorder}`,
  borderRadius: '10px',
  boxShadow: '0 14px 36px rgba(0, 0, 0, 0.45)',
  fontSize: '12px',
  color: CHART_COLORS.tooltipText,
  padding: '8px 12px',
} as const

function buildChartPoints(
  history: TelemetrySample[],
  locale: Locale,
): {
  points: ChartPoint[]
  multiDay: boolean
} {
  const sorted = [...history].sort(
    (left, right) => Date.parse(left.timestamp) - Date.parse(right.timestamp),
  )
  const parsed = sorted.map((sample) => ({ sample, date: new Date(sample.timestamp) }))
  const validDates = parsed
    .map((entry) => entry.date)
    .filter((date) => !Number.isNaN(date.getTime()))
  const firstDay = validDates[0]?.toDateString()
  const multiDay = validDates.some((date) => date.toDateString() !== firstDay)
  const points: ChartPoint[] = parsed.map(({ sample, date }) => {
    const valid = !Number.isNaN(date.getTime())
    return {
      id: sample.id,
      ts: valid ? date.getTime() : 0,
      timeLabel: valid ? formatChartTick(date.getTime(), multiDay, locale) : sample.timestamp,
      fullTime: formatTimestamp(sample.timestamp, locale),
      calcSoc: sample.calc_soc,
      rawSoc: sample.raw_soc,
      batteryVoltage: sample.battery_voltage,
      batteryCurrent: sample.battery_current,
    }
  })
  return { points, multiDay }
}

type TooltipValue = number | string | ReadonlyArray<number | string> | undefined

type TooltipName = number | string | undefined

function formatSocTooltip(
  value: TooltipValue,
  name: TooltipName,
  locale: Locale,
): [string, string] {
  const label = name === undefined ? 'SoC' : String(name)
  if (typeof value === 'number') {
    return [`${formatNumber(value, 1, '—', locale)}%`, label]
  }
  if (value === undefined) {
    return ['—', label]
  }
  return [String(value), label]
}

function formatPowerTooltip(
  value: TooltipValue,
  name: TooltipName,
  locale: Locale,
  voltageName: string,
): [string, string] {
  const label = name === undefined ? 'Value' : String(name)
  if (typeof value !== 'number') {
    return [value === undefined ? '—' : String(value), label]
  }
  const unit = label === voltageName ? (locale === 'uk' ? 'В' : 'V') : locale === 'uk' ? 'А' : 'A'
  return [`${formatNumber(value, 2, '—', locale)} ${unit}`, label]
}

interface ChartCardProps {
  history: TelemetrySample[]
  historyError: string | null
  latest: TelemetrySample | null
  runtimeHours?: number | null
  onRetry: () => void
  range: TelemetryRangeKey
  onRangeChange: (range: TelemetryRangeKey) => void
  onExportCsv: () => Promise<void>
  exporting: boolean
  exportError: string | null
}

function ChartFrame({
  icon,
  title,
  subtitle,
  legend,
  note,
  children,
}: {
  icon: ReactNode
  title: string
  subtitle: string
  legend: ReactNode
  note?: string | null
  children: ReactNode
}) {
  return (
    <article className="panel chart-card">
      <header className="panel-head chart-head">
        <div className="panel-title-group">
          <span className="panel-icon" aria-hidden="true">
            {icon}
          </span>
          <div>
            <h2 className="panel-title">{title}</h2>
            <p className="panel-subtitle">{subtitle}</p>
          </div>
        </div>
        <div className="chart-legend">{legend}</div>
      </header>
      <div className="chart-body">{children}</div>
      {note ? <p className="chart-note">{note}</p> : null}
    </article>
  )
}

export function TelemetryCharts({
  history,
  historyError,
  latest,
  runtimeHours,
  onRetry,
  range,
  onRangeChange,
  onExportCsv,
  exporting,
  exportError,
}: ChartCardProps) {
  const { t, locale } = useI18n()
  const { points } = useMemo(() => buildChartPoints(history, locale), [history, locale])
  const singlePoint = points.length === 1
  const voltageName = t('charts.power.seriesVoltage')
  const currentName = t('charts.power.seriesCurrent')
  const calculatedName = t('charts.soc.legendCalculated')
  const rawName = t('charts.soc.legendRaw')

  const latestNote = latest
    ? runtimeHours !== null && runtimeHours !== undefined
      ? t('charts.power.latestRuntime', {
          voltage: formatNumber(latest.battery_voltage, 2, '—', locale),
          current: formatNumber(latest.battery_current, 1, '—', locale),
          runtime: formatRuntime(runtimeHours, locale),
        })
      : t('charts.power.latest', {
          voltage: formatNumber(latest.battery_voltage, 2, '—', locale),
          current: formatNumber(latest.battery_current, 1, '—', locale),
        })
    : null

  return (
    <section className="charts-section" aria-label={t('charts.soc.title')}>
      <div className="charts-toolbar">
        <div className="range-selector" role="group" aria-label={t('charts.range.label')}>
          {TELEMETRY_RANGES.map((option) => (
            <button
              key={option.key}
              type="button"
              className={`range-btn ${range === option.key ? 'range-btn-active' : ''}`}
              aria-pressed={range === option.key}
              onClick={() => onRangeChange(option.key)}
            >
              {t(option.labelKey)}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => void onExportCsv()}
          disabled={exporting}
        >
          {exporting ? (
            <Loader2 size={14} className="spin" aria-hidden="true" />
          ) : (
            <Download size={14} aria-hidden="true" />
          )}
          {exporting ? t('charts.exporting') : t('charts.export')}
        </button>
      </div>

      {exportError ? (
        <div className="inline-alert inline-alert-error" role="alert">
          {exportError}
        </div>
      ) : null}

      <div className="charts-grid">
        <ChartFrame
          icon={<BatteryCharging size={17} />}
          title={t('charts.soc.title')}
          subtitle={t('charts.soc.subtitle')}
          legend={
            <>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS.calcSoc }} />
                {calculatedName}
              </span>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS.rawSoc }} />
                {rawName}
              </span>
            </>
          }
          note={singlePoint ? t('charts.soc.singlePoint') : null}
        >
          {historyError ? (
            <div className="chart-state chart-state-error">
              <span>{historyError}</span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
                {t('common.retry')}
              </button>
            </div>
          ) : points.length === 0 ? (
            <div className="chart-state">{t('charts.empty')}</div>
          ) : (
            <ResponsiveContainer width="100%" height={282}>
              <LineChart data={points} margin={{ top: 10, right: 16, left: -8, bottom: 0 }}>
                <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 5" vertical={false} />
                <XAxis
                  dataKey="timeLabel"
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={{ stroke: CHART_COLORS.axis }}
                  tickLine={false}
                  minTickGap={28}
                  tickMargin={10}
                />
                <YAxis
                  domain={[0, 100]}
                  ticks={[0, 25, 50, 75, 100]}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) => `${value}%`}
                  width={44}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelStyle={{ color: CHART_COLORS.tooltipText, marginBottom: 4 }}
                  itemStyle={{ padding: 0 }}
                  cursor={{ stroke: CHART_COLORS.cursor, strokeDasharray: '4 4' }}
                  formatter={(value: TooltipValue, name: TooltipName) =>
                    formatSocTooltip(value, name, locale)
                  }
                  labelFormatter={(label) => String(label)}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="calcSoc"
                  name={calculatedName}
                  stroke={CHART_COLORS.calcSoc}
                  strokeWidth={2.6}
                  dot={{ r: 3.6, strokeWidth: 2, fill: CHART_COLORS.tooltipBg }}
                  activeDot={{ r: 5.6, strokeWidth: 0 }}
                  connectNulls
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="rawSoc"
                  name={rawName}
                  stroke={CHART_COLORS.rawSoc}
                  strokeWidth={2.1}
                  strokeDasharray="5 4"
                  dot={{ r: 3.2, strokeWidth: 2, fill: CHART_COLORS.tooltipBg }}
                  activeDot={{ r: 5, strokeWidth: 0 }}
                  connectNulls
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          )}
        </ChartFrame>

        <ChartFrame
          icon={<TrendingUp size={17} />}
          title={t('charts.power.title')}
          subtitle={t('charts.power.subtitle')}
          legend={
            <>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS.voltage }} />
                {t('charts.power.legendVoltage')}
              </span>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS.current }} />
                {t('charts.power.legendCurrent')}
              </span>
            </>
          }
          note={latestNote}
        >
          {historyError ? (
            <div className="chart-state chart-state-error">
              <span>{historyError}</span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
                {t('common.retry')}
              </button>
            </div>
          ) : points.length === 0 ? (
            <div className="chart-state">{t('charts.empty')}</div>
          ) : (
            <ResponsiveContainer width="100%" height={282}>
              <LineChart data={points} margin={{ top: 10, right: 0, left: -8, bottom: 0 }}>
                <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 5" vertical={false} />
                <XAxis
                  dataKey="timeLabel"
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={{ stroke: CHART_COLORS.axis }}
                  tickLine={false}
                  minTickGap={28}
                  tickMargin={10}
                />
                <YAxis
                  yAxisId="voltage"
                  domain={['auto', 'auto']}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) =>
                    `${formatNumber(value, 0, '—', locale)}${locale === 'uk' ? 'В' : 'V'}`
                  }
                  width={46}
                />
                <YAxis
                  yAxisId="current"
                  orientation="right"
                  domain={['auto', 'auto']}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) =>
                    `${formatNumber(value, 0, '—', locale)}${locale === 'uk' ? 'А' : 'A'}`
                  }
                  width={44}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelStyle={{ color: CHART_COLORS.tooltipText, marginBottom: 4 }}
                  itemStyle={{ padding: 0 }}
                  cursor={{ stroke: CHART_COLORS.cursor, strokeDasharray: '4 4' }}
                  formatter={(value: TooltipValue, name: TooltipName) =>
                    formatPowerTooltip(value, name, locale, voltageName)
                  }
                  labelFormatter={(label) => String(label)}
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="voltage"
                  type="monotone"
                  dataKey="batteryVoltage"
                  name={voltageName}
                  stroke={CHART_COLORS.voltage}
                  strokeWidth={2.5}
                  dot={{ r: 3.6, strokeWidth: 2, fill: CHART_COLORS.tooltipBg }}
                  activeDot={{ r: 5.6, strokeWidth: 0 }}
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="current"
                  type="monotone"
                  dataKey="batteryCurrent"
                  name={currentName}
                  stroke={CHART_COLORS.current}
                  strokeWidth={2.5}
                  dot={{ r: 3.6, strokeWidth: 2, fill: CHART_COLORS.tooltipBg }}
                  activeDot={{ r: 5.6, strokeWidth: 0 }}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          )}
          {!historyError && points.length > 0 ? (
            <div className="chart-axis-hint">
              <Activity size={12} aria-hidden="true" />
              {t('charts.power.axisHint')}
            </div>
          ) : null}
        </ChartFrame>
      </div>
    </section>
  )
}
