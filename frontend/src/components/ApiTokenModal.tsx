import { useState } from 'react'
import type { FormEvent } from 'react'
import { KeyRound, Loader2 } from 'lucide-react'

import { getErrorMessage, isApiError } from '../api/client'
import { useI18n } from '../lib/i18nContext'

interface ApiTokenModalProps {
  onSubmit: (token: string) => Promise<void>
}

export function ApiTokenModal({ onSubmit }: ApiTokenModalProps) {
  const { t } = useI18n()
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
      setError(t('auth.error.empty'))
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
          ? t('auth.error.invalid')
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
                {t('auth.title')}
              </h2>
              <p className="modal-subtitle">{t('auth.subtitle')}</p>
            </div>
          </div>
        </header>

        <form className="modal-form" onSubmit={(event) => void handleSubmit(event)}>
          <div className="form-field">
            <label htmlFor="api-token-input">{t('auth.label')}</label>
            <input
              id="api-token-input"
              className="text-input mono-input"
              type="password"
              value={token}
              onChange={(event) => setToken(event.target.value)}
              placeholder={t('auth.placeholder')}
              autoComplete="current-password"
              autoFocus
              required
              disabled={submitting}
            />
            <span className="field-hint">{t('auth.hint')}</span>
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
              {submitting ? t('auth.unlocking') : t('auth.unlock')}
            </button>
          </footer>
        </form>
      </section>
    </div>
  )
}
