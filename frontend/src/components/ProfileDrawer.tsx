import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Info,
  Loader2,
  RotateCcw,
  Save,
  Settings2,
  X,
} from 'lucide-react'

import { getErrorMessage } from '../api/client'
import type {
  BatteryChemistry,
  BatteryProfileResponse,
  BatteryProfileUpdate,
  Device,
  NominalVoltage,
} from '../api/types'
import { chemistryLabel, formatNumber, formatTimestamp } from '../lib/format'

type NominalVoltageInput = '' | '12' | '24' | '48'

interface ProfileFormState {
  chemistry: BatteryChemistry
  nominalVoltage: NominalVoltageInput
  capacityAh: string
  fullChargeVoltage: string
  cutoffVoltage: string
  chargeEfficiency: string
  tailCurrentAmps: string
  internalResistanceOhms: string
}

type NumericField =
  | 'capacityAh'
  | 'fullChargeVoltage'
  | 'cutoffVoltage'
  | 'chargeEfficiency'
  | 'tailCurrentAmps'
  | 'internalResistanceOhms'

type FieldErrors = Partial<Record<NumericField, string>>

const EMPTY_FORM: ProfileFormState = {
  chemistry: 'auto',
  nominalVoltage: '',
  capacityAh: '',
  fullChargeVoltage: '',
  cutoffVoltage: '',
  chargeEfficiency: '',
  tailCurrentAmps: '',
  internalResistanceOhms: '',
}

function numberToInput(value: number | null): string {
  return value === null ? '' : String(value)
}

function formFromProfile(profile: BatteryProfileResponse): ProfileFormState {
  return {
    chemistry: profile.chemistry,
    nominalVoltage:
      profile.nominal_voltage === null ? '' : (String(profile.nominal_voltage) as NominalVoltageInput),
    capacityAh: numberToInput(profile.capacity_ah),
    fullChargeVoltage: numberToInput(profile.full_charge_voltage),
    cutoffVoltage: numberToInput(profile.cutoff_voltage),
    chargeEfficiency: numberToInput(profile.charge_efficiency),
    tailCurrentAmps: numberToInput(profile.tail_current_amps),
    internalResistanceOhms: numberToInput(profile.internal_resistance_ohms),
  }
}

function parseOptionalNumber(raw: string): number | null | 'invalid' {
  const trimmed = raw.trim()
  if (!trimmed) {
    return null
  }
  const parsed = Number(trimmed)
  return Number.isFinite(parsed) ? parsed : 'invalid'
}

function nominalVoltageFromInput(value: NominalVoltageInput): NominalVoltage | null {
  switch (value) {
    case '12':
      return 12
    case '24':
      return 24
    case '48':
      return 48
    default:
      return null
  }
}

interface ValidationResult {
  payload: BatteryProfileUpdate | null
  fieldErrors: FieldErrors
  formError: string | null
}

