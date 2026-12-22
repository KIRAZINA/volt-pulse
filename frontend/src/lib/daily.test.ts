import { describe, expect, it } from 'vitest'

import type { DailyPoint, DailyReport } from '../api/types'
import {
  DAILY_MAX_GAP_MS,
  buildGridBands,
  buildTimeTicks,
  consumptionInfo,
  dailyBounds,
  hasSinglePoint,
  localHourLabel,
  toChartPoints,
  todayInTimeZone,
  withGapMarkers,
} from './daily'

function point(overrides: Partial<DailyPoint> = {}): DailyPoint {
  return {
    timestamp: '2026-12-20T00:00:00Z',
    grid_voltage: 230,
    grid_present: true,
    grid_state: 'on',
    consumption_watts: 300,
    consumption_source: 'measured',
    load_percent: 25,
    mode: 'grid',
    ...overrides,
  }
}

function chartPoint(overrides: Partial<ReturnType<typeof toChartPoints>[number]> = {}) {
  return {
    time: Date.parse('2026-12-20T00:00:00Z'),
    hour: '02:00',
    measuredWatts: null,
    estimatedWatts: null,
    loadPercent: null,
    gridVoltage: 230,
    gridState: 'on' as const,
    gridPresent: true,
    isGap: false,
    ...overrides,
  }
}

function reportWith(points: DailyPoint[]): DailyReport {
  return {
    device_id: 'dev-1',
    day: '2026-12-20',
    timezone: 'Europe/Kyiv',
    window_start: '2026-12-19T22:00:00Z',
    window_end: '2026-12-20T22:00:00Z',
    sample_count: points.length,
    points,
    summary: {
      uptime_minutes: 0,
      outage_minutes: 0,
      outage_count: 0,
      grid_voltage_min: null,
      grid_voltage_avg: null,
      grid_voltage_max: null,
      peak_consumption_watts: null,
      avg_consumption_watts: null,
      peak_load_percent: null,
      avg_load_percent: null,
      measured_sample_count: 0,
      estimated_sample_count: 0,
      load_percent_sample_count: 0,
    },
  }
}

describe('todayInTimeZone', () => {
  it('uses the requested zone instead of the UTC date', () => {
    const now = new Date('2026-12-20T22:30:00Z')

    expect(todayInTimeZone('Europe/Kyiv', now)).toBe('2026-12-21')
    expect(todayInTimeZone('UTC', now)).toBe('2026-12-20')
  })

  it('falls back to the local calendar date for an invalid zone', () => {
    const now = new Date(2026, 0, 2, 12, 0, 0)

    expect(todayInTimeZone('Not/AZone', now)).toBe('2026-01-02')
  })
})

describe('localHourLabel and buildTimeTicks', () => {
  it('formats hours in the report timezone', () => {
    expect(localHourLabel('2026-12-20T00:00:00Z', 'Europe/Kyiv')).toBe('02:00')
  })

  it('builds elapsed-time ticks for a 23-hour DST day', () => {
    const start = Date.parse('2026-03-28T22:00:00Z')
    const end = Date.parse('2026-03-29T21:00:00Z')

    const ticks = buildTimeTicks(start, end, 7)

    expect(ticks).toHaveLength(7)
    expect(ticks[0]).toBe(start)
    expect(ticks[6]).toBe(end)
    const step = (end - start) / 6
    expect(ticks[1] - ticks[0]).toBeCloseTo(step, 0)
    expect(ticks[3] - ticks[2]).toBeCloseTo(step, 0)
  })

  it('builds elapsed-time ticks for a 25-hour DST day', () => {
    const start = Date.parse('2026-10-24T21:00:00Z')
    const end = Date.parse('2026-10-25T22:00:00Z')

    const ticks = buildTimeTicks(start, end, 7)

    expect(ticks).toHaveLength(7)
    expect(ticks[6] - ticks[0]).toBe(25 * 60 * 60 * 1000)
  })

  it('returns no ticks for invalid or inverted windows', () => {
    expect(buildTimeTicks('2026-12-20T22:00:00Z', '2026-12-19T22:00:00Z')).toEqual([])
    expect(buildTimeTicks('not-a-date', '2026-12-19T22:00:00Z')).toEqual([])
    expect(buildTimeTicks('2026-12-19T22:00:00Z', '2026-12-20T22:00:00Z', 1)).toEqual([])
  })
})

