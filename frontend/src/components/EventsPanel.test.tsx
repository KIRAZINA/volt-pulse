import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { DeviceEvent } from '../api/types'
import { I18nProvider } from '../lib/i18nContext'
import { EventsPanel } from './EventsPanel'

function makeEvent(overrides: Partial<DeviceEvent> = {}): DeviceEvent {
  return {
    id: 1,
    device_id: 'device-1',
    event_type: 'grid_lost',
    severity: 'warning',
    message: 'Grid power lost; inverter switched to battery mode.',
    timestamp: '2026-12-22T12:00:00Z',
    metadata_json: null,
    ...overrides,
  }
}

function render(events: DeviceEvent[]): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <EventsPanel events={events} error={null} onRetry={() => undefined} />
    </I18nProvider>,
  )
}

function useLocale(locale: 'en' | 'uk'): void {
  const language = locale === 'uk' ? 'uk-UA' : 'en-US'
  vi.stubGlobal('navigator', { language, languages: [language] })
}

describe('EventsPanel', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('renders Ukrainian descriptions for grid_restored and grid_lost', () => {
    useLocale('uk')
    const markup = render([
      makeEvent({
        id: 1,
        event_type: 'grid_restored',
        severity: 'info',
        message: 'Grid power restored; inverter left battery mode.',
      }),
      makeEvent({
        id: 2,
        event_type: 'grid_lost',
        severity: 'warning',
        message: 'Grid power lost; inverter switched to battery mode.',
      }),
    ])

    expect(markup).toContain('Мережу відновлено')
    expect(markup).toContain('Інвертор повернувся до режиму мережі.')
    expect(markup).toContain('Мережу втрачено')
    expect(markup).toContain('Інвертор перейшов на живлення від батареї.')
    expect(markup).not.toContain('Grid power restored')
    expect(markup).not.toContain('Grid power lost')
  })

  it('renders English descriptions for grid_restored and grid_lost', () => {
    useLocale('en')
    const markup = render([
      makeEvent({
        id: 1,
        event_type: 'grid_restored',
        severity: 'info',
        message: 'Grid power restored; inverter left battery mode.',
      }),
      makeEvent({
        id: 2,
        event_type: 'grid_lost',
        severity: 'warning',
        message: 'Grid power lost; inverter switched to battery mode.',
      }),
    ])

    expect(markup).toContain('Grid Restored')
    expect(markup).toContain('Grid power restored; inverter left battery mode.')
    expect(markup).toContain('Grid Lost')
    expect(markup).toContain('Grid power lost; inverter switched to battery mode.')
  })

  it('falls back to the raw backend message for unknown event types', () => {
    useLocale('en')
    const markup = render([
      makeEvent({
        id: 1,
        event_type: 'custom_event',
        severity: 'info',
        message: 'Custom inverter note from backend.',
      }),
    ])

    expect(markup).toContain('Custom Event')
    expect(markup).toContain('Custom inverter note from backend.')
  })

  it('localizes known event descriptions with metadata details', () => {
    useLocale('en')
    const markup = render([
      makeEvent({
        id: 1,
        event_type: 'low_battery',
        severity: 'warning',
        message: 'Battery state of charge 15.0% is at or below the 20.0% threshold.',
        metadata_json: { calc_soc: 15, threshold: 20 },
      }),
      makeEvent({
        id: 2,
        event_type: 'telemetry_stale',
        severity: 'warning',
        message: 'No telemetry received from the device for 30 min.',
        metadata_json: { age_seconds: 1800 },
      }),
      makeEvent({
        id: 3,
        event_type: 'soc_calibrated',
        severity: 'info',
        message: 'Battery state of charge manually calibrated to 62.0%. Note: BMS sync',
        metadata_json: { soc_percent: 62, method: 'manual_calibration', note: 'BMS sync' },
      }),
      makeEvent({
        id: 4,
        event_type: 'high_discharge',
        severity: 'warning',
        message: 'High battery discharge: 25.0 A sustained for 180 s.',
        metadata_json: { battery_current: -25, duration_seconds: 180 },
      }),
      makeEvent({
        id: 5,
        event_type: 'telemetry_recovered',
        severity: 'info',
        message: 'Telemetry has resumed.',
      }),
    ])

    expect(markup).toContain(
      'Battery state of charge 15% is at or below the 20.0% threshold.',
    )
    expect(markup).toContain('No telemetry received from the device for 30 min.')
    expect(markup).toContain('Battery state of charge manually calibrated to 62%.')
    expect(markup).toContain('Note: BMS sync')
    expect(markup).toContain('High battery discharge: 25.0 A sustained for 180 s.')
    expect(markup).toContain('Telemetry has resumed.')
    expect(markup).not.toContain('мануально')
  })
})
