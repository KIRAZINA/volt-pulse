import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { LatestTelemetryResponse } from '../api/types'
import { RuntimeCard } from './RuntimeCard'

function telemetry(
  current: number,
  soc: number | null,
  runtime: number | null,
  charge: number | null,
): LatestTelemetryResponse {
  return {
    sample: {
      id: 1,
      device_id: 'device-1',
      timestamp: '2026-12-22T12:00:00Z',
      is_online: true,
      grid_voltage: null,
      grid_frequency: null,
      load_watts: null,
      load_percent: null,
      pv_voltage: null,
      pv_watts: null,
      battery_voltage: 12.5,
      battery_current: current,
      battery_power: null,
      raw_soc: null,
      temperature: null,
      mode: 'grid',
      calc_soc: soc,
      soc_method: 'coulomb',
      raw_payload: {},
    },
    runtime_hours: runtime,
    estimated_charge_minutes: charge,
  }
}

describe('RuntimeCard', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows the charging ETA in English even with Ukrainian browser preferences', () => {
    vi.stubGlobal('navigator', { language: 'uk-UA', languages: ['uk-UA'] })
    const latest = telemetry(27, 50, null, 115)
    const english = renderToStaticMarkup(<RuntimeCard latest={latest} />)
    expect(english).toContain('Time to Full')
    expect(english).toContain('1h 55m')
    expect(english).toContain('Charging at +27.0 A · ETA to 100%')
  })

  it('shows discharge runtime, idle, and full without a charge ETA', () => {
    const discharge = renderToStaticMarkup(<RuntimeCard latest={telemetry(-10, 99.5, 4.2, 174)} />)
    expect(discharge).toContain('Estimated Runtime')
    expect(discharge).toContain('4h 12m')
    expect(discharge).not.toContain('Time to Full')

    const idle = renderToStaticMarkup(<RuntimeCard latest={telemetry(0, 50, null, null)} />)
    expect(idle).toContain('Idle')

    const full = renderToStaticMarkup(<RuntimeCard latest={telemetry(2, 99.5, null, 174)} />)
    expect(full).toContain('Fully charged')
    expect(full).not.toContain('Time to Full')
  })

  it('shows charging when an ETA is unavailable', () => {
    const card = renderToStaticMarkup(<RuntimeCard latest={telemetry(0.5, 50, null, null)} />)
    expect(card).toContain('Charging · ETA unavailable')
    expect(card).not.toContain('Time to Full')
  })
})