describe('toChartPoints', () => {
  it('keeps measured, estimated, and percent consumption separate', () => {
    const points = toChartPoints(
      [
        point({
          timestamp: '2026-12-20T00:00:00Z',
          consumption_watts: 300,
          consumption_source: 'measured',
          load_percent: 25,
        }),
        point({
          timestamp: '2026-12-20T01:00:00Z',
          consumption_watts: 200,
          consumption_source: 'estimated_battery_power',
          grid_voltage: null,
          grid_present: false,
          grid_state: 'off',
          load_percent: 40,
        }),
        point({
          timestamp: '2026-12-20T02:00:00Z',
          consumption_watts: null,
          consumption_source: 'load_percent',
          load_percent: 55,
          grid_voltage: null,
          grid_present: null,
          grid_state: 'unknown',
        }),
      ],
      'Europe/Kyiv',
    )

    expect(points.map((p) => p.measuredWatts)).toEqual([300, null, null])
    expect(points.map((p) => p.estimatedWatts)).toEqual([null, 200, null])
    expect(points.map((p) => p.loadPercent)).toEqual([null, null, 55])
    expect(points.map((p) => p.gridState)).toEqual(['on', 'off', 'unknown'])
    expect(points.map((p) => p.gridPresent)).toEqual([true, false, null])
    expect(points.every((p) => p.isGap === false)).toBe(true)
  })
})

describe('withGapMarkers', () => {
  it('inserts an empty gap row between observations separated by too much time', () => {
    const start = Date.parse('2026-12-20T00:00:00Z')
    const points = [
      chartPoint({ time: start }),
      chartPoint({ time: start + DAILY_MAX_GAP_MS + 60_000 }),
    ]

    const result = withGapMarkers(points)

    expect(result).toHaveLength(3)
    expect(result[1].isGap).toBe(true)
    expect(result[1].measuredWatts).toBeNull()
    expect(result[1].estimatedWatts).toBeNull()
    expect(result[1].loadPercent).toBeNull()
    expect(result[1].gridVoltage).toBeNull()
    expect(result[1].gridState).toBe('unknown')
    expect(result[1].time).toBe(Math.round(start + (DAILY_MAX_GAP_MS + 60_000) / 2))
  })

  it('does not insert a gap marker at exactly the threshold or for a single point', () => {
    const start = Date.parse('2026-12-20T00:00:00Z')
    const boundary = [
      chartPoint({ time: start }),
      chartPoint({ time: start + DAILY_MAX_GAP_MS }),
    ]

    expect(withGapMarkers(boundary)).toHaveLength(2)
    expect(withGapMarkers([chartPoint({ time: start })])).toHaveLength(1)
    expect(withGapMarkers([])).toEqual([])
  })
})

describe('consumptionInfo', () => {
  it('reports no consumption data when every source is absent', () => {
    const info = consumptionInfo([chartPoint()])

    expect(info).toMatchObject({
      mode: 'none',
      hasMeasured: false,
      hasEstimated: false,
      hasPercent: false,
      badge: 'No data',
    })
  })

  it('distinguishes measured watts, estimated watts, and percent-only days', () => {
    expect(consumptionInfo([chartPoint({ measuredWatts: 250 })])).toMatchObject({
      mode: 'watts',
      badge: 'Measured W',
    })
    expect(consumptionInfo([chartPoint({ estimatedWatts: 120 })])).toMatchObject({
      mode: 'watts',
      badge: 'Estimated W',
      subtitle: 'Apartment consumption (~W estimated)',
    })
    expect(consumptionInfo([chartPoint({ loadPercent: 42 })])).toMatchObject({
      mode: 'percent',
      badge: '% load',
      subtitle: 'Load % of inverter rating',
    })
  })

  it('labels mixed measured + estimated watts', () => {
    const info = consumptionInfo([
      chartPoint({ measuredWatts: 250 }),
      chartPoint({ estimatedWatts: 120 }),
    ])

    expect(info.mode).toBe('watts')
    expect(info.badge).toBe('Mixed W')
    expect(info.subtitle).toBe('Apartment consumption (measured + estimated W)')
  })

  it('labels mixed watts and percent fallback', () => {
    const info = consumptionInfo([
      chartPoint({ measuredWatts: 250 }),
      chartPoint({ loadPercent: 42 }),
    ])

    expect(info.mode).toBe('mixed')
    expect(info.badge).toBe('Mixed W + %')
    expect(info.hasMeasured).toBe(true)
    expect(info.hasEstimated).toBe(false)
    expect(info.hasPercent).toBe(true)
    expect(info.subtitle).toBe('Apartment consumption (W) + load % fallback')
  })

  it('localizes badges and subtitles for Ukrainian', () => {
    expect(consumptionInfo([chartPoint({ measuredWatts: 250 })], 'uk')).toMatchObject({
      badge: 'Виміряно Вт',
      subtitle: 'Споживання квартири (Вт)',
    })
    expect(consumptionInfo([chartPoint({ estimatedWatts: 120 })], 'uk')).toMatchObject({
      badge: 'Оцінка Вт',
      subtitle: 'Споживання квартири (~Вт, оцінка)',
    })
    expect(consumptionInfo([chartPoint({ loadPercent: 42 })], 'uk')).toMatchObject({
      badge: '% навантаження',
      subtitle: 'Навантаження у % від номіналу інвертора',
    })
    expect(consumptionInfo([chartPoint()], 'uk').badge).toBe('Немає даних')
  })
})

