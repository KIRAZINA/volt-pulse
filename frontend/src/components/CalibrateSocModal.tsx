import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { AlertTriangle, Gauge, Loader2, X } from 'lucide-react'

import { getErrorMessage } from '../api/client'

interface CalibrateSocModalProps {
  currentSoc: number | null
  onClose: () => void
  onCalibrate: (socPercent: number, note?: string) => Promise<void>
}

function initialSocInput(currentSoc: number | null): string {
  if (currentSoc === null || !Number.isFinite(currentSoc)) {
    return ''
  }
  return String(Math.round(currentSoc * 10) / 10)
}

export function CalibrateSocModal({
  currentSoc,
  onClose,
  onCalibrate,
}: CalibrateSocModalProps) {
  const [socInput, setSocInput] = useState<string>(() => initialSocInput(currentSoc))
  const [note, setNote] = useState('')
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
    const trimmed = socInput.trim()
    if (!trimmed) {
      setError('Enter a state of charge between 0 and 100%.')
      return
    }
    const parsed = Number(trimmed)
    if (!Number.isFinite(parsed)) {
      setError('State of charge must be a valid number.')
      return
    }
    if (parsed < 0 || parsed > 100) {
      setError('State of charge must be between 0 and 100%.')
      return
    }
    const trimmedNote = note.trim()
    setSubmitting(true)
    setError(null)
    try {
      await onCalibrate(parsed, trimmedNote ? trimmedNote : undefined)
      onClose()
    } catch (failure) {
      setError(getErrorMessage(failure))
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
        aria-labelledby="calibrate-soc-title"
      >
        <header className="modal-header">
          <div className="modal-title-wrap">
            <span className="modal-icon" aria-hidden="true">
              <Gauge size={18} />
            </span>
            <div>
              <h2 id="calibrate-soc-title" className="modal-title">
                Calibrate SoC
              </h2>
              <p className="modal-subtitle">
                Anchor the latest telemetry sample at a known state of charge.
              </p>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close calibrate SoC dialog"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <form className="modal-form" onSubmit={(event) => void handleSubmit(event)} noValidate>
          <p className="calibrate-hint">
            The latest sample is marked as a manual calibration and becomes the anchor for future
            Coulomb counting. You can recalculate history afterwards without losing this anchor.
          </p>

          <div className="form-field">
            <label htmlFor="calibrate-soc-input">State of charge (%)</label>
            <input
              id="calibrate-soc-input"
              className="text-input"
              type="number"
              inputMode="decimal"
              min="0"
              max="100"
              step="0.1"
              value={socInput}
              onChange={(event) => {
                setSocInput(event.target.value)
                setError(null)
              }}
              placeholder="e.g. 62.5"
              disabled={submitting}
              autoFocus
            />
            <span className="field-hint">
              {currentSoc !== null
                ? `Current calculated SoC: ${formatCurrentSoc(currentSoc)}%.`
                : 'Enter the battery state of charge between 0 and 100%.'}
            </span>
          </div>

          <div className="form-field">
            <label htmlFor="calibrate-soc-note">
              Note <span className="optional-tag">optional</span>
            </label>
            <input
              id="calibrate-soc-note"
              className="text-input"
              type="text"
              maxLength={500}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder="e.g. Synced with battery BMS reading"
              disabled={submitting}
            />
          </div>

          {error ? (
            <div className="inline-alert inline-alert-error" role="alert">
              <AlertTriangle size={15} aria-hidden="true" />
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
                <Gauge size={16} aria-hidden="true" />
              )}
              {submitting ? 'Calibrating…' : 'Apply Calibration'}
            </button>
          </footer>
        </form>
      </section>
    </div>
  )
}

function formatCurrentSoc(value: number): string {
  return new Intl.NumberFormat(undefined, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(value)
}
