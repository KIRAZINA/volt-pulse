import type {
  BatteryProfileResponse,
  BatteryProfileUpdate,
  Device,
  DeviceCreate,
  DeviceEvent,
  DeviceUpdate,
  DailyChartNotificationResponse,
  DailyReport,
  DiagnosticsReport,
  HealthResponse,
  LatestTelemetryResponse,
  PollResponse,
  TelemetryHistoryOptions,
  TelemetryRecalculationResponse,
  TelemetrySample,
  TestNotificationResponse,
} from './types'

function resolveApiBase(raw: string | undefined): string {
  const trimmed = raw?.trim()
  if (!trimmed) {
    return '/api/v1'
  }
  const withoutTrailingSlash = trimmed.replace(/\/+$/, '')
  return withoutTrailingSlash.endsWith('/api/v1')
    ? withoutTrailingSlash
    : `${withoutTrailingSlash}/api/v1`
}

// Deployed frontends point at the Render API via VITE_API_BASE_URL; local
// Docker/Nginx and Vite dev keep using the same-origin `/api/v1` proxy.
export const API_BASE = resolveApiBase(import.meta.env.VITE_API_BASE_URL)

export const API_TOKEN_STORAGE_KEY = 'volt-pulse.api-token'

type UnauthorizedListener = () => void
const unauthorizedListeners = new Set<UnauthorizedListener>()

function browserStorage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

export function getStoredApiToken(): string | null {
  try {
    const token = browserStorage()?.getItem(API_TOKEN_STORAGE_KEY)?.trim()
    return token ? token : null
  } catch {
    return null
  }
}

export function setStoredApiToken(token: string): void {
  try {
    browserStorage()?.setItem(API_TOKEN_STORAGE_KEY, token.trim())
  } catch {
    // Storage can be unavailable in private browsing modes; the token still works in memory.
  }
}

export function clearStoredApiToken(): void {
  try {
    browserStorage()?.removeItem(API_TOKEN_STORAGE_KEY)
  } catch {
    // Ignore unavailable storage.
  }
}

export function onUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener)
  return () => {
    unauthorizedListeners.delete(listener)
  }
}

function notifyUnauthorized(): void {
  for (const listener of unauthorizedListeners) {
    listener()
  }
}

