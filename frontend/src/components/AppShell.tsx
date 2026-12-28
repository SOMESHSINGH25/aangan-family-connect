import { useEffect, useState, type ReactNode } from 'react'
import { useI18n } from '../i18n'
import type { AppPath, AppUser } from '../types'
import { Header } from './Header'
import { Sidebar } from './Sidebar'

type AppShellProps = {
  activePath: AppPath
  user: AppUser
  onNavigate: (path: AppPath) => void
  onSignOut: () => void
  children: ReactNode
}

export function AppShell({ activePath, user, onNavigate, onSignOut, children }: AppShellProps) {
  const { t } = useI18n()
  const [collapsed, setCollapsed] = useState(() => window.localStorage.getItem('aangan-sidebar-collapsed') === 'true')
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    window.localStorage.setItem('aangan-sidebar-collapsed', String(collapsed))
  }, [collapsed])

  const handleNavigate = (path: AppPath) => {
    onNavigate(path)
    setMobileOpen(false)
  }

  return (
    <div className={`app-shell${collapsed ? ' sidebar-is-collapsed' : ''}`}>
      <Sidebar
        activePath={activePath}
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        user={user}
        onNavigate={handleNavigate}
        onToggle={() => setCollapsed((value) => !value)}
        onSignOut={onSignOut}
      />
      {mobileOpen && <button className="drawer-backdrop" onClick={() => setMobileOpen(false)} aria-label={t('nav.closeDrawer')} />}
      <main className="main-area">
        <Header
          activePath={activePath}
          user={user}
          mobileOpen={mobileOpen}
          onMobileToggle={() => setMobileOpen((value) => !value)}
          onSignOut={onSignOut}
        />
        <div className="page-content">{children}</div>
      </main>
    </div>
  )
}
