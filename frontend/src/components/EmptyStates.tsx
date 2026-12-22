import { Activity, BatteryCharging, Loader2, Plus, Radio, Server, Zap } from 'lucide-react'

import { useI18n } from '../lib/i18nContext'

interface OnboardingEmptyStateProps {
  onAddMock: () => void
  adding: boolean
  error: string | null
  onOpenAddDevice: () => void
}

export function OnboardingEmptyState({
  onAddMock,
  adding,
  error,
  onOpenAddDevice,
}: OnboardingEmptyStateProps) {
  const { t } = useI18n()
  return (
    <section className="empty-card onboarding-card" aria-labelledby="onboarding-title">
      <div className="empty-illustration" aria-hidden="true">
        <span className="empty-orbit empty-orbit-one" />
        <span className="empty-orbit empty-orbit-two" />
        <span className="empty-icon">
          <Zap size={30} strokeWidth={2.2} />
        </span>
      </div>
      <p className="eyebrow">{t('empty.onboarding.eyebrow')}</p>
      <h2 id="onboarding-title" className="empty-title">
        {t('empty.onboarding.title')}
      </h2>
      <p className="empty-copy">{t('empty.onboarding.copy')}</p>

      <div className="onboarding-steps">
        <div className="onboarding-step">
          <span className="step-icon" aria-hidden="true">
            <Server size={16} />
          </span>
          <div>
            <strong>{t('empty.onboarding.step1.title')}</strong>
            <span>{t('empty.onboarding.step1.body')}</span>
          </div>
        </div>
        <div className="onboarding-step">
          <span className="step-icon" aria-hidden="true">
            <Radio size={16} />
          </span>
          <div>
            <strong>{t('empty.onboarding.step2.title')}</strong>
            <span>{t('empty.onboarding.step2.body')}</span>
          </div>
        </div>
        <div className="onboarding-step">
          <span className="step-icon" aria-hidden="true">
            <Activity size={16} />
          </span>
          <div>
            <strong>{t('empty.onboarding.step3.title')}</strong>
            <span>{t('empty.onboarding.step3.body')}</span>
          </div>
        </div>
      </div>

      {error ? (
        <div className="inline-alert inline-alert-error" role="alert">
          {error}
        </div>
      ) : null}

      <div className="empty-actions">
        <button
          type="button"
          className="btn btn-primary btn-lg"
          onClick={onAddMock}
          disabled={adding}
        >
          {adding ? (
            <Loader2 size={18} className="spin" aria-hidden="true" />
          ) : (
            <Plus size={18} aria-hidden="true" />
          )}
          {adding ? t('empty.onboarding.addingMock') : t('empty.onboarding.addMock')}
        </button>
        <button type="button" className="btn btn-secondary btn-lg" onClick={onOpenAddDevice}>
          <Server size={18} aria-hidden="true" />
          {t('empty.onboarding.customize')}
        </button>
      </div>
    </section>
  )
}

interface NoTelemetryEmptyStateProps {
  deviceName: string
  onPoll: () => void
  polling: boolean
  error: string | null
}

export function NoTelemetryEmptyState({
  deviceName,
  onPoll,
  polling,
  error,
}: NoTelemetryEmptyStateProps) {
  const { t } = useI18n()
  return (
    <section className="empty-card no-telemetry-card" aria-labelledby="no-telemetry-title">
      <div className="empty-illustration compact" aria-hidden="true">
        <span className="empty-icon">
          <BatteryCharging size={28} strokeWidth={2.1} />
        </span>
      </div>
      <p className="eyebrow">{t('empty.noTelemetry.eyebrow')}</p>
      <h2 id="no-telemetry-title" className="empty-title">
        {t('empty.noTelemetry.title', { device: deviceName })}
      </h2>
      <p className="empty-copy">{t('empty.noTelemetry.copy')}</p>

      {error ? (
        <div className="inline-alert inline-alert-error" role="alert">
          {error}
        </div>
      ) : null}

      <div className="empty-actions">
        <button
          type="button"
          className="btn btn-primary btn-lg"
          onClick={onPoll}
          disabled={polling}
        >
          {polling ? (
            <Loader2 size={18} className="spin" aria-hidden="true" />
          ) : (
            <BatteryCharging size={18} aria-hidden="true" />
          )}
          {polling ? t('empty.noTelemetry.polling') : t('empty.noTelemetry.poll')}
        </button>
      </div>
      <p className="empty-footnote">{t('empty.noTelemetry.footnote')}</p>
    </section>
  )
}
