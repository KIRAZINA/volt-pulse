import {
  BatteryCharging,
  Gauge,
  Minus,
  TrendingDown,
  TrendingUp,
} from 'lucide-react'

import type { LatestTelemetryResponse } from '../api/types'
import {
  formatNumber,
  formatSigned,
  formatTimestamp,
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

  return (
    <section className="kpi-grid kpi-grid-overview" aria-label={t('kpi.calculatedSoc')}>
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

      <RuntimeCard latest={latest} />

      <article className="kpi-card kpi-raw">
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
                delta: formatSigned(rawDelta, 1, t('kpi.rawSoc.deltaUnit'), locale),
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
    </section>
  )
}