function apiUrl(path: string): string {
  return `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
}

function authHeaders(): Record<string, string> {
  const token = getStoredApiToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

const DEFAULT_LATEST_EMPTY = 'No telemetry samples found for this device yet.'

export class ApiError extends Error {
  readonly status: number
  readonly detail: string

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = message
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

export function getErrorMessage(error: unknown): string {
  if (error instanceof Error && error.message.trim()) {
    return error.message
  }
  if (typeof error === 'string' && error.trim()) {
    return error
  }
  return 'Something went wrong while talking to the API.'
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function detailFromValidationErrors(detail: unknown[]): string | null {
  const parts: string[] = []
  for (const item of detail) {
    if (!isRecord(item)) {
      continue
    }
    const message = typeof item.msg === 'string' ? item.msg : null
    if (!message) {
      continue
    }
    const location = Array.isArray(item.loc)
      ? item.loc
          .filter((segment): segment is string | number => {
            return typeof segment === 'string' || typeof segment === 'number'
          })
          .map(String)
          .filter((segment) => segment !== 'body')
          .join('.')
      : ''
    parts.push(location ? `${location}: ${message}` : message)
  }
  return parts.length > 0 ? parts.join('; ') : null
}

function extractDetail(payload: unknown, fallback: string): string {
  if (!isRecord(payload)) {
    return fallback
  }
  const detail = payload.detail
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (Array.isArray(detail)) {
    const formatted = detailFromValidationErrors(detail)
    if (formatted) {
      return formatted
    }
  }
  if (isRecord(detail) && typeof detail.message === 'string' && detail.message.trim()) {
    return detail.message
  }
  return fallback
}

async function errorFromResponse(response: Response): Promise<ApiError> {
  const fallback = `Request failed with HTTP ${response.status} ${response.statusText}`.trim()
  let payload: unknown = null
  try {
    const text = await response.text()
    if (text) {
      payload = JSON.parse(text) as unknown
    }
  } catch {
    payload = null
  }
  return new ApiError(extractDetail(payload, fallback), response.status)
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...authHeaders(),
  }
  const init: RequestInit = {
    method: options.method ?? 'GET',
    headers,
  }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(apiUrl(path), init)
  } catch (error) {
    const reason = error instanceof Error ? error.message : 'network error'
    throw new ApiError(
      `Unable to reach the Volt Pulse API (${reason}). Is the backend running on port 8000?`,
      0,
    )
  }

  if (!response.ok) {
    if (response.status === 401) {
      notifyUnauthorized()
    }
    throw await errorFromResponse(response)
  }

  if (response.status === 204) {
    return undefined as T
  }

  const text = await response.text()
  if (!text) {
    return undefined as T
  }

  try {
    return JSON.parse(text) as T
  } catch {
    throw new ApiError('The API returned an invalid JSON response.', response.status)
  }
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/health')
}

export function listDevices(): Promise<Device[]> {
  return request<Device[]>('/devices')
}

export function createDevice(payload: DeviceCreate): Promise<Device> {
  return request<Device>('/devices', { method: 'POST', body: payload })
}

export function getDevice(deviceId: string): Promise<Device> {
  return request<Device>(`/devices/${encodeURIComponent(deviceId)}`)
}

export function updateDevice(deviceId: string, payload: DeviceUpdate): Promise<Device> {
  return request<Device>(`/devices/${encodeURIComponent(deviceId)}`, {
    method: 'PATCH',
    body: payload,
  })
}

export function deleteDevice(deviceId: string): Promise<void> {
  return request<void>(`/devices/${encodeURIComponent(deviceId)}`, { method: 'DELETE' })
}

export function getBatteryProfile(deviceId: string): Promise<BatteryProfileResponse> {
  return request<BatteryProfileResponse>(
    `/devices/${encodeURIComponent(deviceId)}/profile`,
  )
}

export function updateBatteryProfile(
  deviceId: string,
  payload: BatteryProfileUpdate,
): Promise<BatteryProfileResponse> {
  return request<BatteryProfileResponse>(
    `/devices/${encodeURIComponent(deviceId)}/profile`,
    { method: 'PUT', body: payload },
  )
}

export function getLatestTelemetry(deviceId: string): Promise<LatestTelemetryResponse> {
  return request<LatestTelemetryResponse>(
    `/devices/${encodeURIComponent(deviceId)}/telemetry/latest`,
  )
}

export function getDeviceDiagnostics(
  deviceId: string,
  options: { days?: number; limit?: number } = {},
): Promise<DiagnosticsReport> {
  const query = new URLSearchParams()
  if (options.days !== undefined) {
    query.set('days', String(options.days))
  }
  if (options.limit !== undefined) {
    query.set('limit', String(options.limit))
  }
  const suffix = query.toString()
  return request<DiagnosticsReport>(
    `/devices/${encodeURIComponent(deviceId)}/diagnostics${suffix ? `?${suffix}` : ''}`,
  )
}

function telemetryQuery(options: TelemetryHistoryOptions): URLSearchParams {
  const query = new URLSearchParams()
  if (options.fromTs) {
    query.set('from_ts', options.fromTs)
  }
  if (options.toTs) {
    query.set('to_ts', options.toTs)
  }
  if (options.limit !== undefined) {
    query.set('limit', String(options.limit))
  }
  return query
}

export function getTelemetryHistory(
  deviceId: string,
  options: TelemetryHistoryOptions = {},
): Promise<TelemetrySample[]> {
  const query = telemetryQuery(options)
  if (!query.has('limit')) {
    query.set('limit', '200')
  }
  return request<TelemetrySample[]>(
    `/devices/${encodeURIComponent(deviceId)}/telemetry?${query.toString()}`,
  )
}

function filenameFromDisposition(header: string | null, fallback: string): string {
  if (!header) {
    return fallback
  }
  const match = /filename="?([^";]+)"?/i.exec(header)
  return match?.[1] ?? fallback
}

/**
 * Download telemetry history as a CSV file.
 *
 * Uses fetch + Blob so API errors surface as messages instead of replacing the
 * app with a raw error page.
 */
export async function downloadTelemetryCsv(
  deviceId: string,
  options: TelemetryHistoryOptions = {},
): Promise<string> {
  const query = telemetryQuery(options)
  const suffix = query.toString()
  const url = apiUrl(
    `/devices/${encodeURIComponent(deviceId)}/telemetry/export${suffix ? `?${suffix}` : ''}`,
  )

  let response: Response
  try {
    response = await fetch(url, { headers: { Accept: 'text/csv', ...authHeaders() } })
  } catch (error) {
    const reason = error instanceof Error ? error.message : 'network error'
    throw new ApiError(
      `Unable to reach the Volt Pulse API (${reason}). Is the backend running on port 8000?`,
      0,
    )
  }

  if (!response.ok) {
    if (response.status === 401) {
      notifyUnauthorized()
    }
    throw await errorFromResponse(response)
  }

  const blob = await response.blob()
  const filename = filenameFromDisposition(
    response.headers.get('Content-Disposition'),
    `volt-pulse-${deviceId}.csv`,
  )
  const objectUrl = URL.createObjectURL(blob)
  try {
    const anchor = document.createElement('a')
    anchor.href = objectUrl
    anchor.download = filename
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
  } finally {
    URL.revokeObjectURL(objectUrl)
  }
  return filename
}

export function pollDevice(deviceId: string): Promise<PollResponse> {
  return request<PollResponse>(`/devices/${encodeURIComponent(deviceId)}/poll`, {
    method: 'POST',
  })
}

export function getDeviceEvents(deviceId: string, limit = 50): Promise<DeviceEvent[]> {
  const query = new URLSearchParams({ limit: String(limit) })
  return request<DeviceEvent[]>(
    `/devices/${encodeURIComponent(deviceId)}/events?${query.toString()}`,
  )
}

export function calibrateDeviceSoc(
  deviceId: string,
  socPercent: number,
  note?: string,
): Promise<LatestTelemetryResponse> {
  const trimmedNote = note?.trim()
  return request<LatestTelemetryResponse>(
    `/devices/${encodeURIComponent(deviceId)}/soc/calibrate`,
    {
      method: 'POST',
      body: {
        soc_percent: socPercent,
        note: trimmedNote ? trimmedNote : null,
      },
    },
  )
}

export function recalculateDeviceTelemetry(
  deviceId: string,
): Promise<TelemetryRecalculationResponse> {
  return request<TelemetryRecalculationResponse>(
    `/devices/${encodeURIComponent(deviceId)}/telemetry/recalculate`,
    { method: 'POST' },
  )
}

export function sendTestNotification(
  locale?: 'en' | 'uk',
): Promise<TestNotificationResponse> {
  const query = locale ? `?${new URLSearchParams({ locale }).toString()}` : ''
  return request<TestNotificationResponse>(`/notifications/test${query}`, { method: 'POST' })
}

export function getDailyTelemetry(
  deviceId: string,
  options: { date?: string; tz?: string } = {},
): Promise<DailyReport> {
  const query = new URLSearchParams()
  if (options.date) {
    query.set('date', options.date)
  }
  if (options.tz) {
    query.set('tz', options.tz)
  }
  const suffix = query.toString()
  return request<DailyReport>(
    `/devices/${encodeURIComponent(deviceId)}/telemetry/daily${suffix ? `?${suffix}` : ''}`,
  )
}

export function getDailyChartPngUrl(
  deviceId: string,
  options: { date?: string; tz?: string; locale?: string } = {},
): string {
  const query = new URLSearchParams()
  if (options.date) {
    query.set('date', options.date)
  }
  if (options.tz) {
    query.set('tz', options.tz)
  }
  if (options.locale) {
    query.set('locale', options.locale)
  }
  const suffix = query.toString()
  return apiUrl(
    `/devices/${encodeURIComponent(deviceId)}/charts/daily.png${suffix ? `?${suffix}` : ''}`,
  )
}

export function sendDailyCharts(
  deviceId: string,
  options: { date?: string; tz?: string; locale?: string } = {},
): Promise<DailyChartNotificationResponse> {
  const query = new URLSearchParams()
  if (options.date) {
    query.set('date', options.date)
  }
  if (options.tz) {
    query.set('tz', options.tz)
  }
  if (options.locale) {
    query.set('locale', options.locale)
  }
  const suffix = query.toString()
  return request<DailyChartNotificationResponse>(
    `/devices/${encodeURIComponent(deviceId)}/notifications/daily-charts${suffix ? `?${suffix}` : ''}`,
    { method: 'POST' },
  )
}

export { DEFAULT_LATEST_EMPTY }
