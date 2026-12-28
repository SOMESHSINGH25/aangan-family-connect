import { ChevronFirst, ChevronLast, House, LogOut, Mail, MessagesSquare, Settings, Users, type LucideIcon } from 'lucide-react'
import { useI18n } from '../i18n'
import type { TranslationKey } from '../i18n/types'
import type { AppPath, AppUser } from '../types'
import { getLanguageName } from '../services/languages'

type SidebarProps = {
  activePath: AppPath
  collapsed: boolean
  mobileOpen: boolean
  user: AppUser
  onNavigate: (path: AppPath) => void
  onToggle: () => void
  onSignOut: () => void
}

const navigation: { label: TranslationKey; path: AppPath; icon: LucideIcon }[] = [
  { label: 'nav.family', path: '/family', icon: House },
  { label: 'nav.conversations', path: '/conversations', icon: MessagesSquare },
  { label: 'nav.members', path: '/members', icon: Users },
  { label: 'nav.invitations', path: '/invitations', icon: Mail },
  { label: 'nav.settings', path: '/settings', icon: Settings },
]

export function Sidebar({ activePath, collapsed, mobileOpen, user, onNavigate, onToggle, onSignOut }: SidebarProps) {
  const { locale, t } = useI18n()
  return (
    <aside className={`sidebar${collapsed ? ' collapsed' : ''}${mobileOpen ? ' mobile-open' : ''}`}>
      <button className="brand" onClick={() => onNavigate('/family')} aria-label={t('nav.brandHome')}>
        <span className="brand-mark"><House size={20} strokeWidth={2.2} /></span>
        <span className="brand-name">aangan<span>आँगन</span></span>
      </button>

      <div className="sidebar-label">{t('nav.yourSpace')}</div>
      <nav className="side-nav" aria-label={t('nav.mainNavigation')}>
        {navigation.map(({ label, path, icon: Icon }) => (
          <button
            className={`nav-item${activePath === path ? ' active' : ''}`}
            key={path}
            onClick={() => onNavigate(path)}
            aria-current={activePath === path ? 'page' : undefined}
            title={collapsed ? t(label) : undefined}
          >
            <Icon size={20} strokeWidth={1.8} />
            <span className="nav-label">{t(label)}</span>
          </button>
        ))}
      </nav>

      <div className="sidebar-note">
        <span className="note-spark">✳</span>
        <p>{t('nav.sidebarMotto')}</p>
        <span>{t('nav.sidebarSubtext')}</span>
      </div>

      <button className="sidebar-profile" onClick={() => onNavigate('/settings')} title={collapsed ? `${user.displayName} · ${getLanguageName(user.preferredLanguage, locale)}` : undefined} aria-label={t('nav.profileSettings')}>
        <span className="avatar avatar-user">{user.displayName.slice(0, 1).toUpperCase()}</span>
        <span className="profile-copy"><strong>{user.displayName}</strong><small>{getLanguageName(user.preferredLanguage, locale)}</small></span>
      </button>
      <button className="sidebar-logout" onClick={onSignOut} title={collapsed ? t('nav.signOut') : undefined} aria-label={t('nav.signOutAria')}>
        <LogOut size={18} /><span>{t('nav.signOut')}</span>
      </button>
      <button className="sidebar-toggle" onClick={onToggle} aria-label={t(collapsed ? 'nav.expand' : 'nav.collapse')} aria-expanded={!collapsed}>
        {collapsed ? <ChevronLast size={18} /> : <ChevronFirst size={18} />}
        <span>{t(collapsed ? 'nav.expand' : 'nav.collapse')}</span>
      </button>
    </aside>
  )
}
