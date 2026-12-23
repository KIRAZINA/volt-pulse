import type { ReactNode } from 'react'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  Activity,
  BatteryCharging,
  Download,
  Gauge,
  House,
  Loader2,
  Plug,
  TrendingUp,
} from 'lucide-react'
import { useMemo } from 'react'

import type { TelemetryRangeKey, TelemetrySample } from '../api/types'
import { formatChartTick, formatNumber, formatRuntime, formatTimestamp } from '../lib/format'
import { type Locale, translate } from '../lib/i18n'
import { useI18n } from '../lib/i18nContext'
import { TELEMETRY_RANGES } from '../lib/telemetryRange'

interface ChartPoint {
  id: number
  ts: number
  timeLabel: string
  fullTime: string
  calcSoc: number | null
  rawSoc: number | null
  batteryVoltage: number
  batteryCurrent: number
  loadWatts: number | null
  loadPercent: number | null
  gridVoltage: number | null
  gridFrequency: number | null
}

const CHART_COLORS = {
  calcSoc: '#38bdf8',
  rawSoc: '#a78bfa',
  voltage: '#2dd4bf',
  current: '#fbbf24',
  loadWatts: '#38bdf8',
  loadPercent: '#fb923c',
  gridVoltage: '#34d399',
  gridFrequency: '#a78bfa',
  zeroLine: '#587291',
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
      loadWatts: sample.load_watts,
      loadPercent: sample.load_percent,
      gridVoltage: sample.grid_voltage,
      gridFrequency: sample.grid_frequency,
    }
  })
  return { points, multiDay }
}

type TooltipValue =
  | number
  | string
  | ReadonlyArray<number | string>
  | null
  | undefined

type TooltipName = number | string | undefined

interface TooltipUnitSpec {
  unit: string
  digits: number
}

function formatTooltipLabel(name: TooltipName, locale: Locale): string {
  return name === undefined ? translate(locale, 'charts.tooltip.value') : String(name)
}

function formatMissingTooltipValue(value: TooltipValue): string {
  return value === null || value === undefined ? '—' : String(value)
}

function formatSocTooltip(
  value: TooltipValue,
  name: TooltipName,
  locale: Locale,
): [string, string] {
  const label = name === undefined ? translate(locale, 'charts.tooltip.soc') : String(name)
  if (typeof value === 'number') {
    return [`${formatNumber(value, 1, '—', locale)}%`, label]
  }
  return [formatMissingTooltipValue(value), label]
}

function formatUnitTooltip(
  value: TooltipValue,
  name: TooltipName,
  locale: Locale,
  specs: Readonly<Record<string, TooltipUnitSpec>>,
): [string, string] {
  const label = formatTooltipLabel(name, locale)
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return [formatMissingTooltipValue(value), label]
  }
  const spec = specs[label] ?? { unit: '', digits: 1 }
  const formatted = formatNumber(value, spec.digits, '—', locale)
  if (!spec.unit) {
    return [formatted, label]
  }
  if (spec.unit === '%') {
    return [`${formatted}%`, label]
  }
  return [`${formatted} ${spec.unit}`, label]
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

function TimeXAxis() {
  return (
    <XAxis
      dataKey="timeLabel"
      tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
      axisLine={{ stroke: CHART_COLORS.axis }}
      tickLine={false}
      minTickGap={28}
      tickMargin={10}
    />
  )
}

