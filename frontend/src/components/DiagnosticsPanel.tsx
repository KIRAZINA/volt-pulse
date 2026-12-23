import { useEffect, useState } from 'react'
import { Activity, AlertTriangle, Loader2, RefreshCw } from 'lucide-react'

import { getDeviceDiagnostics, getErrorMessage } from '../api/client'
import type { DiagnosticsReport } from '../api/types'
import { formatNumber } from '../lib/format'
import { useI18n } from '../lib/i18nContext'

interface DiagnosticsPanelProps {
  deviceId: string
  refreshToken: number
}

export function DiagnosticsPanel({ deviceId, refreshToken }: DiagnosticsPanelProps) {
  const { t, locale } = useI18n()
  const [report, setReport] = useState<DiagnosticsReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retryToken, setRetryToken] = useState(0)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    void getDeviceDiagnostics(deviceId)
      .then((result) => {
        if (!cancelled) {
          setReport(result)
          setError(null)
        }
      })
      .catch((failure: unknown) => {
        if (!cancelled) {
          setError(getErrorMessage(failure))
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [deviceId, refreshToken, retryToken])

  const socValue = (value: number | null): string =>
    value === null ? '—' : `${formatNumber(value, 1, '—', locale)}%`
  const confidence = report?.soc_comparison.confidence ?? 'low'
  const health = report?.health
  const hoursSince = report?.soc_comparison.hours_since_calibration

  return (
    <section className="panel diagnostics-panel" aria-labelledby="diagnostics-title">
      <header className="panel-head">
        <div className="panel-title-group">
          <span className="panel-icon diagnostics-icon" aria-hidden="true">
            <Activity size={17} />
          </span>
          <div>
            <h2 id="diagnostics-title" className="panel-title">
              {t('diagnostics.title')}
            </h2>
            <p className="panel-subtitle">
              {t('diagnostics.subtitle', { count: report?.sample_count ?? '—' })}
            </p>
          </div>
        </div>
        <div className="diagnostics-head-meta">
          {loading ? (
            <Loader2 size={15} className="spin" aria-label={t('diagnostics.refreshing')} />
          ) : null}
          <span className={`diagnostics-confidence confidence-${confidence}`}>
            {t('diagnostics.confidence', {
              level: t(`diagnostics.confidence.${confidence}` as const),
            })}
          </span>
          <button
            type="button"
            className="icon-btn icon-btn-sm"
            onClick={() => setRetryToken((value) => value + 1)}
            aria-label={t('diagnostics.refresh')}
            title={t('diagnostics.refresh')}
            disabled={loading}
          >
            <RefreshCw size={14} aria-hidden="true" />
          </button>
        </div>
      </header>

      {error ? (
        <div className="inline-alert inline-alert-error" role="alert">
          <AlertTriangle size={15} aria-hidden="true" />
          <span>{error}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setRetryToken((value) => value + 1)}
          >
            <RefreshCw size={13} aria-hidden="true" />
            {t('common.retry')}
          </button>
        </div>
      ) : null}

      <div className="diagnostics-section">
        <div className="diagnostics-section-heading">
          <h3>{t('diagnostics.soc.title')}</h3>
          <span>
            {t('diagnostics.soc.spread', {
              value: socValue(report?.soc_comparison.spread_percent ?? null),
            })}
          </span>
        </div>
        <div className="diagnostics-soc-grid">
          <Metric
            label={t('diagnostics.soc.coulomb')}
            value={socValue(report?.soc_comparison.coulomb_soc ?? null)}
          />
          <Metric
            label={t('diagnostics.soc.energyWh')}
            value={socValue(report?.soc_comparison.energy_wh_soc ?? null)}
          />
          <Metric
            label={t('diagnostics.soc.ocv')}
            value={socValue(report?.soc_comparison.ocv_compensated_soc ?? null)}
          />
          <Metric
            label={t('diagnostics.soc.raw')}
            value={socValue(report?.soc_comparison.raw_inverter_soc ?? null)}
          />
        </div>
        <p className="diagnostics-meta">
          {hoursSince === null || hoursSince === undefined
            ? t('diagnostics.soc.noAnchor')
            : t('diagnostics.soc.hoursSince', {
                hours: formatNumber(hoursSince, 1, '—', locale),
              })}
        </p>
      </div>

      <div className="diagnostics-section">
        <h3 className="diagnostics-section-title">{t('diagnostics.health.title')}</h3>
        <div className="diagnostics-health-grid">
          <Metric
            label={t('diagnostics.health.efc')}
            value={formatNumber(health?.efc_cycles ?? null, 2, '—', locale)}
          />
          <Metric
            label={t('diagnostics.health.throughput')}
            value={`${formatNumber(health?.total_discharged_ah ?? null, 1, '—', locale)} / ${formatNumber(
              health?.total_charged_ah ?? null,
              1,
              '—',
              locale,
            )} ${t('unit.ah')}`}
          />
          <Metric
            label={t('diagnostics.health.ir')}
            value={`${
              health?.estimated_ir_ohms === null || health?.estimated_ir_ohms === undefined
                ? '—'
                : `${formatNumber(health.estimated_ir_ohms, 4, '—', locale)} ${t('unit.ohm')}`
            } / ${formatNumber(health?.configured_ir_ohms ?? null, 4, '—', locale)} ${t('unit.ohm')}`}
            detail={t('diagnostics.health.irDetail', { count: health?.ir_sample_count ?? 0 })}
          />
          <Metric
            label={t('diagnostics.health.soh')}
            value={
              health?.soh_status === 'estimated' && health.soh_percent !== null
                ? `${formatNumber(health.soh_percent, 1, '—', locale)}%`
                : t('diagnostics.health.sohInsufficient')
            }
          />
        </div>
        <p className="diagnostics-note">{health?.note ?? t('diagnostics.note.fallback')}</p>
      </div>
    </section>
  )
}

interface MetricProps {
  label: string
  value: string
  detail?: string
}

function Metric({ label, value, detail }: MetricProps) {
  return (
    <div className="diagnostics-metric">
      <span className="diagnostics-metric-label">{label}</span>
      <strong className="diagnostics-metric-value">{value}</strong>
      {detail ? <span className="diagnostics-metric-detail">{detail}</span> : null}
    </div>
  )
}
