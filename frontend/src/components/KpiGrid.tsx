import {
  Activity,
  BatteryCharging,
  Gauge,
  Minus,
  Plug,
  Timer,
  TrendingDown,
  TrendingUp,
  Zap,
} from 'lucide-react'

import type { LatestTelemetryResponse } from '../api/types'
import {
  currentDirection,
  formatNumber,
  formatRuntime,
  formatSigned,
  formatTimestamp,
  modeLabel,
  socMethodLabel,
  socTone,
} from '../lib/format'

interface KpiGridProps {
  latest: LatestTelemetryResponse
}

export function KpiGrid({ latest }: KpiGridProps) {
  const { sample, runtime_hours: runtimeHours } = latest
  const calcSoc = sample.calc_soc
  const rawSoc = sample.raw_soc
  const tone = socTone(calcSoc)
  const progressWidth = Math.max(0, Math.min(100, calcSoc ?? 0))
  const rawDelta = rawSoc !== null && calcSoc !== null ? rawSoc - calcSoc : null
  const direction = currentDirection(sample.battery_current)

  return (
    <section className="kpi-grid" aria-label="Latest telemetry overview">
      <article className={`kpi-card kpi-hero tone-${tone}`}>
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className={`kpi-icon tone-${tone}`} aria-hidden="true">
              <BatteryCharging size={17} />
            </span>
            <span className="kpi-label">Calculated SoC</span>
          </div>
          <span className={`method-badge method-${sample.soc_method ?? 'unknown'}`}>
            {socMethodLabel(sample.soc_method)}
          </span>
        </header>

        <div className="kpi-hero-value">
          <span className="kpi-value">{formatNumber(calcSoc, 1)}</span>
          <span className="kpi-unit">%</span>
        </div>

        <div
          className="soc-progress"
          role="progressbar"
          aria-label="Calculated state of charge"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={calcSoc ?? 0}
        >
          <div
            className={`soc-progress-fill tone-${tone}`}
            style={{ width: `${progressWidth}%` }}
          />
        </div>

        <footer className="kpi-foot">
          <span>Hybrid OCV + Coulomb estimator</span>
          <span className="kpi-foot-strong">{formatTimestamp(sample.timestamp)}</span>
        </footer>
      </article>

      <article className="kpi-card">
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className="kpi-icon tone-violet" aria-hidden="true">
              <Gauge size={17} />
            </span>
            <span className="kpi-label">Raw Inverter SoC</span>
          </div>
        </header>
        <div className="kpi-value-row">
          <span className="kpi-value">{formatNumber(rawSoc, 1)}</span>
          <span className="kpi-unit">%</span>
        </div>
        <div className="kpi-foot kpi-foot-stack">
          {rawDelta !== null ? (
            <span className={`delta-chip ${rawDelta > 0.05 ? 'up' : rawDelta < -0.05 ? 'down' : 'flat'}`}>
              {rawDelta > 0.05 ? (
                <TrendingUp size={13} aria-hidden="true" />
              ) : rawDelta < -0.05 ? (
                <TrendingDown size={13} aria-hidden="true" />
              ) : (
                <Minus size={13} aria-hidden="true" />
              )}
              {formatSigned(rawDelta, 1, ' pts')} vs calculated
            </span>
          ) : (
            <span className="delta-chip flat">
              <Minus size={13} aria-hidden="true" />
              {rawSoc === null ? 'Raw SoC not reported' : 'Calculated SoC unavailable'}
            </span>
          )}
          <span className="kpi-subtle">Side-by-side against estimator</span>
        </div>
      </article>

      <article className="kpi-card">
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className="kpi-icon tone-sky" aria-hidden="true">
              <Timer size={17} />
            </span>
            <span className="kpi-label">Estimated Runtime</span>
          </div>
        </header>
        <div className="kpi-value-row kpi-runtime-row">
          <span className={runtimeHours === null ? 'kpi-value kpi-value-text' : 'kpi-value'}>
            {formatRuntime(runtimeHours)}
          </span>
        </div>
        <div className="kpi-foot">
          {runtimeHours !== null ? (
            <span>Until reserve at current discharge load</span>
          ) : (
            <span>
              {direction === 'charging'
                ? 'Battery is charging — runtime unavailable'
                : direction === 'discharging'
                  ? 'Load too small for a meaningful estimate'
                  : 'No active discharge load'}
            </span>
          )}
        </div>
      </article>

      <article className="kpi-card kpi-wide">
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className="kpi-icon tone-amber" aria-hidden="true">
              <Zap size={17} />
            </span>
            <span className="kpi-label">Battery</span>
          </div>
          <span className={`direction-chip direction-${direction}`}>
            {direction === 'charging' ? (
              <TrendingUp size={13} aria-hidden="true" />
            ) : direction === 'discharging' ? (
              <TrendingDown size={13} aria-hidden="true" />
            ) : (
              <Minus size={13} aria-hidden="true" />
            )}
            {direction === 'charging'
              ? '+ Charging'
              : direction === 'discharging'
                ? '- Discharging'
                : 'Idle'}
          </span>
        </header>
        <div className="battery-readings">
          <div>
            <span className="reading-value">{formatNumber(sample.battery_voltage, 1)}</span>
            <span className="reading-unit">V</span>
            <span className="reading-caption">Voltage</span>
          </div>
          <div className="reading-divider" aria-hidden="true" />
          <div>
            <span className="reading-value">{formatSigned(sample.battery_current, 1)}</span>
            <span className="reading-unit">A</span>
            <span className="reading-caption">Current</span>
          </div>
        </div>
        <div className="kpi-foot">
          {sample.battery_power !== null ? (
            <span>
              Battery power <strong>{formatSigned(sample.battery_power, 0, ' W')}</strong>
            </span>
          ) : (
            <span>Battery power not reported</span>
          )}
        </div>
      </article>

      <article className="kpi-card kpi-wide">
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className="kpi-icon tone-teal" aria-hidden="true">
              <Plug size={17} />
            </span>
            <span className="kpi-label">Grid &amp; Load</span>
          </div>
          <span className={`mode-badge mode-${sample.mode}`}>{modeLabel(sample.mode)}</span>
        </header>
        <div className="grid-load-readings">
          <div className="grid-load-item">
            <span className="reading-value">
              {sample.grid_voltage !== null ? formatNumber(sample.grid_voltage, 1) : '—'}
            </span>
            <span className="reading-unit">V</span>
            <span className="reading-caption">Grid voltage</span>
          </div>
          <div className="grid-load-item">
            <span className="reading-value">
              {sample.load_watts !== null ? formatNumber(sample.load_watts, 0) : '—'}
            </span>
            <span className="reading-unit">W</span>
            <span className="reading-caption">Load power</span>
          </div>
        </div>
        <footer className="kpi-foot kpi-foot-split">
          <span>
            {sample.grid_frequency !== null ? `${formatNumber(sample.grid_frequency, 1)} Hz` : 'Hz —'}
            {sample.load_percent !== null
              ? ` · Load ${formatNumber(sample.load_percent, 1)}%`
              : ''}
          </span>
          <span className={`online-chip ${sample.is_online ? 'online' : 'offline'}`}>
            <Activity size={12} aria-hidden="true" />
            {sample.is_online ? 'Online' : 'Offline'}
          </span>
        </footer>
      </article>
    </section>
  )
}
