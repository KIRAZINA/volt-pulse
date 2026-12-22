import {
  AlertTriangle,
  BatteryCharging,
  CheckCircle2,
  ChevronDown,
  Loader2,
  LogOut,
  Plus,
  Settings2,
  Trash2,
  WifiOff,
  Zap,
} from 'lucide-react'

import type { Device } from '../api/types'

export type HealthState = 'checking' | 'ok' | 'error'

interface HeaderProps {
  health: HealthState
  devices: Device[]
  selectedDeviceId: string | null
  onSelectDevice: (deviceId: string) => void
  onOpenAddDevice: () => void
  onPoll: () => void
  polling: boolean
  autoRefresh: boolean
  onToggleAutoRefresh: (enabled: boolean) => void
  refreshing: boolean
  onOpenProfile: () => void
  onRequestDelete: () => void
  deleteConfirm: boolean
  onCancelDelete: () => void
  onConfirmDelete: () => void
  deleting: boolean
  hasApiToken: boolean
  onClearApiToken: () => void
}

export function Header({
  health,
  devices,
  selectedDeviceId,
  onSelectDevice,
  onOpenAddDevice,
  onPoll,
  polling,
  autoRefresh,
  onToggleAutoRefresh,
  refreshing,
  onOpenProfile,
  onRequestDelete,
  deleteConfirm,
  onCancelDelete,
  onConfirmDelete,
  deleting,
  hasApiToken,
  onClearApiToken,
}: HeaderProps) {
  const selectedDevice = devices.find((device) => device.id === selectedDeviceId) ?? null
  const hasSelection = selectedDevice !== null

  return (
    <header className="top-shell">
      <div className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <Zap size={20} strokeWidth={2.4} />
          </span>
          <div>
            <h1 className="brand-title">Volt Pulse</h1>
            <p className="brand-subtitle">Inverter telemetry console</p>
          </div>
        </div>

        <div className="topbar-status">
          <span
            className={`status-pill status-${health}`}
            role="status"
            aria-live="polite"
            title="FastAPI backend readiness"
          >
            {health === 'ok' ? (
              <CheckCircle2 size={14} aria-hidden="true" />
            ) : health === 'error' ? (
              <WifiOff size={14} aria-hidden="true" />
            ) : (
              <Loader2 size={14} className="spin" aria-hidden="true" />
            )}
            Backend {health === 'checking' ? 'checking' : health}
          </span>

          <label className="switch-control" title="Reload dashboard data every 15 seconds">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(event) => onToggleAutoRefresh(event.target.checked)}
            />
            <span className="switch-track" aria-hidden="true">
              <span className="switch-thumb" />
            </span>
            <span className="switch-label">
              Auto-refresh <span className="switch-interval">15s</span>
              {autoRefresh && refreshing ? <Loader2 size={12} className="spin" /> : null}
            </span>
          </label>
        </div>
      </div>

      <div className="toolbar">
        <div className="toolbar-group toolbar-device">
          <label className="field-inline" htmlFor="device-selector">
            <span className="field-inline-label">Device</span>
            <span className="select-shell">
              <select
                id="device-selector"
                className="select-input device-select"
                value={selectedDeviceId ?? ''}
                onChange={(event) => onSelectDevice(event.target.value)}
                disabled={devices.length === 0}
              >
                {devices.length === 0 ? <option value="">No devices registered</option> : null}
                {devices.map((device) => (
                  <option key={device.id} value={device.id}>
                    {device.name} · {device.provider}
                    {device.is_active ? '' : ' (inactive)'}
                  </option>
                ))}
              </select>
              <ChevronDown className="select-chevron" size={16} aria-hidden="true" />
            </span>
          </label>

          <button type="button" className="btn btn-secondary" onClick={onOpenAddDevice}>
            <Plus size={16} aria-hidden="true" />
            Add Device
          </button>
        </div>

        <div className="toolbar-group toolbar-actions">
          <button
            type="button"
            className="btn btn-primary"
            onClick={onPoll}
            disabled={!hasSelection || polling}
          >
            {polling ? (
              <Loader2 size={16} className="spin" aria-hidden="true" />
            ) : (
              <BatteryCharging size={16} aria-hidden="true" />
            )}
            {polling ? 'Polling…' : 'Poll Now'}
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={onOpenProfile}
            disabled={!hasSelection}
          >
            <Settings2 size={16} aria-hidden="true" />
            Battery Profile
          </button>

          <button
            type="button"
            className="btn btn-ghost-danger"
            onClick={onRequestDelete}
            disabled={!hasSelection || deleting}
          >
            <Trash2 size={16} aria-hidden="true" />
            Delete
          </button>

          {hasApiToken ? (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onClearApiToken}
              title="Remove the saved API token from this browser"
            >
              <LogOut size={16} aria-hidden="true" />
              Log out / Clear token
            </button>
          ) : null}
        </div>
      </div>

      {deleteConfirm && selectedDevice ? (
        <div className="confirm-bar" role="alert">
          <AlertTriangle size={18} className="confirm-icon" aria-hidden="true" />
          <div className="confirm-copy">
            <strong>Delete “{selectedDevice.name}”?</strong>
            <span>
              This permanently removes the device, battery profile, telemetry history, and events.
            </span>
          </div>
          <div className="confirm-actions">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onCancelDelete}
              disabled={deleting}
            >
              Cancel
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
              {deleting ? 'Deleting…' : 'Confirm delete'}
            </button>
          </div>
        </div>
      ) : null}

      {selectedDevice ? (
        <div className="device-meta-strip" aria-label="Selected device details">
          <span className={`device-state-dot ${selectedDevice.is_active ? 'active' : 'inactive'}`} />
          <span className="device-meta-name">{selectedDevice.name}</span>
          <span className="meta-pill">{selectedDevice.provider}</span>
          <span className="meta-item">
            <span className="meta-label">External ID</span> {selectedDevice.external_device_id}
          </span>
          {selectedDevice.model ? (
            <span className="meta-item">
              <span className="meta-label">Model</span> {selectedDevice.model}
            </span>
          ) : null}
          {selectedDevice.serial_number ? (
            <span className="meta-item">
              <span className="meta-label">Serial</span> {selectedDevice.serial_number}
            </span>
          ) : null}
          <span className={`meta-item meta-state ${selectedDevice.is_active ? '' : 'inactive'}`}>
            {selectedDevice.is_active ? 'Active' : 'Polling paused'}
          </span>
        </div>
      ) : null}
    </header>
  )
}
