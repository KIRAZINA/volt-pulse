import { useMemo } from 'react'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { CalendarDays, Loader2, Send } from 'lucide-react'

import type { DailyReport } from '../api/types'
import {
  DAILY_TZ,
  buildGridBands,
  buildTimeTicks,
  consumptionInfo,
  dailyBounds,
  hasSinglePoint,
  localHourLabel,
  toChartPoints,
  withGapMarkers,
} from '../lib/daily'
import { formatNumber } from '../lib/format'
import { useI18n } from '../lib/i18nContext'

interface DailyChartsProps {
  report: DailyReport | null
  loading: boolean
  error: string | null
  date: string
  onDateChange: (date: string) => void
  onSendTelegram: () => Promise<void>
  sending: boolean
  sendMessage: string | null
  sendError: string | null
}

const COLORS = {
  consumption: '#38bdf8',
  estimated: '#fbbf24',
  percent: '#fb923c',
  voltage: '#2dd4bf',
  gridOn: '#34d399',
  gridOff: '#f87171',
  grid: '#1b2940',
  axis: '#263a55',
  tick: '#8fa3bf',
  tooltipBg: '#0c1422',
  tooltipBorder: '#2a3c56',
  tooltipText: '#e6edf7',
} as const

const TOOLTIP_STYLE = {
  backgroundColor: COLORS.tooltipBg,
  border: `1px solid ${COLORS.tooltipBorder}`,
  borderRadius: '10px',
  fontSize: '12px',
  color: COLORS.tooltipText,
  padding: '8px 12px',
} as const

function dotProps(color: string, singlePoint: boolean) {
  return { r: singlePoint ? 5 : 2.5, strokeWidth: 0, fill: color }
}

