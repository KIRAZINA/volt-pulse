import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  BatteryCharging,
  CheckCircle2,
  ChevronDown,
  Globe,
  Loader2,
  LogOut,
  MoreVertical,
  Plus,
  Settings2,
  Trash2,
  WifiOff,
  Zap,
} from 'lucide-react'

import type { Device } from '../api/types'
import { useI18n } from '../lib/i18nContext'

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
  const { t, locale, setLocale } = useI18n()
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement | null>(null)

  const selectedDevice = devices.find((device) => device.id === selectedDeviceId) ?? null
  const hasSelection = selectedDevice !== null

  useEffect(() => {
    if (!menuOpen) {
      return
    }
    const handlePointer = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false)
      }
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handlePointer)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handlePointer)
      document.removeEventListener('keydown', handleKey)
    }
  }, [menuOpen])

  const closeMenu = () => setMenuOpen(false)

  return (
    <header className="top-shell">
      <div className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <Zap size={20} strokeWidth={2.4} />
          </span>
          <div>
            <h1 className="brand-title">Volt Pulse</h1>
            <p className="brand-subtitle">{t('header.subtitle')}</p>
          </div>
        </div>

        <div className="topbar-status">
          <span
            className={`status-pill status-${health}`}
            role="status"
            aria-live="polite"
            title={t('header.backend.title')}
          >
            {health === 'ok' ? (
              <CheckCircle2 size={14} aria-hidden="true" />
            ) : health === 'error' ? (
              <WifiOff size={14} aria-hidden="true" />
            ) : (
              <Loader2 size={14} className="spin" aria-hidden="true" />
            )}
            {health === 'ok'
              ? t('header.backend.ok')
              : health === 'error'
                ? t('header.backend.error')
                : t('header.backend.checking')}
          </span>

          <label className="switch-control" title={t('header.autoRefresh.title')}>
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(event) => onToggleAutoRefresh(event.target.checked)}
            />
            <span className="switch-track" aria-hidden="true">
              <span className="switch-thumb" />
            </span>
            <span className="switch-label">
              {t('header.autoRefresh')} <span className="switch-interval">15s</span>
              {autoRefresh && refreshing ? <Loader2 size={12} className="spin" /> : null}
            </span>
          </label>
        </div>
      </div>

      <div className="toolbar">
        <div className="toolbar-group toolbar-menu">
          <div className="menu-wrap" ref={menuRef}>
            <button
              type="button"
              className="btn btn-secondary menu-trigger"
              onClick={() => setMenuOpen((open) => !open)}
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              aria-label={t('header.menu')}
              title={t('header.menu.title')}
            >
              <MoreVertical size={16} aria-hidden="true" />
              <span className="menu-trigger-label">{t('header.menu')}</span>
            </button>

            {menuOpen ? (
              <div className="menu-panel" role="menu">
                <button
                  type="button"
                  className="menu-item"
                  role="menuitem"
                  onClick={() => {
                    closeMenu()
                    onOpenAddDevice()
                  }}
                >
                  <Plus size={15} aria-hidden="true" />
                  {t('header.addDevice')}
                </button>
                <button
                  type="button"
                  className="menu-item"
                  role="menuitem"
                  disabled={!hasSelection}
                  onClick={() => {
                    closeMenu()
                    onOpenProfile()
                  }}
                >
                  <Settings2 size={15} aria-hidden="true" />
                  {t('header.batteryProfile')}
                </button>
                <button
                  type="button"
                  className="menu-item menu-item-danger"
                  role="menuitem"
                  disabled={!hasSelection || deleting}
                  onClick={() => {
                    closeMenu()
                    onRequestDelete()
                  }}
                >
                  <Trash2 size={15} aria-hidden="true" />
                  {t('header.delete')}
                </button>
                {hasApiToken ? (
                  <>
                    <span className="menu-divider" aria-hidden="true" />
                    <button
                      type="button"
                      className="menu-item"
                      role="menuitem"
                      title={t('header.logout.title')}
                      onClick={() => {
                        closeMenu()
                        onClearApiToken()
                      }}
                    >
                      <LogOut size={15} aria-hidden="true" />
                      {t('header.logout')}
                    </button>
                  </>
                ) : null}
                <span className="menu-divider" aria-hidden="true" />
                <div className="menu-lang" role="group" aria-label={t('header.language')}>
                  <Globe size={15} aria-hidden="true" />
                  <span>{t('header.language')}</span>
                  <div className="lang-toggle lang-toggle-sm">
                    <button
                      type="button"
                      className={`lang-btn ${locale === 'uk' ? 'lang-btn-active' : ''}`}
                      aria-pressed={locale === 'uk'}
                      onClick={() => setLocale('uk')}
                    >
                      {t('header.language.uk')}
                    </button>
                    <button
                      type="button"
                      className={`lang-btn ${locale === 'en' ? 'lang-btn-active' : ''}`}
                      aria-pressed={locale === 'en'}
                      onClick={() => setLocale('en')}
                    >
                      {t('header.language.en')}
                    </button>
                  </div>
                </div>
              </div>
            ) : null}
          </div>
        </div>

        <div className="toolbar-group toolbar-actions">
          <div className="toolbar-device">
            <label className="field-inline" htmlFor="device-selector">
              <span className="field-inline-label">{t('header.device')}</span>
              <span className="select-shell">
                <select
                  id="device-selector"
                  className="select-input device-select"
                  value={selectedDeviceId ?? ''}
                  onChange={(event) => onSelectDevice(event.target.value)}
                  disabled={devices.length === 0}
                >
                  {devices.length === 0 ? (
                    <option value="">{t('header.noDevices')}</option>
                  ) : null}
                  {devices.map((device) => (
                    <option key={device.id} value={device.id}>
                      {device.name} · {device.provider}
                      {device.is_active ? '' : t('header.inactiveSuffix')}
                    </option>
                  ))}
                </select>
                <ChevronDown className="select-chevron" size={16} aria-hidden="true" />
              </span>
            </label>
          </div>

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
            {polling ? t('header.polling') : t('header.pollNow')}
          </button>

          <div className="lang-toggle" role="group" aria-label={t('header.language')}>
            <button
              type="button"
              className={`lang-btn ${locale === 'uk' ? 'lang-btn-active' : ''}`}
              aria-pressed={locale === 'uk'}
              onClick={() => setLocale('uk')}
              title={t('header.language.title')}
            >
              {t('header.language.uk')}
            </button>
            <button
              type="button"
              className={`lang-btn ${locale === 'en' ? 'lang-btn-active' : ''}`}
              aria-pressed={locale === 'en'}
              onClick={() => setLocale('en')}
              title={t('header.language.title')}
            >
              {t('header.language.en')}
            </button>
          </div>
        </div>
      </div>

      {deleteConfirm && selectedDevice ? (
        <div className="confirm-bar" role="alert">
          <AlertTriangle size={18} className="confirm-icon" aria-hidden="true" />
          <div className="confirm-copy">
            <strong>{t('delete.title', { name: selectedDevice.name })}</strong>
            <span>{t('delete.body')}</span>
          </div>
          <div className="confirm-actions">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onCancelDelete}
              disabled={deleting}
            >
              {t('common.cancel')}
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
              {deleting ? t('delete.deleting') : t('delete.confirm')}
            </button>
          </div>
        </div>
      ) : null}

      {selectedDevice ? (
        <div className="device-meta-strip" aria-label={t('header.device')}>
          <span className={`device-state-dot ${selectedDevice.is_active ? 'active' : 'inactive'}`} />
          <span className="device-meta-name">{selectedDevice.name}</span>
          <span className="meta-pill">{selectedDevice.provider}</span>
          <span className="meta-item">
            <span className="meta-label">{t('meta.externalId')}</span>{' '}
            {selectedDevice.external_device_id}
          </span>
          {selectedDevice.model ? (
            <span className="meta-item">
              <span className="meta-label">{t('meta.model')}</span> {selectedDevice.model}
            </span>
          ) : null}
          {selectedDevice.serial_number ? (
            <span className="meta-item">
              <span className="meta-label">{t('meta.serial')}</span> {selectedDevice.serial_number}
            </span>
          ) : null}
          <span className={`meta-item meta-state ${selectedDevice.is_active ? '' : 'inactive'}`}>
            {selectedDevice.is_active ? t('meta.active') : t('meta.paused')}
          </span>
        </div>
      ) : null}
    </header>
  )
}
