import { LogOut, Menu, X } from 'lucide-react'
import { useI18n } from '../i18n'
import type { TranslationKey } from '../i18n/types'
import type { AppPath, AppUser } from '../types'
import { getLanguageName } from '../services/languages'

type HeaderProps = {
  activePath: AppPath
  user: AppUser
  mobileOpen: boolean
  onMobileToggle: () => void
  onSignOut: () => void
}

const pageTitleKeys: Record<AppPath, TranslationKey> = {
  '/family': 'nav.family',
  '/conversations': 'nav.conversations',
  '/members': 'nav.members',
  '/invitations': 'nav.invitations',
  '/settings': 'nav.settings',
  '/login': 'auth.loginButton',
  '/register': 'auth.registerButton',
}

export function Header({ activePath, user, mobileOpen, onMobileToggle, onSignOut }: HeaderProps) {
  const { locale, t } = useI18n()
  return (
    <header className="topbar">
      <div className="topbar-leading">
        <button className="mobile-menu-button" onClick={onMobileToggle} aria-label={t(mobileOpen ? 'nav.closeMenu' : 'nav.openMenu')}>
          {mobileOpen ? <X size={21} /> : <Menu size={21} />}
        </button>
        <div className="breadcrumb">
          <span>{t('common.welcomeBack')}</span>
          <strong>{t(pageTitleKeys[activePath])}</strong>
        </div>
      </div>
      <div className="topbar-actions">
        <span className="demo-pill"><span /> {t('common.localPreview')}</span>
        <span className="topbar-divider" />
        <span className="language-chip"><span className="language-code">{user.preferredLanguage}</span>{getLanguageName(user.preferredLanguage, locale)}</span>
        <button className="header-avatar" onClick={onSignOut} aria-label={t('nav.signOutAria')}>
          <span className="avatar avatar-user">{user.displayName.slice(0, 1).toUpperCase()}</span>
          <LogOut size={15} />
        </button>
      </div>
    </header>
  )
}
