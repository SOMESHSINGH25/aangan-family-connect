import { Bell, Check, Globe2, ShieldCheck, UserRound } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useI18n } from '../i18n'
import { AuthApiError } from '../services/authService'
import { getLanguageName, isLanguageCode, preferredLanguages } from '../services/languages'
import type { TranslationKey } from '../i18n/types'
import type { AppUser, LanguageCode } from '../types'

type SettingsPageProps = {
  user: AppUser
  notificationsEnabled: boolean
  onSave: (displayName: string, preferredLanguage: LanguageCode, interfaceLanguage: LanguageCode, notificationsEnabled: boolean) => Promise<void>
}

export function SettingsPage({ user, notificationsEnabled, onSave }: SettingsPageProps) {
  const { locale, setLocale, t } = useI18n()
  const [displayName, setDisplayName] = useState(user.displayName)
  const [preferredLanguage, setPreferredLanguage] = useState<LanguageCode>(user.preferredLanguage)
  const [interfaceLanguage, setInterfaceLanguage] = useState<LanguageCode>(user.interfaceLanguage)
  const [notifications, setNotifications] = useState(notificationsEnabled)
  const [notice, setNotice] = useState<TranslationKey | ''>('')
  const [saving, setSaving] = useState(false)
  const [isError, setIsError] = useState(false)

  const cancel = () => {
    setDisplayName(user.displayName)
    setPreferredLanguage(user.preferredLanguage)
    setInterfaceLanguage(user.interfaceLanguage)
    setLocale(user.interfaceLanguage)
    setNotifications(notificationsEnabled)
    setNotice('settings.cancelled')
    setIsError(false)
  }

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (displayName.trim().length < 2) {
      setNotice('settings.invalidName')
      setIsError(true)
      return
    }

    setSaving(true)
    setNotice('')
    setIsError(false)
    try {
      await onSave(displayName.trim(), preferredLanguage, interfaceLanguage, notifications)
      setNotice('settings.profileSaved')
    } catch (error) {
      setNotice(error instanceof AuthApiError && error.status === 401 ? 'errors.sessionExpired' : 'settings.saveError')
      setIsError(true)
    } finally {
      setSaving(false)
    }
  }

  const updateInterfaceLanguage = (value: string) => {
    if (!isLanguageCode(value)) return
    setInterfaceLanguage(value)
    setLocale(value)
    setNotice('')
    setIsError(false)
  }

  const updatePreferredLanguage = (value: string) => {
    if (!isLanguageCode(value)) return
    setPreferredLanguage(value)
    setNotice('')
    setIsError(false)
  }

  return (
    <div className="page-stack">
      <section className="page-intro-row">
        <div><span className="section-kicker">{t('settings.kicker')}</span><h1>{t('settings.title')}</h1><p>{t('settings.description')}</p></div>
        <span className="local-only-badge"><ShieldCheck size={14} /> {t('settings.accountConnected')}</span>
      </section>
      <form className="settings-layout" onSubmit={(event) => { void save(event) }}>
        <section className="settings-main">
          <div className="settings-section">
            <div className="settings-section-heading"><span className="settings-heading-icon"><UserRound size={18} /></span><span><h2>{t('settings.profileHeading')}</h2><p>{t('settings.profileDescription')}</p></span></div>
            <label className="settings-field">{t('settings.displayName')}<input value={displayName} onChange={(event) => { setDisplayName(event.target.value); setNotice('') }} autoComplete="name" required minLength={2} maxLength={100} /></label>
            <label className="settings-field">{t('settings.email')}<span className="input-readonly">{user.email}<small>{t('settings.emailReadOnly')}</small></span></label>
            <div className="settings-field"><span>{t('settings.accountMode')}</span><span className="input-readonly"><span className="local-status-dot" /> {t('settings.accountConnected')}</span></div>
          </div>

          <div className="settings-section">
            <div className="settings-section-heading"><span className="settings-heading-icon"><Globe2 size={18} /></span><span><h2>{t('settings.languageHeading')}</h2><p>{t('settings.languageDescription')}</p></span></div>
            <label className="settings-field">{t('settings.interfaceLanguage')}
              <select value={interfaceLanguage} onChange={(event) => updateInterfaceLanguage(event.target.value)}>
                {preferredLanguages.map((language) => <option key={language.code} value={language.code}>{getLanguageName(language.code, locale)} ({language.code})</option>)}
              </select>
              <small className="settings-field-help">{t('settings.interfaceHelp')}</small>
            </label>
            <label className="settings-field">{t('settings.preferredLanguage')}
              <select value={preferredLanguage} onChange={(event) => updatePreferredLanguage(event.target.value)}>
                {preferredLanguages.map((language) => <option key={language.code} value={language.code}>{getLanguageName(language.code, locale)} ({language.code})</option>)}
              </select>
              <small className="settings-field-help">{t('settings.preferredHelp')}</small>
            </label>
            <div className="language-preview"><span className="language-preview-icon">Aa</span><span><strong>{getLanguageName(interfaceLanguage, locale)}</strong><small>{t('settings.languageCode', { code: interfaceLanguage })}</small></span><span className="language-preview-divider" /><span><strong>{getLanguageName(preferredLanguage, locale)}</strong><small>{t('settings.languageCode', { code: preferredLanguage })}</small></span></div>
          </div>

          <div className="settings-section notification-section">
            <div className="settings-section-heading"><span className="settings-heading-icon"><Bell size={18} /></span><span><h2>{t('settings.notificationsHeading')}</h2><p>{t('settings.notificationsDescription')}</p></span></div>
            <label className="notification-choice"><span><strong>{t('settings.familyActivity')}</strong><small>{t('settings.notificationHelp')}</small></span><input type="checkbox" checked={notifications} onChange={(event) => { setNotifications(event.target.checked); setNotice('') }} aria-label={t('settings.familyActivity')} /></label>
            <p className="settings-local-note">{t('settings.notificationLocal')}</p>
          </div>

          {notice && <p className={`settings-notice${isError ? ' settings-notice-error' : ''}`} role={isError ? 'alert' : 'status'}>{!isError && <Check size={16} />}{t(notice)}</p>}
          <div className="settings-actions"><button type="button" className="button-secondary" onClick={cancel} disabled={saving}>{t('common.cancel')}</button><button type="submit" className="button-primary" disabled={saving}>{saving ? t('common.saving') : t('common.save')}</button></div>
        </section>

        <aside className="settings-aside">
          <span className="settings-aside-icon"><ShieldCheck size={19} /></span>
          <h2>{t('settings.dataHeading')}</h2>
          <p>{t('settings.dataDescription')}</p>
          <div className="settings-aside-rule" />
          <span className="aside-detail-label">{t('settings.currentInterface')}</span>
          <strong>{getLanguageName(user.interfaceLanguage, locale)}</strong>
          <span className="aside-detail-label">{t('settings.currentPreferred')}</span>
          <strong>{getLanguageName(user.preferredLanguage, locale)}</strong>
        </aside>
      </form>
    </div>
  )
}
