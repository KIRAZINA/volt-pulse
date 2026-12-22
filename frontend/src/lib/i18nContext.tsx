import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'

import {
  type Locale,
  type MessageKey,
  type TranslateParams,
  initialLocale,
  localeTag,
  storeLocale,
  translate,
} from './i18n'

export interface I18nContextValue {
  locale: Locale
  tag: string
  t: (key: MessageKey, params?: TranslateParams) => string
  setLocale: (locale: Locale) => void
  toggleLocale: () => void
}

const I18nContext = createContext<I18nContextValue | null>(null)

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(() => initialLocale())

  useEffect(() => {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = locale
    }
  }, [locale])

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next)
    storeLocale(next)
  }, [])

  const toggleLocale = useCallback(() => {
    setLocaleState((current) => {
      const next: Locale = current === 'uk' ? 'en' : 'uk'
      storeLocale(next)
      return next
    })
  }, [])

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      tag: localeTag(locale),
      t: (key, params) => translate(locale, key, params),
      setLocale,
      toggleLocale,
    }),
    [locale, setLocale, toggleLocale],
  )

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useI18n(): I18nContextValue {
  const context = useContext(I18nContext)
  if (!context) {
    throw new Error('useI18n must be used inside an I18nProvider.')
  }
  return context
}
