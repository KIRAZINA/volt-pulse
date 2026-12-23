import { useState } from 'react'
import {
  AlertTriangle,
  BellRing,
  CheckCircle2,
  Cpu,
  KeyRound,
  Languages,
  Loader2,
  LogOut,
  Plus,
  Send,
  Shield,
  Trash2,
  WifiOff,
} from 'lucide-react'

import { getErrorMessage, sendTestNotification } from '../../api/client'
import type { Device } from '../../api/types'
import type { HealthState } from '../../lib/health'
import { useI18n } from '../../lib/i18nContext'

interface SettingsPageProps {
  health: HealthState
  backendVersion: string | null
  autoRefresh: boolean
  onToggleAutoRefresh: (enabled: boolean) => void
  selectedDevice: Device | null
  onOpenAddDevice: () => void
  deleteConfirm: boolean
  onRequestDelete: () => void
  onCancelDelete: () => void
  onConfirmDelete: () => void
  deleting: boolean
  hasApiToken: boolean
  onClearApiToken: () => void
}

export function SettingsPage({
  health,
  backendVersion,
  autoRefresh,
  onToggleAutoRefresh,
  selectedDevice,
  onOpenAddDevice,
  deleteConfirm,
  onRequestDelete,
  onCancelDelete,
  onConfirmDelete,
  deleting,
  hasApiToken,
  onClearApiToken,
}: SettingsPageProps) {
  const { t, locale, setLocale } = useI18n()
  const [sendingTest, setSendingTest] = useState(false)
  const [testMessage, setTestMessage] = useState<string | null>(null)
  const [testError, setTestError] = useState<string | null>(null)

  const healthLabel =
    health === 'ok'
      ? t('header.backend.ok')
      : health === 'error'
        ? t('header.backend.error')
        : t('header.backend.checking')

  const handleSendTest = async () => {
    if (sendingTest) {
      return
    }
    setSendingTest(true)
    setTestMessage(null)
    setTestError(null)
    try {
      const result = await sendTestNotification(locale)
      setTestMessage(
        result.sent
          ? t('settings.notifications.sent', { channel: result.channel })
          : t('settings.notifications.notConfirmed'),
      )
    } catch (failure) {
      setTestError(t('settings.notifications.error', { error: getErrorMessage(failure) }))
    } finally {
      setSendingTest(false)
    }
  }

  return (
    <div className="settings-grid">
      <section className="panel settings-card" aria-labelledby="settings-device-title">
        <header className="panel-head">
          <div className="panel-title-group">
            <span className="panel-icon" aria-hidden="true">
              <Cpu size={17} />
            </span>
            <div>
              <h2 id="settings-device-title" className="panel-title">
                {t('settings.device.title')}
              </h2>
              <p className="panel-subtitle">{t('settings.device.subtitle')}</p>
            </div>
          </div>
        </header>
        <div className="settings-card-body">
          {selectedDevice ? (
            <>
              <div className="settings-device-heading">
                <span
                  className={`device-state-dot ${selectedDevice.is_active ? 'active' : 'inactive'}`}
                  aria-hidden="true"
                />
                <strong>{selectedDevice.name}</strong>
              </div>
              <dl className="settings-details">
                <div>
                  <dt>{t('addDevice.provider')}</dt>
                  <dd>{selectedDevice.provider}</dd>
                </div>
                <div>
                  <dt>{t('meta.externalId')}</dt>
                  <dd>
                    <code>{selectedDevice.external_device_id}</code>
                  </dd>
                </div>
                <div>
                  <dt>{t('meta.model')}</dt>
                  <dd>{selectedDevice.model ?? '—'}</dd>
                </div>
                <div>
                  <dt>{t('meta.serial')}</dt>
                  <dd>{selectedDevice.serial_number ?? '—'}</dd>
                </div>
                <div>
                  <dt>{t('meta.active')}</dt>
                  <dd>
                    <span
                      className={`meta-item meta-state ${selectedDevice.is_active ? '' : 'inactive'}`}
                    >
                      {selectedDevice.is_active ? t('meta.active') : t('meta.paused')}
                    </span>
                  </dd>
                </div>
              </dl>
            </>
          ) : (
            <p className="settings-empty">{t('settings.device.none')}</p>
          )}

          {deleteConfirm && selectedDevice ? (
            <div className="settings-confirm" role="alert">
              <AlertTriangle size={18} className="confirm-icon" aria-hidden="true" />
              <div className="confirm-copy">
                <strong>{t('delete.title', { name: selectedDevice.name })}</strong>
                <span>{t('delete.body')}</span>
              </div>
              <div className="confirm-actions">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={onCancelDelete}
                  disabled={deleting}
                >
                  {t('common.cancel')}
                </button>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  onClick={onConfirmDelete}
                  disabled={deleting}
                >
                  {deleting ? (
                    <Loader2 size={14} className="spin" aria-hidden="true" />
                  ) : (
                    <Trash2 size={14} aria-hidden="true" />
                  )}
                  {deleting ? t('delete.deleting') : t('delete.confirm')}
                </button>
              </div>
            </div>
          ) : null}

          <div className="settings-actions">
            <button type="button" className="btn btn-secondary" onClick={onOpenAddDevice}>
              <Plus size={16} aria-hidden="true" />
              {t('header.addDevice')}
            </button>
            <button
              type="button"
              className="btn btn-danger"
              onClick={onRequestDelete}
              disabled={!selectedDevice || deleting || deleteConfirm}
            >
              <Trash2 size={16} aria-hidden="true" />
              {t('settings.device.delete')}
            </button>
          </div>
        </div>
      </section>

      <section className="panel settings-card" aria-labelledby="settings-interface-title">
        <header className="panel-head">
          <div className="panel-title-group">
            <span className="panel-icon" aria-hidden="true">
              <Languages size={17} />
            </span>
            <div>
              <h2 id="settings-interface-title" className="panel-title">
                {t('settings.interface.title')}
              </h2>
              <p className="panel-subtitle">{t('settings.interface.subtitle')}</p>
            </div>
          </div>
        </header>
        <div className="settings-card-body">
          <div className="settings-row">
            <span className="settings-row-label">{t('settings.interface.language')}</span>
            <div className="lang-toggle" role="group" aria-label={t('header.language')}>
              <button
                type="button"
                className={`lang-btn ${locale === 'uk' ? 'lang-btn-active' : ''}`}
                aria-pressed={locale === 'uk'}
                onClick={() => setLocale('uk')}
                title={t('header.language.title')}
              >
                {t('header.language.uk')}
              </button>
              <button
                type="button"
                className={`lang-btn ${locale === 'en' ? 'lang-btn-active' : ''}`}
                aria-pressed={locale === 'en'}
                onClick={() => setLocale('en')}
                title={t('header.language.title')}
              >
                {t('header.language.en')}
              </button>
            </div>
          </div>

          <div className="settings-row">
            <span className="settings-row-label">{t('settings.interface.autoRefresh')}</span>
            <label className="switch-control" title={t('header.autoRefresh.title')}>
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(event) => onToggleAutoRefresh(event.target.checked)}
              />
              <span className="switch-track" aria-hidden="true">
                <span className="switch-thumb" />
              </span>
              <span className="switch-label">
                {t('header.autoRefresh')} {t('header.autoRefresh.interval')}
              </span>
            </label>
          </div>

          <div className="settings-row">
            <span className="settings-row-label">{t('settings.interface.backend')}</span>
            <div className="settings-backend">
              <span
                className={`status-pill status-${health}`}
                role="status"
                aria-live="polite"
                title={t('header.backend.title')}
              >
                {health === 'ok' ? (
                  <CheckCircle2 size={14} aria-hidden="true" />
                ) : health === 'error' ? (
                  <WifiOff size={14} aria-hidden="true" />
                ) : (
                  <Loader2 size={14} className="spin" aria-hidden="true" />
                )}
                {healthLabel}
              </span>
              {backendVersion ? (
                <span className="settings-version">
                  {t('settings.interface.version', { version: backendVersion })}
                </span>
              ) : null}
            </div>
          </div>
        </div>
      </section>

      <section className="panel settings-card" aria-labelledby="settings-notifications-title">
        <header className="panel-head">
          <div className="panel-title-group">
            <span className="panel-icon" aria-hidden="true">
              <BellRing size={17} />
            </span>
            <div>
              <h2 id="settings-notifications-title" className="panel-title">
                {t('settings.notifications.title')}
              </h2>
              <p className="panel-subtitle">{t('settings.notifications.subtitle')}</p>
            </div>
          </div>
        </header>
        <div className="settings-card-body">
          {testError ? (
            <div className="inline-alert inline-alert-error" role="alert">
              <AlertTriangle size={15} aria-hidden="true" />
              {testError}
            </div>
          ) : null}
          {testMessage ? (
            <div className="inline-alert inline-alert-success" role="status">
              <CheckCircle2 size={15} aria-hidden="true" />
              {testMessage}
            </div>
          ) : null}
          <div className="settings-actions">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => void handleSendTest()}
              disabled={sendingTest}
            >
              {sendingTest ? (
                <Loader2 size={15} className="spin" aria-hidden="true" />
              ) : (
                <Send size={15} aria-hidden="true" />
              )}
              {sendingTest
                ? t('settings.notifications.sending')
                : t('settings.notifications.send')}
            </button>
          </div>
        </div>
      </section>

      <section className="panel settings-card" aria-labelledby="settings-security-title">
        <header className="panel-head">
          <div className="panel-title-group">
            <span className="panel-icon" aria-hidden="true">
              <Shield size={17} />
            </span>
            <div>
              <h2 id="settings-security-title" className="panel-title">
                {t('settings.security.title')}
              </h2>
              <p className="panel-subtitle">{t('settings.security.subtitle')}</p>
            </div>
          </div>
        </header>
        <div className="settings-card-body">
          <div className="settings-security-status">
            <span className="panel-icon" aria-hidden="true">
              <KeyRound size={16} />
            </span>
            <span>{hasApiToken ? t('settings.security.stored') : t('settings.security.missing')}</span>
          </div>
          <div className="settings-actions">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onClearApiToken}
              disabled={!hasApiToken}
              title={t('header.logout.title')}
            >
              <LogOut size={15} aria-hidden="true" />
              {t('header.logout')}
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}
