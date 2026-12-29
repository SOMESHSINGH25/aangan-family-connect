import type { LanguageCode } from '../types.ts'

const apiBaseUrl = (import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000/api').replace(/\/+$/, '')

export type ConversationKind = 'family' | 'direct'
export type MessageKind = 'text' | 'voice'
export type ProcessingStatus = 'pending' | 'processing' | 'completed' | 'failed'

export type ConversationParticipant = {
  userId: string
  displayName: string
}

export type ConversationSummary = {
  id: string
  familyId: string
  familyName: string
  kind: ConversationKind
  createdBy: string
  createdAt: string
  updatedAt: string
  participants: ConversationParticipant[]
}

export type VoiceTranslation = {
  targetLanguage: string
  translatedText: string | null
  processingStatus: ProcessingStatus
  translatedAudioStatus: ProcessingStatus
  translatedAudioAvailable: boolean
}

export type VoiceMessageDetails = {
  id: string
  originalLanguage: string
  originalAudioMimeType: string
  originalAudioSize: number
  originalAudioDuration: number | null
  originalAudioAvailable: boolean
  processingStatus: ProcessingStatus
  transcript: string | null
  transcriptionAvailable: boolean
  translations: VoiceTranslation[]
}

export type ConversationMessage = {
  id: string
  conversationId: string
  senderId: string
  senderDisplayName: string
  kind: MessageKind
  body: string | null
  voiceMessageId: string | null
  createdAt: string
  voiceMessage?: VoiceMessageDetails
}

export type MessagePage = {
  items: ConversationMessage[]
  nextCursor: string | null
}

export type TranslationResult = {
  translationId: string
  recipientId: string
  targetLanguage: string
  translatedText: string | null
  processingStatus: ProcessingStatus
  processingError: string | null
}

export type TranslatedAudioResult = {
  messageId: string
  translationId: string
  recipientId: string
  targetLanguage: string
  translatedAudioStatus: ProcessingStatus
}

export type TranscriptionResult = {
  messageId: string
  transcript: string
  originalLanguage: string
  processingStatus: 'completed'
}

export class ConversationApiError extends Error {
  readonly status: number

  constructor(status: number, message = 'Conversation request failed') {
    super(message)
    this.status = status
    this.name = 'ConversationApiError'
  }
}

export const VOICE_MESSAGE_DURATION_ERROR = 'Voice messages can be up to 30 seconds long.'

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isString(value: unknown): value is string {
  return typeof value === 'string'
}

function isNullableString(value: unknown): value is string | null {
  return value === null || isString(value)
}

function isProcessingStatus(value: unknown): value is ProcessingStatus {
  return value === 'pending' || value === 'processing' || value === 'completed' || value === 'failed'
}

function parseConversation(value: unknown): ConversationSummary {
  if (!isRecord(value)
    || !isString(value.id)
    || !isString(value.family_id)
    || !isString(value.family_name)
    || (value.kind !== 'family' && value.kind !== 'direct')
    || !isString(value.created_by)
    || !isString(value.created_at)
    || !isString(value.updated_at)
    || !Array.isArray(value.participants)) {
    throw new ConversationApiError(502, 'Invalid conversation response')
  }

  const participants = value.participants.map((participant): ConversationParticipant => {
    if (!isRecord(participant)
      || !isString(participant.user_id)
      || !isString(participant.display_name)) {
      throw new ConversationApiError(502, 'Invalid conversation participant response')
    }
    return { userId: participant.user_id, displayName: participant.display_name }
  })

  return {
    id: value.id,
    familyId: value.family_id,
    familyName: value.family_name,
    kind: value.kind,
    createdBy: value.created_by,
    createdAt: value.created_at,
    updatedAt: value.updated_at,
    participants,
  }
}

function parseVoiceMessage(value: unknown): VoiceMessageDetails {
  if (!isRecord(value)
    || !isString(value.id)
    || !isString(value.original_language)
    || !isString(value.original_audio_mime_type)
    || typeof value.original_audio_size !== 'number'
    || !(typeof value.original_audio_duration === 'number' || value.original_audio_duration === null)
    || typeof value.original_audio_available !== 'boolean'
    || !isProcessingStatus(value.processing_status)
    || !isNullableString(value.transcript)
    || typeof value.transcription_available !== 'boolean'
    || !Array.isArray(value.translations)) {
    throw new ConversationApiError(502, 'Invalid voice-message response')
  }

  const translations = value.translations.map((translation): VoiceTranslation => {
    if (!isRecord(translation)
      || !isString(translation.target_language)
      || !isNullableString(translation.translated_text)
      || !isProcessingStatus(translation.processing_status)
      || !isProcessingStatus(translation.translated_audio_status)
      || typeof translation.translated_audio_available !== 'boolean') {
      throw new ConversationApiError(502, 'Invalid voice translation response')
    }
    return {
      targetLanguage: translation.target_language,
      translatedText: translation.translated_text,
      processingStatus: translation.processing_status,
      translatedAudioStatus: translation.translated_audio_status,
      translatedAudioAvailable: translation.translated_audio_available,
    }
  })

  return {
    id: value.id,
    originalLanguage: value.original_language,
    originalAudioMimeType: value.original_audio_mime_type,
    originalAudioSize: value.original_audio_size,
    originalAudioDuration: value.original_audio_duration,
    originalAudioAvailable: value.original_audio_available,
    processingStatus: value.processing_status,
    transcript: value.transcript,
    transcriptionAvailable: value.transcription_available,
    translations,
  }
}

function parseMessage(value: unknown): ConversationMessage {
  if (!isRecord(value)
    || !isString(value.id)
    || !isString(value.conversation_id)
    || !isString(value.sender_id)
    || !isString(value.sender_display_name)
    || (value.kind !== 'text' && value.kind !== 'voice')
    || !isNullableString(value.body)
    || !(isString(value.voice_message_id) || value.voice_message_id === null || value.voice_message_id === undefined)
    || !isString(value.created_at)) {
    throw new ConversationApiError(502, 'Invalid message response')
  }

  if (value.kind === 'voice' && !isRecord(value.voice_message)) {
    throw new ConversationApiError(502, 'Voice-message metadata is missing')
  }

  return {
    id: value.id,
    conversationId: value.conversation_id,
    senderId: value.sender_id,
    senderDisplayName: value.sender_display_name,
    kind: value.kind,
    body: value.body,
    voiceMessageId: isString(value.voice_message_id) ? value.voice_message_id : null,
    createdAt: value.created_at,
    ...(isRecord(value.voice_message) ? { voiceMessage: parseVoiceMessage(value.voice_message) } : {}),
  }
}

function parseMessagePage(value: unknown): MessagePage {
  if (!isRecord(value)
    || !Array.isArray(value.items)
    || !(isString(value.next_cursor) || value.next_cursor === null)) {
    throw new ConversationApiError(502, 'Invalid message history response')
  }
  return {
    items: value.items.map(parseMessage),
    nextCursor: isString(value.next_cursor) ? value.next_cursor : null,
  }
}

function parseTranslationResult(value: unknown): TranslationResult {
  if (!isRecord(value)
    || !isString(value.translation_id)
    || !isString(value.recipient_id)
    || !isString(value.target_language)
    || !isNullableString(value.translated_text)
    || !isProcessingStatus(value.processing_status)
    || !isNullableString(value.processing_error)) {
    throw new ConversationApiError(502, 'Invalid translation response')
  }
  return {
    translationId: value.translation_id,
    recipientId: value.recipient_id,
    targetLanguage: value.target_language,
    translatedText: value.translated_text,
    processingStatus: value.processing_status,
    processingError: value.processing_error,
  }
}

function parseTranslatedAudio(value: unknown): TranslatedAudioResult {
  if (!isRecord(value)
    || !isString(value.message_id)
    || !isString(value.translation_id)
    || !isString(value.recipient_id)
    || !isString(value.target_language)
    || !isProcessingStatus(value.translated_audio_status)) {
    throw new ConversationApiError(502, 'Invalid translated-audio response')
  }
  return {
    messageId: value.message_id,
    translationId: value.translation_id,
    recipientId: value.recipient_id,
    targetLanguage: value.target_language,
    translatedAudioStatus: value.translated_audio_status,
  }
}

async function request(path: string, accessToken: string, init: RequestInit = {}): Promise<unknown> {
  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${accessToken}`)
  if (typeof init.body === 'string' && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { ...init, headers })
  } catch {
    throw new ConversationApiError(0, 'Network request failed')
  }

  if (!response.ok) {
    let message: string | undefined
    try {
      const errorBody: unknown = await response.json()
      if (isRecord(errorBody) && isString(errorBody.detail)) message = errorBody.detail
    } catch {
      // Keep the status available when the server does not return JSON.
    }
    throw new ConversationApiError(response.status, message)
  }
  if (response.status === 204) return null
  try {
    return await response.json()
  } catch {
    throw new ConversationApiError(502, 'Invalid server response')
  }
}

function parseList<T>(value: unknown, parser: (item: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new ConversationApiError(502, 'Invalid conversation list response')
  return value.map(parser)
}

function familyVoicePath(familyId: string, voiceMessageId: string): string {
  return `/families/${encodeURIComponent(familyId)}/messages/${encodeURIComponent(voiceMessageId)}`
}

export async function listConversations(accessToken: string): Promise<ConversationSummary[]> {
  return parseList(await request('/conversations', accessToken), parseConversation)
}

export async function getConversation(
  accessToken: string,
  conversationId: string,
): Promise<ConversationSummary> {
  return parseConversation(await request(
    `/conversations/${encodeURIComponent(conversationId)}`,
    accessToken,
  ))
}

export async function createDirectConversation(
  accessToken: string,
  familyId: string,
  participantId: string,
): Promise<ConversationSummary> {
  return parseConversation(await request(
    `/families/${encodeURIComponent(familyId)}/conversations/direct`,
    accessToken,
    {
      method: 'POST',
      body: JSON.stringify({ participant_id: participantId }),
    },
  ))
}

export async function fetchMessageHistory(
  accessToken: string,
  conversationId: string,
  options: { limit?: number; before?: string } = {},
): Promise<MessagePage> {
  const query = new URLSearchParams({ limit: String(options.limit ?? 50) })
  if (options.before) query.set('before', options.before)
  return parseMessagePage(await request(
    `/conversations/${encodeURIComponent(conversationId)}/messages?${query.toString()}`,
    accessToken,
  ))
}

export async function sendTextMessage(
  accessToken: string,
  conversationId: string,
  body: string,
): Promise<ConversationMessage> {
  return parseMessage(await request(
    `/conversations/${encodeURIComponent(conversationId)}/messages`,
    accessToken,
    {
      method: 'POST',
      body: JSON.stringify({ body }),
    },
  ))
}

export async function uploadVoiceMessage(
  accessToken: string,
  conversationId: string,
  file: File,
  originalLanguage: LanguageCode,
): Promise<ConversationMessage> {
  const form = new FormData()
  form.append('file', file, file.name)
  form.append('original_language', originalLanguage)
  return parseMessage(await request(
    `/conversations/${encodeURIComponent(conversationId)}/voice-messages`,
    accessToken,
    { method: 'POST', body: form },
  ))
}

export async function transcribeVoiceMessage(
  accessToken: string,
  familyId: string,
  voiceMessageId: string,
): Promise<TranscriptionResult> {
  const value = await request(
    `${familyVoicePath(familyId, voiceMessageId)}/transcribe`,
    accessToken,
    { method: 'POST' },
  )
  if (!isRecord(value)
    || !isString(value.message_id)
    || !isString(value.transcript)
    || !isString(value.original_language)
    || value.processing_status !== 'completed') {
    throw new ConversationApiError(502, 'Invalid transcription response')
  }
  return {
    messageId: value.message_id,
    transcript: value.transcript,
    originalLanguage: value.original_language,
    processingStatus: 'completed',
  }
}

export async function requestVoiceTranslations(
  accessToken: string,
  familyId: string,
  voiceMessageId: string,
): Promise<TranslationResult[]> {
  const value = await request(
    `${familyVoicePath(familyId, voiceMessageId)}/translate`,
    accessToken,
    { method: 'POST' },
  )
  if (!isRecord(value)
    || value.message_id !== voiceMessageId
    || !Array.isArray(value.translations)) {
    throw new ConversationApiError(502, 'Invalid voice translation response')
  }
  return value.translations.map(parseTranslationResult)
}

export async function generateTranslatedAudio(
  accessToken: string,
  familyId: string,
  voiceMessageId: string,
  translationId: string,
): Promise<TranslatedAudioResult> {
  return parseTranslatedAudio(await request(
    `${familyVoicePath(familyId, voiceMessageId)}/translations/${encodeURIComponent(translationId)}/audio`,
    accessToken,
    { method: 'POST' },
  ))
}

export async function fetchTranslatedAudio(
  accessToken: string,
  familyId: string,
  voiceMessageId: string,
  translationId: string,
): Promise<Blob> {
  const path = `${familyVoicePath(familyId, voiceMessageId)}/translations/${encodeURIComponent(translationId)}/audio`
  const headers = new Headers({ Authorization: `Bearer ${accessToken}` })
  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { method: 'GET', headers })
  } catch {
    throw new ConversationApiError(0, 'Network request failed')
  }
  if (!response.ok) throw new ConversationApiError(response.status)
  const blob = await response.blob()
  if (blob.size === 0) throw new ConversationApiError(502, 'Translated audio response was empty')
  return blob
}

export async function fetchOriginalAudio(
  accessToken: string,
  familyId: string,
  voiceMessageId: string,
): Promise<Blob> {
  const path = `${familyVoicePath(familyId, voiceMessageId)}/audio`
  const headers = new Headers({ Authorization: `Bearer ${accessToken}` })
  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, { method: 'GET', headers })
  } catch {
    throw new ConversationApiError(0, 'Network request failed')
  }
  if (!response.ok) throw new ConversationApiError(response.status)
  const blob = await response.blob()
  if (blob.size === 0) throw new ConversationApiError(502, 'Original audio response was empty')
  return blob
}
