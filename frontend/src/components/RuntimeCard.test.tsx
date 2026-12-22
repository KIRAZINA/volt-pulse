import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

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
  it('shows the charging ETA and current in both locales', () => {
    const latest = telemetry(29, 50, null, 174)
    const english = renderToStaticMarkup(<RuntimeCard latest={latest} locale="en" />)
    expect(english).toContain('Time to Full')
    expect(english).toContain('2h 54m')
    expect(english).toMatch(/Charging at \+29[.,]0 A · ETA to 100%/)

    const ukrainian = renderToStaticMarkup(<RuntimeCard latest={latest} locale="uk" />)
    expect(ukrainian).toContain('Час до повного заряду')
    expect(ukrainian).toContain('2 год 54 хв')
  })

  it('shows discharge runtime, idle, and full without a charge ETA', () => {
    const discharge = renderToStaticMarkup(<RuntimeCard latest={telemetry(-10, 99.5, 4.2, 174)} locale="en" />)
    expect(discharge).toContain('Estimated Runtime')
    expect(discharge).toContain('4h 12m')
    expect(discharge).not.toContain('Time to Full')

    const idle = renderToStaticMarkup(<RuntimeCard latest={telemetry(0, 50, null, null)} locale="en" />)
    expect(idle).toContain('Idle')

    const full = renderToStaticMarkup(<RuntimeCard latest={telemetry(2, 99.5, null, 174)} locale="en" />)
    expect(full).toContain('Fully charged')
    expect(full).not.toContain('Time to Full')
  })
})
