import { BatteryCharging, ChevronDown, Loader2, Menu } from 'lucide-react'

import type { Device } from '../api/types'
import { useI18n } from '../lib/i18nContext'
import { PAGE_TITLE_KEYS } from '../lib/pageMeta'
import type { PageId } from '../lib/routing'

interface HeaderProps {
  page: PageId
  onOpenMenu: () => void
  devices: Device[]
  selectedDeviceId: string | null
  onSelectDevice: (deviceId: string) => void
  onPoll: () => void
  polling: boolean
  autoRefresh: boolean
  onToggleAutoRefresh: (enabled: boolean) => void
  refreshing: boolean
}

export function Header({
  page,
  onOpenMenu,
  devices,
  selectedDeviceId,
  onSelectDevice,
  onPoll,
  polling,
  autoRefresh,
  onToggleAutoRefresh,
  refreshing,
}: HeaderProps) {
  const { t, locale, setLocale } = useI18n()
  const selectedDevice = devices.find((device) => device.id === selectedDeviceId) ?? null
  const hasSelection = selectedDevice !== null

  return (
    <header className="app-header">
      <div className="header-left">
        <button
          type="button"
          className="icon-btn header-menu-btn"
          onClick={onOpenMenu}
          aria-label={t('header.openMenu')}
          title={t('header.openMenu')}
        >
          <Menu size={19} aria-hidden="true" />
        </button>
        <h1 className="header-page-title">{t(PAGE_TITLE_KEYS[page])}</h1>
      </div>

      <div className="header-actions">
        <div className="header-device">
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
          className="btn btn-primary header-poll-btn"
          onClick={onPoll}
          disabled={!hasSelection || polling}
          title={t('header.pollNow')}
        >
          {polling ? (
            <Loader2 size={16} className="spin" aria-hidden="true" />
          ) : (
            <BatteryCharging size={16} aria-hidden="true" />
          )}
          <span>{polling ? t('header.polling') : t('header.pollNow')}</span>
        </button>

        <label className="switch-control header-auto-refresh" title={t('header.autoRefresh.title')}>
          <input
            type="checkbox"
            checked={autoRefresh}
            onChange={(event) => onToggleAutoRefresh(event.target.checked)}
          />
          <span className="switch-track" aria-hidden="true">
            <span className="switch-thumb" />
          </span>
          <span className="switch-label">
            <span className="switch-label-text">{t('header.autoRefresh')}</span>
            <span className="switch-interval">{t('header.autoRefresh.interval')}</span>
            {autoRefresh && refreshing ? (
              <Loader2 size={12} className="spin" aria-hidden="true" />
            ) : null}
          </span>
        </label>

        <div className="lang-toggle lang-toggle-compact" role="group" aria-label={t('header.language')}>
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
    </header>
  )
}
