import {
  Activity,
  BatteryCharging,
  Minus,
  Plug,
  TrendingDown,
  TrendingUp,
} from 'lucide-react'

import type { LatestTelemetryResponse } from '../api/types'
import {
  currentDirection,
  formatNumber,
  formatSigned,
  modeLabel,
} from '../lib/format'
import { useI18n } from '../lib/i18nContext'

interface PowerStatusProps {
  latest: LatestTelemetryResponse
}

export function PowerStatus({ latest }: PowerStatusProps) {
  const { t, locale } = useI18n()
  const { sample } = latest
  const direction = currentDirection(sample.battery_current)

  return (
    <section className="power-status-section" aria-label={t('overview.powerStatus.aria')}>
      <h2 className="section-label">{t('overview.powerStatus.title')}</h2>
      <div className="power-status-grid">
        <article className="kpi-card power-status-card">
          <header className="kpi-head">
            <div className="kpi-label-group">
              <span className="kpi-icon tone-amber" aria-hidden="true">
                <BatteryCharging size={17} />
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

          <div className="power-readings power-readings-three">
            <div className="power-reading">
              <span className="reading-value">
                {formatNumber(sample.battery_voltage, 1, '—', locale)}
              </span>
              <span className="reading-unit">{t('unit.v')}</span>
              <span className="reading-caption">{t('kpi.battery.voltage')}</span>
            </div>
            <div className="power-reading">
              <span className="reading-value">
                {formatSigned(sample.battery_current, 1, '', locale)}
              </span>
              <span className="reading-unit">{t('unit.a')}</span>
              <span className="reading-caption">{t('kpi.battery.current')}</span>
            </div>
            <div className="power-reading">
              <span className="reading-value">
                {sample.battery_power !== null
                  ? formatSigned(sample.battery_power, 0, '', locale)
                  : '—'}
              </span>
              <span className="reading-unit">{t('unit.w')}</span>
              <span className="reading-caption">{t('kpi.battery.power')}</span>
            </div>
          </div>
          {sample.battery_power === null ? (
            <footer className="kpi-foot">
              <span>{t('kpi.battery.power.notReported')}</span>
            </footer>
          ) : null}
        </article>

        <article className="kpi-card power-status-card">
          <header className="kpi-head">
            <div className="kpi-label-group">
              <span className="kpi-icon tone-teal" aria-hidden="true">
                <Plug size={17} />
              </span>
              <span className="kpi-label">{t('kpi.gridLoad')}</span>
            </div>
            <div className="power-status-badges">
              <span className={`mode-badge mode-${sample.mode}`}>
                {modeLabel(sample.mode, locale)}
              </span>
              <span className={`online-chip ${sample.is_online ? 'online' : 'offline'}`}>
                <Activity size={12} aria-hidden="true" />
                {sample.is_online ? t('kpi.gridLoad.online') : t('kpi.gridLoad.offline')}
              </span>
            </div>
          </header>

          <div className="power-readings power-readings-two">
            <div className="power-reading">
              <span className="reading-value">
                {sample.grid_voltage !== null
                  ? formatNumber(sample.grid_voltage, 1, '—', locale)
                  : '—'}
              </span>
              <span className="reading-unit">{t('unit.v')}</span>
              <span className="reading-caption">{t('kpi.gridLoad.gridVoltage')}</span>
            </div>
            <div className="power-reading">
              <span className="reading-value">
                {sample.grid_frequency !== null
                  ? formatNumber(sample.grid_frequency, 1, '—', locale)
                  : '—'}
              </span>
              <span className="reading-unit">{t('unit.hz')}</span>
              <span className="reading-caption">{t('kpi.gridLoad.gridFrequency')}</span>
            </div>
          </div>

          <footer className="kpi-foot">
            <span>
              {sample.load_percent !== null
                ? t('kpi.gridLoad.loadPercent', {
                    value: formatNumber(sample.load_percent, 1, '—', locale),
                  })
                : t('kpi.gridLoad.loadPercentNone')}
            </span>
          </footer>
        </article>
      </div>
    </section>
  )
}
