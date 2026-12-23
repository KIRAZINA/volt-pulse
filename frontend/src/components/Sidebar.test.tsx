import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Device } from '../api/types'
import { I18nProvider } from '../lib/i18nContext'
import { Sidebar, activateSidebarPage } from './Sidebar'

const device: Device = {
  id: 'device-1',
  external_device_id: 'mock-1',
  provider: 'mock',
  name: 'Garage Inverter',
  model: 'VP-MOCK-48',
  serial_number: 'MOCK-0001',
  is_active: true,
  preferred_locale: 'en',
  created_at: '2026-12-22T12:00:00Z',
  updated_at: '2026-12-22T12:00:00Z',
}

function render(page: 'overview' | 'charts' | 'battery' | 'settings'): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <Sidebar
        page={page}
        onNavigate={() => undefined}
        mobileOpen={false}
        onCloseMobile={() => undefined}
        health="ok"
        backendVersion="1.2.3"
        selectedDevice={device}
      />
    </I18nProvider>,
  )
}

describe('Sidebar', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('renders the brand, navigation items, device, and backend footer', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render('overview')
    expect(markup).toContain('Volt Pulse')
    expect(markup).toContain('Overview')
    expect(markup).toContain('Charts')
    expect(markup).toContain('Battery &amp; Health')
    expect(markup).toContain('Settings')
    expect(markup).toContain('Garage Inverter')
    expect(markup).toContain('Backend ok')
    expect(markup).toContain('v1.2.3')
  })

  it('marks only the active route with aria-current and active styling', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render('battery')
    expect(markup.match(/aria-current="page"/g)).toHaveLength(1)
    expect(markup.match(/sidebar-link-active/g)).toHaveLength(1)
    expect(markup).toMatch(/aria-current="page"[^>]*title="[^"]*"[^>]*>|<button[^>]*aria-current="page"/)
  })

  it('navigates and closes the mobile drawer through the shared handler', () => {
    const navigated: string[] = []
    let closed = 0
    activateSidebarPage(
      'settings',
      (page) => navigated.push(page),
      () => {
        closed += 1
      },
    )
    expect(navigated).toEqual(['settings'])
    expect(closed).toBe(1)
  })
})
