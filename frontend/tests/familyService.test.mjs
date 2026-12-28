import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  createFamily,
  listFamilyMembers,
  renameFamily,
} from '../src/services/familyService.ts'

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

function family(overrides = {}) {
  return {
    id: 'family-id',
    name: 'Our Family',
    description: 'A family description',
    created_by: 'owner-id',
    is_active: true,
    created_at: '2026-12-28T00:00:00Z',
    updated_at: '2026-12-28T00:00:00Z',
    current_user_role: 'owner',
    ...overrides,
  }
}

test('creating a family sends the custom name using bearer authentication', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse(family())
  }

  const result = await createFamily('owner-jwt', 'Our Family')

  assert.equal(request.url, 'http://localhost:8000/api/families')
  assert.equal(request.init.method, 'POST')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer owner-jwt')
  assert.deepEqual(JSON.parse(request.init.body), { name: 'Our Family' })
  assert.equal(result.name, 'Our Family')
  assert.equal(result.description, 'A family description')
})

test('renaming a family calls the owner-only patch endpoint', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse(family({ name: 'Aangan House' }))
  }

  const result = await renameFamily('owner-jwt', 'family/id', 'Aangan House')

  assert.equal(request.url, 'http://localhost:8000/api/families/family%2Fid')
  assert.equal(request.init.method, 'PATCH')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer owner-jwt')
  assert.deepEqual(JSON.parse(request.init.body), { name: 'Aangan House' })
  assert.equal(result.name, 'Aangan House')
})

test('listing members maps the API family membership data without adding sample members', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse([
      {
        membership_id: 'membership-1',
        user_id: 'owner-id',
        display_name: 'Asha',
        email: 'asha@example.com',
        preferred_language: 'en-IN',
        role: 'owner',
        status: 'active',
        joined_at: '2026-12-28T00:00:00Z',
      },
      {
        membership_id: 'membership-2',
        user_id: 'relative-id',
        display_name: 'Relative',
        email: 'relative@example.com',
        preferred_language: 'hi-IN',
        role: 'member',
        status: 'active',
        joined_at: '2026-12-28T01:00:00Z',
      },
    ])
  }

  const members = await listFamilyMembers('owner-jwt', 'family-id')

  assert.equal(request.url, 'http://localhost:8000/api/families/family-id/members')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer owner-jwt')
  assert.equal(members.length, 2)
  assert.deepEqual(members.map((member) => member.id), ['owner-id', 'relative-id'])
  assert.equal(members[1].role, 'member')
  assert.equal(members[1].preferredLanguage, 'hi-IN')
})
