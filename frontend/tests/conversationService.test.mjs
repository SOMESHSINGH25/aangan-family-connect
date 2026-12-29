import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  ConversationApiError,
  createDirectConversation,
  fetchOriginalAudio,
  fetchMessageHistory,
  fetchTranslatedAudio,
  generateTranslatedAudio,
  getConversation,
  listConversations,
  requestVoiceTranslations,
  sendTextMessage,
  transcribeVoiceMessage,
  uploadVoiceMessage,
} from '../src/services/conversationService.ts'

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

function conversation(overrides = {}) {
  return {
    id: 'conversation-id',
    family_id: 'family-id',
    family_name: 'Our Family',
    kind: 'family',
    created_by: 'owner-id',
    created_at: '2026-12-29T00:00:00Z',
    updated_at: '2026-12-29T00:00:00Z',
    participants: [{ user_id: 'owner-id', display_name: 'Asha' }],
    ...overrides,
  }
}

function message(overrides = {}) {
  return {
    id: 'message-id',
    conversation_id: 'conversation-id',
    sender_id: 'owner-id',
    sender_display_name: 'Asha',
    kind: 'text',
    body: 'Hello',
    voice_message_id: null,
    created_at: '2026-12-29T00:00:00Z',
    ...overrides,
  }
}

test('listing conversations uses bearer authentication and maps API fields', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse([conversation()])
  }

  const result = await listConversations('member-jwt')

  assert.equal(request.url, 'http://localhost:8000/api/conversations')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer member-jwt')
  assert.equal(result[0].familyName, 'Our Family')
  assert.equal(result[0].participants[0].userId, 'owner-id')
})

test('conversation detail and direct creation use the authenticated API contracts', async () => {
  const requests = []
  globalThis.fetch = async (url, init) => {
    requests.push({ url, init })
    return mockResponse(conversation({
      kind: 'direct',
      participants: [
        { user_id: 'owner-id', display_name: 'Asha' },
        { user_id: 'member-id', display_name: 'Ravi' },
      ],
    }))
  }

  const detail = await getConversation('member-jwt', 'conversation/id')
  const direct = await createDirectConversation('member-jwt', 'family/id', 'member-id')

  assert.equal(requests[0].url, 'http://localhost:8000/api/conversations/conversation%2Fid')
  assert.equal(requests[0].init.headers.get('Authorization'), 'Bearer member-jwt')
  assert.equal(requests[1].url, 'http://localhost:8000/api/families/family%2Fid/conversations/direct')
  assert.equal(requests[1].init.method, 'POST')
  assert.deepEqual(JSON.parse(requests[1].init.body), { participant_id: 'member-id' })
  assert.equal(detail.kind, 'direct')
  assert.equal(direct.participants.length, 2)
})

test('message history sends bounded pagination and maps chronological results', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse({ items: [message()], next_cursor: 'older-message-id' })
  }

  const page = await fetchMessageHistory('member-jwt', 'conversation-id', {
    limit: 25,
    before: 'cursor/id',
  })

  const url = new URL(request.url)
  assert.equal(url.pathname, '/api/conversations/conversation-id/messages')
  assert.equal(url.searchParams.get('limit'), '25')
  assert.equal(url.searchParams.get('before'), 'cursor/id')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer member-jwt')
  assert.equal(page.items[0].senderDisplayName, 'Asha')
  assert.equal(page.nextCursor, 'older-message-id')
})

test('text messages are posted with JSON and return the persisted API message', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse(message())
  }

  const sent = await sendTextMessage('member-jwt', 'conversation-id', 'Hello')

  assert.equal(request.init.method, 'POST')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer member-jwt')
  assert.equal(request.init.headers.get('Content-Type'), 'application/json')
  assert.deepEqual(JSON.parse(request.init.body), { body: 'Hello' })
  assert.equal(sent.id, 'message-id')
})

test('voice upload sends multipart data without setting its content type manually', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return mockResponse(message({
      kind: 'voice',
      body: null,
      voice_message_id: 'voice-id',
      voice_message: {
        id: 'voice-id',
        original_language: 'hi-IN',
        original_audio_mime_type: 'audio/wav',
        original_audio_size: 120,
        original_audio_duration: 1.5,
        original_audio_available: true,
        processing_status: 'pending',
        transcript: null,
        transcription_available: false,
        translations: [],
      },
    }), 201)
  }

  const file = new File([new Uint8Array([1, 2, 3])], 'voice.wav', { type: 'audio/wav' })
  const result = await uploadVoiceMessage('member-jwt', 'conversation-id', file, 'hi-IN')

  assert.equal(request.url, 'http://localhost:8000/api/conversations/conversation-id/voice-messages')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer member-jwt')
  assert.equal(request.init.headers.has('Content-Type'), false)
  assert.ok(request.init.body instanceof FormData)
  assert.equal(request.init.body.get('original_language'), 'hi-IN')
  assert.equal(request.init.body.get('file').name, 'voice.wav')
  assert.equal(result.voiceMessage?.processingStatus, 'pending')
})

