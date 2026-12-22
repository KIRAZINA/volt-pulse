import {
  Activity,
  BatteryCharging,
  Gauge,
  Minus,
  Plug,
  TrendingDown,
  TrendingUp,
  Zap,
} from 'lucide-react'

import type { LatestTelemetryResponse } from '../api/types'
import {
  currentDirection,
  formatNumber,
  formatSigned,
  formatTimestamp,
  modeLabel,
  socMethodLabel,
  socTone,
} from '../lib/format'
import { useI18n } from '../lib/i18nContext'
import { RuntimeCard } from './RuntimeCard'

interface KpiGridProps {
  latest: LatestTelemetryResponse
}

export function KpiGrid({ latest }: KpiGridProps) {
  const { t, locale } = useI18n()
  const { sample } = latest
  const calcSoc = sample.calc_soc
  const rawSoc = sample.raw_soc
  const tone = socTone(calcSoc)
  const progressWidth = Math.max(0, Math.min(100, calcSoc ?? 0))
  const rawDelta = rawSoc !== null && calcSoc !== null ? rawSoc - calcSoc : null
  const direction = currentDirection(sample.battery_current)

  return (
    <section className="kpi-grid" aria-label={t('kpi.calculatedSoc')}>
      <article className={`kpi-card kpi-hero tone-${tone}`}>
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className={`kpi-icon tone-${tone}`} aria-hidden="true">
              <BatteryCharging size={17} />
            </span>
            <span className="kpi-label">{t('kpi.calculatedSoc')}</span>
          </div>
          <span className={`method-badge method-${sample.soc_method ?? 'unknown'}`}>
            {socMethodLabel(sample.soc_method, locale)}
          </span>
        </header>

        <div className="kpi-hero-value">
          <span className="kpi-value">{formatNumber(calcSoc, 1, '—', locale)}</span>
          <span className="kpi-unit">%</span>
        </div>

        <div
          className="soc-progress"
          role="progressbar"
          aria-label={t('kpi.calculatedSoc.aria')}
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
          <span>{t('kpi.calculatedSoc.foot')}</span>
          <span className="kpi-foot-strong">{formatTimestamp(sample.timestamp, locale)}</span>
        </footer>
      </article>

      <article className="kpi-card">
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className="kpi-icon tone-violet" aria-hidden="true">
              <Gauge size={17} />
            </span>
            <span className="kpi-label">{t('kpi.rawSoc')}</span>
          </div>
        </header>
        <div className="kpi-value-row">
          <span className="kpi-value">{formatNumber(rawSoc, 1, '—', locale)}</span>
          <span className="kpi-unit">%</span>
        </div>
        <div className="kpi-foot kpi-foot-stack">
          {rawDelta !== null ? (
            <span
              className={`delta-chip ${rawDelta > 0.05 ? 'up' : rawDelta < -0.05 ? 'down' : 'flat'}`}
            >
              {rawDelta > 0.05 ? (
                <TrendingUp size={13} aria-hidden="true" />
              ) : rawDelta < -0.05 ? (
                <TrendingDown size={13} aria-hidden="true" />
              ) : (
                <Minus size={13} aria-hidden="true" />
              )}
              {t('kpi.rawSoc.vsCalculated', {
                delta: formatSigned(rawDelta, 1, locale === 'uk' ? ' в.п.' : ' pts', locale),
              })}
            </span>
          ) : (
            <span className="delta-chip flat">
              <Minus size={13} aria-hidden="true" />
              {rawSoc === null ? t('kpi.rawSoc.notReported') : t('kpi.rawSoc.unavailable')}
            </span>
          )}
          <span className="kpi-subtle">{t('kpi.rawSoc.foot')}</span>
        </div>
      </article>

      <RuntimeCard latest={latest} />

      <article className="kpi-card kpi-wide">
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className="kpi-icon tone-amber" aria-hidden="true">
              <Zap size={17} />
            </span>
            <span className="kpi-label">{t('kpi.battery')}</span>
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
              ? t('kpi.battery.charging')
              : direction === 'discharging'
                ? t('kpi.battery.discharging')
                : t('kpi.battery.idle')}
          </span>
        </header>
        <div className="battery-readings">
          <div>
            <span className="reading-value">
              {formatNumber(sample.battery_voltage, 1, '—', locale)}
            </span>
            <span className="reading-unit">{locale === 'uk' ? 'В' : 'V'}</span>
            <span className="reading-caption">{t('kpi.battery.voltage')}</span>
          </div>
          <div className="reading-divider" aria-hidden="true" />
          <div>
            <span className="reading-value">
              {formatSigned(sample.battery_current, 1, '', locale)}
            </span>
            <span className="reading-unit">{locale === 'uk' ? 'А' : 'A'}</span>
            <span className="reading-caption">{t('kpi.battery.current')}</span>
          </div>
        </div>
        <div className="kpi-foot">
          {sample.battery_power !== null ? (
            <span>
              {t('kpi.battery.power')}{' '}
              <strong>
                {formatSigned(sample.battery_power, 0, locale === 'uk' ? ' Вт' : ' W', locale)}
              </strong>
            </span>
          ) : (
            <span>{t('kpi.battery.power.notReported')}</span>
          )}
        </div>
      </article>

      <article className="kpi-card kpi-wide">
        <header className="kpi-head">
          <div className="kpi-label-group">
            <span className="kpi-icon tone-teal" aria-hidden="true">
              <Plug size={17} />
            </span>
            <span className="kpi-label">{t('kpi.gridLoad')}</span>
          </div>
          <span className={`mode-badge mode-${sample.mode}`}>
            {modeLabel(sample.mode, locale)}
          </span>
        </header>
        <div className="grid-load-readings">
          <div className="grid-load-item">
            <span className="reading-value">
              {sample.grid_voltage !== null
                ? formatNumber(sample.grid_voltage, 1, '—', locale)
                : '—'}
            </span>
            <span className="reading-unit">{locale === 'uk' ? 'В' : 'V'}</span>
            <span className="reading-caption">{t('kpi.gridLoad.gridVoltage')}</span>
          </div>
          <div className="grid-load-item">
            <span className="reading-value">
              {sample.load_watts !== null ? formatNumber(sample.load_watts, 0, '—', locale) : '—'}
            </span>
            <span className="reading-unit">{locale === 'uk' ? 'Вт' : 'W'}</span>
            <span className="reading-caption">{t('kpi.gridLoad.loadPower')}</span>
          </div>
        </div>
        <footer className="kpi-foot kpi-foot-split">
          <span>
            {sample.grid_frequency !== null
              ? t('kpi.gridLoad.hz', { value: formatNumber(sample.grid_frequency, 1, '—', locale) })
              : t('kpi.gridLoad.hzNone')}
            {sample.load_percent !== null
              ? ` · ${t('kpi.gridLoad.loadPercent', {
                  value: formatNumber(sample.load_percent, 1, '—', locale),
                })}`
              : ''}
          </span>
          <span className={`online-chip ${sample.is_online ? 'online' : 'offline'}`}>
            <Activity size={12} aria-hidden="true" />
            {sample.is_online ? t('kpi.gridLoad.online') : t('kpi.gridLoad.offline')}
          </span>
        </footer>
      </article>
    </section>
  )
}
