import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { LatestTelemetryResponse, TelemetrySample } from '../api/types'
import { I18nProvider } from '../lib/i18nContext'
import { SystemStatusCard } from './SystemStatusCard'

function makeSample(overrides: Partial<TelemetrySample> = {}): TelemetrySample {
  return {
    id: 1,
    device_id: 'device-1',
    timestamp: '2026-12-20T12:00:00Z',
    is_online: true,
    grid_voltage: 230,
    grid_frequency: 50,
    load_watts: null,
    load_percent: 10,
    pv_voltage: 0,
    pv_watts: 0,
    battery_voltage: 26.3,
    battery_current: 0,
    battery_power: 0,
    raw_soc: 80,
    temperature: 25,
    mode: 'grid',
    calc_soc: 80,
    soc_method: 'coulomb',
    ...overrides,
  }
}

function render(latest?: LatestTelemetryResponse, provider?: string | null): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <SystemStatusCard latest={latest} provider={provider} />
    </I18nProvider>,
  )
}

function latestWith(overrides: Partial<TelemetrySample> = {}): LatestTelemetryResponse {
  return { sample: makeSample(overrides), runtime_hours: null }
}

describe('SystemStatusCard', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows running on battery when discharging off grid', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render(
      latestWith({ mode: 'battery', battery_current: -12, grid_voltage: 0 }),
    )
    expect(markup).toContain('data-status="running-on-battery"')
    expect(markup).toContain('Running on battery')
    expect(markup).toContain('system-status-running-on-battery')
  })

  it('shows charging from grid when battery current is positive', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render(
      latestWith({ mode: 'grid', battery_current: 8, grid_voltage: 230 }),
    )
    expect(markup).toContain('data-status="charging-from-grid"')
    expect(markup).toContain('Charging from grid')
    expect(markup).toContain('system-status-charging-from-grid')
  })

  it('shows powered by grid when online with idle battery and grid present', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render(
      latestWith({ mode: 'grid', battery_current: 0, grid_voltage: 230 }),
    )
    expect(markup).toContain('data-status="powered-by-grid"')
    expect(markup).toContain('Powered by grid')
    expect(markup).toContain('system-status-powered-by-grid')
  })

  it('shows no recent data when offline or missing', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const offline = render(latestWith({ is_online: false }))
    expect(offline).toContain('data-status="no-recent-data"')
    expect(offline).toContain('No recent data')
    expect(offline).toContain('system-status-no-recent-data')

    const missing = render()
    expect(missing).toContain('data-status="no-recent-data"')
    expect(missing).toContain('No recent data')
  })

  it('localizes status labels in Ukrainian', () => {
    vi.stubGlobal('navigator', { language: 'uk-UA', languages: ['uk-UA'] })
    const battery = render(
      latestWith({ mode: 'battery', battery_current: -12, grid_voltage: 0 }),
    )
    expect(battery).toContain('Працює від батареї')

    const charging = render(
      latestWith({ mode: 'grid', battery_current: 8, grid_voltage: 230 }),
    )
    expect(charging).toContain('Заряджається від мережі')

    const grid = render(
      latestWith({ mode: 'grid', battery_current: 0, grid_voltage: 230 }),
    )
    expect(grid).toContain('Живлення від мережі')

    const noData = render()
    expect(noData).toContain('Немає свіжих даних')
  })

  it('shows the SmartESS freshness note only for SmartESS devices', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const smartess = render(latestWith(), 'smartess')
    expect(smartess).toContain('system-status-freshness')
    expect(smartess).toContain('SmartESS cloud telemetry updates roughly every 5 minutes.')

    const mock = render(latestWith(), 'mock')
    expect(mock).not.toContain('system-status-freshness')
    expect(mock).not.toContain('SmartESS cloud telemetry')
  })

  it('localizes the SmartESS freshness note in Ukrainian', () => {
    vi.stubGlobal('navigator', { language: 'uk-UA', languages: ['uk-UA'] })
    const markup = render(latestWith(), 'smartess')
    expect(markup).toContain(
      'Хмарна телеметрія SmartESS оновлюється приблизно кожні 5 хвилин.',
    )
  })
})