function validateForm(form: ProfileFormState): ValidationResult {
  const fieldErrors: FieldErrors = {}
  let formError: string | null = null

  const capacity = parseOptionalNumber(form.capacityAh)
  const fullCharge = parseOptionalNumber(form.fullChargeVoltage)
  const cutoff = parseOptionalNumber(form.cutoffVoltage)
  const efficiency = parseOptionalNumber(form.chargeEfficiency)
  const tailCurrent = parseOptionalNumber(form.tailCurrentAmps)
  const internalResistance = parseOptionalNumber(form.internalResistanceOhms)

  if (capacity === 'invalid') {
    fieldErrors.capacityAh = 'Capacity must be a valid number.'
  } else if (capacity !== null && capacity <= 0) {
    fieldErrors.capacityAh = 'Capacity must be greater than 0 Ah.'
  }

  if (fullCharge === 'invalid') {
    fieldErrors.fullChargeVoltage = 'Full charge voltage must be a valid number.'
  } else if (fullCharge !== null && fullCharge <= 0) {
    fieldErrors.fullChargeVoltage = 'Full charge voltage must be greater than 0 V.'
  }

  if (cutoff === 'invalid') {
    fieldErrors.cutoffVoltage = 'Cutoff voltage must be a valid number.'
  } else if (cutoff !== null && cutoff <= 0) {
    fieldErrors.cutoffVoltage = 'Cutoff voltage must be greater than 0 V.'
  }

  if (
    typeof fullCharge === 'number' &&
    typeof cutoff === 'number' &&
    fullCharge <= cutoff
  ) {
    fieldErrors.fullChargeVoltage = 'Full charge voltage must be greater than cutoff voltage.'
  }

  if (efficiency === 'invalid') {
    fieldErrors.chargeEfficiency = 'Charge efficiency must be a valid number.'
  } else if (efficiency !== null && (efficiency < 0.5 || efficiency > 1)) {
    fieldErrors.chargeEfficiency = 'Charge efficiency must be between 0.5 and 1.0.'
  }

  if (tailCurrent === 'invalid') {
    fieldErrors.tailCurrentAmps = 'Tail current must be a valid number.'
  } else if (tailCurrent !== null && tailCurrent < 0) {
    fieldErrors.tailCurrentAmps = 'Tail current must be 0 A or greater.'
  }

  if (internalResistance === 'invalid') {
    fieldErrors.internalResistanceOhms = 'Internal resistance must be a valid number.'
  } else if (internalResistance !== null && (internalResistance < 0 || internalResistance > 10)) {
    fieldErrors.internalResistanceOhms =
      'Internal resistance must be 0 or greater and at most 10 Ω.'
  }

  if (Object.keys(fieldErrors).length > 0) {
    formError = 'Fix the highlighted battery profile fields before saving.'
    return { payload: null, fieldErrors, formError }
  }

  const capacityValue = typeof capacity === 'number' ? capacity : null
  const fullChargeValue = typeof fullCharge === 'number' ? fullCharge : null
  const cutoffValue = typeof cutoff === 'number' ? cutoff : null
  const efficiencyValue = typeof efficiency === 'number' ? efficiency : null
  const tailCurrentValue = typeof tailCurrent === 'number' ? tailCurrent : null
  const internalResistanceValue =
    typeof internalResistance === 'number' ? internalResistance : null

  return {
    payload: {
      chemistry: form.chemistry,
      nominal_voltage: nominalVoltageFromInput(form.nominalVoltage),
      capacity_ah: capacityValue,
      full_charge_voltage: fullChargeValue,
      cutoff_voltage: cutoffValue,
      charge_efficiency: efficiencyValue,
      tail_current_amps: tailCurrentValue,
      internal_resistance_ohms: internalResistanceValue,
    },
    fieldErrors,
    formError,
  }
}

interface ProfileDrawerProps {
  device: Device
  profile: BatteryProfileResponse | null
  loading: boolean
  error: string | null
  onRetry: () => void
  onClose: () => void
  onSave: (payload: BatteryProfileUpdate) => Promise<BatteryProfileResponse>
}

