import { isLanguageCode } from './languages'
import type { AppUser, AuthSession, LanguageCode } from '../types'

const sessionKey = 'aangan-auth-session'
const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api').replace(/\/+$/, '')

export class AuthApiError extends Error {
  readonly status: number

  constructor(status: number, message = 'Aangan request failed') {
    super(message)
    this.status = status
    this.name = 'AuthApiError'
  }
}

export interface AuthService {
  signIn(email: string, password: string): Promise<AuthSession>
  signUp(displayName: string, email: string, password: string, interfaceLanguage: LanguageCode): Promise<AuthSession>
  restoreSession(session: AuthSession): Promise<AuthSession>
  signOut(): void
  updateProfile(profile: Pick<AppUser, 'displayName' | 'preferredLanguage' | 'interfaceLanguage'>): Promise<AuthSession>
  getSession(): AuthSession | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function parseUser(value: unknown): AppUser {
  if (!isRecord(value)
    || typeof value.id !== 'string'
    || typeof value.email !== 'string'
    || typeof value.display_name !== 'string'
    || !isLanguageCode(value.preferred_language)
    || !isLanguageCode(value.interface_language)) {
    throw new AuthApiError(0, 'Invalid profile response')
  }
  return {
    id: value.id,
    email: value.email,
    displayName: value.display_name,
    preferredLanguage: value.preferred_language,
    interfaceLanguage: value.interface_language,
  }
}

function parseSession(value: unknown): AuthSession {
  if (!isRecord(value) || typeof value.access_token !== 'string' || value.access_token.length === 0) {
    throw new AuthApiError(0, 'Invalid authentication response')
  }
  return {
    accessToken: value.access_token,
    user: parseUser(value.user),
  }
}

function parseStoredSession(value: unknown): AuthSession | null {
  if (!isRecord(value)
    || typeof value.accessToken !== 'string'
    || value.accessToken.length === 0
    || !isRecord(value.user)
    || typeof value.user.id !== 'string'
    || typeof value.user.email !== 'string'
    || typeof value.user.displayName !== 'string'
    || !isLanguageCode(value.user.preferredLanguage)
    || !isLanguageCode(value.user.interfaceLanguage)) return null
  return {
    accessToken: value.accessToken,
    user: {
      id: value.user.id,
      email: value.user.email,
      displayName: value.user.displayName,
      preferredLanguage: value.user.preferredLanguage,
      interfaceLanguage: value.user.interfaceLanguage,
    },
  }
}

async function request(path: string, init: RequestInit = {}, accessToken?: string): Promise<unknown> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)

  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { ...init, headers })
  } catch {
    throw new AuthApiError(0, 'Network request failed')
  }

  if (!response.ok) throw new AuthApiError(response.status)
  if (response.status === 204) return null
  return await response.json()
}

function persistSession(session: AuthSession): AuthSession {
  window.sessionStorage.setItem(sessionKey, JSON.stringify(session))
  return session
}

async function authenticate(path: '/auth/login' | '/auth/register', body: Record<string, string>): Promise<AuthSession> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return persistSession(parseSession(response))
}

export const authService: AuthService = {
  signIn(email, password) {
    return authenticate('/auth/login', { email, password })
  },
  signUp(displayName, email, password, interfaceLanguage) {
    return authenticate('/auth/register', {
      display_name: displayName,
      email,
      password,
      preferred_language: 'en-IN',
      interface_language: interfaceLanguage,
    })
  },
  async restoreSession(session) {
    const profile = await request('/auth/me', { method: 'GET' }, session.accessToken)
    return persistSession({ ...session, user: parseUser(profile) })
  },
  signOut() {
    window.sessionStorage.removeItem(sessionKey)
  },
  async updateProfile(profile) {
    const current = authService.getSession()
    if (!current) throw new AuthApiError(401, 'No authenticated session')
    const response = await request('/users/me', {
      method: 'PATCH',
      body: JSON.stringify({
        display_name: profile.displayName,
        preferred_language: profile.preferredLanguage,
        interface_language: profile.interfaceLanguage,
      }),
    }, current.accessToken)
    return persistSession({ ...current, user: parseUser(response) })
  },
  getSession() {
    const stored = window.sessionStorage.getItem(sessionKey)
    if (!stored) return null
    try {
      const parsed: unknown = JSON.parse(stored)
      const session = parseStoredSession(parsed)
      if (session?.user.id && session.user.email && session.user.displayName) return session
    } catch {
      window.sessionStorage.removeItem(sessionKey)
      return null
    }
    window.sessionStorage.removeItem(sessionKey)
    return null
  },
}
