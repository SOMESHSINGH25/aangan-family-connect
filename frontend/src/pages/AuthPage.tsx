import { Eye, EyeOff, House, Languages, LockKeyhole, Mail, Mic2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useI18n } from '../i18n'
import { AuthApiError } from '../services/authService'
import { getLanguageName } from '../services/languages'
import { languageCodes } from '../types'

type AuthPageProps = {
  mode: 'login' | 'register'
  initialError?: string
  onLogin: (email: string, password: string) => Promise<void>
  onRegister: (displayName: string, email: string, password: string, interfaceLanguage: (typeof languageCodes)[number]) => Promise<void>
  onSwitch: (mode: 'login' | 'register') => void
}

function getAuthError(error: unknown, t: ReturnType<typeof useI18n>['t']): string {
  if (!(error instanceof AuthApiError)) return t('auth.genericError')
  if (error.status === 0) return error.message === 'Network request failed' ? t('auth.networkError') : t('auth.genericError')
  if (error.status === 401) return t('auth.invalidCredentials')
  if (error.status === 409) return t('auth.emailExists')
  if (error.status === 422) return t('auth.invalidInput')
  if (error.status === 503) return t('auth.serverUnavailable')
  if (error.status >= 500) return t('auth.serverUnavailable')
  return t('auth.genericError')
}

export function AuthPage({ mode, initialError, onLogin, onRegister, onSwitch }: AuthPageProps) {
  const isRegister = mode === 'register'
  const { locale, setLocale, t } = useI18n()
  const [displayName, setDisplayName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(initialError ?? '')

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setError(t('auth.invalidEmail'))
      return
    }
    if (isRegister && displayName.trim().length < 2) {
      setError(t('auth.shortName'))
      return
    }
    if (isRegister && password.length < 12) {
      setError(t('auth.shortPassword'))
      return
    }
    if (!password) {
      setError(t('errors.required'))
      return
    }
    if (isRegister && password !== confirmPassword) {
      setError(t('auth.passwordMismatch'))
      return
    }

    setLoading(true)
    try {
      if (isRegister) await onRegister(displayName.trim(), email.trim(), password, locale)
      else await onLogin(email.trim(), password)
    } catch (submitError) {
      setError(getAuthError(submitError, t))
      setLoading(false)
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-story">
        <button className="auth-brand" onClick={() => onSwitch('login')} aria-label="Aangan">
          <span className="brand-mark"><House size={20} /></span>
          <span>aangan <small>आँगन</small></span>
        </button>
        <div className="auth-story-copy">
          <span className="eyebrow"><span className="eyebrow-dot" /> {t('auth.storyEyebrow')}</span>
          <h1>{t('auth.storyTitle')}<br /><em>{t('auth.storyEmphasis')}</em></h1>
          <p>{t('auth.storyText')}</p>
        </div>
        <div className="auth-story-foot">
          <span className="story-icon"><Mic2 size={18} /></span>
          <span>{t('auth.storyVoice')}</span>
          <span className="story-language"><Languages size={14} /> {t('auth.languageCount')}</span>
        </div>
        <div className="auth-orbit orbit-a" /><div className="auth-orbit orbit-b" />
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-mobile-brand"><House size={18} /> aangan <span>आँगन</span></div>
          <label className="auth-locale-picker">
            <span>{t('auth.interfaceLanguage')}</span>
            <select value={locale} onChange={(event) => {
              const nextLocale = languageCodes.find((code) => code === event.target.value)
              if (nextLocale) setLocale(nextLocale)
              setError('')
            }}>
              {languageCodes.map((code) => <option key={code} value={code}>{getLanguageName(code, locale)} ({code})</option>)}
            </select>
          </label>
          <span className="form-eyebrow">{t(isRegister ? 'auth.registerEyebrow' : 'auth.loginEyebrow')}</span>
          <h2>{t(isRegister ? 'auth.registerTitle' : 'auth.loginTitle')}</h2>
          <p className="auth-intro">{t(isRegister ? 'auth.registerIntro' : 'auth.loginIntro')}</p>

          <form className="auth-form" onSubmit={submit} noValidate>
            {isRegister && (
              <label className="field-label">{t('auth.name')}
                <input value={displayName} onChange={(event) => setDisplayName(event.target.value)} autoComplete="name" placeholder={t('auth.namePlaceholder')} required minLength={2} maxLength={100} />
              </label>
            )}
            <label className="field-label">{t('auth.email')}
              <span className="field-control"><Mail size={17} /><input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" placeholder={t('auth.emailPlaceholder')} required maxLength={254} /></span>
            </label>
            <label className="field-label">{t('auth.password')}
              <span className="field-control"><LockKeyhole size={17} /><input type={showPassword ? 'text' : 'password'} value={password} onChange={(event) => setPassword(event.target.value)} autoComplete={isRegister ? 'new-password' : 'current-password'} placeholder={isRegister ? t('auth.passwordRequirement') : t('auth.passwordPlaceholder')} minLength={isRegister ? 12 : 1} maxLength={128} required />
                <button type="button" className="reveal-password" onClick={() => setShowPassword((value) => !value)} aria-label={t(showPassword ? 'auth.hidePassword' : 'auth.showPassword')}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button>
              </span>
            </label>
            {isRegister && <label className="field-label">{t('auth.confirmPassword')}
              <input type={showPassword ? 'text' : 'password'} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} autoComplete="new-password" placeholder={t('auth.confirmPlaceholder')} required maxLength={128} />
            </label>}
            {error && <div className="form-error" role="alert">{error}</div>}
            <button type="submit" className="auth-submit" disabled={loading}>
              {loading ? <><span className="button-spinner" /> {t(isRegister ? 'auth.registerLoading' : 'auth.loginLoading')}</> : t(isRegister ? 'auth.registerButton' : 'auth.loginButton')}
            </button>
          </form>

          <p className="auth-switch">
            {t(isRegister ? 'auth.haveAccount' : 'auth.noAccount')}{' '}
            <button onClick={() => onSwitch(isRegister ? 'login' : 'register')}>{t(isRegister ? 'auth.loginLink' : 'auth.registerLink')}</button>
          </p>
          <p className="auth-privacy">{t('auth.privacy')}</p>
        </div>
      </section>
    </main>
  )
}
