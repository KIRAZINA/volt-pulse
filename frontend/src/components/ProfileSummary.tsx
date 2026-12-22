import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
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
import { useI18n } from '../lib/i18nContext'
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
  const { t, locale } = useI18n()
  const [calibrateOpen, setCalibrateOpen] = useState(false)
  const [recalculating, setRecalculating] = useState(false)
  const [recalcMessage, setRecalcMessage] = useState<string | null>(null)
  const [recalcError, setRecalcError] = useState<string | null>(null)
  const [expanded, setExpanded] = useState(false)

  const profileDeviceId = profile?.device_id

  useEffect(() => {
    setCalibrateOpen(false)
    setRecalculating(false)
    setRecalcMessage(null)
    setRecalcError(null)
    setExpanded(false)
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
        setRecalcMessage(t('profile.recalc.none'))
      } else {
        setRecalcMessage(
          t('profile.recalc.done', {
            count: result.updated_count,
            noun:
              result.updated_count === 1 ? t('profile.recalc.sample') : t('profile.recalc.samples'),
          }),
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
                {t('profile.title')}
              </h2>
              <p className="panel-subtitle">{t('profile.subtitle')}</p>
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
              {recalculating ? t('profile.recalculating') : t('profile.recalculate')}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setCalibrateOpen(true)}
              disabled={!profile && loading}
            >
              <Gauge size={14} aria-hidden="true" />
              {t('profile.calibrate')}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onEdit}
              disabled={!profile && loading}
            >
              <Settings2 size={14} aria-hidden="true" />
              {t('profile.edit')}
            </button>
          </div>
        </header>

        {loading && !profile ? (
          <div className="panel-state">
            <span className="panel-state-icon" aria-hidden="true">
              <Loader2 size={20} className="spin" />
            </span>
            <strong>{t('profile.loading')}</strong>
          </div>
        ) : error && !profile ? (
          <div className="panel-state panel-state-error">
            <p>{error}</p>
            <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
              {t('common.retry')}
            </button>
          </div>
        ) : profile ? (
          <div className="profile-summary-body">
            {profile.observed_voltage_source === 'placeholder' ? (
              <div className="source-note source-placeholder">
                <Info size={16} aria-hidden="true" />
                <p>
                  {t('profile.placeholder', {
                    voltage: formatNumber(profile.observed_voltage_used, 1, '—', locale),
                  })}
                </p>
              </div>
            ) : (
              <div className="source-note source-live">
                <CheckCircle2 size={16} aria-hidden="true" />
                <p>
                  {t('profile.resolvedFrom', {
                    voltage: formatNumber(profile.observed_voltage_used, 1, '—', locale),
                  })}
                </p>
              </div>
            )}

            <button
              type="button"
              className="profile-expand-toggle"
              aria-expanded={expanded}
              onClick={() => setExpanded((value) => !value)}
            >
              <ChevronDown
                size={15}
                aria-hidden="true"
                className={expanded ? 'chevron-open' : undefined}
              />
              {t('profile.label.chemistry')}: {chemistryLabel(profile.resolved.chemistry, locale)} ·{' '}
              {profile.resolved.nominal_voltage} {locale === 'uk' ? 'В' : 'V'} ·{' '}
              {formatNumber(profile.resolved.capacity_ah, 0, '—', locale)}{' '}
              {locale === 'uk' ? 'А·год' : 'Ah'}
            </button>

            <dl className={`resolved-grid ${expanded ? '' : 'resolved-grid-collapsed'}`}>
              <div className="resolved-item">
                <dt className="resolved-label">{t('profile.label.chemistry')}</dt>
                <dd className="resolved-value">
                  {chemistryLabel(profile.resolved.chemistry, locale)}
                  {profile.chemistry === 'auto' ? (
                    <span className="resolved-tag">{t('profile.tag.auto')}</span>
                  ) : (
                    <span className="resolved-tag override">{t('profile.tag.override')}</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">{t('profile.label.nominalVoltage')}</dt>
                <dd className="resolved-value">
                  {profile.resolved.nominal_voltage} {locale === 'uk' ? 'В' : 'V'}
                  {profile.nominal_voltage === null ? (
                    <span className="resolved-tag">{t('profile.tag.auto')}</span>
                  ) : (
                    <span className="resolved-tag override">{t('profile.tag.override')}</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">{t('profile.label.capacity')}</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.capacity_ah, 1, '—', locale)}{' '}
                  {locale === 'uk' ? 'А·год' : 'Ah'}
                  {profile.capacity_ah === null ? (
                    <span className="resolved-tag">{t('profile.tag.default')}</span>
                  ) : (
                    <span className="resolved-tag override">{t('profile.tag.override')}</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">{t('profile.label.fullCharge')}</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.full_charge_voltage, 2, '—', locale)}{' '}
                  {locale === 'uk' ? 'В' : 'V'}
                  {profile.full_charge_voltage === null ? (
                    <span className="resolved-tag">{t('profile.tag.default')}</span>
                  ) : (
                    <span className="resolved-tag override">{t('profile.tag.override')}</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">{t('profile.label.cutoff')}</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.cutoff_voltage, 2, '—', locale)}{' '}
                  {locale === 'uk' ? 'В' : 'V'}
                  {profile.cutoff_voltage === null ? (
                    <span className="resolved-tag">{t('profile.tag.default')}</span>
                  ) : (
                    <span className="resolved-tag override">{t('profile.tag.override')}</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">{t('profile.label.efficiency')}</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.charge_efficiency, 2, '—', locale)}
                  {profile.charge_efficiency === null ? (
                    <span className="resolved-tag">{t('profile.tag.default')}</span>
                  ) : (
                    <span className="resolved-tag override">{t('profile.tag.override')}</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">{t('profile.label.tailCurrent')}</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.tail_current_amps, 2, '—', locale)}{' '}
                  {locale === 'uk' ? 'А' : 'A'}
                  {profile.tail_current_amps === null ? (
                    <span className="resolved-tag">{t('profile.tag.default')}</span>
                  ) : (
                    <span className="resolved-tag override">{t('profile.tag.override')}</span>
                  )}
                </dd>
              </div>
              <div className="resolved-item">
                <dt className="resolved-label">{t('profile.label.internalResistance')}</dt>
                <dd className="resolved-value">
                  {formatNumber(profile.resolved.internal_resistance_ohms, 4, '—', locale)}{' '}
                  {locale === 'uk' ? 'Ом' : 'Ω'}
                  {profile.internal_resistance_ohms === null ? (
                    <span className="resolved-tag">{t('profile.tag.default')}</span>
                  ) : (
                    <span className="resolved-tag override">{t('profile.tag.override')}</span>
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
              {t('profile.updated', { time: formatTimestamp(profile.updated_at, locale) })}
            </p>
          </div>
        ) : (
          <div className="panel-state">{t('profile.unavailable')}</div>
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
