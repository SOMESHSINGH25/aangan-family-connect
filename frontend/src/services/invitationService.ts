import type { Invitation, InvitationRole, RecipientInvitation } from '../types'

const apiBaseUrl = (import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000/api').replace(/\/+$/, '')

export class InvitationApiError extends Error {
  readonly status: number

  constructor(status: number, message = 'Invitation request failed') {
    super(message)
    this.status = status
    this.name = 'InvitationApiError'
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function parseInvitation(value: unknown): Invitation {
  if (!isRecord(value)
    || typeof value.id !== 'string'
    || typeof value.family_id !== 'string'
    || typeof value.email !== 'string'
    || (value.role !== 'admin' && value.role !== 'member')
    || (value.status !== 'pending'
      && value.status !== 'accepted'
      && value.status !== 'declined'
      && value.status !== 'expired'
      && value.status !== 'revoked')
    || typeof value.expires_at !== 'string'
    || typeof value.created_at !== 'string'
    || !(typeof value.accepted_at === 'string' || value.accepted_at === null)) {
    throw new InvitationApiError(502, 'Invalid invitation response')
  }
  return {
    id: value.id,
    familyId: value.family_id,
    familyName: typeof value.family_name === 'string' ? value.family_name : undefined,
    email: value.email,
    role: value.role,
    status: value.status,
    expiresAt: value.expires_at,
    acceptedAt: value.accepted_at,
    createdAt: value.created_at,
    invitedByName: typeof value.invited_by_name === 'string' ? value.invited_by_name : undefined,
    invitedByEmail: typeof value.invited_by_email === 'string' ? value.invited_by_email : undefined,
  }
}

function parseRecipientInvitation(value: unknown): RecipientInvitation {
  const invitation = parseInvitation(value)
  if (!isRecord(value)
    || typeof value.family_name !== 'string'
    || typeof value.invited_by_name !== 'string'
    || typeof value.invited_by_email !== 'string') {
    throw new InvitationApiError(502, 'Invalid recipient invitation response')
  }
  return {
    ...invitation,
    familyName: value.family_name,
    invitedByName: value.invited_by_name,
    invitedByEmail: value.invited_by_email,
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
    throw new InvitationApiError(0, 'Network request failed')
  }

  if (!response.ok) throw new InvitationApiError(response.status)
  if (response.status === 204) return null
  return await response.json()
}

function parseList<T>(value: unknown, parser: (item: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new InvitationApiError(502, 'Invalid list response')
  return value.map(parser)
}

export async function listFamilyInvitations(accessToken: string, familyId: string): Promise<Invitation[]> {
  return parseList(
    await request(`/families/${encodeURIComponent(familyId)}/invitations`, accessToken),
    parseInvitation,
  )
}

export async function sendInvitation(
  accessToken: string,
  familyId: string,
  email: string,
  role: InvitationRole,
): Promise<Invitation> {
  const value = await request(`/families/${encodeURIComponent(familyId)}/invitations`, accessToken, {
    method: 'POST',
    body: JSON.stringify({ email, role }),
  })
  return parseInvitation(value)
}

export async function listInvitationInbox(accessToken: string): Promise<RecipientInvitation[]> {
  return parseList(await request('/invitations', accessToken), parseRecipientInvitation)
}

export async function acceptInvitation(
  accessToken: string,
  invitationId: string,
): Promise<{ familyId: string; familyName: string }> {
  const value = await request(`/invitations/${encodeURIComponent(invitationId)}/accept`, accessToken, {
    method: 'POST',
  })
  if (!isRecord(value) || typeof value.family_id !== 'string' || typeof value.family_name !== 'string') {
    throw new InvitationApiError(502, 'Invalid acceptance response')
  }
  return { familyId: value.family_id, familyName: value.family_name }
}

export async function declineInvitation(accessToken: string, invitationId: string): Promise<RecipientInvitation> {
  const value = await request(`/invitations/${encodeURIComponent(invitationId)}/decline`, accessToken, {
    method: 'POST',
  })
  return parseRecipientInvitation(value)
}
