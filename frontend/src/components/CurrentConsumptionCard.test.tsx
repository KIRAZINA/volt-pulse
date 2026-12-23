import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { I18nProvider } from '../lib/i18nContext'
import {
  CurrentConsumptionCard,
  type CurrentConsumptionCardProps,
} from './CurrentConsumptionCard'

function render(overrides: Partial<CurrentConsumptionCardProps> = {}): string {
  const props: CurrentConsumptionCardProps = {
    loadPowerW: null,
    loadPct: null,
    ...overrides,
  }
  return renderToStaticMarkup(
    <I18nProvider>
      <CurrentConsumptionCard {...props} />
    </I18nProvider>,
  )
}

describe('CurrentConsumptionCard', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('renders watts with load percentage subtitle', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render({ loadPowerW: 1250, loadPct: 42 })
    expect(markup).toContain('Current Home Consumption')
    expect(markup).toContain('1,250')
    expect(markup).toContain('Load 42.0%')
    expect(markup).not.toContain('consumption-card-fallback')
  })

  it('shows load percentage prominently when watts are missing on grid', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render({
      loadPct: 42,
      batteryVoltage: 26.3,
      batteryCurrent: -12,
      gridVoltage: 230,
      pvWatts: 0,
      mode: 'grid',
    })
    expect(markup).toContain('42.0')
    expect(markup).toContain('%')
    expect(markup).toContain('Power not reported · load 42.0%')
    expect(markup).toContain('consumption-card-pct')
    expect(markup).not.toContain('consumption-card-estimated')
    expect(markup).not.toContain('Est.')
  })

  it('estimates consumption from battery discharge when off grid', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render({
      loadPct: 10,
      batteryVoltage: 26.3,
      batteryCurrent: -12,
      gridVoltage: 0,
      pvWatts: 0,
      mode: 'battery',
    })
    expect(markup).toContain('316')
    expect(markup).toContain('Estimated from battery discharge')
    expect(markup).toContain('Est.')
    expect(markup).toContain('consumption-card-estimated')
    expect(markup).not.toContain('consumption-card-fallback')
  })

  it('does not estimate while charging or with significant PV', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const charging = render({
      loadPct: 20,
      batteryVoltage: 26.3,
      batteryCurrent: 5,
      gridVoltage: 0,
      pvWatts: 0,
      mode: 'battery',
    })
    expect(charging).not.toContain('consumption-card-estimated')
    expect(charging).toContain('Power not reported · load 20.0%')

    const solar = render({
      loadPct: 20,
      batteryVoltage: 26.3,
      batteryCurrent: -12,
      gridVoltage: 0,
      pvWatts: 800,
      mode: 'battery',
    })
    expect(solar).not.toContain('consumption-card-estimated')
  })

  it('shows an unavailable note when watts, percentage, and estimate are missing', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render()
    expect(markup).toContain('—')
    expect(markup).toContain('W')
    expect(markup).toContain('Load power not reported by this inverter.')
    expect(markup).toContain('consumption-card-fallback')
  })

  it('localizes the fallback note in Ukrainian', () => {
    vi.stubGlobal('navigator', { language: 'uk-UA', languages: ['uk-UA'] })
    const markup = render()
    expect(markup).toContain('Цей інвертор не повідомляє потужність навантаження.')
  })

  it('localizes the estimated badge and subtitle in Ukrainian', () => {
    vi.stubGlobal('navigator', { language: 'uk-UA', languages: ['uk-UA'] })
    const markup = render({
      loadPct: 10,
      batteryVoltage: 26.3,
      batteryCurrent: -12,
      gridVoltage: 0,
      pvWatts: 0,
      mode: 'battery',
    })
    expect(markup).toContain('Оцінка')
    expect(markup).toContain('Оцінка за розрядом батареї')
  })
})
