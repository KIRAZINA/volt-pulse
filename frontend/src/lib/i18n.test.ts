import { describe, expect, it } from 'vitest'

import {
  LOCALE_STORAGE_KEY,
  MESSAGES,
  type Locale,
  type MessageKey,
  detectLocale,
  localeTag,
  primaryLanguage,
  resolveLocale,
  translate,
} from './i18n'

describe('detectLocale', () => {
  it('maps Ukrainian and Russian preferences to uk', () => {
    expect(detectLocale(['ru-RU', 'en-US'])).toBe('uk')
    expect(detectLocale(['uk-UA'])).toBe('uk')
    expect(detectLocale(['uk'])).toBe('uk')
    expect(detectLocale(['ru'])).toBe('uk')
  })

  it('honours the first supported preference', () => {
    // English is listed first, so it wins over the later Russian entry.
    expect(detectLocale(['en-US', 'ru'])).toBe('en')
    expect(detectLocale(['ru-UA', 'en-US'])).toBe('uk')
  })

  it('falls back to en for unsupported languages', () => {
    expect(detectLocale(['de-DE'])).toBe('en')
    expect(detectLocale(['fr-FR', 'es-ES'])).toBe('en')
    expect(detectLocale([])).toBe('en')
    expect(detectLocale(null)).toBe('en')
    expect(detectLocale(undefined)).toBe('en')
  })

  it('handles underscore-separated and mixed-case tags', () => {
    expect(detectLocale(['uk_UA'])).toBe('uk')
    expect(detectLocale(['EN-gb'])).toBe('en')
  })
})

describe('resolveLocale', () => {
  it('lets a manual override win over browser preferences', () => {
    expect(resolveLocale('en', ['uk-UA'])).toBe('en')
    expect(resolveLocale('uk', ['en-US'])).toBe('uk')
  })

  it('falls back to detection when there is no valid override', () => {
    expect(resolveLocale(null, ['uk-UA'])).toBe('uk')
    expect(resolveLocale('', ['uk-UA'])).toBe('uk')
    expect(resolveLocale('de', ['uk-UA'])).toBe('uk')
    expect(resolveLocale('de', ['de-DE'])).toBe('en')
  })
})

describe('localeTag', () => {
  it('returns the matching BCP-47 tag', () => {
    expect(localeTag('uk')).toBe('uk-UA')
    expect(localeTag('en')).toBe('en-US')
  })
})

describe('primaryLanguage', () => {
  it('extracts the primary subtag', () => {
    expect(primaryLanguage('uk-UA')).toBe('uk')
    expect(primaryLanguage('EN_us')).toBe('en')
    expect(primaryLanguage('  de-DE  ')).toBe('de')
  })
})

describe('dictionaries', () => {
  it('has the same keys in en and uk', () => {
    const enKeys = Object.keys(MESSAGES.en).sort()
    const ukKeys = Object.keys(MESSAGES.uk).sort()
    expect(ukKeys).toEqual(enKeys)
  })

  it('has no empty translations', () => {
    for (const locale of ['en', 'uk'] as const) {
      for (const [key, value] of Object.entries(MESSAGES[locale])) {
        expect(value.trim(), `${locale}:${key}`).not.toBe('')
      }
    }
  })

  it('keeps the same placeholders in both languages', () => {
    const placeholders = (value: string) => (value.match(/\{(\w+)\}/g) ?? []).sort()
    for (const key of Object.keys(MESSAGES.en) as MessageKey[]) {
      expect(placeholders(MESSAGES.uk[key]), key).toEqual(placeholders(MESSAGES.en[key]))
    }
  })
})

describe('translate', () => {
  it('interpolates named parameters', () => {
    expect(translate('en', 'delete.title', { name: 'Garage' })).toBe('Delete “Garage”?')
    expect(translate('uk', 'delete.title', { name: 'Garage' })).toBe('Видалити «Garage»?')
  })

  it('leaves unknown placeholders intact', () => {
    expect(translate('en', 'delete.title', {})).toBe('Delete “{name}”?')
  })

  it('returns the plain string when no params are passed', () => {
    expect(translate('en', 'common.retry')).toBe('Retry')
    expect(translate('uk', 'common.retry')).toBe('Повторити')
  })

  it('localizes durations and units', () => {
    expect(translate('en', 'runtime.fullTime')).toBe('Time to Full')
    expect(translate('uk', 'runtime.fullTime')).toBe('Час до повного заряду')
    expect(translate('en', 'daily.badge.measured')).toBe('Measured W')
    expect(translate('uk', 'daily.badge.measured')).toBe('Виміряно Вт')
  })
})

describe('LOCALE_STORAGE_KEY', () => {
  it('uses a stable namespaced key', () => {
    expect(LOCALE_STORAGE_KEY).toBe('volt-pulse.locale')
  })
})

describe('type coverage', () => {
  it('covers every locale', () => {
    const locales: Locale[] = ['en', 'uk']
    for (const locale of locales) {
      expect(Object.keys(MESSAGES[locale]).length).toBeGreaterThan(100)
    }
  })
})
