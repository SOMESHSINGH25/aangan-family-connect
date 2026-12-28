import { languageCodes, type LanguageCode, type PreferredLanguage } from '../types'

export const preferredLanguages: PreferredLanguage[] = languageCodes.map((code) => ({ code }))

const englishLanguageNames: Record<LanguageCode, string> = {
  'en-IN': 'English',
  'hi-IN': 'Hindi',
  'bn-IN': 'Bengali',
  'gu-IN': 'Gujarati',
  'kn-IN': 'Kannada',
  'ml-IN': 'Malayalam',
  'mr-IN': 'Marathi',
  'od-IN': 'Odia',
  'pa-IN': 'Punjabi',
  'ta-IN': 'Tamil',
  'te-IN': 'Telugu',
}

export function isLanguageCode(value: unknown): value is LanguageCode {
  return typeof value === 'string' && languageCodes.some((code) => code === value)
}

export function getLanguageName(languageCode: string, interfaceLanguage: LanguageCode = 'en-IN'): string {
  if (!isLanguageCode(languageCode)) return languageCode
  if (interfaceLanguage === 'en-IN') return englishLanguageNames[languageCode]
  const language = languageCode === 'od-IN' ? 'or' : languageCode.split('-')[0]
  try {
    return new Intl.DisplayNames([interfaceLanguage], { type: 'language' }).of(language) ?? englishLanguageNames[languageCode]
  } catch {
    return englishLanguageNames[languageCode]
  }
}
