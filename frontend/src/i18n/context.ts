import { createContext } from 'react'
import type { LanguageCode } from '../types'
import type { TranslationKey } from './types'

export type TranslationParams = Record<string, string | number>

export type I18nContextValue = {
  locale: LanguageCode
  setLocale: (locale: LanguageCode) => void
  t: (key: TranslationKey, params?: TranslationParams) => string
  formatDateTime: (date: string | Date) => string
  formatNumber: (value: number) => string
}

export const I18nContext = createContext<I18nContextValue | null>(null)
