import { useState } from 'react'
import type { FormEvent } from 'react'
import { KeyRound, Loader2 } from 'lucide-react'

import { getErrorMessage, isApiError } from '../api/client'

interface ApiTokenModalProps {
  onSubmit: (token: string) => Promise<void>
}

export function ApiTokenModal({ onSubmit }: ApiTokenModalProps) {
  const [token, setToken] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (submitting) {
      return
    }
    const trimmed = token.trim()
    if (!trimmed) {
      setError('Enter an API token to continue.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await onSubmit(trimmed)
      setToken('')
    } catch (submitError) {
      setError(
        isApiError(submitError) && submitError.status === 401
          ? 'Invalid API token. Check the token and try again.'
          : getErrorMessage(submitError),
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="modal-backdrop" role="presentation">
      <section
        className="modal-card auth-modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="api-token-title"
      >
        <header className="modal-header">
          <div className="modal-title-wrap">
            <span className="modal-icon" aria-hidden="true">
              <KeyRound size={18} />
            </span>
            <div>
              <h2 id="api-token-title" className="modal-title">
                Unlock Volt Pulse
              </h2>
              <p className="modal-subtitle">Enter the API token configured for this server.</p>
            </div>
          </div>
        </header>

        <form className="modal-form" onSubmit={(event) => void handleSubmit(event)}>
          <div className="form-field">
            <label htmlFor="api-token-input">API token</label>
            <input
              id="api-token-input"
              className="text-input mono-input"
              type="password"
              value={token}
              onChange={(event) => setToken(event.target.value)}
              placeholder="Paste API token"
              autoComplete="current-password"
              autoFocus
              required
              disabled={submitting}
            />
            <span className="field-hint">
              The token is stored only in this browser and sent as a Bearer header.
            </span>
          </div>

          {error ? (
            <div className="inline-alert inline-alert-error" role="alert">
              {error}
            </div>
          ) : null}

          <footer className="modal-footer">
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? (
                <Loader2 size={16} className="spin" aria-hidden="true" />
              ) : (
                <KeyRound size={16} aria-hidden="true" />
              )}
              {submitting ? 'Unlocking…' : 'Unlock'}
            </button>
          </footer>
        </form>
      </section>
    </div>
  )
}
