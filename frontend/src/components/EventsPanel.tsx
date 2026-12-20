import { useState } from 'react'
import {
  Activity,
  AlertTriangle,
  BellRing,
  CheckCircle2,
  History,
  Loader2,
  Plug,
  Unplug,
} from 'lucide-react'

import { getErrorMessage, sendTestNotification } from '../api/client'
import type { DeviceEvent } from '../api/types'
import { eventTypeLabel, formatTimestamp, severityLabel } from '../lib/format'
import { detectAlertLocale } from '../lib/locale'

interface EventsPanelProps {
  events: DeviceEvent[]
  error: string | null
  onRetry: () => void
}

function eventIcon(eventType: string) {
  switch (eventType) {
    case 'grid_lost':
      return <Unplug size={16} aria-hidden="true" />
    case 'grid_restored':
      return <Plug size={16} aria-hidden="true" />
    case 'soc_calibrated':
      return <CheckCircle2 size={16} aria-hidden="true" />
    case 'low_battery':
      return <AlertTriangle size={16} aria-hidden="true" />
    default:
      return <Activity size={16} aria-hidden="true" />
  }
}

export function EventsPanel({ events, error, onRetry }: EventsPanelProps) {
  const [sendingTest, setSendingTest] = useState(false)
  const [testMessage, setTestMessage] = useState<string | null>(null)
  const [testError, setTestError] = useState<string | null>(null)

  const handleSendTest = async () => {
    if (sendingTest) {
      return
    }
    setSendingTest(true)
    setTestMessage(null)
    setTestError(null)
    try {
      const result = await sendTestNotification(detectAlertLocale())
      setTestMessage(
        result.sent
          ? `Test alert sent via ${result.channel}`
          : 'The notification service did not confirm the test alert.',
      )
    } catch (failure) {
      setTestError(getErrorMessage(failure))
    } finally {
      setSendingTest(false)
    }
  }

  return (
    <section className="panel events-panel" aria-labelledby="events-title">
      <header className="panel-head">
        <div className="panel-title-group">
          <span className="panel-icon" aria-hidden="true">
            <History size={17} />
          </span>
          <div>
            <h2 id="events-title" className="panel-title">
              Events Log
            </h2>
            <p className="panel-subtitle">Recent grid, calibration, and battery transitions</p>
          </div>
        </div>
        <div className="panel-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void handleSendTest()}
            disabled={sendingTest}
          >
            {sendingTest ? (
              <Loader2 size={14} className="spin" aria-hidden="true" />
            ) : (
              <BellRing size={14} aria-hidden="true" />
            )}
            {sendingTest ? 'Sending...' : 'Send Test Alert'}
          </button>
          <span className="count-pill" aria-label={`${events.length} events`}>
            {events.length}
          </span>
        </div>
      </header>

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

      {error ? (
        <div className="panel-state panel-state-error">
          <p>{error}</p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
            Retry
          </button>
        </div>
      ) : events.length === 0 ? (
        <div className="panel-state events-empty">
          <span className="panel-state-icon" aria-hidden="true">
            <History size={22} />
          </span>
          <strong>No events recorded yet</strong>
          <p>
            Grid loss/restore, full-charge calibration, and low-battery alerts will appear here
            as telemetry transitions are detected.
          </p>
        </div>
      ) : (
        <ol className="events-list">
          {events.map((event) => (
            <li key={event.id} className={`event-item severity-${event.severity}`}>
              <span className={`event-icon severity-${event.severity}`}>
                {eventIcon(event.event_type)}
              </span>
              <div className="event-content">
                <div className="event-top">
                  <span className="event-name">{eventTypeLabel(event.event_type)}</span>
                  <span className={`severity-badge severity-${event.severity}`}>
                    {severityLabel(event.severity)}
                  </span>
                </div>
                <p className="event-message">{event.message}</p>
                <div className="event-meta">
                  <code className="event-code">{event.event_type}</code>
                  <time dateTime={event.timestamp}>{formatTimestamp(event.timestamp)}</time>
                </div>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
