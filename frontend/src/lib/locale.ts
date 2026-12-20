export type AlertLocale = 'en' | 'uk'

const SUPPORTED_LOCALES: readonly AlertLocale[] = ['en', 'uk']

function primaryLocale(tag: string): string {
  return tag.trim().replace(/_/g, '-').split('-')[0].toLowerCase()
}

/**
 * Pick the alert locale from the browser's preferred languages.
 * Ukrainian (`uk`, `uk-UA`, ...) selects `uk`; everything else falls back to `en`.
 */
export function detectAlertLocale(): AlertLocale {
  if (typeof navigator === 'undefined') {
    return 'en'
  }
  const candidates =
    navigator.languages && navigator.languages.length > 0
      ? navigator.languages
      : [navigator.language]
  for (const tag of candidates) {
    if (!tag) {
      continue
    }
    const primary = primaryLocale(tag)
    if ((SUPPORTED_LOCALES as readonly string[]).includes(primary)) {
      return primary as AlertLocale
    }
  }
  return 'en'
}