test('voice processing methods use family-scoped endpoints and authenticated audio playback', async () => {
  const requests = []
  globalThis.fetch = async (url, init) => {
    requests.push({ url, init })
    if (init.method === 'GET') {
      return new Response(new Uint8Array([1, 2, 3]), {
        status: 200,
        headers: { 'Content-Type': 'audio/wav' },
      })
    }
    if (url.endsWith('/transcribe')) {
      return mockResponse({
        message_id: 'voice-id',
        transcript: 'नमस्ते',
        original_language: 'hi-IN',
        processing_status: 'completed',
      })
    }
    if (url.endsWith('/translate')) {
      return mockResponse({
        message_id: 'voice-id',
        translations: [{
          translation_id: 'translation-id',
          recipient_id: 'member-id',
          target_language: 'en-IN',
          translated_text: 'Hello',
          processing_status: 'completed',
          processing_error: null,
        }],
      })
    }
    return mockResponse({
      message_id: 'voice-id',
      translation_id: 'translation-id',
      recipient_id: 'member-id',
      target_language: 'en-IN',
      translated_audio_status: 'completed',
    })
  }

  const transcript = await transcribeVoiceMessage('member-jwt', 'family-id', 'voice-id')
  const translations = await requestVoiceTranslations('member-jwt', 'family-id', 'voice-id')
  const audioState = await generateTranslatedAudio(
    'member-jwt', 'family-id', 'voice-id', 'translation-id',
  )
  const audio = await fetchTranslatedAudio(
    'member-jwt', 'family-id', 'voice-id', 'translation-id',
  )

  assert.equal(transcript.transcript, 'नमस्ते')
  assert.equal(translations[0].translationId, 'translation-id')
  assert.equal(audioState.translatedAudioStatus, 'completed')
  assert.equal(audio.size, 3)
  assert.equal(requests[0].url, 'http://localhost:8000/api/families/family-id/messages/voice-id/transcribe')
  assert.equal(requests[1].url, 'http://localhost:8000/api/families/family-id/messages/voice-id/translate')
  assert.equal(requests[3].init.headers.get('Authorization'), 'Bearer member-jwt')
})

test('unauthorized and network failures preserve meaningful HTTP status', async () => {
  globalThis.fetch = async () => mockResponse({ detail: 'Authentication required' }, 401)

  await assert.rejects(listConversations('expired-jwt'), (error) => {
    assert.ok(error instanceof ConversationApiError)
    assert.equal(error.status, 401)
    return true
  })

  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch')
  }
  await assert.rejects(listConversations('member-jwt'), (error) => {
    assert.equal(error.status, 0)
    return true
  })
})

test('voice upload preserves the server duration error for a clear localized UI message', async () => {
  globalThis.fetch = async () => mockResponse({ detail: 'Voice messages can be up to 30 seconds long.' }, 400)

  const file = new File([new Uint8Array([1, 2, 3])], 'voice.wav', { type: 'audio/wav' })
  await assert.rejects(
    uploadVoiceMessage('member-jwt', 'conversation-id', file, 'hi-IN'),
    (error) => {
      assert.ok(error instanceof ConversationApiError)
      assert.equal(error.status, 400)
      assert.equal(error.message, 'Voice messages can be up to 30 seconds long.')
      return true
    },
  )
})

test('original voice playback uses the authenticated family-scoped audio endpoint', async () => {
  let request
  globalThis.fetch = async (url, init) => {
    request = { url, init }
    return new Response(new Uint8Array([7, 8, 9]), {
      status: 200,
      headers: { 'Content-Type': 'audio/wav' },
    })
  }

  const audio = await fetchOriginalAudio('member-jwt', 'family-id', 'voice-id')

  assert.equal(request.url, 'http://localhost:8000/api/families/family-id/messages/voice-id/audio')
  assert.equal(request.init.method, 'GET')
  assert.equal(request.init.headers.get('Authorization'), 'Bearer member-jwt')
  assert.equal(audio.size, 3)
})

test('original voice playback surfaces authorization and empty-response errors', async () => {
  globalThis.fetch = async () => new Response(null, { status: 404 })
  await assert.rejects(
    fetchOriginalAudio('outsider-jwt', 'family-id', 'voice-id'),
    (error) => error instanceof ConversationApiError && error.status === 404,
  )

  globalThis.fetch = async () => new Response(new Uint8Array(), { status: 200 })
  await assert.rejects(
    fetchOriginalAudio('member-jwt', 'family-id', 'voice-id'),
    (error) => error instanceof ConversationApiError && error.status === 502,
  )
})
