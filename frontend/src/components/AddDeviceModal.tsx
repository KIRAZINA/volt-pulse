import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Loader2, Server, X } from 'lucide-react'

import { getErrorMessage } from '../api/client'
import type { Device, DeviceCreate } from '../api/types'
import { type MessageKey } from '../lib/i18n'
import { useI18n } from '../lib/i18nContext'

interface AddDeviceModalProps {
  onClose: () => void
  onCreate: (payload: DeviceCreate) => Promise<Device>
}

const PROVIDERS: ReadonlyArray<{
  value: 'mock' | 'smartess'
  hintKey: MessageKey
}> = [
  { value: 'mock', hintKey: 'addDevice.provider.mock.hint' },
  { value: 'smartess', hintKey: 'addDevice.provider.smartess.hint' },
]

type ProviderValue = (typeof PROVIDERS)[number]['value']

function parseProvider(value: string): ProviderValue {
  return value === 'smartess' ? 'smartess' : 'mock'
}

export function AddDeviceModal({ onClose, onCreate }: AddDeviceModalProps) {
  const { t } = useI18n()
  const [provider, setProvider] = useState<ProviderValue>('mock')
  const [name, setName] = useState('')
  const [externalDeviceId, setExternalDeviceId] = useState('')
  const [model, setModel] = useState('')
  const [serialNumber, setSerialNumber] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !submitting) {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose, submitting])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (submitting) {
      return
    }
    const trimmedName = name.trim()
    const trimmedExternalId = externalDeviceId.trim()
    if (!trimmedName || !trimmedExternalId) {
      setError(t('addDevice.error.required'))
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await onCreate({
        provider,
        external_device_id: trimmedExternalId,
        name: trimmedName,
        model: model.trim() ? model.trim() : null,
        serial_number: serialNumber.trim() ? serialNumber.trim() : null,
      })
      onClose()
    } catch (createError) {
      setError(getErrorMessage(createError))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !submitting) {
          onClose()
        }
      }}
    >
      <section
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="add-device-title"
      >
        <header className="modal-header">
          <div className="modal-title-wrap">
            <span className="modal-icon" aria-hidden="true">
              <Server size={18} />
            </span>
            <div>
              <h2 id="add-device-title" className="modal-title">
                {t('addDevice.title')}
              </h2>
              <p className="modal-subtitle">{t('addDevice.subtitle')}</p>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            disabled={submitting}
            aria-label={t('addDevice.close.aria')}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <form className="modal-form" onSubmit={(event) => void handleSubmit(event)}>
          <div className="form-field">
            <label htmlFor="device-provider">{t('addDevice.provider')}</label>
            <span className="select-shell">
              <select
                id="device-provider"
                className="select-input"
                value={provider}
                onChange={(event) => setProvider(parseProvider(event.target.value))}
                disabled={submitting}
              >
                {PROVIDERS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.value}
                  </option>
                ))}
              </select>
            </span>
            <span className="field-hint">
              {t(PROVIDERS.find((option) => option.value === provider)?.hintKey ?? 'addDevice.provider.mock.hint')}
            </span>
          </div>

          <div className="form-field">
            <label htmlFor="device-name">{t('addDevice.name')}</label>
            <input
              id="device-name"
              className="text-input"
              type="text"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder={t('addDevice.namePlaceholder')}
              maxLength={128}
              autoFocus
              required
              disabled={submitting}
            />
          </div>

          <div className="form-field">
            <label htmlFor="device-external-id">{t('addDevice.externalId')}</label>
            <input
              id="device-external-id"
              className="text-input mono-input"
              type="text"
              value={externalDeviceId}
              onChange={(event) => setExternalDeviceId(event.target.value)}
              placeholder={
                provider === 'smartess' ? 'pn=PN-001|sn=SN-001|dc=DC-001|addr=1' : 'mock-inverter-001'
              }
              maxLength={128}
              required
              disabled={submitting}
            />
            <span className="field-hint">
              {provider === 'smartess'
                ? t('addDevice.externalId.smartessHint')
                : t('addDevice.externalId.mockHint')}
            </span>
          </div>

          <div className="form-grid-two">
            <div className="form-field">
              <label htmlFor="device-model">
                {t('addDevice.model')} <span className="optional-tag">{t('common.optional')}</span>
              </label>
              <input
                id="device-model"
                className="text-input"
                type="text"
                value={model}
                onChange={(event) => setModel(event.target.value)}
                placeholder={
                  provider === 'smartess'
                    ? t('addDevice.model.smartessPlaceholder')
                    : t('addDevice.model.mockPlaceholder')
                }
                maxLength={128}
                disabled={submitting}
              />
            </div>
            <div className="form-field">
              <label htmlFor="device-serial">
                {t('addDevice.serial')} <span className="optional-tag">{t('common.optional')}</span>
              </label>
              <input
                id="device-serial"
                className="text-input"
                type="text"
                value={serialNumber}
                onChange={(event) => setSerialNumber(event.target.value)}
                placeholder={
                  provider === 'smartess'
                    ? t('addDevice.serial.smartessPlaceholder')
                    : t('addDevice.serial.mockPlaceholder')
                }
                maxLength={128}
                disabled={submitting}
              />
            </div>
          </div>

          {error ? (
            <div className="inline-alert inline-alert-error" role="alert">
              {error}
            </div>
          ) : null}

          <footer className="modal-footer">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onClose}
              disabled={submitting}
            >
              {t('common.cancel')}
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? (
                <Loader2 size={16} className="spin" aria-hidden="true" />
              ) : (
                <Server size={16} aria-hidden="true" />
              )}
              {submitting ? t('addDevice.adding') : t('addDevice.add')}
            </button>
          </footer>
        </form>
      </section>
    </div>
  )
}
