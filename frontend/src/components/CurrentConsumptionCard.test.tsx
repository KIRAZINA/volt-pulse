import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { I18nProvider } from '../lib/i18nContext'
import { CurrentConsumptionCard } from './CurrentConsumptionCard'

function render(loadPowerW: number | null, loadPct: number | null): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <CurrentConsumptionCard loadPowerW={loadPowerW} loadPct={loadPct} />
    </I18nProvider>,
  )
}

describe('CurrentConsumptionCard', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('renders watts with load percentage subtitle', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render(1250, 42)
    expect(markup).toContain('Current Home Consumption')
    expect(markup).toContain('1,250')
    expect(markup).toContain('Load 42.0%')
    expect(markup).not.toContain('consumption-card-fallback')
  })

  it('falls back to — W with a single load percentage note when watts are missing', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render(null, 42)
    const note = 'Power not reported · load 42.0%'
    expect(markup).toContain('—')
    expect(markup).toContain('W')
    expect(markup.split(note)).toHaveLength(2)
    expect(markup).toContain('consumption-card-fallback')
  })

  it('shows an unavailable note when both watts and percentage are missing', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    const markup = render(null, null)
    expect(markup).toContain('—')
    expect(markup).toContain('Load power not reported by this inverter.')
    expect(markup).toContain('consumption-card-fallback')
  })

  it('localizes the fallback note in Ukrainian', () => {
    vi.stubGlobal('navigator', { language: 'uk-UA', languages: ['uk-UA'] })
    const markup = render(null, null)
    expect(markup).toContain('Цей інвертор не повідомляє потужність навантаження.')
  })
})
