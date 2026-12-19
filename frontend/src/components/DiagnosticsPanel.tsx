import { useEffect, useState } from 'react'
import { Activity, AlertTriangle, Loader2, RefreshCw } from 'lucide-react'

import { getDeviceDiagnostics, getErrorMessage } from '../api/client'
import type { DiagnosticsReport } from '../api/types'
import { formatNumber } from '../lib/format'

interface DiagnosticsPanelProps {
  deviceId: string
  refreshToken: number
}

function socValue(value: number | null): string {
  return value === null ? '—' : `${formatNumber(value)}%`
}

export function DiagnosticsPanel({ deviceId, refreshToken }: DiagnosticsPanelProps) {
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

  const confidence = report?.soc_comparison.confidence ?? 'low'
  const health = report?.health

  return (
    <section className="panel diagnostics-panel" aria-labelledby="diagnostics-title">
      <header className="panel-head">
        <div className="panel-title-group">
          <span className="panel-icon diagnostics-icon" aria-hidden="true">
            <Activity size={17} />
          </span>
          <div>
            <h2 id="diagnostics-title" className="panel-title">
              Battery Diagnostics
            </h2>
            <p className="panel-subtitle">
              Derived from {report?.sample_count ?? '—'} stored telemetry samples
            </p>
          </div>
        </div>
        <div className="diagnostics-head-meta">
          {loading ? <Loader2 size={15} className="spin" aria-label="Refreshing diagnostics" /> : null}
          <span className={`diagnostics-confidence confidence-${confidence}`}>
            {confidence} confidence
          </span>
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
            Retry
          </button>
        </div>
      ) : null}

      <div className="diagnostics-section">
        <div className="diagnostics-section-heading">
          <h3>SoC Method Comparison</h3>
          <span>
            Spread {socValue(report?.soc_comparison.spread_percent ?? null)}
          </span>
        </div>
        <div className="diagnostics-soc-grid">
          <Metric label="Coulomb" value={socValue(report?.soc_comparison.coulomb_soc ?? null)} />
          <Metric label="Energy Wh" value={socValue(report?.soc_comparison.energy_wh_soc ?? null)} />
          <Metric
            label="IR-Compensated OCV"
            value={socValue(report?.soc_comparison.ocv_compensated_soc ?? null)}
          />
          <Metric
            label="Raw Inverter"
            value={socValue(report?.soc_comparison.raw_inverter_soc ?? null)}
          />
        </div>
        <p className="diagnostics-meta">
          {report?.soc_comparison.hours_since_calibration === null ||
          report?.soc_comparison.hours_since_calibration === undefined
            ? 'No calibration anchor in the selected history window.'
            : `${formatNumber(report.soc_comparison.hours_since_calibration)} h since calibration`}
        </p>
      </div>

      <div className="diagnostics-section">
        <h3 className="diagnostics-section-title">Battery Health</h3>
        <div className="diagnostics-health-grid">
          <Metric label="Equivalent Full Cycles" value={formatNumber(health?.efc_cycles ?? null, 2)} />
          <Metric
            label="Discharged / Charged"
            value={`${formatNumber(health?.total_discharged_ah ?? null)} / ${formatNumber(health?.total_charged_ah ?? null)} Ah`}
          />
          <Metric
            label="Estimated R_int"
            value={`${health?.estimated_ir_ohms === null || health?.estimated_ir_ohms === undefined ? '—' : `${formatNumber(health.estimated_ir_ohms, 4)} Ω`} / ${formatNumber(health?.configured_ir_ohms ?? null, 4)} Ω`}
            detail={`${health?.ir_sample_count ?? 0} accepted sample pairs · measured / configured`}
          />
          <Metric
            label="State of Health"
            value={
              health?.soh_status === 'estimated' && health.soh_percent !== null
                ? `${formatNumber(health.soh_percent)}%`
                : 'Insufficient deep-discharge data'
            }
          />
        </div>
        <p className="diagnostics-note">
          {health?.note ??
            'Estimates describe the combined battery bank; per-cell BMS telemetry is not available.'}
        </p>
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
