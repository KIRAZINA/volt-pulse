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
import { type MessageKey } from '../lib/i18n'
import { useI18n } from '../lib/i18nContext'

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

type FieldErrors = Partial<Record<NumericField, MessageKey>>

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
      profile.nominal_voltage === null
        ? ''
        : (String(profile.nominal_voltage) as NominalVoltageInput),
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
  hasFormError: boolean
}

function validateForm(form: ProfileFormState): ValidationResult {
  const fieldErrors: FieldErrors = {}

  const capacity = parseOptionalNumber(form.capacityAh)
  const fullCharge = parseOptionalNumber(form.fullChargeVoltage)
  const cutoff = parseOptionalNumber(form.cutoffVoltage)
  const efficiency = parseOptionalNumber(form.chargeEfficiency)
  const tailCurrent = parseOptionalNumber(form.tailCurrentAmps)
  const internalResistance = parseOptionalNumber(form.internalResistanceOhms)

  if (capacity === 'invalid') {
    fieldErrors.capacityAh = 'drawer.error.capacity'
  } else if (capacity !== null && capacity <= 0) {
    fieldErrors.capacityAh = 'drawer.error.capacityPositive'
  }

  if (fullCharge === 'invalid') {
    fieldErrors.fullChargeVoltage = 'drawer.error.fullCharge'
  } else if (fullCharge !== null && fullCharge <= 0) {
    fieldErrors.fullChargeVoltage = 'drawer.error.fullChargePositive'
  }

  if (cutoff === 'invalid') {
    fieldErrors.cutoffVoltage = 'drawer.error.cutoff'
  } else if (cutoff !== null && cutoff <= 0) {
    fieldErrors.cutoffVoltage = 'drawer.error.cutoffPositive'
  }

  if (typeof fullCharge === 'number' && typeof cutoff === 'number' && fullCharge <= cutoff) {
    fieldErrors.fullChargeVoltage = 'drawer.error.fullChargeVsCutoff'
  }

  if (efficiency === 'invalid') {
    fieldErrors.chargeEfficiency = 'drawer.error.efficiency'
  } else if (efficiency !== null && (efficiency < 0.5 || efficiency > 1)) {
    fieldErrors.chargeEfficiency = 'drawer.error.efficiencyRange'
  }

  if (tailCurrent === 'invalid') {
    fieldErrors.tailCurrentAmps = 'drawer.error.tailCurrent'
  } else if (tailCurrent !== null && tailCurrent < 0) {
    fieldErrors.tailCurrentAmps = 'drawer.error.tailCurrentRange'
  }

  if (internalResistance === 'invalid') {
    fieldErrors.internalResistanceOhms = 'drawer.error.ir'
  } else if (internalResistance !== null && (internalResistance < 0 || internalResistance > 10)) {
    fieldErrors.internalResistanceOhms = 'drawer.error.irRange'
  }

  if (Object.keys(fieldErrors).length > 0) {
    return { payload: null, fieldErrors, hasFormError: true }
  }

  return {
    payload: {
      chemistry: form.chemistry,
      nominal_voltage: nominalVoltageFromInput(form.nominalVoltage),
      capacity_ah: typeof capacity === 'number' ? capacity : null,
      full_charge_voltage: typeof fullCharge === 'number' ? fullCharge : null,
      cutoff_voltage: typeof cutoff === 'number' ? cutoff : null,
      charge_efficiency: typeof efficiency === 'number' ? efficiency : null,
      tail_current_amps: typeof tailCurrent === 'number' ? tailCurrent : null,
      internal_resistance_ohms: typeof internalResistance === 'number' ? internalResistance : null,
    },
    fieldErrors,
    hasFormError: false,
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
  const { t, locale } = useI18n()
  const [form, setForm] = useState<ProfileFormState>(() =>
    profile ? formFromProfile(profile) : EMPTY_FORM,
  )
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [formError, setFormError] = useState<boolean>(false)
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
      setFormError(false)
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

  const updateField = <K extends keyof ProfileFormState>(key: K, value: ProfileFormState[K]) => {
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
    setFormError(false)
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
    setFormError(validation.hasFormError)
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

  const voltUnit = locale === 'uk' ? 'В' : 'V'
  const ampUnit = locale === 'uk' ? 'А' : 'A'
  const ohmUnit = locale === 'uk' ? 'Ом' : 'Ω'
  const ahUnit = locale === 'uk' ? 'А·год' : 'Ah'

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
                {t('drawer.title')}
              </h2>
              <p className="modal-subtitle">{t('drawer.subtitle', { device: device.name })}</p>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            disabled={saving}
            aria-label={t('drawer.close.aria')}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <div className="drawer-body">
          {loading && !profile ? (
            <div className="drawer-loading">
              <Loader2 size={20} className="spin" aria-hidden="true" />
              {t('profile.loading')}
            </div>
          ) : error && !profile ? (
            <div className="panel-state panel-state-error">
              <p>{error}</p>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
                {t('common.retry')}
              </button>
            </div>
          ) : profile ? (
            <>
              <section className="resolved-section" aria-labelledby="resolved-title">
                <div className="section-heading-row">
                  <div>
                    <h3 id="resolved-title" className="section-title">
                      {t('drawer.resolved.title')}
                    </h3>
                    <p className="section-subtitle">{t('drawer.resolved.subtitle')}</p>
                  </div>
                  <span className="resolved-updated">
                    {t('drawer.resolved.updated', {
                      time: formatTimestamp(profile.updated_at, locale),
                    })}
                  </span>
                </div>

                {profile.observed_voltage_source === 'placeholder' ? (
                  <div className="source-note source-placeholder">
                    <Info size={16} aria-hidden="true" />
                    <p>
                      {t('drawer.placeholder', {
                        voltage: formatNumber(profile.observed_voltage_used, 1, '—', locale),
                      })}
                    </p>
                  </div>
                ) : (
                  <div className="source-note source-live">
                    <CheckCircle2 size={16} aria-hidden="true" />
                    <p>
                      {t('drawer.live', {
                        voltage: formatNumber(profile.observed_voltage_used, 1, '—', locale),
                      })}
                    </p>
                  </div>
                )}

                <div className="resolved-grid">
                  <div className="resolved-item">
                    <span className="resolved-label">{t('profile.label.chemistry')}</span>
                    <strong className="resolved-value">
                      {chemistryLabel(profile.resolved.chemistry, locale)}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">{t('profile.label.nominalVoltage')}</span>
                    <strong className="resolved-value">
                      {profile.resolved.nominal_voltage} {voltUnit}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">{t('profile.label.capacity')}</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.capacity_ah, 1, '—', locale)} {ahUnit}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">{t('profile.label.fullCharge')}</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.full_charge_voltage, 2, '—', locale)}{' '}
                      {voltUnit}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">{t('profile.label.cutoff')}</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.cutoff_voltage, 2, '—', locale)} {voltUnit}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">{t('profile.label.efficiency')}</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.charge_efficiency, 2, '—', locale)}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">{t('profile.label.tailCurrent')}</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.tail_current_amps, 2, '—', locale)} {ampUnit}
                    </strong>
                  </div>
                  <div className="resolved-item">
                    <span className="resolved-label">{t('profile.label.internalResistance')}</span>
                    <strong className="resolved-value">
                      {formatNumber(profile.resolved.internal_resistance_ohms, 4, '—', locale)}{' '}
                      {ohmUnit}
                    </strong>
                  </div>
                </div>
              </section>

              <section className="overrides-section" aria-labelledby="overrides-title">
                <div className="section-heading-row">
                  <div>
                    <h3 id="overrides-title" className="section-title">
                      {t('drawer.overrides.title')}
                    </h3>
                    <p className="section-subtitle">{t('drawer.overrides.subtitle')}</p>
                  </div>
                </div>

                {error ? (
                  <div className="inline-alert inline-alert-error" role="alert">
                    {error}
                    <button type="button" className="link-btn" onClick={onRetry}>
                      {t('common.retry')}
                    </button>
                  </div>
                ) : null}

                <form
                  className="profile-form"
                  onSubmit={(event) => void handleSubmit(event)}
                  noValidate
                >
                  <div className="form-grid-two">
                    <div className="form-field">
                      <label htmlFor="profile-chemistry">{t('drawer.chemistry')}</label>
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
                          <option value="auto">{t('drawer.chemistry.auto')}</option>
                          <option value="lifepo4">{t('drawer.chemistry.lifepo4')}</option>
                          <option value="agm">{t('drawer.chemistry.agm')}</option>
                          <option value="gel">{t('drawer.chemistry.gel')}</option>
                          <option value="li_ion">{t('drawer.chemistry.liIon')}</option>
                        </select>
                      </span>
                    </div>

                    <div className="form-field">
                      <label htmlFor="profile-nominal-voltage">{t('drawer.nominalVoltage')}</label>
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
                          <option value="">{t('drawer.nominalVoltage.auto')}</option>
                          <option value="12">12 {voltUnit}</option>
                          <option value="24">24 {voltUnit}</option>
                          <option value="48">48 {voltUnit}</option>
                        </select>
                      </span>
                      <span className="field-hint">
                        {t('drawer.resolved', {
                          value: `${profile.resolved.nominal_voltage} ${voltUnit}`,
                        })}
                      </span>
                    </div>
                  </div>

                  <div className="form-grid-two">
                    <div className="form-field">
                      <label htmlFor="profile-capacity">{t('drawer.capacity')}</label>
                      <input
                        id="profile-capacity"
                        className={`text-input ${fieldErrors.capacityAh ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0.01"
                        step="any"
                        value={form.capacityAh}
                        onChange={(event) => updateField('capacityAh', event.target.value)}
                        placeholder={t('drawer.capacity.placeholder', {
                          value: formatNumber(profile.resolved.capacity_ah, 1, '—', locale),
                        })}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.capacityAh)}
                      />
                      {fieldErrors.capacityAh ? (
                        <span className="field-error">{t(fieldErrors.capacityAh)}</span>
                      ) : (
                        <span className="field-hint">{t('drawer.capacity.hint')}</span>
                      )}
                    </div>

                    <div className="form-field">
                      <label htmlFor="profile-efficiency">{t('drawer.efficiency')}</label>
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
                        placeholder={t('drawer.efficiency.placeholder', {
                          value: formatNumber(profile.resolved.charge_efficiency, 2, '—', locale),
                        })}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.chargeEfficiency)}
                      />
                      {fieldErrors.chargeEfficiency ? (
                        <span className="field-error">{t(fieldErrors.chargeEfficiency)}</span>
                      ) : (
                        <span className="field-hint">{t('drawer.efficiency.hint')}</span>
                      )}
                    </div>
                  </div>

                  <div className="form-grid-two">
                    <div className="form-field">
                      <label htmlFor="profile-full-charge">{t('drawer.fullCharge')}</label>
                      <input
                        id="profile-full-charge"
                        className={`text-input ${fieldErrors.fullChargeVoltage ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0.01"
                        step="0.01"
                        value={form.fullChargeVoltage}
                        onChange={(event) => updateField('fullChargeVoltage', event.target.value)}
                        placeholder={t('drawer.fullCharge.placeholder', {
                          value: formatNumber(
                            profile.resolved.full_charge_voltage,
                            2,
                            '—',
                            locale,
                          ),
                        })}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.fullChargeVoltage)}
                      />
                      {fieldErrors.fullChargeVoltage ? (
                        <span className="field-error">{t(fieldErrors.fullChargeVoltage)}</span>
                      ) : (
                        <span className="field-hint">{t('drawer.fullCharge.hint')}</span>
                      )}
                    </div>

                    <div className="form-field">
                      <label htmlFor="profile-cutoff">{t('drawer.cutoff')}</label>
                      <input
                        id="profile-cutoff"
                        className={`text-input ${fieldErrors.cutoffVoltage ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0.01"
                        step="0.01"
                        value={form.cutoffVoltage}
                        onChange={(event) => updateField('cutoffVoltage', event.target.value)}
                        placeholder={t('drawer.cutoff.placeholder', {
                          value: formatNumber(profile.resolved.cutoff_voltage, 2, '—', locale),
                        })}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.cutoffVoltage)}
                      />
                      {fieldErrors.cutoffVoltage ? (
                        <span className="field-error">{t(fieldErrors.cutoffVoltage)}</span>
                      ) : (
                        <span className="field-hint">{t('drawer.cutoff.hint')}</span>
                      )}
                    </div>
                  </div>

                  <div className="form-grid-two">
                    <div className="form-field">
                      <label htmlFor="profile-tail-current">{t('drawer.tailCurrent')}</label>
                      <input
                        id="profile-tail-current"
                        className={`text-input ${fieldErrors.tailCurrentAmps ? 'input-invalid' : ''}`}
                        type="number"
                        inputMode="decimal"
                        min="0"
                        step="0.1"
                        value={form.tailCurrentAmps}
                        onChange={(event) => updateField('tailCurrentAmps', event.target.value)}
                        placeholder={t('drawer.tailCurrent.placeholder', {
                          value: formatNumber(profile.resolved.tail_current_amps, 2, '—', locale),
                        })}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.tailCurrentAmps)}
                      />
                      {fieldErrors.tailCurrentAmps ? (
                        <span className="field-error">{t(fieldErrors.tailCurrentAmps)}</span>
                      ) : (
                        <span className="field-hint">{t('drawer.tailCurrent.hint')}</span>
                      )}
                    </div>

                    <div className="form-field">
                      <label htmlFor="profile-internal-resistance">{t('drawer.ir')}</label>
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
                        placeholder={t('drawer.ir.placeholder', {
                          value: formatNumber(
                            profile.resolved.internal_resistance_ohms,
                            4,
                            '—',
                            locale,
                          ),
                        })}
                        disabled={saving}
                        aria-invalid={Boolean(fieldErrors.internalResistanceOhms)}
                      />
                      {fieldErrors.internalResistanceOhms ? (
                        <span className="field-error">{t(fieldErrors.internalResistanceOhms)}</span>
                      ) : (
                        <span className="field-hint">{t('drawer.ir.hint')}</span>
                      )}
                    </div>
                  </div>

                  {formError ? (
                    <div className="inline-alert inline-alert-error" role="alert">
                      <AlertTriangle size={15} aria-hidden="true" />
                      {t('drawer.error.fixFields')}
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
                      {t('drawer.saved')}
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
                      {t('drawer.reset')}
                    </button>
                    <button type="submit" className="btn btn-primary" disabled={saving}>
                      {saving ? (
                        <Loader2 size={16} className="spin" aria-hidden="true" />
                      ) : (
                        <Save size={16} aria-hidden="true" />
                      )}
                      {saving ? t('drawer.saving') : t('drawer.save')}
                    </button>
                  </footer>
                </form>
              </section>
            </>
          ) : (
            <div className="panel-state">{t('profile.unavailable')}</div>
          )}
        </div>
      </aside>
    </div>
  )
}
