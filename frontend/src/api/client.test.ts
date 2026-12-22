import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  API_TOKEN_STORAGE_KEY,
  ApiError,
  clearStoredApiToken,
  getStoredApiToken,
  listDevices,
  onUnauthorized,
  pollDevice,
  setStoredApiToken,
} from './client'

function fakeStorage(): Storage {
  const values = new Map<string, string>()
  return {
    get length() {
      return values.size
    },
    clear: () => values.clear(),
    getItem: (key: string) => values.get(key) ?? null,
    key: (index: number) => Array.from(values.keys())[index] ?? null,
    removeItem: (key: string) => {
      values.delete(key)
    },
    setItem: (key: string, value: string) => {
      values.set(key, value)
    },
  }
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('API token client helpers', () => {
  beforeEach(() => {
    vi.stubGlobal('localStorage', fakeStorage())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('stores, reads, and clears the token with trimmed values', () => {
    expect(getStoredApiToken()).toBeNull()

    setStoredApiToken('  secret-token  ')

    expect(getStoredApiToken()).toBe('secret-token')
    expect(localStorage.getItem(API_TOKEN_STORAGE_KEY)).toBe('secret-token')

    clearStoredApiToken()

    expect(getStoredApiToken()).toBeNull()
    expect(localStorage.getItem(API_TOKEN_STORAGE_KEY)).toBeNull()
  })

  it('does not attach an Authorization header when no token is stored', async () => {
    let capturedInit: RequestInit | undefined
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
        capturedInit = init
        return jsonResponse([])
      }),
    )

    await listDevices()

    const headers = capturedInit?.headers as Record<string, string>
    expect(headers.Accept).toBe('application/json')
    expect(headers.Authorization).toBeUndefined()
  })

  it('attaches the Bearer token to API requests when a token is stored', async () => {
    setStoredApiToken('secret-token')
    const capturedInits: RequestInit[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
        capturedInits.push(init ?? {})
        return jsonResponse({ sample: null, runtime_hours: null, events: [] })
      }),
    )

    await listDevices()
    await pollDevice('device-1')

    expect(capturedInits).toHaveLength(2)
    for (const init of capturedInits) {
      const headers = init.headers as Record<string, string>
      expect(headers.Authorization).toBe('Bearer secret-token')
    }
    expect(capturedInits[1].method).toBe('POST')
  })

  it('notifies unauthorized listeners and throws a clean ApiError on 401', async () => {
    setStoredApiToken('wrong-token')
    const listener = vi.fn()
    const unsubscribe = onUnauthorized(listener)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ detail: 'Unauthorized' }, 401)),
    )

    await expect(listDevices()).rejects.toMatchObject({
      name: 'ApiError',
      status: 401,
      detail: 'Unauthorized',
    })
    await expect(listDevices()).rejects.toBeInstanceOf(ApiError)
    expect(listener).toHaveBeenCalledTimes(2)

    unsubscribe()
    await expect(listDevices()).rejects.toBeInstanceOf(ApiError)
    expect(listener).toHaveBeenCalledTimes(2)

    const error = await listDevices().catch((reason: unknown) => reason)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(401)
    expect((error as ApiError).detail).toBe('Unauthorized')
  })

  it('does not notify unauthorized listeners for non-401 errors', async () => {
    const listener = vi.fn()
    const unsubscribe = onUnauthorized(listener)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ detail: 'Not found' }, 404)),
    )

    try {
      await expect(listDevices()).rejects.toMatchObject({ status: 404, detail: 'Not found' })
      expect(listener).not.toHaveBeenCalled()
    } finally {
      unsubscribe()
    }
  })
})
