import { useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  History,
  Plug,
  Unplug,
} from 'lucide-react'

import type { DeviceEvent } from '../api/types'
import {
  eventDescription,
  eventTypeLabel,
  formatTimestamp,
  severityLabel,
} from '../lib/format'
import { useI18n } from '../lib/i18nContext'

const PREVIEW_EVENT_COUNT = 5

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
  const { t, locale } = useI18n()
  const [expanded, setExpanded] = useState(false)
  const hasOverflow = events.length > PREVIEW_EVENT_COUNT
  const visibleEvents = expanded ? events : events.slice(0, PREVIEW_EVENT_COUNT)

  return (
    <section className="panel events-panel" aria-labelledby="events-title">
      <header className="panel-head">
        <div className="panel-title-group">
          <span className="panel-icon" aria-hidden="true">
            <History size={17} />
          </span>
          <div>
            <h2 id="events-title" className="panel-title">
              {t('events.title')}
            </h2>
            <p className="panel-subtitle">{t('events.subtitle')}</p>
          </div>
        </div>
        <div className="panel-actions">
          <span className="count-pill" aria-label={t('events.count.aria', { count: events.length })}>
            {events.length}
          </span>
        </div>
      </header>

      {error ? (
        <div className="panel-state panel-state-error">
          <p>{error}</p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
            {t('common.retry')}
          </button>
        </div>
      ) : events.length === 0 ? (
        <div className="panel-state events-empty">
          <span className="panel-state-icon" aria-hidden="true">
            <History size={22} />
          </span>
          <strong>{t('events.empty.title')}</strong>
          <p>{t('events.empty.body')}</p>
        </div>
      ) : (
        <>
          <ol className="events-list">
            {visibleEvents.map((event) => (
              <li key={event.id} className={`event-item severity-${event.severity}`}>
                <span className={`event-icon severity-${event.severity}`}>
                  {eventIcon(event.event_type)}
                </span>
                <div className="event-content">
                  <div className="event-top">
                    <span className="event-name">{eventTypeLabel(event.event_type, locale)}</span>
                    <span className={`severity-badge severity-${event.severity}`}>
                      {severityLabel(event.severity, locale)}
                    </span>
                  </div>
                  <p className="event-message">{eventDescription(event, locale)}</p>
                  <div className="event-meta">
                    <code className="event-code">{event.event_type}</code>
                    <time dateTime={event.timestamp}>
                      {formatTimestamp(event.timestamp, locale)}
                    </time>
                  </div>
                </div>
              </li>
            ))}
          </ol>
          {hasOverflow ? (
            <div className="events-footer">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                aria-expanded={expanded}
                onClick={() => setExpanded((value) => !value)}
              >
                {expanded ? (
                  <ChevronUp size={14} aria-hidden="true" />
                ) : (
                  <ChevronDown size={14} aria-hidden="true" />
                )}
                {expanded ? t('events.showFewer') : t('events.showAll')}
              </button>
            </div>
          ) : null}
        </>
      )}
    </section>
  )
}
