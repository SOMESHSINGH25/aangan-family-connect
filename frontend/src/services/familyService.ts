import { languageCodes, type FamilyMember, type FamilySummary, type LanguageCode } from '../types.ts'

const apiBaseUrl = (import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000/api').replace(/\/+$/, '')

export class FamilyApiError extends Error {
  readonly status: number

  constructor(status: number, message = 'Family request failed') {
    super(message)
    this.status = status
    this.name = 'FamilyApiError'
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isLanguageCode(value: unknown): value is LanguageCode {
  return typeof value === 'string' && languageCodes.some((code) => code === value)
}

function parseFamily(value: unknown): FamilySummary {
  if (!isRecord(value)
    || typeof value.id !== 'string'
    || typeof value.name !== 'string'
    || !(typeof value.description === 'string' || value.description === null)
    || (value.current_user_role !== 'owner'
      && value.current_user_role !== 'admin'
      && value.current_user_role !== 'member')) {
    throw new FamilyApiError(502, 'Invalid family response')
  }
  return {
    id: value.id,
    name: value.name,
    description: value.description,
    currentUserRole: value.current_user_role,
  }
}

function parseMember(value: unknown): FamilyMember {
  if (!isRecord(value)
    || typeof value.user_id !== 'string'
    || typeof value.display_name !== 'string'
    || typeof value.email !== 'string'
    || !isLanguageCode(value.preferred_language)
    || (value.role !== 'owner' && value.role !== 'admin' && value.role !== 'member')
    || typeof value.joined_at !== 'string') {
    throw new FamilyApiError(502, 'Invalid family member response')
  }
  return {
    id: value.user_id,
    displayName: value.display_name,
    email: value.email,
    preferredLanguage: value.preferred_language,
    role: value.role,
    initials: value.display_name.slice(0, 1).toUpperCase(),
    joinedAt: value.joined_at,
  }
}

async function request(path: string, accessToken: string, init: RequestInit = {}): Promise<unknown> {
  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${accessToken}`)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')

  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { ...init, headers })
  } catch {
    throw new FamilyApiError(0, 'Network request failed')
  }

  if (!response.ok) throw new FamilyApiError(response.status)
  return response.status === 204 ? null : response.json()
}

function parseList<T>(value: unknown, parser: (item: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new FamilyApiError(502, 'Invalid family list response')
  return value.map(parser)
}

export async function listFamilies(accessToken: string): Promise<FamilySummary[]> {
  return parseList(await request('/families', accessToken), parseFamily)
}

export async function listFamilyMembers(accessToken: string, familyId: string): Promise<FamilyMember[]> {
  return parseList(
    await request(`/families/${encodeURIComponent(familyId)}/members`, accessToken),
    parseMember,
  )
}

export async function createFamily(accessToken: string, name: string): Promise<FamilySummary> {
  return parseFamily(await request('/families', accessToken, {
    method: 'POST',
    body: JSON.stringify({ name }),
  }))
}

export async function renameFamily(
  accessToken: string,
  familyId: string,
  name: string,
): Promise<FamilySummary> {
  return parseFamily(await request(`/families/${encodeURIComponent(familyId)}`, accessToken, {
    method: 'PATCH',
    body: JSON.stringify({ name }),
  }))
}
