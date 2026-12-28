import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import english from './locales/en-IN.json'
import bengali from './locales/bn-IN.json'
import gujarati from './locales/gu-IN.json'
import hindi from './locales/hi-IN.json'
import kannada from './locales/kn-IN.json'
import malayalam from './locales/ml-IN.json'
import marathi from './locales/mr-IN.json'
import odia from './locales/od-IN.json'
import punjabi from './locales/pa-IN.json'
import tamil from './locales/ta-IN.json'
import telugu from './locales/te-IN.json'
import { isLanguageCode } from '../services/languages'
import type { LanguageCode } from '../types'
import { I18nContext } from './context'
import type { TranslationKey } from './types'

type Dictionary = Record<TranslationKey, string>

const dictionaries = {
  'en-IN': english,
  'hi-IN': hindi,
  'bn-IN': bengali,
  'gu-IN': gujarati,
  'kn-IN': kannada,
  'ml-IN': malayalam,
  'mr-IN': marathi,
  'od-IN': odia,
  'pa-IN': punjabi,
  'ta-IN': tamil,
  'te-IN': telugu,
} satisfies Record<LanguageCode, Dictionary>

const localeStorageKey = 'aangan-interface-language'

function getInitialLocale(): LanguageCode {
  const saved = window.localStorage.getItem(localeStorageKey)
  return isLanguageCode(saved) ? saved : 'en-IN'
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<LanguageCode>(getInitialLocale)

  const setLocale = useCallback((nextLocale: LanguageCode) => {
    setLocaleState(nextLocale)
    window.localStorage.setItem(localeStorageKey, nextLocale)
  }, [])

  const t = useCallback((key: TranslationKey, params?: Record<string, string | number>) => {
    const template = dictionaries[locale][key] ?? dictionaries['en-IN'][key] ?? key
    return template.replace(/\{([^}]+)\}/g, (match, name: string) => {
      const value = params?.[name]
      return value === undefined ? match : String(value)
    })
  }, [locale])

  const formatDateTime = useCallback((date: string | Date) => new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(typeof date === 'string' ? new Date(date) : date), [locale])

  const formatNumber = useCallback((value: number) => new Intl.NumberFormat(locale).format(value), [locale])

  useEffect(() => {
    document.documentElement.lang = locale
    document.title = t('app.documentTitle')
    const description = document.querySelector<HTMLMetaElement>('meta[name="description"]')
    if (description) description.content = t('app.metaDescription')
  }, [locale, t])

  const value = useMemo(() => ({ locale, setLocale, t, formatDateTime, formatNumber }), [locale, setLocale, t, formatDateTime, formatNumber])
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}