describe('buildGridBands', () => {
  it('merges contiguous ON intervals and splits OFF intervals', () => {
    const start = Date.parse('2026-12-20T00:00:00Z')
    const hour = 3_600_000
    const points = [
      chartPoint({ time: start, gridState: 'on' }),
      chartPoint({ time: start + hour, gridState: 'on' }),
      chartPoint({ time: start + 2 * hour, gridState: 'off', gridVoltage: 0 }),
      chartPoint({ time: start + 3 * hour, gridState: 'off', gridVoltage: 0 }),
      chartPoint({ time: start + 4 * hour, gridState: 'on' }),
    ]

    expect(buildGridBands(points)).toEqual([
      { start, end: start + 2 * hour, state: 'on' },
      { start: start + 2 * hour, end: start + 4 * hour, state: 'off' },
    ])
  })

  it('skips unknown states, telemetry gaps, and gap marker rows', () => {
    const start = Date.parse('2026-12-20T00:00:00Z')
    const hour = 3_600_000
    const points = [
      chartPoint({ time: start, gridState: 'on' }),
      chartPoint({ time: start + hour, gridState: 'unknown', gridVoltage: null }),
      chartPoint({ time: start + 2 * hour, gridState: 'on' }),
      chartPoint({ time: start + 2 * hour + 5000, isGap: true, gridState: 'unknown' }),
      chartPoint({ time: start + 3 * hour, gridState: 'on' }),
      chartPoint({ time: start + 5 * hour, gridState: 'on' }),
      chartPoint({ time: start + 6 * hour, gridState: 'off' }),
    ]

    expect(buildGridBands(points)).toEqual([
      { start: start + 5 * hour, end: start + 6 * hour, state: 'on' },
    ])
  })

  it('handles fewer than two points', () => {
    const start = Date.parse('2026-12-20T00:00:00Z')

    expect(buildGridBands([chartPoint({ time: start })])).toEqual([])
    expect(buildGridBands([])).toEqual([])
  })
})

describe('hasSinglePoint and dailyBounds', () => {
  it('detects a single observation even when a gap marker is present', () => {
    const start = Date.parse('2026-12-20T00:00:00Z')
    const single = [chartPoint({ time: start })]
    const singleWithGap = withGapMarkers([
      chartPoint({ time: start }),
      chartPoint({ time: start + DAILY_MAX_GAP_MS + 60_000 }),
    ])

    expect(hasSinglePoint(single)).toBe(true)
    expect(hasSinglePoint(singleWithGap)).toBe(false)
    expect(hasSinglePoint([])).toBe(false)
    expect(hasSinglePoint([chartPoint({ time: start, isGap: true })])).toBe(false)
  })

  it('returns the report window bounds or null when invalid', () => {
    expect(dailyBounds(reportWith([]))).toEqual([
      Date.parse('2026-12-19T22:00:00Z'),
      Date.parse('2026-12-20T22:00:00Z'),
    ])
    expect(dailyBounds(null)).toBeNull()
    const inverted = reportWith([])
    inverted.window_end = inverted.window_start
    expect(dailyBounds(inverted)).toBeNull()
  })
})
