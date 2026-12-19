import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Gauge,
  Info,
  Loader2,
  RefreshCw,
  Settings2,
  SlidersHorizontal,
} from 'lucide-react'

import { getErrorMessage } from '../api/client'
import type {
  BatteryProfileResponse,
  TelemetryRecalculationResponse,
} from '../api/types'
import { chemistryLabel, formatNumber, formatTimestamp } from '../lib/format'
import { CalibrateSocModal } from './CalibrateSocModal'

interface ProfileSummaryProps {
  profile: BatteryProfileResponse | null
  loading: boolean
  error: string | null
  currentSoc: number | null
  onRetry: () => void
  onEdit: () => void
  onCalibrate: (socPercent: number, note?: string) => Promise<void>
  onRecalculate: () => Promise<TelemetryRecalculationResponse>
}

export function ProfileSummary({
  profile,
  loading,
  error,
  currentSoc,
  onRetry,
  onEdit,
  onCalibrate,
  onRecalculate,
}: ProfileSummaryProps) {
  const [calibrateOpen, setCalibrateOpen] = useState(false)
  const [recalculating, setRecalculating] = useState(false)
  const [recalcMessage, setRecalcMessage] = useState<string | null>(null)
  const [recalcError, setRecalcError] = useState<string | null>(null)

  const profileDeviceId = profile?.device_id

  useEffect(() => {
    setCalibrateOpen(false)
    setRecalculating(false)
    setRecalcMessage(null)
    setRecalcError(null)
  }, [profileDeviceId])

  const handleRecalculate = async () => {
    if (recalculating) {
      return
    }
    setRecalculating(true)
    setRecalcError(null)
    setRecalcMessage(null)
    try {
      const result = await onRecalculate()
      if (result.updated_count === 0) {
        setRecalcMessage('No telemetry samples available to recalculate yet.')
      } else {
        const noun = result.updated_count === 1 ? 'sample' : 'samples'
        setRecalcMessage(
          `Recalculated ${result.updated_count} ${noun} using the current battery profile.`,
        )
      }
    } catch (failure) {
      setRecalcError(getErrorMessage(failure))
    } finally {
      setRecalculating(false)
    }
  }

  return (
    <>
      <section className="panel profile-summary" aria-labelledby="profile-summary-title">
        <header className="panel-head">
          <div className="panel-title-group">
            <span className="panel-icon" aria-hidden="true">
              <SlidersHorizontal size={17} />
            </span>
            <div>
              <h2 id="profile-summary-title" className="panel-title">
                Battery Profile
              </h2>
              <p className="panel-subtitle">Resolved parameters used by the SoC engine</p>
            </div>
          </div>
          <div className="panel-actions">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void handleRecalculate()}
              disabled={recalculating || (!profile && loading)}
            >
              {recalculating ? (
                <Loader2 size={14} className="spin" aria-hidden="true" />
              ) : (
                <RefreshCw size={14} aria-hidden="true" />
              )}
              {recalculating ? 'Recalculating…' : 'Recalculate History'}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setCalibrateOpen(true)}
              disabled={!profile && loading}
            >
              <Gauge size={14} aria-hidden="true" />
              Calibrate SoC
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onEdit}
              disabled={!profile && loading}
            >
              <Settings2 size={14} aria-hidden="true" />
              Edit Profile
            </button>
          </div>
        </header>

        {loading && !profile ? (
          <div className="panel-state">
            <span className="panel-state-icon" aria-hidden="true">
              <Loader2 size={20} className="spin" />
            </span>
            <strong>Loading battery profile…</strong>
          </div>
        ) : error && !profile ? (
          <div className="panel-state panel-state-error">
            <p>{error}</p>
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
              Retry
            </button>
          </div>
        ) : profile ? (
          <div className="profile-summary-body">
            {profile.observed_voltage_source === 'placeholder' ? (
              <div className="source-note source-placeholder">
                <Info size={16} aria-hidden="true" />
                <p>
                  <strong>Placeholder voltage:</strong> resolved with{' '}
                  {formatNumber(profile.observed_voltage_used, 1)} V because no telemetry has been
                  recorded yet. Defaults refresh from the latest sample after a poll.
                </p>
              </div>
            ) : (
              <div className="source-note source-live">
                <CheckCircle2 size={16} aria-hidden="true" />
                <p>
                  Resolved from latest telemetry voltage{' '}
                  <strong>{formatNumber(profile.observed_voltage_used, 1)} V</strong>.
                </p>
              </div>
            )}

            <dl className="resolved-grid">
              <div className="resolved-item">
                <dt className="resolved-label">Chemistry</dt>
                <dd className="resolved-value">
                  {chemistryLabel(profile.resolved.chemistry)}
                  {profile.chemistry === 'auto' ? (
                    <span className="resolved-tag">auto</span>
                  ) : (
                    <span className="resolved-tag override">override</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">Nominal voltage</dt>
                <dd className="resolved-value">
                  {profile.resolved.nominal_voltage} V
                  {profile.nominal_voltage === null ? (
                    <span className="resolved-tag">auto</span>
                  ) : (
                    <span className="resolved-tag override">override</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">Capacity</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.capacity_ah, 1)} Ah
                  {profile.capacity_ah === null ? (
                    <span className="resolved-tag">default</span>
                  ) : (
                    <span className="resolved-tag override">override</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">Full charge</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.full_charge_voltage, 2)} V
                  {profile.full_charge_voltage === null ? (
                    <span className="resolved-tag">default</span>
                  ) : (
                    <span className="resolved-tag override">override</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">Cutoff</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.cutoff_voltage, 2)} V
                  {profile.cutoff_voltage === null ? (
                    <span className="resolved-tag">default</span>
                  ) : (
                    <span className="resolved-tag override">override</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">Charge efficiency</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.charge_efficiency, 2)}
                  {profile.charge_efficiency === null ? (
                    <span className="resolved-tag">default</span>
                  ) : (
                    <span className="resolved-tag override">override</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">Tail current</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.tail_current_amps, 2)} A
                  {profile.tail_current_amps === null ? (
                    <span className="resolved-tag">default</span>
                  ) : (
                    <span className="resolved-tag override">override</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">Internal resistance</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.internal_resistance_ohms, 4)} Ω
                  {profile.internal_resistance_ohms === null ? (
                    <span className="resolved-tag">default</span>
                  ) : (
                    <span className="resolved-tag override">override</span>
                  )}
                </dd>
              </div>
            </dl>

            {recalcError ? (
              <div className="inline-alert inline-alert-error" role="alert">
                <AlertTriangle size={15} aria-hidden="true" />
                {recalcError}
              </div>
            ) : null}

            {recalcMessage ? (
              <div className="inline-alert inline-alert-success" role="status">
                <CheckCircle2 size={15} aria-hidden="true" />
                {recalcMessage}
              </div>
            ) : null}

            <p className="profile-summary-foot">
              Profile updated {formatTimestamp(profile.updated_at)}
            </p>
          </div>
        ) : (
          <div className="panel-state">Battery profile unavailable.</div>
        )}

        {calibrateOpen ? (
          <CalibrateSocModal
            currentSoc={currentSoc}
            onClose={() => setCalibrateOpen(false)}
            onCalibrate={onCalibrate}
          />
        ) : null}
      </section>
    </>
  )
}
