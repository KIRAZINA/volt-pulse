import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Loader2, RefreshCw, X } from 'lucide-react'

import {
  calibrateDeviceSoc,
  clearStoredApiToken,
  createDevice,
  deleteDevice,
  downloadTelemetryCsv,
  getBatteryProfile,
  getDailyTelemetry,
  getDeviceEvents,
  getErrorMessage,
  getHealth,
  getLatestTelemetry,
  getStoredApiToken,
  getTelemetryHistory,
  isApiError,
  listDevices,
  onUnauthorized,
  pollDevice,
  recalculateDeviceTelemetry,
  sendDailyCharts,
  setStoredApiToken,
  updateBatteryProfile,
  updateDevice,
} from './api/client'
import type {
  BatteryProfileResponse,
  BatteryProfileUpdate,
  DailyReport,
  Device,
  DeviceCreate,
  DeviceEvent,
  LatestTelemetryResponse,
  TelemetryRangeKey,
  TelemetryRecalculationResponse,
  TelemetrySample,
} from './api/types'
import { AddDeviceModal } from './components/AddDeviceModal'
import { ApiTokenModal } from './components/ApiTokenModal'
import { NoTelemetryEmptyState, OnboardingEmptyState } from './components/EmptyStates'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Header } from './components/Header'
import { BatteryPage } from './components/pages/BatteryPage'
import { OverviewPage } from './components/pages/OverviewPage'
import { SettingsPage } from './components/pages/SettingsPage'
import { ProfileDrawer } from './components/ProfileDrawer'
import { Sidebar } from './components/Sidebar'
import { DAILY_TZ, todayInTimeZone } from './lib/daily'
import type { HealthState } from './lib/health'
import { I18nProvider, useI18n } from './lib/i18nContext'
import { PAGE_DESCRIPTION_KEYS } from './lib/pageMeta'
import { useHashRoute } from './lib/useHashRoute'
import { rangeFromTs, rangeOption } from './lib/telemetryRange'

const ChartsPage = lazy(() => import('./components/pages/ChartsPage'))

const EVENTS_LIMIT = 50
const DEFAULT_RANGE: TelemetryRangeKey = '24h'
const AUTO_REFRESH_MS = 15_000
const DIAGNOSTICS_INTERVAL_MS = 5 * 60 * 1000 // At most once every 5 minutes
const SELECTED_DEVICE_KEY = 'volt-pulse.selected-device'

// Memory cache for immutable past-day daily reports, keyed by (deviceId, date).
const dailyReportCache = new Map<string, DailyReport>()

function dailyCacheKey(deviceId: string, date: string): string {
  return `${deviceId}|${date}`
}

function isTodayInKyiv(dateStr: string): boolean {
  const today = todayInTimeZone(DAILY_TZ)
  return dateStr === today
}

function getCachedDailyReport(deviceId: string, date: string): DailyReport | null {
  return dailyReportCache.get(dailyCacheKey(deviceId, date)) ?? null
}

async function fetchDailyReport(deviceId: string, date: string): Promise<DailyReport> {
  const cached = isTodayInKyiv(date) ? null : getCachedDailyReport(deviceId, date)
  if (cached) {
    return cached
  }
  const report = await getDailyTelemetry(deviceId, { date, tz: DAILY_TZ })
  if (!isTodayInKyiv(date)) {
    dailyReportCache.set(dailyCacheKey(deviceId, date), report)
  }
  return report
}

function readStoredDeviceId(): string | null {
  try {
    return window.localStorage.getItem(SELECTED_DEVICE_KEY)
  } catch {
    return null
  }
}

function storeDeviceId(deviceId: string | null): void {
  try {
    if (deviceId) {
      window.localStorage.setItem(SELECTED_DEVICE_KEY, deviceId)
    } else {
      window.localStorage.removeItem(SELECTED_DEVICE_KEY)
    }
  } catch {
    // Storage can be unavailable in private browsing modes; selection still works in memory.
  }
}

function makeMockExternalId(): string {
  const randomPart =
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID().slice(0, 8)
      : Math.random().toString(36).slice(2, 10)
  return `mock-${Date.now().toString(36)}-${randomPart}`
}

interface LoadOptions {
  silent?: boolean
}

function ChartsSkeleton() {
  const { t } = useI18n()
  return (
    <section
      className="charts-skeleton"
      role="status"
      aria-live="polite"
      aria-label={t('charts.page.loading')}
    >
      <div className="skeleton-toolbar">
        <span className="skeleton-line skeleton-line-sm" />
        <span className="skeleton-line skeleton-line-sm" />
      </div>
      <div className="skeleton-grid">
        <div className="skeleton-card">
          <span className="skeleton-line skeleton-line-title" />
          <div className="skeleton-chart" />
        </div>
        <div className="skeleton-card">
          <span className="skeleton-line skeleton-line-title" />
          <div className="skeleton-chart" />
        </div>
      </div>
      <div className="skeleton-card skeleton-card-wide">
        <span className="skeleton-line skeleton-line-title" />
        <div className="skeleton-chart" />
      </div>
      <p className="skeleton-label">{t('charts.page.loading')}</p>
    </section>
  )
}

