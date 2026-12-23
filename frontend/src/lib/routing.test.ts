import { describe, expect, it } from 'vitest'

import { DEFAULT_PAGE, PAGE_IDS, isPageId, pageHash, parseHash } from './routing'

describe('routing', () => {
  it('lists all supported pages', () => {
    expect(PAGE_IDS).toEqual(['overview', 'charts', 'battery', 'settings'])
    expect(DEFAULT_PAGE).toBe('overview')
  })

  it('parses valid page hashes', () => {
    expect(parseHash('#/overview')).toBe('overview')
    expect(parseHash('#/charts')).toBe('charts')
    expect(parseHash('#/battery')).toBe('battery')
    expect(parseHash('#/settings')).toBe('settings')
  })

  it('accepts hashes with extra slashes, whitespace, or query strings', () => {
    expect(parseHash(' #/charts/ ')).toBe('charts')
    expect(parseHash('#/settings?tab=device')).toBe('settings')
  })

  it('falls back to overview for empty, malformed, or unknown hashes', () => {
    expect(parseHash('')).toBe('overview')
    expect(parseHash('#')).toBe('overview')
    expect(parseHash('#/')).toBe('overview')
    expect(parseHash('#battery')).toBe('overview')
    expect(parseHash('#/unknown')).toBe('overview')
    expect(parseHash('#/overview/extra')).toBe('overview')
    expect(parseHash('/charts')).toBe('overview')
  })

  it('builds canonical page hashes', () => {
    for (const page of PAGE_IDS) {
      expect(pageHash(page)).toBe(`#/${page}`)
      expect(parseHash(pageHash(page))).toBe(page)
    }
  })

  it('narrows page ids', () => {
    expect(isPageId('battery')).toBe(true)
    expect(isPageId('unknown')).toBe(false)
  })
})
