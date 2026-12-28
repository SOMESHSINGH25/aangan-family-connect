import { useEffect, useState } from 'react'
import { authService } from '../services/authService'
import type { AppUser, AuthSession } from '../types'

export function useAuth() {
  const [session, setSession] = useState<AuthSession | null>(() => authService.getSession())
  const [isRestoring, setIsRestoring] = useState(() => authService.getSession() !== null)
  const [restoreError, setRestoreError] = useState<unknown>(null)

  useEffect(() => {
    const cachedSession = authService.getSession()
    if (!cachedSession) return

    let active = true
    authService.restoreSession(cachedSession)
      .then((restoredSession) => {
        if (active) setSession(restoredSession)
      })
      .catch((error: unknown) => {
        if (!active) return
        authService.signOut()
        setSession(null)
        setRestoreError(error)
      })
      .finally(() => {
        if (active) setIsRestoring(false)
      })

    return () => { active = false }
  }, [])

  const signIn = async (email: string, password: string) => {
    const nextSession = await authService.signIn(email, password)
    setRestoreError(null)
    setSession(nextSession)
  }

  const signUp = async (displayName: string, email: string, password: string, interfaceLanguage: AuthSession['user']['interfaceLanguage']) => {
    const nextSession = await authService.signUp(displayName, email, password, interfaceLanguage)
    setRestoreError(null)
    setSession(nextSession)
  }

  const signOut = () => {
    authService.signOut()
    setSession(null)
    setRestoreError(null)
  }

  const updateProfile = async (profile: Pick<AppUser, 'displayName' | 'preferredLanguage' | 'interfaceLanguage'>) => {
    const nextSession = await authService.updateProfile(profile)
    setSession(nextSession)
  }

  return { session, isRestoring, restoreError, signIn, signUp, signOut, updateProfile }
}