export default function App() {
  return (
    <I18nProvider>
      <AppInner />
    </I18nProvider>
  )
}

function AppInner() {
  const { t, locale } = useI18n()
  const { page, navigate } = useHashRoute()
  const [mobileNavOpen, setMobileNavOpen] = useState(false)

  const [health, setHealth] = useState<HealthState>('checking')
  const [backendVersion, setBackendVersion] = useState<string | null>(null)
  const [hasApiToken, setHasApiToken] = useState<boolean>(() => getStoredApiToken() !== null)
  const [authRequired, setAuthRequired] = useState(false)
  const [authVersion, setAuthVersion] = useState(0)

  const [devices, setDevices] = useState<Device[]>([])
  const [devicesLoading, setDevicesLoading] = useState(true)
  const [devicesError, setDevicesError] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(() => readStoredDeviceId())
  const alertLocale = locale

  const [latest, setLatest] = useState<LatestTelemetryResponse | null>(null)
  const [history, setHistory] = useState<TelemetrySample[]>([])
  const [events, setEvents] = useState<DeviceEvent[]>([])
  const [noTelemetry, setNoTelemetry] = useState(false)
  const [dataLoading, setDataLoading] = useState(false)
  const [latestError, setLatestError] = useState<string | null>(null)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [eventsError, setEventsError] = useState<string | null>(null)
  const [diagnosticsRefreshToken, setDiagnosticsRefreshToken] = useState(0)

  const [dailyDate, setDailyDate] = useState<string>(() => todayInTimeZone(DAILY_TZ))
  const [dailyReport, setDailyReport] = useState<DailyReport | null>(null)
  const [dailyLoading, setDailyLoading] = useState(false)
  const [dailyError, setDailyError] = useState<string | null>(null)
  const [sendingDaily, setSendingDaily] = useState(false)
  const [dailySendMessage, setDailySendMessage] = useState<string | null>(null)
  const [dailySendError, setDailySendError] = useState<string | null>(null)

  const [profile, setProfile] = useState<BatteryProfileResponse | null>(null)
  const [profileLoading, setProfileLoading] = useState(false)
  const [profileError, setProfileError] = useState<string | null>(null)
  const [profileOpen, setProfileOpen] = useState(false)

  const [polling, setPolling] = useState(false)
  const [pollError, setPollError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [bannerError, setBannerError] = useState<string | null>(null)

  const [addOpen, setAddOpen] = useState(false)
  const [addingMock, setAddingMock] = useState(false)
  const [onboardingError, setOnboardingError] = useState<string | null>(null)

  const [deleteConfirm, setDeleteConfirm] = useState(false)
  const [deleting, setDeleting] = useState(false)

  const [autoRefresh, setAutoRefresh] = useState(false)
  const [refreshing, setRefreshing] = useState(false)

  const [range, setRange] = useState<TelemetryRangeKey>(DEFAULT_RANGE)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState<string | null>(null)

  const pageRef = useRef(page)
  const rangeRef = useRef<TelemetryRangeKey>(range)
  const dailyDateRef = useRef<string>(dailyDate)
  const selectedIdRef = useRef<string | null>(selectedId)
  const liveTokenRef = useRef(0)
  const historyTokenRef = useRef(0)
  const dailyTokenRef = useRef(0)
  const dailySendTokenRef = useRef(0)
  const profileTokenRef = useRef(0)
  const refreshingRef = useRef(false)
  // Notices raised while switching selection (device created, device deleted) are
  // applied by the selection-change effect after it clears the previous device's state.
  const pendingNoticeRef = useRef<string | null>(null)
  // Track whether the ApiTokenModal is currently open
  const apiTokenModalOpenRef = useRef(false)
  const lastDiagnosticsRefreshRef = useRef(0)

  useEffect(() => onUnauthorized(() => setAuthRequired(true)), [])

  useEffect(() => {
    apiTokenModalOpenRef.current = authRequired
  }, [authRequired])

  useEffect(() => {
    pageRef.current = page
  }, [page])

  useEffect(() => {
    selectedIdRef.current = selectedId
    storeDeviceId(selectedId)
  }, [selectedId])

  useEffect(() => {
    rangeRef.current = range
  }, [range])

  useEffect(() => {
    dailyDateRef.current = dailyDate
  }, [dailyDate])

  useEffect(() => {
    if (!notice) {
      return
    }
    const timer = window.setTimeout(() => setNotice(null), 6000)
    return () => window.clearTimeout(timer)
  }, [notice])

  const closeMobileNav = useCallback(() => setMobileNavOpen(false), [])

  const checkHealth = useCallback(async () => {
    try {
      const result = await getHealth()
      setHealth(result.status === 'ok' && result.database === 'ok' ? 'ok' : 'error')
      setBackendVersion(result.version ?? null)
    } catch {
      setHealth('error')
      setBackendVersion(null)
    }
  }, [])

  const loadProfile = useCallback(async (deviceId: string) => {
    const token = profileTokenRef.current + 1
    profileTokenRef.current = token
    setProfileLoading(true)
    setProfileError(null)
    try {
      const value = await getBatteryProfile(deviceId)
      if (selectedIdRef.current === deviceId && profileTokenRef.current === token) {
        setProfile(value)
      }
    } catch (error) {
      if (selectedIdRef.current === deviceId && profileTokenRef.current === token) {
        setProfileError(getErrorMessage(error))
      }
    } finally {
      if (selectedIdRef.current === deviceId && profileTokenRef.current === token) {
        setProfileLoading(false)
      }
    }
  }, [])

  const loadLatestAndEvents = useCallback(
    async (deviceId: string, options: LoadOptions = {}) => {
      const silent = options.silent === true
      const token = liveTokenRef.current + 1
      liveTokenRef.current = token
      if (!silent) {
        setDataLoading(true)
        setPollError(null)
      }

      const [latestResult, eventsResult] = await Promise.allSettled([
        getLatestTelemetry(deviceId),
        getDeviceEvents(deviceId, EVENTS_LIMIT),
      ])

      if (liveTokenRef.current !== token || selectedIdRef.current !== deviceId) {
        return
      }

      if (latestResult.status === 'fulfilled') {
        setLatest(latestResult.value)
        setNoTelemetry(false)
        setLatestError(null)
      } else {
        const reason: unknown = latestResult.reason
        if (isApiError(reason) && reason.status === 404) {
          setLatest(null)
          setNoTelemetry(true)
          setLatestError(null)
        } else if (!silent) {
          setNoTelemetry(false)
          setLatestError(getErrorMessage(reason))
        }
      }

      if (eventsResult.status === 'fulfilled') {
        setEvents(eventsResult.value)
        setEventsError(null)
      } else if (!silent) {
        setEventsError(getErrorMessage(eventsResult.reason))
      }

      if (liveTokenRef.current === token) {
        setDataLoading(false)
      }
    },
    [],
  )

  const loadHistory = useCallback(async (deviceId: string, options: LoadOptions = {}) => {
    const silent = options.silent === true
    const token = historyTokenRef.current + 1
    historyTokenRef.current = token
    const activeRange = rangeRef.current
    if (!silent) {
      setHistoryError(null)
    }
    try {
      const result = await getTelemetryHistory(deviceId, {
        fromTs: rangeFromTs(activeRange),
        limit: rangeOption(activeRange).limit,
      })
      if (
        selectedIdRef.current === deviceId &&
        historyTokenRef.current === token &&
        rangeRef.current === activeRange
      ) {
        setHistory(result)
        setHistoryError(null)
      }
    } catch (error) {
      if (
        !silent &&
        selectedIdRef.current === deviceId &&
        historyTokenRef.current === token
      ) {
        setHistoryError(getErrorMessage(error))
      }
    }
  }, [])

  const loadDailyReport = useCallback(
    async (deviceId: string, date: string, options: LoadOptions = {}) => {
      const silent = options.silent === true
      const token = dailyTokenRef.current + 1
      dailyTokenRef.current = token
      const isCurrent = () =>
        selectedIdRef.current === deviceId &&
        dailyTokenRef.current === token &&
        dailyDateRef.current === date

      const cached = isTodayInKyiv(date) ? null : getCachedDailyReport(deviceId, date)
      if (cached) {
        if (isCurrent()) {
          setDailyReport(cached)
          setDailyError(null)
          setDailyLoading(false)
        }
        return
      }

      if (!silent) {
        setDailyLoading(true)
        setDailyError(null)
      }
      try {
        const report = await fetchDailyReport(deviceId, date)
        if (isCurrent()) {
          setDailyReport(report)
          setDailyError(null)
        }
      } catch (error) {
        if (!silent && isCurrent()) {
          setDailyReport(null)
          setDailyError(getErrorMessage(error))
        }
      } finally {
        if (isCurrent()) {
          setDailyLoading(false)
        }
      }
    },
    [],
  )

  const applyDevices = useCallback((list: Device[]) => {
    setDevices(list)
    setOnboardingError(null)
    setSelectedId((current) => {
      if (current && list.some((device) => device.id === current)) {
        return current
      }
      return list[0]?.id ?? null
    })
  }, [])

  const loadDevices = useCallback(async () => {
    setDevicesLoading(true)
    setDevicesError(null)
    try {
      const list = await listDevices()
      applyDevices(list)
    } catch (error) {
      setDevicesError(getErrorMessage(error))
    } finally {
      setDevicesLoading(false)
    }
  }, [applyDevices])

  const handleUnlockToken = useCallback(
    async (rawToken: string): Promise<void> => {
      const token = rawToken.trim()
      if (!token) {
        throw new Error(t('app.error.enterToken'))
      }
      setStoredApiToken(token)
      try {
        const list = await listDevices()
        setHasApiToken(true)
        setAuthRequired(false)
        setDevicesLoading(false)
        setDevicesError(null)
        applyDevices(list)
        setAuthVersion((value) => value + 1)
      } catch (error) {
        clearStoredApiToken()
        setHasApiToken(false)
        throw error
      }
    },
    [applyDevices, t],
  )

  const handleClearApiToken = useCallback(() => {
    clearStoredApiToken()
    setHasApiToken(false)
    setAuthRequired(false)
    setDevicesError(null)
    void loadDevices()
  }, [loadDevices])

  useEffect(() => {
    void checkHealth()
    void loadDevices()
  }, [checkHealth, loadDevices])

  // Keep the backend's per-device alert locale aligned with the browser UI locale.
  useEffect(() => {
    const stale = devices.filter((device) => device.preferred_locale !== alertLocale)
    if (stale.length === 0) {
      return
    }
    let cancelled = false
    void Promise.allSettled(
      stale.map((device) => updateDevice(device.id, { preferred_locale: alertLocale })),
    ).then((results) => {
      if (cancelled) {
        return
      }
      const updated = new Map<string, Device>()
      results.forEach((result, index) => {
        if (result.status === 'fulfilled') {
          updated.set(stale[index].id, result.value)
        }
      })
      if (updated.size > 0) {
        setDevices((current) => current.map((device) => updated.get(device.id) ?? device))
      }
    })
    return () => {
      cancelled = true
    }
  }, [devices, alertLocale])

  // Reset per-device state and fetch the always-available telemetry/profile data
  // whenever the selected device changes or authentication is refreshed.
  useEffect(() => {
    liveTokenRef.current += 1
    historyTokenRef.current += 1
    dailyTokenRef.current += 1
    dailySendTokenRef.current += 1
    profileTokenRef.current += 1
    setLatest(null)
    setHistory([])
    setEvents([])
    setProfile(null)
    setDailyReport(null)
    setDailyLoading(false)
    setDailyError(null)
    setSendingDaily(false)
    setDailySendMessage(null)
    setDailySendError(null)
    setNoTelemetry(false)
    setLatestError(null)
    setHistoryError(null)
    setEventsError(null)
    setProfileError(null)
    setProfileLoading(false)
    setPollError(null)
    setNotice(pendingNoticeRef.current)
    pendingNoticeRef.current = null
    setBannerError(null)
    setDeleteConfirm(false)
    setProfileOpen(false)

    if (!selectedId) {
      setDataLoading(false)
      return
    }
    void loadLatestAndEvents(selectedId)
    void loadProfile(selectedId)
  }, [selectedId, loadLatestAndEvents, loadProfile, authVersion])

  // Route-driven fetching: history and daily reports only on Charts, diagnostics
  // only while Battery & Health is mounted.
  useEffect(() => {
    if (!selectedId) {
      return
    }
    if (page === 'charts') {
      void loadHistory(selectedId)
      void loadDailyReport(selectedId, dailyDateRef.current)
    } else if (page === 'battery') {
      lastDiagnosticsRefreshRef.current = Date.now()
    }
  }, [page, selectedId, authVersion, loadHistory, loadDailyReport])

  useEffect(() => {
    if (!autoRefresh) {
      return
    }
    let cancelled = false

    const tick = async () => {
      if (
        refreshingRef.current ||
        document.hidden ||
        apiTokenModalOpenRef.current
      ) {
        return
      }
      refreshingRef.current = true
      setRefreshing(true)
      try {
        void checkHealth()
        const deviceId = selectedIdRef.current
        if (deviceId) {
          const currentPage = pageRef.current
          if (currentPage === 'charts') {
            const tasks: Promise<void>[] = [
              loadLatestAndEvents(deviceId, { silent: true }),
              loadHistory(deviceId, { silent: true }),
            ]
            if (isTodayInKyiv(dailyDateRef.current)) {
              tasks.push(loadDailyReport(deviceId, dailyDateRef.current, { silent: true }))
            }
            await Promise.all(tasks)
          } else {
            await loadLatestAndEvents(deviceId, { silent: true })
            if (
              currentPage === 'battery' &&
              Date.now() - lastDiagnosticsRefreshRef.current >= DIAGNOSTICS_INTERVAL_MS
            ) {
              lastDiagnosticsRefreshRef.current = Date.now()
              setDiagnosticsRefreshToken((value) => value + 1)
            }
          }
        }
      } finally {
        refreshingRef.current = false
        if (!cancelled) {
          setRefreshing(false)
        }
      }
    }

    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        void tick()
      }
    }

    void tick()
    const timer = window.setInterval(() => {
      void tick()
    }, AUTO_REFRESH_MS)
    document.addEventListener('visibilitychange', handleVisibilityChange)

    return () => {
      cancelled = true
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      setRefreshing(false)
    }
  }, [autoRefresh, checkHealth, loadLatestAndEvents, loadHistory, loadDailyReport])

  const handleCreateDevice = useCallback(
    async (payload: DeviceCreate): Promise<Device> => {
      const created = await createDevice(payload)
      setDevices((current) => [...current, created])
      setOnboardingError(null)
      setBannerError(null)
      pendingNoticeRef.current = t('app.notice.deviceCreated', { name: created.name })
      setSelectedId(created.id)
      return created
    },
    [t],
  )

  const handleAddMock = useCallback(async () => {
    if (addingMock) {
      return
    }
    setAddingMock(true)
    setOnboardingError(null)
    try {
      await handleCreateDevice({
        provider: 'mock',
        external_device_id: makeMockExternalId(),
        name: t('app.device.mockName', { index: devices.length + 1 }),
      })
    } catch (error) {
      setOnboardingError(getErrorMessage(error))
    } finally {
      setAddingMock(false)
    }
  }, [addingMock, devices.length, handleCreateDevice, t])

  const handlePoll = useCallback(async () => {
    const deviceId = selectedIdRef.current
    if (!deviceId || polling) {
      return
    }
    setPolling(true)
    setPollError(null)
    setBannerError(null)
    setNotice(null)
    try {
      const result = await pollDevice(deviceId)
      if (selectedIdRef.current === deviceId) {
        setLatest({
          sample: result.sample,
          runtime_hours: result.runtime_hours,
          estimated_charge_minutes: result.estimated_charge_minutes,
        })
        setNoTelemetry(false)
        setLatestError(null)
        const newEvents = result.events.length
        setNotice(
          newEvents > 0
            ? t(newEvents === 1 ? 'app.notice.pollEvents' : 'app.notice.pollEventsPlural', {
                count: newEvents,
              })
            : t('app.notice.pollStored'),
        )
        const currentPage = pageRef.current
        const tasks: Promise<void>[] = [loadLatestAndEvents(deviceId, { silent: true })]
        if (currentPage === 'charts') {
          tasks.push(loadHistory(deviceId, { silent: true }))
          tasks.push(loadDailyReport(deviceId, dailyDateRef.current, { silent: true }))
        }
        await Promise.all(tasks)
        if (currentPage === 'battery') {
          lastDiagnosticsRefreshRef.current = Date.now()
          setDiagnosticsRefreshToken((value) => value + 1)
        }
      }
    } catch (error) {
      if (selectedIdRef.current === deviceId) {
        setPollError(getErrorMessage(error))
      }
    } finally {
      setPolling(false)
      void checkHealth()
    }
  }, [polling, checkHealth, loadLatestAndEvents, loadHistory, loadDailyReport, t])

  const handleRequestDelete = useCallback(() => {
    setDeleteConfirm(true)
    setBannerError(null)
  }, [])

  const handleCancelDelete = useCallback(() => {
    setDeleteConfirm(false)
  }, [])

  const handleConfirmDelete = useCallback(async () => {
    const deviceId = selectedIdRef.current
    if (!deviceId || deleting) {
      return
    }
    setDeleting(true)
    setBannerError(null)
    try {
      await deleteDevice(deviceId)
      const remaining = devices.filter((device) => device.id !== deviceId)
      setDevices(remaining)
      setDeleteConfirm(false)
      setProfileOpen(false)
      pendingNoticeRef.current = t('app.notice.deviceDeleted')
      setSelectedId((current) => (current === deviceId ? (remaining[0]?.id ?? null) : current))
    } catch (error) {
      setDeleteConfirm(false)
      setBannerError(getErrorMessage(error))
    } finally {
      setDeleting(false)
    }
  }, [deleting, devices, t])

  const handleOpenProfile = useCallback(() => {
    const deviceId = selectedIdRef.current
    if (!deviceId) {
      return
    }
    setProfileOpen(true)
  }, [])

  const handleSaveProfile = useCallback(
    async (payload: BatteryProfileUpdate): Promise<BatteryProfileResponse> => {
      const deviceId = selectedIdRef.current
      if (!deviceId) {
        throw new Error(t('app.error.noDevice'))
      }
      const updated = await updateBatteryProfile(deviceId, payload)
      if (selectedIdRef.current === deviceId) {
        setProfile(updated)
        setProfileError(null)
        void loadLatestAndEvents(deviceId, { silent: true })
      }
      return updated
    },
    [loadLatestAndEvents, t],
  )

  const handleCalibrateSoc = useCallback(
    async (socPercent: number, note?: string): Promise<void> => {
      const deviceId = selectedIdRef.current
      if (!deviceId) {
        throw new Error(t('app.error.noDevice'))
      }
      const updated = await calibrateDeviceSoc(deviceId, socPercent, note)
      if (selectedIdRef.current === deviceId) {
        setLatest(updated)
        setNoTelemetry(false)
        setLatestError(null)
        setBannerError(null)
        setNotice(t('app.notice.calibrated', { soc: socPercent.toFixed(1) }))
        const tasks: Promise<void>[] = [loadLatestAndEvents(deviceId, { silent: true })]
        if (pageRef.current === 'charts') {
          tasks.push(loadHistory(deviceId, { silent: true }))
          tasks.push(loadDailyReport(deviceId, dailyDateRef.current, { silent: true }))
        }
        await Promise.all(tasks)
        if (pageRef.current === 'battery') {
          lastDiagnosticsRefreshRef.current = Date.now()
          setDiagnosticsRefreshToken((value) => value + 1)
        }
      }
    },
    [loadLatestAndEvents, loadHistory, loadDailyReport, t],
  )

  const handleRecalculateTelemetry = useCallback(async (): Promise<TelemetryRecalculationResponse> => {
    const deviceId = selectedIdRef.current
    if (!deviceId) {
      throw new Error(t('app.error.noDevice'))
    }
    const result = await recalculateDeviceTelemetry(deviceId)
    if (selectedIdRef.current === deviceId) {
      const tasks: Promise<void>[] = [loadLatestAndEvents(deviceId, { silent: true })]
      if (pageRef.current === 'charts') {
        tasks.push(loadHistory(deviceId, { silent: true }))
        tasks.push(loadDailyReport(deviceId, dailyDateRef.current, { silent: true }))
      }
      await Promise.all(tasks)
      if (pageRef.current === 'battery') {
        lastDiagnosticsRefreshRef.current = Date.now()
        setDiagnosticsRefreshToken((value) => value + 1)
      }
      if (result.updated_count > 0) {
        const noun =
          result.updated_count === 1 ? t('profile.recalc.sample') : t('profile.recalc.samples')
        setBannerError(null)
        setNotice(t('app.notice.recalculated', { count: result.updated_count, noun }))
      }
    }
    return result
  }, [loadLatestAndEvents, loadHistory, loadDailyReport, t])

  const handleRangeChange = useCallback(
    (next: TelemetryRangeKey) => {
      rangeRef.current = next
      setRange(next)
      setExportError(null)
      const deviceId = selectedIdRef.current
      if (deviceId && pageRef.current === 'charts') {
        void loadHistory(deviceId)
      }
    },
    [loadHistory],
  )

  const handleExportCsv = useCallback(async (): Promise<void> => {
    const deviceId = selectedIdRef.current
    if (!deviceId) {
      setExportError(t('app.error.noDevice'))
      return
    }
    setExporting(true)
    setExportError(null)
    try {
      const activeRange = rangeRef.current
      await downloadTelemetryCsv(deviceId, {
        fromTs: rangeFromTs(activeRange),
        limit: rangeOption(activeRange).limit,
      })
    } catch (error) {
      setExportError(getErrorMessage(error))
    } finally {
      setExporting(false)
    }
  }, [t])

  const handleDailyDateChange = useCallback(
    (next: string) => {
      dailyTokenRef.current += 1
      dailySendTokenRef.current += 1
      dailyDateRef.current = next
      setDailyDate(next)
      setDailyReport(null)
      setDailyError(null)
      setDailyLoading(false)
      setSendingDaily(false)
      setDailySendMessage(null)
      setDailySendError(null)
      const deviceId = selectedIdRef.current
      if (!deviceId || pageRef.current !== 'charts') {
        return
      }
      void loadDailyReport(deviceId, next)
    },
    [loadDailyReport],
  )

  const handleSendDailyCharts = useCallback(async (): Promise<void> => {
    const deviceId = selectedIdRef.current
    if (!deviceId || sendingDaily) {
      if (!deviceId) {
        setDailySendError(t('app.error.noDevice'))
      }
      return
    }
    const token = dailySendTokenRef.current + 1
    dailySendTokenRef.current = token
    const sendDate = dailyDateRef.current
    const isCurrent = () =>
      selectedIdRef.current === deviceId &&
      dailySendTokenRef.current === token &&
      dailyDateRef.current === sendDate
    setSendingDaily(true)
    setDailySendMessage(null)
    setDailySendError(null)
    try {
      const result = await sendDailyCharts(deviceId, {
        date: sendDate,
        tz: DAILY_TZ,
        locale: alertLocale,
      })
      if (isCurrent()) {
        if (result.mode === 'photo') {
          setDailySendMessage(t('app.notice.dailySent', { day: result.day }))
        } else {
          setDailySendMessage(t('app.notice.dailyFallback', { day: result.day }))
        }
      }
    } catch (error) {
      if (isCurrent()) {
        setDailySendError(getErrorMessage(error))
      }
    } finally {
      if (dailySendTokenRef.current === token) {
        setSendingDaily(false)
      }
    }
  }, [alertLocale, sendingDaily, t])

  const handleRetryProfile = useCallback(() => {
    const deviceId = selectedIdRef.current
    if (deviceId) {
      void loadProfile(deviceId)
    }
  }, [loadProfile])

  const handleRetryDeviceData = useCallback(() => {
    const deviceId = selectedIdRef.current
    if (!deviceId) {
      return
    }
    void loadLatestAndEvents(deviceId)
    if (pageRef.current === 'charts') {
      void loadHistory(deviceId)
      void loadDailyReport(deviceId, dailyDateRef.current)
    }
  }, [loadLatestAndEvents, loadHistory, loadDailyReport])

  const handleRetryHistory = useCallback(() => {
    const deviceId = selectedIdRef.current
    if (deviceId) {
      void loadHistory(deviceId)
    }
  }, [loadHistory])

  const closeAddDevice = useCallback(() => setAddOpen(false), [])
  const closeProfile = useCallback(() => setProfileOpen(false), [])

  const selectedDevice = devices.find((device) => device.id === selectedId) ?? null

  const renderContent = () => {
    if (devicesLoading && devices.length === 0) {
      return (
        <section className="loading-card" role="status" aria-live="polite">
          <Loader2 size={22} className="spin" aria-hidden="true" />
          <div>
            <strong>{t('empty.loading.connecting')}</strong>
            <p>{t('empty.loading.connectingBody')}</p>
          </div>
        </section>
      )
    }

    if (devicesError && devices.length === 0) {
      return (
        <section className="empty-card error-card" role="alert">
          <span className="error-card-icon" aria-hidden="true">
            <AlertTriangle size={26} />
          </span>
          <p className="eyebrow">{t('empty.connection.eyebrow')}</p>
          <h2 className="empty-title">{t('empty.connection.title')}</h2>
          <p className="empty-copy">{devicesError}</p>
          <div className="empty-actions">
            <button
              type="button"
              className="btn btn-primary btn-lg"
              onClick={() => {
                void checkHealth()
                void loadDevices()
              }}
            >
              <RefreshCw size={17} aria-hidden="true" />
              {t('empty.connection.retry')}
            </button>
          </div>
        </section>
      )
    }

    if (devices.length === 0 && page !== 'settings') {
      return (
        <OnboardingEmptyState
          onAddMock={() => void handleAddMock()}
          adding={addingMock}
          error={onboardingError}
          onOpenAddDevice={() => setAddOpen(true)}
        />
      )
    }

    if (page === 'settings') {
      return (
        <SettingsPage
          health={health}
          backendVersion={backendVersion}
          autoRefresh={autoRefresh}
          onToggleAutoRefresh={setAutoRefresh}
          selectedDevice={selectedDevice}
          onOpenAddDevice={() => setAddOpen(true)}
          deleteConfirm={deleteConfirm}
          onRequestDelete={handleRequestDelete}
          onCancelDelete={handleCancelDelete}
          onConfirmDelete={() => void handleConfirmDelete()}
          deleting={deleting}
          hasApiToken={hasApiToken}
          onClearApiToken={handleClearApiToken}
        />
      )
    }

    if (!selectedDevice) {
      return (
        <section className="empty-card">
          <p className="eyebrow">{t('empty.noSelection.eyebrow')}</p>
          <h2 className="empty-title">{t('empty.noSelection.title')}</h2>
          <p className="empty-copy">{t('empty.noSelection.copy')}</p>
        </section>
      )
    }

    if (page === 'overview') {
      if (dataLoading && !latest && !noTelemetry && !latestError) {
        return (
          <section className="loading-card" role="status" aria-live="polite">
            <Loader2 size={22} className="spin" aria-hidden="true" />
            <div>
              <strong>{t('empty.loading.telemetry', { device: selectedDevice.name })}</strong>
              <p>{t('empty.loading.telemetryBody')}</p>
            </div>
          </section>
        )
      }

      if (noTelemetry) {
        return (
          <NoTelemetryEmptyState
            deviceName={selectedDevice.name}
            onPoll={() => void handlePoll()}
            polling={polling}
            error={pollError}
          />
        )
      }

      if (!latest) {
        return (
          <section className="empty-card error-card" role="alert">
            <span className="error-card-icon" aria-hidden="true">
              <AlertTriangle size={26} />
            </span>
            <p className="eyebrow">{t('empty.telemetry.eyebrow')}</p>
            <h2 className="empty-title">
              {t('empty.telemetry.title', { device: selectedDevice.name })}
            </h2>
            <p className="empty-copy">{latestError ?? t('empty.telemetry.unexpected')}</p>
            <div className="empty-actions">
              <button
                type="button"
                className="btn btn-primary btn-lg"
                onClick={handleRetryDeviceData}
              >
                <RefreshCw size={17} aria-hidden="true" />
                {t('common.retry')}
              </button>
            </div>
          </section>
        )
      }

      return (
        <OverviewPage
          latest={latest}
          provider={selectedDevice.provider}
          events={events}
          eventsError={eventsError}
          onRetry={handleRetryDeviceData}
          latestError={latestError}
          pollError={pollError}
          onDismissPollError={() => setPollError(null)}
        />
      )
    }

    if (page === 'charts') {
      return (
        <ErrorBoundary
          title={t('errorBoundary.title')}
          message={t('errorBoundary.message')}
          retryLabel={t('errorBoundary.retry')}
        >
          <Suspense fallback={<ChartsSkeleton />}>
            <ChartsPage
            history={history}
            historyError={historyError}
            latest={latest?.sample ?? null}
            runtimeHours={latest?.runtime_hours ?? null}
            onRetry={handleRetryHistory}
            range={range}
            onRangeChange={handleRangeChange}
            onExportCsv={handleExportCsv}
            exporting={exporting}
            exportError={exportError}
            dailyReport={dailyReport}
            dailyLoading={dailyLoading}
            dailyError={dailyError}
            dailyDate={dailyDate}
            onDailyDateChange={handleDailyDateChange}
            onSendDailyCharts={handleSendDailyCharts}
            sendingDaily={sendingDaily}
            dailySendMessage={dailySendMessage}
            dailySendError={dailySendError}
          />
          </Suspense>
        </ErrorBoundary>
      )
    }

    return (
      <BatteryPage
        deviceId={selectedId}
        profile={profile}
        profileLoading={profileLoading}
        profileError={profileError}
        currentSoc={latest?.sample.calc_soc ?? null}
        onRetryProfile={handleRetryProfile}
        onOpenProfile={handleOpenProfile}
        onCalibrate={handleCalibrateSoc}
        onRecalculate={handleRecalculateTelemetry}
        diagnosticsRefreshToken={diagnosticsRefreshToken}
      />
    )
  }

  return (
    <div className="app-layout">
      <Sidebar
        page={page}
        onNavigate={navigate}
        mobileOpen={mobileNavOpen}
        onCloseMobile={closeMobileNav}
        health={health}
        backendVersion={backendVersion}
        selectedDevice={selectedDevice}
      />

      <div className="app-main">
        <Header
          page={page}
          onOpenMenu={() => setMobileNavOpen(true)}
          devices={devices}
          selectedDeviceId={selectedId}
          onSelectDevice={setSelectedId}
          onPoll={() => void handlePoll()}
          polling={polling}
          autoRefresh={autoRefresh}
          onToggleAutoRefresh={setAutoRefresh}
          refreshing={refreshing}
        />

        <main className="page">
          <p className="page-description">{t(PAGE_DESCRIPTION_KEYS[page])}</p>

          {notice ? (
            <div className="banner banner-success" role="status">
              <CheckCircle2 size={16} aria-hidden="true" />
              <span>{notice}</span>
              <button
                type="button"
                className="icon-btn icon-btn-sm"
                onClick={() => setNotice(null)}
                aria-label={t('common.dismiss')}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          ) : null}

          {bannerError ? (
            <div className="banner banner-error" role="alert">
              <AlertTriangle size={16} aria-hidden="true" />
              <span>{bannerError}</span>
              <button
                type="button"
                className="icon-btn icon-btn-sm"
                onClick={() => setBannerError(null)}
                aria-label={t('common.dismiss')}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          ) : null}

          {renderContent()}
        </main>

        <footer className="page-footer">
          <span>{t('app.footer.tagline')}</span>
          <span>
            {t('app.footer.source')} <code>/api/v1</code>
          </span>
        </footer>
      </div>

      {addOpen ? (
        <AddDeviceModal onClose={closeAddDevice} onCreate={handleCreateDevice} />
      ) : null}

      {profileOpen && selectedDevice ? (
        <ProfileDrawer
          device={selectedDevice}
          profile={profile}
          loading={profileLoading}
          error={profileError}
          onRetry={handleRetryProfile}
          onClose={closeProfile}
          onSave={handleSaveProfile}
        />
      ) : null}

      {authRequired ? <ApiTokenModal onSubmit={handleUnlockToken} /> : null}
    </div>
  )
}