function ChartFrame({
  icon,
  title,
  subtitle,
  legend,
  caption,
  note,
  children,
}: {
  icon: ReactNode
  title: string
  subtitle: string
  legend: ReactNode
  caption: string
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
      <p className="chart-caption">{caption}</p>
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
  const loadWattsName = t('charts.load.seriesWatts')
  const loadPercentName = t('charts.load.seriesPercent')
  const batteryVoltageName = t('charts.battery.seriesVoltage')
  const batteryCurrentName = t('charts.battery.seriesCurrent')
  const gridVoltageName = t('charts.grid.seriesVoltage')
  const gridFrequencyName = t('charts.grid.seriesFrequency')

  const loadTooltipSpecs: Readonly<Record<string, TooltipUnitSpec>> = {
    [loadWattsName]: { unit: t('unit.w'), digits: 0 },
    [loadPercentName]: { unit: '%', digits: 1 },
  }
  const batteryTooltipSpecs: Readonly<Record<string, TooltipUnitSpec>> = {
    [batteryVoltageName]: { unit: t('unit.v'), digits: 2 },
    [batteryCurrentName]: { unit: t('unit.a'), digits: 2 },
  }
  const gridTooltipSpecs: Readonly<Record<string, TooltipUnitSpec>> = {
    [gridVoltageName]: { unit: t('unit.v'), digits: 1 },
    [gridFrequencyName]: { unit: t('unit.hz'), digits: 2 },
  }

  const chartFallback = historyError ? (
    <div className="chart-state chart-state-error">
      <span>{historyError}</span>
      <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
        {t('common.retry')}
      </button>
    </div>
  ) : points.length === 0 ? (
    <div className="chart-state">{t('charts.empty')}</div>
  ) : null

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
          caption={t('charts.soc.caption')}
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
          {chartFallback ?? (
            <ResponsiveContainer width="100%" height={282}>
              <LineChart data={points} margin={{ top: 10, right: 16, left: -8, bottom: 0 }}>
                <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 5" vertical={false} />
                <TimeXAxis />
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
          caption={t('charts.power.caption')}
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
          {chartFallback ?? (
            <>
              <ResponsiveContainer width="100%" height={282}>
                <LineChart data={points} margin={{ top: 10, right: 0, left: -8, bottom: 0 }}>
                  <CartesianGrid
                    stroke={CHART_COLORS.grid}
                    strokeDasharray="3 5"
                    vertical={false}
                  />
                  <TimeXAxis />
                  <YAxis
                    yAxisId="voltage"
                    domain={['auto', 'auto']}
                    tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(value: number) =>
                      `${formatNumber(value, 0, '—', locale)}${translate(locale, 'unit.v')}`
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
                      `${formatNumber(value, 0, '—', locale)}${translate(locale, 'unit.a')}`
                    }
                    width={44}
                  />
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    labelStyle={{ color: CHART_COLORS.tooltipText, marginBottom: 4 }}
                    itemStyle={{ padding: 0 }}
                    cursor={{ stroke: CHART_COLORS.cursor, strokeDasharray: '4 4' }}
                    formatter={(value: TooltipValue, name: TooltipName) =>
                      formatUnitTooltip(value, name, locale, batteryTooltipSpecs)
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
              <div className="chart-axis-hint">
                <Activity size={12} aria-hidden="true" />
                {t('charts.power.axisHint')}
              </div>
            </>
          )}
        </ChartFrame>

        <ChartFrame
          icon={<House size={17} />}
          title={t('charts.load.title')}
          subtitle={t('charts.load.subtitle')}
          caption={t('charts.load.caption')}
          legend={
            <>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS.loadWatts }} />
                {t('charts.load.legendWatts')}
              </span>
              <span className="legend-item">
                <span
                  className="legend-swatch"
                  style={{ background: CHART_COLORS.loadPercent }}
                />
                {t('charts.load.legendPercent')}
              </span>
            </>
          }
        >
          {chartFallback ?? (
            <ResponsiveContainer width="100%" height={282}>
              <ComposedChart data={points} margin={{ top: 10, right: 0, left: -8, bottom: 0 }}>
                <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 5" vertical={false} />
                <TimeXAxis />
                <YAxis
                  yAxisId="watts"
                  domain={['auto', 'auto']}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) =>
                    `${formatNumber(value, 0, '—', locale)}${translate(locale, 'unit.w')}`
                  }
                  width={52}
                />
                <YAxis
                  yAxisId="percent"
                  orientation="right"
                  domain={[0, 100]}
                  ticks={[0, 25, 50, 75, 100]}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) => `${formatNumber(value, 0, '—', locale)}%`}
                  width={44}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelStyle={{ color: CHART_COLORS.tooltipText, marginBottom: 4 }}
                  itemStyle={{ padding: 0 }}
                  cursor={{ stroke: CHART_COLORS.cursor, strokeDasharray: '4 4' }}
                  formatter={(value: TooltipValue, name: TooltipName) =>
                    formatUnitTooltip(value, name, locale, loadTooltipSpecs)
                  }
                  labelFormatter={(label) => String(label)}
                  isAnimationActive={false}
                />
                <Area
                  yAxisId="watts"
                  type="monotone"
                  dataKey="loadWatts"
                  name={loadWattsName}
                  stroke={CHART_COLORS.loadWatts}
                  strokeWidth={2.4}
                  fill={CHART_COLORS.loadWatts}
                  fillOpacity={0.18}
                  connectNulls={false}
                  dot={{ r: 3.2, strokeWidth: 2, fill: CHART_COLORS.tooltipBg }}
                  activeDot={{ r: 5.4, strokeWidth: 0 }}
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="percent"
                  type="monotone"
                  dataKey="loadPercent"
                  name={loadPercentName}
                  stroke={CHART_COLORS.loadPercent}
                  strokeWidth={2}
                  strokeDasharray="5 4"
                  connectNulls={false}
                  dot={{ r: 2.8, strokeWidth: 0, fill: CHART_COLORS.loadPercent }}
                  activeDot={{ r: 5, strokeWidth: 0 }}
                  isAnimationActive={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          )}
        </ChartFrame>

        <ChartFrame
          icon={<Gauge size={17} />}
          title={t('charts.battery.title')}
          subtitle={t('charts.battery.subtitle')}
          caption={t('charts.battery.caption')}
          legend={
            <>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS.voltage }} />
                {t('charts.battery.legendVoltage')}
              </span>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS.current }} />
                {t('charts.battery.legendCurrent')}
              </span>
            </>
          }
        >
          {chartFallback ?? (
            <ResponsiveContainer width="100%" height={282}>
              <LineChart data={points} margin={{ top: 10, right: 0, left: -8, bottom: 0 }}>
                <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 5" vertical={false} />
                <TimeXAxis />
                <YAxis
                  yAxisId="voltage"
                  domain={['auto', 'auto']}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) =>
                    `${formatNumber(value, 0, '—', locale)}${translate(locale, 'unit.v')}`
                  }
                  width={46}
                />
                <YAxis
                  yAxisId="current"
                  orientation="right"
                  domain={[
                    (dataMin: number) => Math.min(0, dataMin),
                    (dataMax: number) => Math.max(0, dataMax),
                  ]}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) =>
                    `${formatNumber(value, 0, '—', locale)}${translate(locale, 'unit.a')}`
                  }
                  width={44}
                />
                <ReferenceLine
                  yAxisId="current"
                  y={0}
                  stroke={CHART_COLORS.zeroLine}
                  strokeDasharray="4 4"
                  strokeOpacity={0.8}
                  label={{
                    value: t('charts.battery.zeroLine'),
                    position: 'insideTopRight',
                    fill: CHART_COLORS.tick,
                    fontSize: 10,
                  }}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelStyle={{ color: CHART_COLORS.tooltipText, marginBottom: 4 }}
                  itemStyle={{ padding: 0 }}
                  cursor={{ stroke: CHART_COLORS.cursor, strokeDasharray: '4 4' }}
                  formatter={(value: TooltipValue, name: TooltipName) =>
                    formatUnitTooltip(value, name, locale, batteryTooltipSpecs)
                  }
                  labelFormatter={(label) => String(label)}
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="voltage"
                  type="monotone"
                  dataKey="batteryVoltage"
                  name={batteryVoltageName}
                  stroke={CHART_COLORS.voltage}
                  strokeWidth={2.5}
                  connectNulls={false}
                  dot={{ r: 3.4, strokeWidth: 2, fill: CHART_COLORS.tooltipBg }}
                  activeDot={{ r: 5.4, strokeWidth: 0 }}
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="current"
                  type="monotone"
                  dataKey="batteryCurrent"
                  name={batteryCurrentName}
                  stroke={CHART_COLORS.current}
                  strokeWidth={2.3}
                  connectNulls={false}
                  dot={{ r: 3.2, strokeWidth: 2, fill: CHART_COLORS.tooltipBg }}
                  activeDot={{ r: 5.2, strokeWidth: 0 }}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          )}
        </ChartFrame>

        <ChartFrame
          icon={<Plug size={17} />}
          title={t('charts.grid.title')}
          subtitle={t('charts.grid.subtitle')}
          caption={t('charts.grid.caption')}
          legend={
            <>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS.gridVoltage }} />
                {t('charts.grid.legendVoltage')}
              </span>
              <span className="legend-item">
                <span
                  className="legend-swatch"
                  style={{ background: CHART_COLORS.gridFrequency }}
                />
                {t('charts.grid.legendFrequency')}
              </span>
            </>
          }
        >
          {chartFallback ?? (
            <ResponsiveContainer width="100%" height={282}>
              <LineChart data={points} margin={{ top: 10, right: 0, left: -8, bottom: 0 }}>
                <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 5" vertical={false} />
                <TimeXAxis />
                <YAxis
                  yAxisId="voltage"
                  domain={['auto', 'auto']}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) =>
                    `${formatNumber(value, 0, '—', locale)}${translate(locale, 'unit.v')}`
                  }
                  width={46}
                />
                <YAxis
                  yAxisId="frequency"
                  orientation="right"
                  domain={['auto', 'auto']}
                  tick={{ fill: CHART_COLORS.tick, fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) =>
                    `${formatNumber(value, 1, '—', locale)}${translate(locale, 'unit.hz')}`
                  }
                  width={52}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelStyle={{ color: CHART_COLORS.tooltipText, marginBottom: 4 }}
                  itemStyle={{ padding: 0 }}
                  cursor={{ stroke: CHART_COLORS.cursor, strokeDasharray: '4 4' }}
                  formatter={(value: TooltipValue, name: TooltipName) =>
                    formatUnitTooltip(value, name, locale, gridTooltipSpecs)
                  }
                  labelFormatter={(label) => String(label)}
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="voltage"
                  type="monotone"
                  dataKey="gridVoltage"
                  name={gridVoltageName}
                  stroke={CHART_COLORS.gridVoltage}
                  strokeWidth={2.4}
                  connectNulls={false}
                  dot={{ r: 3.4, strokeWidth: 2, fill: CHART_COLORS.tooltipBg }}
                  activeDot={{ r: 5.4, strokeWidth: 0 }}
                  isAnimationActive={false}
                />
                <Line
                  yAxisId="frequency"
                  type="monotone"
                  dataKey="gridFrequency"
                  name={gridFrequencyName}
                  stroke={CHART_COLORS.gridFrequency}
                  strokeWidth={2.1}
                  strokeDasharray="5 4"
                  connectNulls={false}
                  dot={{ r: 2.8, strokeWidth: 0, fill: CHART_COLORS.gridFrequency }}
                  activeDot={{ r: 5, strokeWidth: 0 }}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          )}
        </ChartFrame>
      </div>
    </section>
  )
}
