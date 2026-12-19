import { Activity, BatteryCharging, Loader2, Plus, Radio, Server, Zap } from 'lucide-react'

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
  return (
    <section className="empty-card onboarding-card" aria-labelledby="onboarding-title">
      <div className="empty-illustration" aria-hidden="true">
        <span className="empty-orbit empty-orbit-one" />
        <span className="empty-orbit empty-orbit-two" />
        <span className="empty-icon">
          <Zap size={30} strokeWidth={2.2} />
        </span>
      </div>
      <p className="eyebrow">Getting started</p>
      <h2 id="onboarding-title" className="empty-title">
        No inverters registered yet
      </h2>
      <p className="empty-copy">
        Register a device to start collecting normalized telemetry, estimating battery state of
        charge, and tracking grid and battery events. The built-in mock provider generates
        deterministic readings without vendor credentials.
      </p>

      <div className="onboarding-steps">
        <div className="onboarding-step">
          <span className="step-icon" aria-hidden="true">
            <Server size={16} />
          </span>
          <div>
            <strong>1. Register a device</strong>
            <span>Add a mock inverter with a unique external device ID.</span>
          </div>
        </div>
        <div className="onboarding-step">
          <span className="step-icon" aria-hidden="true">
            <Radio size={16} />
          </span>
          <div>
            <strong>2. Poll the provider</strong>
            <span>Fetch a snapshot through the backend ingestion pipeline.</span>
          </div>
        </div>
        <div className="onboarding-step">
          <span className="step-icon" aria-hidden="true">
            <Activity size={16} />
          </span>
          <div>
            <strong>3. Watch the telemetry</strong>
            <span>SoC, runtime, power charts, profile defaults, and events update live.</span>
          </div>
        </div>
      </div>

      {error ? (
        <div className="inline-alert inline-alert-error" role="alert">
          {error}
        </div>
      ) : null}

      <div className="empty-actions">
        <button type="button" className="btn btn-primary btn-lg" onClick={onAddMock} disabled={adding}>
          {adding ? (
            <Loader2 size={18} className="spin" aria-hidden="true" />
          ) : (
            <Plus size={18} aria-hidden="true" />
          )}
          {adding ? 'Adding mock device…' : 'Add Mock Device'}
        </button>
        <button type="button" className="btn btn-secondary btn-lg" onClick={onOpenAddDevice}>
          <Server size={18} aria-hidden="true" />
          Customize in Add Device dialog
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
  return (
    <section className="empty-card no-telemetry-card" aria-labelledby="no-telemetry-title">
      <div className="empty-illustration compact" aria-hidden="true">
        <span className="empty-icon">
          <BatteryCharging size={28} strokeWidth={2.1} />
        </span>
      </div>
      <p className="eyebrow">Waiting for data</p>
      <h2 id="no-telemetry-title" className="empty-title">
        No telemetry for {deviceName} yet
      </h2>
      <p className="empty-copy">
        The device is registered and its battery profile is ready, but the backend has not
        recorded any telemetry samples. Run the first poll to fetch a snapshot, initialize the
        calculated SoC, and populate the charts and event log.
      </p>

      {error ? (
        <div className="inline-alert inline-alert-error" role="alert">
          {error}
        </div>
      ) : null}

      <div className="empty-actions">
        <button type="button" className="btn btn-primary btn-lg" onClick={onPoll} disabled={polling}>
          {polling ? (
            <Loader2 size={18} className="spin" aria-hidden="true" />
          ) : (
            <BatteryCharging size={18} aria-hidden="true" />
          )}
          {polling ? 'Polling provider…' : 'Run First Poll'}
        </button>
      </div>
      <p className="empty-footnote">
        Calls <code>POST /api/v1/devices/&lt;id&gt;/poll</code> and stores the normalized sample.
      </p>
    </section>
  )
}
