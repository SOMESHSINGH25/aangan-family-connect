import { useCallback, useEffect, useState } from 'react'
import type { AppPath } from '../types'

export function isAppPath(path: string): path is AppPath {
  return ['/family', '/conversations', '/members', '/invitations', '/settings', '/login', '/register'].includes(path)
}

export function useAppRouter(initialPath: AppPath) {
  const [path, setPath] = useState<AppPath>(initialPath)

  useEffect(() => {
    if (window.location.pathname !== path) window.history.replaceState({}, '', path)
  }, [path])

  useEffect(() => {
    const syncPath = () => {
      if (isAppPath(window.location.pathname)) setPath(window.location.pathname)
    }
    window.addEventListener('popstate', syncPath)
    return () => window.removeEventListener('popstate', syncPath)
  }, [])

  const navigate = useCallback((nextPath: AppPath, replace = false) => {
    window.history[replace ? 'replaceState' : 'pushState']({}, '', nextPath)
    setPath(nextPath)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [])

  return { path, navigate }
}
