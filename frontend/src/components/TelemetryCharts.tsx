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

import type { TelemetryRangeKey, TelemetrySample } from '../api/types'
import { formatChartTick, formatNumber, formatRuntime, formatTimestamp } from '../lib/format'

export const TELEMETRY_RANGES: ReadonlyArray<{
  key: TelemetryRangeKey
  label: string
  hours: number
  limit: number
}> = [
  { key: '1h', label: '1h', hours: 1, limit: 500 },
  { key: '6h', label: '6h', hours: 6, limit: 500 },
  { key: '24h', label: '24h', hours: 24, limit: 1000 },
  { key: '7d', label: '7d', hours: 168, limit: 1000 },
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

function buildChartPoints(history: TelemetrySample[]): {
  points: ChartPoint[]
  multiDay: boolean
} {
  const sorted = [...history].sort(
    (left, right) => Date.parse(left.timestamp) - Date.parse(right.timestamp),
  )
  const parsed = sorted.map((sample) => ({ sample, date: new Date(sample.timestamp) }))
  const validDates = parsed.map((entry) => entry.date).filter((date) => !Number.isNaN(date.getTime()))
  const firstDay = validDates[0]?.toDateString()
  const multiDay = validDates.some((date) => date.toDateString() !== firstDay)
  const points: ChartPoint[] = parsed.map(({ sample, date }) => {
    const valid = !Number.isNaN(date.getTime())
    return {
      id: sample.id,
      ts: valid ? date.getTime() : 0,
      timeLabel: valid
        ? formatChartTick(date.getTime(), multiDay)
        : sample.timestamp,
      fullTime: formatTimestamp(sample.timestamp),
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

function formatSocTooltip(value: TooltipValue, name: TooltipName): [string, string] {
  const label = name === undefined ? 'SoC' : String(name)
  if (typeof value === 'number') {
    return [`${formatNumber(value, 1)}%`, label]
  }
  if (value === undefined) {
    return ['—', label]
  }
  return [String(value), label]
}

function formatPowerTooltip(value: TooltipValue, name: TooltipName): [string, string] {
  const label = name === undefined ? 'Value' : String(name)
  if (typeof value !== 'number') {
    return [value === undefined ? '—' : String(value), label]
  }
  if (label === 'Battery Voltage') {
    return [`${formatNumber(value, 2)} V`, label]
  }
  return [`${formatNumber(value, 2)} A`, label]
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
  const { points } = buildChartPoints(history)
  const singlePoint = points.length === 1

  return (
    <section className="charts-section" aria-label="Telemetry charts">
      <div className="charts-toolbar">
        <div className="range-selector" role="group" aria-label="Chart time range">
          {TELEMETRY_RANGES.map((option) => (
            <button
              key={option.key}
              type="button"
              className={`range-btn ${range === option.key ? 'range-btn-active' : ''}`}
              aria-pressed={range === option.key}
              onClick={() => onRangeChange(option.key)}
            >
              {option.label}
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
          {exporting ? 'Exporting…' : 'Export CSV'}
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
        title="SoC Comparison"
        subtitle="Calculated hybrid SoC vs inverter raw SoC over time"
        legend={
          <>
            <span className="legend-item">
              <span className="legend-swatch" style={{ background: CHART_COLORS.calcSoc }} />
              Calculated SoC
            </span>
            <span className="legend-item">
              <span className="legend-swatch" style={{ background: CHART_COLORS.rawSoc }} />
              Raw SoC
            </span>
          </>
        }
        note={
          singlePoint
            ? 'Only one sample recorded — dots are visible now; poll again to trace lines.'
            : null
        }
      >
        {historyError ? (
          <div className="chart-state chart-state-error">
            <span>{historyError}</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
              Retry
            </button>
          </div>
        ) : points.length === 0 ? (
          <div className="chart-state">No historical telemetry available yet.</div>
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
                formatter={formatSocTooltip}
                labelFormatter={(label) => String(label)}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="calcSoc"
                name="Calculated SoC"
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
                name="Raw SoC"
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
        title="Battery Power Signals"
        subtitle="Battery voltage and charge / discharge current over time"
        legend={
          <>
            <span className="legend-item">
              <span className="legend-swatch" style={{ background: CHART_COLORS.voltage }} />
              Voltage (V)
            </span>
            <span className="legend-item">
              <span className="legend-swatch" style={{ background: CHART_COLORS.current }} />
              Current (A)
            </span>
          </>
        }
        note={
          latest
            ? `Latest: ${formatNumber(latest.battery_voltage, 2)} V · ${formatNumber(
                latest.battery_current,
                1,
              )} A${
                runtimeHours !== null && runtimeHours !== undefined
                  ? ` · Runtime ${formatRuntime(runtimeHours)}`
                  : ''
              }`
            : null
        }
      >
        {historyError ? (
          <div className="chart-state chart-state-error">
            <span>{historyError}</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
              Retry
            </button>
          </div>
        ) : points.length === 0 ? (
          <div className="chart-state">No historical telemetry available yet.</div>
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
                tickFormatter={(value: number) => `${formatNumber(value, 0)}V`}
                width={46}
              />
              <YAxis
                yAxisId="current"
                orientation="right"
                domain={['auto', 'auto']}
                tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(value: number) => `${formatNumber(value, 0)}A`}
                width={44}
              />
              <Tooltip
                contentStyle={TOOLTIP_STYLE}
                labelStyle={{ color: CHART_COLORS.tooltipText, marginBottom: 4 }}
                itemStyle={{ padding: 0 }}
                cursor={{ stroke: CHART_COLORS.cursor, strokeDasharray: '4 4' }}
                formatter={formatPowerTooltip}
                labelFormatter={(label) => String(label)}
                isAnimationActive={false}
              />
              <Line
                yAxisId="voltage"
                type="monotone"
                dataKey="batteryVoltage"
                name="Battery Voltage"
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
                name="Battery Current"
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
            Positive current = charging · Negative current = discharging
          </div>
        ) : null}
      </ChartFrame>
      </div>
    </section>
  )
}