export function ProfileDrawer({
  device,
  profile,
  loading,
  error,
  onRetry,
  onClose,
  onSave,
}: ProfileDrawerProps) {
  const [form, setForm] = useState<ProfileFormState>(() =>
    profile ? formFromProfile(profile) : EMPTY_FORM,
  )
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)

  const profileDeviceId = profile?.device_id
  const profileUpdatedAt = profile?.updated_at

  // Only reset the editable form when the persisted profile actually changes
  // (device switch or successful save), not when a background refresh returns
  // identical override values.
  useEffect(() => {
    if (profile) {
      setForm(formFromProfile(profile))
      setFieldErrors({})
      setFormError(null)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profileDeviceId, profileUpdatedAt])

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !saving) {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose, saving])

  const updateField = <K extends keyof ProfileFormState>(
    key: K,
    value: ProfileFormState[K],
  ) => {
    setForm((previous) => ({ ...previous, [key]: value }))
    setSaved(false)
    setSaveError(null)
    if (key !== 'chemistry' && key !== 'nominalVoltage') {
      setFieldErrors((previous) => ({ ...previous, [key]: undefined }))
    }
  }

  const handleReset = () => {
    setForm(profile ? formFromProfile(profile) : EMPTY_FORM)
    setFieldErrors({})
    setFormError(null)
    setSaveError(null)
    setSaved(false)
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (saving) {
      return
    }
    const validation = validateForm(form)
    setFieldErrors(validation.fieldErrors)
    setFormError(validation.formError)
    setSaved(false)
    setSaveError(null)
    if (!validation.payload) {
      return
    }
    setSaving(true)
    try {
      const updated = await onSave(validation.payload)
      setForm(formFromProfile(updated))
      setSaved(true)
    } catch (saveFailure) {
      setSaveError(getErrorMessage(saveFailure))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className="drawer-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !saving) {
          onClose()
        }
      }}
    >
      <aside
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="profile-drawer-title"
      >
        <header className="drawer-header">
          <div className="drawer-title-wrap">
            <span className="modal-icon" aria-hidden="true">
              <Settings2 size={18} />
            </span>
            <div>
              <h2 id="profile-drawer-title" className="modal-title">
                Battery Profile
              </h2>
              <p className="modal-subtitle">
                {device.name} · overrides &amp; resolved defaults
              </p>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            disabled={saving}
            aria-label="Close battery profile drawer"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <div className="drawer-body">
          {loading && !profile ? (
            <div className="drawer-loading">
              <Loader2 size={20} className="spin" aria-hidden="true" />
              Loading battery profile…
            </div>
          ) : error && !profile ? (
            <div className="panel-state panel-state-error">
              <p>{error}</p>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
                Retry
              </button>
            </div>
          ) : profile ? (
            <>
              <section className="resolved-section" aria-labelledby="resolved-title">
                <div className="section-heading-row">
                  <div>
                    <h3 id="resolved-title" className="section-title">
                      Resolved Defaults
                    </h3>
                    <p className="section-subtitle">
                      Concrete values currently used by the SoC engine, computed from overrides
                      and observed voltage.
                    </p>
                  </div>
                  <span className="resolved-updated">
                    Updated {formatTimestamp(profile.updated_at)}
                  </span>
                </div>

                {profile.observed_voltage_source === 'placeholder' ? (
                  <div className="source-note source-placeholder">
                    <Info size={16} aria-hidden="true" />
                    <p>
                      <strong>Placeholder voltage:</strong> no telemetry yet, so the backend
                      resolved defaults using{' '}
                      <strong>{formatNumber(profile.observed_voltage_used, 1)} V</strong> as a
                      placeholder. Auto-detected nominal voltage will update after the first poll.
                    </p>
                  </div>
                ) : (
                  <div className="source-note source-live">
                    <CheckCircle2 size={16} aria-hidden="true" />
                    <p>
                      Resolved using the latest telemetry voltage:{' '}
                      <strong>{formatNumber(profile.observed_voltage_used, 1)} V</strong>.
                    </p>
                  </div>
                )}

                <div className="resolved-grid">
                  <div className="resolved-item">
                    <span className="resolved-label">Chemistry</span>
                    <strong className="resolved-value">
                      {chemistryLabel(profile.resolved.chemistry)}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">Nominal voltage</span>
                    <strong className="resolved-value">
                      {profile.resolved.nominal_voltage} V
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">Capacity</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.capacity_ah, 1)} Ah
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">Full charge voltage</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.full_charge_voltage, 2)} V
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">Cutoff voltage</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.cutoff_voltage, 2)} V
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">Charge efficiency</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.charge_efficiency, 2)}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">Tail current</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.tail_current_amps, 2)} A
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">Internal resistance</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.internal_resistance_ohms, 4)} Ω
                    </strong>
                  </div>
                </div>
              </section>

              <section className="overrides-section" aria-labelledby="overrides-title">
                <div className="section-heading-row">
                  <div>
                    <h3 id="overrides-title" className="section-title">
                      Overrides
                    </h3>
                    <p className="section-subtitle">
                      Leave numeric fields blank to inherit the resolved default. Chemistry
                      &ldquo;Auto-detect&rdquo; resets detection.
                    </p>
                  </div>
                </div>

                {error ? (
                  <div className="inline-alert inline-alert-error" role="alert">
                    {error}
                    <button type="button" className="link-btn" onClick={onRetry}>
                      Retry
                    </button>
                  </div>
                ) : null}

                <form className="profile-form" onSubmit={(event) => void handleSubmit(event)} noValidate>
                  <div className="form-grid-two">
                    <div className="form-field">
                      <label htmlFor="profile-chemistry">Chemistry</label>
                      <span className="select-shell">
                        <select
                          id="profile-chemistry"
                          className="select-input"
                          value={form.chemistry}
                          onChange={(event) =>
                            updateField('chemistry', event.target.value as BatteryChemistry)
                          }
                          disabled={saving}
                        >
                          <option value="auto">Auto-detect (fallback AGM)</option>
                          <option value="lifepo4">LiFePO4</option>
                          <option value="agm">AGM</option>
                          <option value="gel">Gel</option>
                          <option value="li_ion">Li-ion</option>
                        </select>
                      </span>
                    </div>

                    <div className="form-field">
                      <label htmlFor="profile-nominal-voltage">Nominal voltage</label>
                      <span className="select-shell">
                        <select
                          id="profile-nominal-voltage"
                          className="select-input"
                          value={form.nominalVoltage}
                          onChange={(event) =>
                            updateField(
                              'nominalVoltage',
                              event.target.value as NominalVoltageInput,
                            )
                          }
                          disabled={saving}
                        >
                          <option value="">Auto (infer from voltage)</option>
                          <option value="12">12 V</option>
                          <option value="24">24 V</option>
                          <option value="48">48 V</option>
                        </select>
                      </span>
                      <span className="field-hint">
                        Resolved: {profile.resolved.nominal_voltage} V
                      </span>
                    </div>
                  </div>

                  <div className="form-grid-two">
                    <div className="form-field">
                      <label htmlFor="profile-capacity">Capacity (Ah)</label>
                      <input
                        id="profile-capacity"
                        className={`text-input ${fieldErrors.capacityAh ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0.01"
                        step="any"
                        value={form.capacityAh}
                        onChange={(event) => updateField('capacityAh', event.target.value)}
                        placeholder={`Default: ${formatNumber(profile.resolved.capacity_ah, 1)} Ah`}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.capacityAh)}
                      />
                      {fieldErrors.capacityAh ? (
                        <span className="field-error">{fieldErrors.capacityAh}</span>
                      ) : (
                        <span className="field-hint">Must be greater than 0.</span>
                      )}
                    </div>

                    <div className="form-field">
                      <label htmlFor="profile-efficiency">Charge efficiency (0.5–1.0)</label>
                      <input
                        id="profile-efficiency"
                        className={`text-input ${fieldErrors.chargeEfficiency ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0.5"
                        max="1"
                        step="0.01"
                        value={form.chargeEfficiency}
                        onChange={(event) => updateField('chargeEfficiency', event.target.value)}
                        placeholder={`Default: ${formatNumber(profile.resolved.charge_efficiency, 2)}`}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.chargeEfficiency)}
                      />
                      {fieldErrors.chargeEfficiency ? (
                        <span className="field-error">{fieldErrors.chargeEfficiency}</span>
                      ) : (
                        <span className="field-hint">Applied while charging.</span>
                      )}
                    </div>
                  </div>

                  <div className="form-grid-two">
                    <div className="form-field">
                      <label htmlFor="profile-full-charge">Full charge voltage (V)</label>
                      <input
                        id="profile-full-charge"
                        className={`text-input ${fieldErrors.fullChargeVoltage ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0.01"
                        step="0.01"
                        value={form.fullChargeVoltage}
                        onChange={(event) => updateField('fullChargeVoltage', event.target.value)}
                        placeholder={`Default: ${formatNumber(profile.resolved.full_charge_voltage, 2)} V`}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.fullChargeVoltage)}
                      />
                      {fieldErrors.fullChargeVoltage ? (
                        <span className="field-error">{fieldErrors.fullChargeVoltage}</span>
                      ) : (
                        <span className="field-hint">
                          Must be greater than cutoff voltage.
                        </span>
                      )}
                    </div>

                    <div className="form-field">
                      <label htmlFor="profile-cutoff">Cutoff voltage (V)</label>
                      <input
                        id="profile-cutoff"
                        className={`text-input ${fieldErrors.cutoffVoltage ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0.01"
                        step="0.01"
                        value={form.cutoffVoltage}
                        onChange={(event) => updateField('cutoffVoltage', event.target.value)}
                        placeholder={`Default: ${formatNumber(profile.resolved.cutoff_voltage, 2)} V`}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.cutoffVoltage)}
                      />
                      {fieldErrors.cutoffVoltage ? (
                        <span className="field-error">{fieldErrors.cutoffVoltage}</span>
                      ) : (
                        <span className="field-hint">Lower discharge threshold.</span>
                      )}
                    </div>
                  </div>

                  <div className="form-grid-two">
                    <div className="form-field">
                      <label htmlFor="profile-tail-current">Tail current (A)</label>
                      <input
                        id="profile-tail-current"
                        className={`text-input ${fieldErrors.tailCurrentAmps ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0"
                        step="0.1"
                        value={form.tailCurrentAmps}
                        onChange={(event) => updateField('tailCurrentAmps', event.target.value)}
                        placeholder={`Default: ${formatNumber(profile.resolved.tail_current_amps, 2)} A`}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.tailCurrentAmps)}
                      />
                      {fieldErrors.tailCurrentAmps ? (
                        <span className="field-error">{fieldErrors.tailCurrentAmps}</span>
                      ) : (
                        <span className="field-hint">
                          Full-charge detection window; must be ≥ 0.
                        </span>
                      )}
                    </div>

                    <div className="form-field">
                      <label htmlFor="profile-internal-resistance">
                        Internal resistance (Ω)
                      </label>
                      <input
                        id="profile-internal-resistance"
                        className={`text-input ${fieldErrors.internalResistanceOhms ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0"
                        max="10"
                        step="0.001"
                        value={form.internalResistanceOhms}
                        onChange={(event) =>
                          updateField('internalResistanceOhms', event.target.value)
                        }
                        placeholder={`Default: ${formatNumber(profile.resolved.internal_resistance_ohms, 4)} Ω`}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.internalResistanceOhms)}
                      />
                      {fieldErrors.internalResistanceOhms ? (
                        <span className="field-error">{fieldErrors.internalResistanceOhms}</span>
                      ) : (
                        <span className="field-hint">
                          Leave blank to auto-scale by chemistry/voltage/capacity; set 0 to disable
                          compensation.
                        </span>
                      )}
                    </div>
                  </div>

                  {formError ? (
                    <div className="inline-alert inline-alert-error" role="alert">
                      <AlertTriangle size={15} aria-hidden="true" />
                      {formError}
                    </div>
                  ) : null}

                  {saveError ? (
                    <div className="inline-alert inline-alert-error" role="alert">
                      <AlertTriangle size={15} aria-hidden="true" />
                      {saveError}
                    </div>
                  ) : null}

                  {saved ? (
                    <div className="inline-alert inline-alert-success" role="status">
                      <CheckCircle2 size={15} aria-hidden="true" />
                      Profile saved. Resolved defaults refreshed.
                    </div>
                  ) : null}

                  <footer className="drawer-footer">
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={handleReset}
                      disabled={saving}
                    >
                      <RotateCcw size={15} aria-hidden="true" />
                      Reset
                    </button>
                    <button type="submit" className="btn btn-primary" disabled={saving}>
                      {saving ? (
                        <Loader2 size={16} className="spin" aria-hidden="true" />
                      ) : (
                        <Save size={16} aria-hidden="true" />
                      )}
                      {saving ? 'Saving…' : 'Save Profile'}
                    </button>
                  </footer>
                </form>
              </section>
            </>
          ) : (
            <div className="panel-state">Battery profile unavailable.</div>
          )}
        </div>
      </aside>
    </div>
  )
}
