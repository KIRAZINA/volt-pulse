import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Loader2, Server, X } from 'lucide-react'

import { getErrorMessage } from '../api/client'
import type { Device, DeviceCreate } from '../api/types'

interface AddDeviceModalProps {
  onClose: () => void
  onCreate: (payload: DeviceCreate) => Promise<Device>
}

const PROVIDERS = [
  { value: 'mock', label: 'mock', hint: 'The built-in deterministic simulator. Provider names are case-insensitive.' },
  {
    value: 'smartess',
    label: 'smartess',
    hint: 'Polls real inverter telemetry from the SmartESS cloud. Credentials come from the backend .env (SMARTESS_USERNAME / SMARTESS_PASSWORD).',
  },
] as const

type ProviderValue = (typeof PROVIDERS)[number]['value']

function parseProvider(value: string): ProviderValue {
  return value === 'smartess' ? 'smartess' : 'mock'
}

export function AddDeviceModal({ onClose, onCreate }: AddDeviceModalProps) {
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
      setError('Device name and external device ID are required.')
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
                Add Device
              </h2>
              <p className="modal-subtitle">Register an inverter with a supported provider.</p>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close add device dialog"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <form className="modal-form" onSubmit={(event) => void handleSubmit(event)}>
          <div className="form-field">
            <label htmlFor="device-provider">Provider</label>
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
                    {option.label}
                  </option>
                ))}
              </select>
            </span>
            <span className="field-hint">
              {PROVIDERS.find((option) => option.value === provider)?.hint}
            </span>
          </div>

          <div className="form-field">
            <label htmlFor="device-name">Name</label>
            <input
              id="device-name"
              className="text-input"
              type="text"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Garage Inverter"
              maxLength={128}
              autoFocus
              required
              disabled={submitting}
            />
          </div>

          <div className="form-field">
            <label htmlFor="device-external-id">External device ID</label>
            <input
              id="device-external-id"
              className="text-input mono-input"
              type="text"
              value={externalDeviceId}
              onChange={(event) => setExternalDeviceId(event.target.value)}
              placeholder={
                provider === 'smartess'
                  ? 'pn=PN-001|sn=SN-001|dc=DC-001|addr=1'
                  : 'mock-inverter-001'
              }
              maxLength={128}
              required
              disabled={submitting}
            />
            <span className="field-hint">
              {provider === 'smartess'
                ? 'Composed vendor identifiers (pn, sn, dc, addr). Duplicate IDs are rejected with HTTP 409.'
                : 'Unique per provider; duplicates are rejected by the API with HTTP 409.'}
            </span>
          </div>

          <div className="form-grid-two">
            <div className="form-field">
              <label htmlFor="device-model">
                Model <span className="optional-tag">optional</span>
              </label>
              <input
                id="device-model"
                className="text-input"
                type="text"
                value={model}
                onChange={(event) => setModel(event.target.value)}
                placeholder={provider === 'smartess' ? 'SmartESS Inverter' : 'VP-MOCK-48'}
                maxLength={128}
                disabled={submitting}
              />
            </div>
            <div className="form-field">
              <label htmlFor="device-serial">
                Serial number <span className="optional-tag">optional</span>
              </label>
              <input
                id="device-serial"
                className="text-input"
                type="text"
                value={serialNumber}
                onChange={(event) => setSerialNumber(event.target.value)}
                placeholder={provider === 'smartess' ? 'SN-001' : 'MOCK-0001'}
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
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? (
                <Loader2 size={16} className="spin" aria-hidden="true" />
              ) : (
                <Server size={16} aria-hidden="true" />
              )}
              {submitting ? 'Adding…' : 'Add Device'}
            </button>
          </footer>
        </form>
      </section>
    </div>
  )
}
