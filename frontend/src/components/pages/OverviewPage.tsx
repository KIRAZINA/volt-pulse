import { AlertTriangle, X } from 'lucide-react'

import type { DeviceEvent, LatestTelemetryResponse } from '../../api/types'
import { useI18n } from '../../lib/i18nContext'
import { CurrentConsumptionCard } from '../CurrentConsumptionCard'
import { EventsPanel } from '../EventsPanel'
import { KpiGrid } from '../KpiGrid'
import { PowerStatus } from '../PowerStatus'
import { SystemStatusCard } from '../SystemStatusCard'

interface OverviewPageProps {
  latest: LatestTelemetryResponse
  provider?: string | null
  events: DeviceEvent[]
  eventsError: string | null
  onRetry: () => void
  latestError: string | null
  pollError: string | null
  onDismissPollError: () => void
}

export function OverviewPage({
  latest,
  provider,
  events,
  eventsError,
  onRetry,
  latestError,
  pollError,
  onDismissPollError,
}: OverviewPageProps) {
  const { t } = useI18n()

  return (
    <div className="overview-page">
      {latestError ? (
        <div className="banner banner-error banner-inline" role="alert">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>{t('app.error.refreshFailed', { error: latestError })}</span>
          <button type="button" className="banner-action" onClick={onRetry}>
            {t('common.retry')}
          </button>
        </div>
      ) : null}

      {pollError ? (
        <div className="banner banner-error banner-inline" role="alert">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>{t('app.error.pollFailed', { error: pollError })}</span>
          <button
            type="button"
            className="icon-btn icon-btn-sm"
            onClick={onDismissPollError}
            aria-label={t('common.dismiss')}
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      ) : null}

      <KpiGrid latest={latest} />

      <div className="overview-status-row">
        <CurrentConsumptionCard
          loadPowerW={latest.sample.load_watts}
          loadPct={latest.sample.load_percent}
          batteryVoltage={latest.sample.battery_voltage}
          batteryCurrent={latest.sample.battery_current}
          gridVoltage={latest.sample.grid_voltage}
          pvWatts={latest.sample.pv_watts}
          mode={latest.sample.mode}
        />
        <SystemStatusCard latest={latest} provider={provider} />
      </div>

      <PowerStatus latest={latest} />

      <EventsPanel events={events} error={eventsError} onRetry={onRetry} />
    </div>
  )
}
