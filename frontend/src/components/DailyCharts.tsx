import { useMemo } from 'react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { CalendarDays, Loader2, Send } from 'lucide-react'

import type { DailyPoint, DailyReport } from '../api/types'
import { formatNumber } from '../lib/format'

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

interface ChartPoint {
  hour: string
  hourValue: number
  consumptionWatts: number | null
  loadPercent: number | null
  gridVoltage: number | null
  gridPresent: boolean
}

const COLORS = {
  consumption: '#38bdf8',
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

function localHourLabel(timestamp: string, timeZone: string): string {
  try {
    return new Intl.DateTimeFormat('uk-UA', {
      hour: '2-digit',
      minute: '2-digit',
      timeZone,
    }).format(new Date(timestamp))
  } catch {
    return timestamp.slice(11, 16)
  }
}

function toChartPoints(points: DailyPoint[], timeZone: string): ChartPoint[] {
  return points.map((point) => {
    const date = new Date(point.timestamp)
    const hourValue = Number.isNaN(date.getTime()) ? 0 : date.getTime()
    return {
      hour: localHourLabel(point.timestamp, timeZone),
      hourValue,
      consumptionWatts: point.consumption_watts,
      loadPercent: point.load_percent,
      gridVoltage: point.grid_voltage,
      gridPresent: point.grid_present,
    }
  })
}

function consumptionBadge(report: DailyReport): string {
  const { measured_sample_count, estimated_sample_count, load_percent_sample_count } =
    report.summary
  if (measured_sample_count >= estimated_sample_count && measured_sample_count > 0) {
    return 'Measured W'
  }
  if (estimated_sample_count > 0) {
    return 'Estimated W'
  }
  if (load_percent_sample_count > 0) {
    return '% load'
  }
  return 'No data'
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
  const points = useMemo(
    () => (report ? toChartPoints(report.points, report.timezone) : []),
    [report],
  )
  const usesPercent = report ? consumptionBadge(report) === '% load' : false

  return (
    <section className="daily-charts" aria-label="Daily consumption and grid charts">
      <header className="daily-charts-toolbar">
        <div className="daily-charts-title">
          <CalendarDays size={16} aria-hidden="true" />
          <h2 className="panel-title">Daily Consumption &amp; Grid</h2>
        </div>
        <div className="daily-charts-controls">
          <input
            type="date"
            className="text-input date-input"
            value={date}
            onChange={(event) => onDateChange(event.target.value)}
            aria-label="Chart date"
          />
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void onSendTelegram()}
            disabled={sending}
          >
            {sending ? (
              <Loader2 size={14} className="spin" aria-hidden="true" />
            ) : (
              <Send size={14} aria-hidden="true" />
            )}
            {sending ? 'Sending…' : "Send Today's Charts to Telegram"}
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
          <strong>Loading daily charts…</strong>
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
                  <h3 className="panel-title">Consumption</h3>
                  <p className="panel-subtitle">
                    {usesPercent ? 'Load % of inverter rating' : 'Apartment consumption (W)'}
                  </p>
                </div>
              </div>
              <span className="count-pill">{consumptionBadge(report)}</span>
            </header>
            <div className="chart-body">
              {points.length === 0 ? (
                <div className="chart-state">No telemetry for this day.</div>
              ) : (
                <ResponsiveContainer width="100%" height={240}>
                  <AreaChart data={points} margin={{ top: 10, right: 16, left: -8, bottom: 0 }}>
                    <CartesianGrid stroke={COLORS.grid} strokeDasharray="3 5" vertical={false} />
                    <XAxis
                      dataKey="hour"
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
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} isAnimationActive={false} />
                    {usesPercent ? (
                      <Area
                        type="monotone"
                        dataKey="loadPercent"
                        name="Load %"
                        stroke={COLORS.consumption}
                        fill={COLORS.consumption}
                        fillOpacity={0.18}
                        isAnimationActive={false}
                      />
                    ) : (
                      <Area
                        type="monotone"
                        dataKey="consumptionWatts"
                        name="Consumption (W)"
                        stroke={COLORS.consumption}
                        fill={COLORS.consumption}
                        fillOpacity={0.18}
                        connectNulls
                        isAnimationActive={false}
                      />
                    )}
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </div>
          </article>

          <article className="panel chart-card">
            <header className="panel-head chart-head">
              <div className="panel-title-group">
                <div>
                  <h3 className="panel-title">Grid Power &amp; Voltage</h3>
                  <p className="panel-subtitle">
                    Central grid voltage with ON / OFF bands
                  </p>
                </div>
              </div>
            </header>
            <div className="chart-body">
              {points.length === 0 ? (
                <div className="chart-state">No telemetry for this day.</div>
              ) : (
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={points} margin={{ top: 10, right: 16, left: -8, bottom: 0 }}>
                    <CartesianGrid stroke={COLORS.grid} strokeDasharray="3 5" vertical={false} />
                    <XAxis
                      dataKey="hour"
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
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} isAnimationActive={false} />
                    {points.map((point, index) =>
                      index > 0 && point.gridPresent !== points[index - 1].gridPresent ? (
                        <ReferenceArea
                          key={`band-${point.hourValue}`}
                          x1={points[index - 1].hour}
                          x2={point.hour}
                          fill={point.gridPresent ? COLORS.gridOn : COLORS.gridOff}
                          fillOpacity={0.16}
                        />
                      ) : null,
                    )}
                    <Line
                      type="monotone"
                      dataKey="gridVoltage"
                      name="Grid voltage (V)"
                      stroke={COLORS.voltage}
                      strokeWidth={2.4}
                      dot={false}
                      connectNulls
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </div>
          </article>
        </div>
      ) : (
        <div className="panel-state">Daily charts unavailable.</div>
      )}

      {report ? (
        <p className="daily-charts-summary">
          Outages: {report.summary.outage_count} ·{' '}
          {formatNumber(report.summary.outage_minutes, 0)} min · Grid{' '}
          {report.summary.grid_voltage_min !== null && report.summary.grid_voltage_max !== null
            ? `${formatNumber(report.summary.grid_voltage_min, 0)}–${formatNumber(
                report.summary.grid_voltage_max,
                0,
              )} V`
            : 'n/a'}
        </p>
      ) : null}
    </section>
  )
}
