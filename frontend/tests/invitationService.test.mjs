import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  acceptInvitation,
  declineInvitation,
  listInvitationInbox,
  sendInvitation,
} from '../src/services/invitationService.ts'

const originalFetch = globalThis.fetch

afterEach(() => {
  globalThis.fetch = originalFetch
})

function mockResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function invitation(overrides = {}) {
  return {
    id: 'invitation-id',
    family_id: 'family-id',
    email: 'relative@example.com',
    role: 'member',
    status: 'pending',
    expires_at: '2026-12-30T00:00:00Z',
    accepted_at: null,
    created_at: '2026-12-28T00:00:00Z',
    ...overrides,
  }
}

test('sending an invitation calls the family endpoint with bearer auth, email, and role', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse(invitation())
  }

  const result = await sendInvitation('account-a-jwt', 'family-id', 'relative@example.com', 'member')

  assert.equal(request.url, 'http://localhost:8000/api/families/family-id/invitations')
  assert.equal(request.init.method, 'POST')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer account-a-jwt')
  assert.deepEqual(JSON.parse(request.init.body), { email: 'relative@example.com', role: 'member' })
  assert.equal(result.status, 'pending')
})

test('receiving invitations loads the authenticated inbox without token data', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse([invitation({
      family_name: 'Sharma Family',
      invited_by_name: 'Asha',
      invited_by_email: 'asha@example.com',
    })])
  }

  const result = await listInvitationInbox('account-b-jwt')

  assert.equal(request.url, 'http://localhost:8000/api/invitations')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer account-b-jwt')
  assert.equal(result[0].familyName, 'Sharma Family')
  assert.equal(result[0].invitedByName, 'Asha')
  assert.equal(result[0].role, 'member')
})

test('malformed invitation API responses are reported as server errors, not network failures', async () => {
  globalThis.fetch = async () => mockResponse({ unexpected: 'shape' })

  await assert.rejects(listInvitationInbox('account-b-jwt'), (error) => {
    assert.equal(error.status, 502)
    return true
  })
})

test('accepting an inbox invitation posts by ID with the authenticated token', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse({ family_id: 'family-id', family_name: 'Sharma Family' })
  }

  const result = await acceptInvitation('account-b-jwt', 'invitation-id')

  assert.equal(request.url, 'http://localhost:8000/api/invitations/invitation-id/accept')
  assert.equal(request.init.method, 'POST')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer account-b-jwt')
  assert.deepEqual(result, { familyId: 'family-id', familyName: 'Sharma Family' })
})

test('declining an inbox invitation uses the authenticated ID-based endpoint', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse(invitation({
      status: 'declined',
      family_name: 'Sharma Family',
      invited_by_name: 'Asha',
      invited_by_email: 'asha@example.com',
    }))
  }

  const result = await declineInvitation('account-b-jwt', 'invitation-id')

  assert.equal(request.url, 'http://localhost:8000/api/invitations/invitation-id/decline')
  assert.equal(request.init.method, 'POST')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer account-b-jwt')
  assert.equal(result.status, 'declined')
})
