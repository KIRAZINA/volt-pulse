import { useEffect, useState } from 'react'
import {
  BatteryCharging,
  CheckCircle2,
  LayoutDashboard,
  LineChart,
  Loader2,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  WifiOff,
  X,
  Zap,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import type { Device } from '../api/types'
import type { HealthState } from '../lib/health'
import { type MessageKey } from '../lib/i18n'
import { useI18n } from '../lib/i18nContext'
import type { PageId } from '../lib/routing'

export const SIDEBAR_COLLAPSED_STORAGE_KEY = 'volt-pulse.sidebar-collapsed'

export interface SidebarItem {
  page: PageId
  labelKey: MessageKey
  icon: LucideIcon
}

export const SIDEBAR_ITEMS: ReadonlyArray<SidebarItem> = [
  { page: 'overview', labelKey: 'sidebar.nav.overview', icon: LayoutDashboard },
  { page: 'charts', labelKey: 'sidebar.nav.charts', icon: LineChart },
  { page: 'battery', labelKey: 'sidebar.nav.battery', icon: BatteryCharging },
  { page: 'settings', labelKey: 'sidebar.nav.settings', icon: Settings },
]

export function readSidebarCollapsed(): boolean {
  try {
    return (
      typeof window !== 'undefined' &&
      window.localStorage.getItem(SIDEBAR_COLLAPSED_STORAGE_KEY) === 'true'
    )
  } catch {
    return false
  }
}

export function storeSidebarCollapsed(collapsed: boolean): void {
  try {
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(SIDEBAR_COLLAPSED_STORAGE_KEY, collapsed ? 'true' : 'false')
    }
  } catch {
    // Storage can be unavailable in private browsing; the rail still toggles in memory.
  }
}

/** Shared navigation handler so route selection always closes the mobile drawer. */
export function activateSidebarPage(
  page: PageId,
  onNavigate: (page: PageId) => void,
  onCloseMobile: () => void,
): void {
  onNavigate(page)
  onCloseMobile()
}

interface SidebarProps {
  page: PageId
  onNavigate: (page: PageId) => void
  mobileOpen: boolean
  onCloseMobile: () => void
  health: HealthState
  backendVersion?: string | null
  selectedDevice?: Device | null
}

export function Sidebar({
  page,
  onNavigate,
  mobileOpen,
  onCloseMobile,
  health,
  backendVersion,
  selectedDevice,
}: SidebarProps) {
  const { t } = useI18n()
  const [collapsed, setCollapsed] = useState<boolean>(() => readSidebarCollapsed())

  useEffect(() => {
    if (!mobileOpen || typeof window === 'undefined') {
      return
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onCloseMobile()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [mobileOpen, onCloseMobile])

  const toggleCollapsed = () => {
    setCollapsed((current) => {
      const next = !current
      storeSidebarCollapsed(next)
      return next
    })
  }

  const healthLabel =
    health === 'ok'
      ? t('header.backend.ok')
      : health === 'error'
        ? t('header.backend.error')
        : t('header.backend.checking')

  return (
    <>
      {mobileOpen ? (
        <div
          className="sidebar-backdrop"
          aria-hidden="true"
          onClick={onCloseMobile}
        />
      ) : null}
      <aside
        className={`sidebar ${collapsed ? 'sidebar-collapsed' : ''} ${
          mobileOpen ? 'sidebar-open' : ''
        }`}
        aria-label={t('sidebar.nav.aria')}
      >
        <div className="sidebar-brand-row">
          <div className="sidebar-brand">
            <span className="sidebar-brand-mark" aria-hidden="true">
              <Zap size={18} strokeWidth={2.4} />
            </span>
            <div className="sidebar-brand-text">
              <span className="sidebar-brand-title">{t('sidebar.brand')}</span>
              <span className="sidebar-brand-subtitle">{t('header.subtitle')}</span>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn sidebar-mobile-close"
            onClick={onCloseMobile}
            aria-label={t('sidebar.close')}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <nav className="sidebar-nav" aria-label={t('sidebar.nav.aria')}>
          {SIDEBAR_ITEMS.map((item) => {
            const Icon = item.icon
            const active = page === item.page
            const label = t(item.labelKey)
            return (
              <button
                key={item.page}
                type="button"
                className={`sidebar-link ${active ? 'sidebar-link-active' : ''}`}
                aria-current={active ? 'page' : undefined}
                onClick={() => activateSidebarPage(item.page, onNavigate, onCloseMobile)}
                title={collapsed ? label : undefined}
              >
                <Icon size={18} aria-hidden="true" />
                <span className="sidebar-label">{label}</span>
              </button>
            )
          })}
        </nav>

        {selectedDevice ? (
          <div className="sidebar-device" title={selectedDevice.name}>
            <span
              className={`device-state-dot ${selectedDevice.is_active ? 'active' : 'inactive'}`}
              aria-hidden="true"
            />
            <span className="sidebar-device-text">{selectedDevice.name}</span>
          </div>
        ) : null}

        <div className="sidebar-footer">
          <span
            className={`status-pill sidebar-status status-${health}`}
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
            <span className="sidebar-status-text">
              {healthLabel}
              {backendVersion ? ` · ${t('sidebar.version', { version: backendVersion })}` : ''}
            </span>
          </span>

          <button
            type="button"
            className="btn btn-secondary btn-sm sidebar-collapse-btn"
            onClick={toggleCollapsed}
            aria-label={t(collapsed ? 'sidebar.expand' : 'sidebar.collapse')}
            aria-expanded={!collapsed}
            title={t(collapsed ? 'sidebar.expand' : 'sidebar.collapse')}
          >
            {collapsed ? (
              <PanelLeftOpen size={16} aria-hidden="true" />
            ) : (
              <>
                <PanelLeftClose size={16} aria-hidden="true" />
                <span>{t('sidebar.collapse')}</span>
              </>
            )}
          </button>
        </div>
      </aside>
    </>
  )
}