export function DailyCharts({
  report,
  loading,
  error,
  date,
  onDateChange,
  onSendTelegram,
  sending,
  sendMessage,
  sendError,
}: DailyChartsProps) {
  const { t, locale } = useI18n()
  const timeZone = report?.timezone ?? DAILY_TZ
  const rawPoints = useMemo(
    () => (report ? toChartPoints(report.points, timeZone) : []),
    [report, timeZone],
  )
  const points = useMemo(() => withGapMarkers(rawPoints), [rawPoints])
  const singlePoint = useMemo(() => hasSinglePoint(rawPoints), [rawPoints])
  const consumption = useMemo(() => consumptionInfo(rawPoints, locale), [rawPoints, locale])
  const bands = useMemo(() => buildGridBands(points), [points])
  const bounds = useMemo(() => dailyBounds(report), [report])
  const ticks = useMemo(() => (bounds ? buildTimeTicks(bounds[0], bounds[1]) : []), [bounds])
  const xDomain: [number, number] | ['dataMin', 'dataMax'] = bounds ?? ['dataMin', 'dataMax']
  const tickFormatter = (value: number) => localHourLabel(Number(value), timeZone)
  const labelFormatter = (value: unknown) =>
    typeof value === 'number' || typeof value === 'string'
      ? localHourLabel(Number(value), timeZone)
      : ''
  const usesWatts = consumption.hasMeasured || consumption.hasEstimated
  const usesPercent = consumption.hasPercent
  const usesSecondaryPercent = usesWatts && usesPercent
  const wattUnit = t('unit.w')
  const voltUnit = t('unit.v')
  const primarySuffix = usesWatts ? wattUnit : usesPercent ? '%' : ''
  const sendDisabled = sending || loading || !report

  return (
    <section className="daily-charts" aria-label={t('daily.title')}>
      <header className="daily-charts-toolbar">
        <div className="daily-charts-title">
          <CalendarDays size={16} aria-hidden="true" />
          <h2 className="panel-title">{t('daily.title')}</h2>
        </div>
        <div className="daily-charts-controls">
          <input
            type="date"
            className="text-input date-input"
            value={date}
            onChange={(event) => onDateChange(event.target.value)}
            aria-label={t('daily.date.aria')}
          />
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void onSendTelegram()}
            disabled={sendDisabled}
            title={sendDisabled && !sending ? t('daily.send.disabledTitle') : undefined}
          >
            {sending ? (
              <Loader2 size={14} className="spin" aria-hidden="true" />
            ) : (
              <Send size={14} aria-hidden="true" />
            )}
            {sending ? t('daily.sending') : t('daily.send', { date })}
          </button>
        </div>
      </header>

      {sendError ? (
        <div className="inline-alert inline-alert-error" role="alert">
          {sendError}
        </div>
      ) : null}
      {sendMessage ? (
        <div className="inline-alert inline-alert-success" role="status">
          {sendMessage}
        </div>
      ) : null}

      {loading && !report ? (
        <div className="panel-state">
          <span className="panel-state-icon" aria-hidden="true">
            <Loader2 size={20} className="spin" />
          </span>
          <strong>{t('daily.loading')}</strong>
        </div>
      ) : error && !report ? (
        <div className="panel-state panel-state-error">
          <p>{error}</p>
        </div>
      ) : report ? (
        <div className="daily-charts-grid">
          <article className="panel chart-card">
            <header className="panel-head chart-head">
              <div className="panel-title-group">
                <div>
                  <h3 className="panel-title">{t('daily.consumption.title')}</h3>
                  <p className="panel-subtitle">{consumption.subtitle}</p>
                </div>
              </div>
              <span className="count-pill">{consumption.badge}</span>
            </header>
            <div className="chart-body">
              {points.length === 0 ? (
                <div className="chart-state">{t('daily.noTelemetry')}</div>
              ) : (
                <ResponsiveContainer width="100%" height={240}>
                  <ComposedChart
                    data={points}
                    margin={{ top: 10, right: 16, left: -8, bottom: 0 }}
                  >
                    <CartesianGrid stroke={COLORS.grid} strokeDasharray="3 5" vertical={false} />
                    <XAxis
                      type="number"
                      dataKey="time"
                      scale="time"
                      domain={xDomain}
                      ticks={ticks.length > 0 ? ticks : undefined}
                      tickFormatter={tickFormatter}
                      tick={{ fill: COLORS.tick, fontSize: 11 }}
                      axisLine={{ stroke: COLORS.axis }}
                      tickLine={false}
                      minTickGap={28}
                    />
                    <YAxis
                      yAxisId="primary"
                      tick={{ fill: COLORS.tick, fontSize: 11 }}
                      axisLine={false}
                      tickLine={false}
                      width={46}
                      tickFormatter={(value: number) =>
                        formatNumber(value, 0, '—', locale) + primarySuffix
                      }
                    />
                    {usesSecondaryPercent ? (
                      <YAxis
                        yAxisId="percent"
                        orientation="right"
                        domain={[0, 100]}
                        tick={{ fill: COLORS.tick, fontSize: 11 }}
                        axisLine={false}
                        tickLine={false}
                        width={40}
                        tickFormatter={(value: number) => `${formatNumber(value, 0, '—', locale)}%`}
                      />
                    ) : null}
                    <Tooltip
                      contentStyle={TOOLTIP_STYLE}
                      labelFormatter={labelFormatter}
                      isAnimationActive={false}
                    />
                    {consumption.hasMeasured ? (
                      <Area
                        type="monotone"
                        dataKey="measuredWatts"
                        name={t('daily.series.measured')}
                        yAxisId="primary"
                        stroke={COLORS.consumption}
                        fill={COLORS.consumption}
                        fillOpacity={0.18}
                        connectNulls={false}
                        dot={dotProps(COLORS.consumption, singlePoint)}
                        activeDot={{ r: singlePoint ? 6 : 4 }}
                        isAnimationActive={false}
                      />
                    ) : null}
                    {consumption.hasEstimated ? (
                      <Area
                        type="monotone"
                        dataKey="estimatedWatts"
                        name={t('daily.series.estimated')}
                        yAxisId="primary"
                        stroke={COLORS.estimated}
                        fill={COLORS.estimated}
                        fillOpacity={0.12}
                        strokeDasharray="5 4"
                        connectNulls={false}
                        dot={dotProps(COLORS.estimated, singlePoint)}
                        activeDot={{ r: singlePoint ? 6 : 4 }}
                        isAnimationActive={false}
                      />
                    ) : null}
                    {usesSecondaryPercent ? (
                      <Line
                        type="monotone"
                        dataKey="loadPercent"
                        name={t('daily.series.loadPercentFallback')}
                        yAxisId="percent"
                        stroke={COLORS.percent}
                        strokeWidth={2}
                        strokeDasharray="4 3"
                        connectNulls={false}
                        dot={dotProps(COLORS.percent, singlePoint)}
                        activeDot={{ r: singlePoint ? 6 : 4 }}
                        isAnimationActive={false}
                      />
                    ) : null}
                    {!usesWatts && usesPercent ? (
                      <Area
                        type="monotone"
                        dataKey="loadPercent"
                        name={t('daily.series.loadPercent')}
                        yAxisId="primary"
                        stroke={COLORS.consumption}
                        fill={COLORS.consumption}
                        fillOpacity={0.18}
                        connectNulls={false}
                        dot={dotProps(COLORS.consumption, singlePoint)}
                        activeDot={{ r: singlePoint ? 6 : 4 }}
                        isAnimationActive={false}
                      />
                    ) : null}
                  </ComposedChart>
                </ResponsiveContainer>
              )}
            </div>
            <p className="chart-caption">{t('daily.consumption.caption')}</p>
          </article>

          <article className="panel chart-card">
            <header className="panel-head chart-head">
              <div className="panel-title-group">
                <div>
                  <h3 className="panel-title">{t('daily.grid.title')}</h3>
                  <p className="panel-subtitle">{t('daily.grid.subtitle')}</p>
                </div>
              </div>
            </header>
            <div className="chart-body">
              {points.length === 0 ? (
                <div className="chart-state">{t('daily.noTelemetry')}</div>
              ) : (
                <ResponsiveContainer width="100%" height={240}>
                  <ComposedChart
                    data={points}
                    margin={{ top: 10, right: 16, left: -8, bottom: 0 }}
                  >
                    <CartesianGrid stroke={COLORS.grid} strokeDasharray="3 5" vertical={false} />
                    <XAxis
                      type="number"
                      dataKey="time"
                      scale="time"
                      domain={xDomain}
                      ticks={ticks.length > 0 ? ticks : undefined}
                      tickFormatter={tickFormatter}
                      tick={{ fill: COLORS.tick, fontSize: 11 }}
                      axisLine={{ stroke: COLORS.axis }}
                      tickLine={false}
                      minTickGap={28}
                    />
                    <YAxis
                      tick={{ fill: COLORS.tick, fontSize: 11 }}
                      axisLine={false}
                      tickLine={false}
                      width={46}
                      tickFormatter={(value: number) =>
                        `${formatNumber(value, 0, '—', locale)}${voltUnit}`
                      }
                    />
                    <Tooltip
                      contentStyle={TOOLTIP_STYLE}
                      labelFormatter={labelFormatter}
                      isAnimationActive={false}
                    />
                    {bands.map((band, index) => (
                      <ReferenceArea
                        key={`band-${band.state}-${band.start}-${index}`}
                        x1={band.start}
                        x2={band.end}
                        fill={band.state === 'on' ? COLORS.gridOn : COLORS.gridOff}
                        fillOpacity={0.16}
                        ifOverflow="hidden"
                      />
                    ))}
                    <Line
                      type="monotone"
                      dataKey="gridVoltage"
                      name={t('daily.series.gridVoltage')}
                      stroke={COLORS.voltage}
                      strokeWidth={2.4}
                      connectNulls={false}
                      dot={dotProps(COLORS.voltage, singlePoint)}
                      activeDot={{ r: singlePoint ? 6 : 4 }}
                      isAnimationActive={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              )}
            </div>
            <p className="chart-caption">{t('daily.grid.caption')}</p>
          </article>
        </div>
      ) : (
        <div className="panel-state">{t('daily.unavailable')}</div>
      )}

      {report ? (
        <p className="daily-charts-summary">
          {t('daily.summary', {
            count: report.summary.outage_count,
            minutes: formatNumber(report.summary.outage_minutes, 0, '—', locale),
            range:
              report.summary.grid_voltage_min !== null && report.summary.grid_voltage_max !== null
                ? `${formatNumber(report.summary.grid_voltage_min, 0, '—', locale)}–${formatNumber(
                    report.summary.grid_voltage_max,
                    0,
                    '—',
                    locale,
                  )} ${voltUnit}`
                : t('daily.summary.noGrid'),
          })}
        </p>
      ) : null}
    </section>
  )
}
