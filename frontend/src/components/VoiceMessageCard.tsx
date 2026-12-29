import { Check, Headphones, LoaderCircle, Mic, Play, Languages } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../i18n'
import type { TranslationKey } from '../i18n/types'
import { getLanguageName } from '../services/languages'
import {
  ConversationApiError,
  fetchOriginalAudio,
  fetchTranslatedAudio,
  generateTranslatedAudio,
  requestVoiceTranslations,
  transcribeVoiceMessage,
  type ConversationMessage,
  type ConversationSummary,
  type ProcessingStatus,
} from '../services/conversationService'
import type { AppUser } from '../types'

type VoiceMessageCardProps = {
  message: ConversationMessage
  conversation: ConversationSummary
  user: AppUser
  accessToken: string
  onRefresh: (conversationId: string) => Promise<void>
}

const transcriptionStatusKeys: Record<ProcessingStatus, TranslationKey> = {
  pending: 'voice.statusPending',
  processing: 'voice.statusProcessing',
  completed: 'voice.statusCompleted',
  failed: 'voice.statusFailed',
}

function formatDuration(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return '—'
  const totalSeconds = Math.max(0, Math.floor(seconds))
  return `${Math.floor(totalSeconds / 60)}:${String(totalSeconds % 60).padStart(2, '0')}`
}

function actionErrorKey(error: unknown, fallback: TranslationKey): TranslationKey {
  if (error instanceof ConversationApiError) {
    if (error.status === 401) return 'errors.sessionExpired'
    if (error.status === 0) return 'auth.networkError'
    if (error.status === 404) return 'conversation.accessRevoked'
  }
  return fallback
}

function initials(displayName: string): string {
  return displayName.trim().split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() ?? '').join('')
}

export function VoiceMessageCard({
  message,
  conversation,
  user,
  accessToken,
  onRefresh,
}: VoiceMessageCardProps) {
  const { locale, t, formatDateTime } = useI18n()
  const voice = message.voiceMessage
  const [busyAction, setBusyAction] = useState<'transcribe' | 'translate' | 'originalAudio' | 'translatedAudio' | null>(null)
  const [errorKey, setErrorKey] = useState<TranslationKey>()
  const [translationId, setTranslationId] = useState<string>()
  const [originalAudioUrl, setOriginalAudioUrl] = useState<string>()
  const [translatedAudioUrl, setTranslatedAudioUrl] = useState<string>()
  const [originalPlaybackError, setOriginalPlaybackError] = useState(false)
  const [translatedPlaybackError, setTranslatedPlaybackError] = useState(false)
  const originalAudioRef = useRef<HTMLAudioElement>(null)
  const translatedAudioRef = useRef<HTMLAudioElement>(null)
  const translation = voice?.translations.find(
    (item) => item.targetLanguage === user.preferredLanguage,
  )

  useEffect(() => {
    return () => {
      if (originalAudioUrl) URL.revokeObjectURL(originalAudioUrl)
    }
  }, [originalAudioUrl])

  useEffect(() => {
    return () => {
      if (translatedAudioUrl) URL.revokeObjectURL(translatedAudioUrl)
    }
  }, [translatedAudioUrl])

  useEffect(() => () => {
    originalAudioRef.current?.pause()
    originalAudioRef.current?.removeAttribute('src')
    translatedAudioRef.current?.pause()
    translatedAudioRef.current?.removeAttribute('src')
  }, [])

  if (!voice) return null

  const requestTranscription = async () => {
    setBusyAction('transcribe')
    setErrorKey(undefined)
    try {
      await transcribeVoiceMessage(accessToken, conversation.familyId, voice.id)
      await onRefresh(conversation.id)
    } catch (error) {
      setErrorKey(actionErrorKey(error, 'voice.transcriptionUnavailable'))
    } finally {
      setBusyAction(null)
    }
  }

  const requestTranslation = async () => {
    setBusyAction('translate')
    setErrorKey(undefined)
    try {
      const results = await requestVoiceTranslations(
        accessToken,
        conversation.familyId,
        voice.id,
      )
      const ownTranslation = results.find((result) =>
        result.recipientId === user.id
        && result.targetLanguage === user.preferredLanguage)
      if (!ownTranslation) {
        setErrorKey('voice.translationUnavailable')
      } else {
        setTranslationId(ownTranslation.translationId)
        if (ownTranslation.processingStatus === 'failed') {
          setErrorKey('voice.translationFailed')
        }
        await onRefresh(conversation.id)
      }
    } catch (error) {
      setErrorKey(actionErrorKey(error, 'voice.translationFailed'))
    } finally {
      setBusyAction(null)
    }
  }

  const prepareTranslatedAudio = async () => {
    setBusyAction('translatedAudio')
    setTranslatedPlaybackError(false)
    setErrorKey(undefined)
    try {
      let activeTranslationId = translationId
      if (!activeTranslationId) {
        const results = await requestVoiceTranslations(
          accessToken,
          conversation.familyId,
          voice.id,
        )
        const ownTranslation = results.find((result) =>
          result.recipientId === user.id
          && result.targetLanguage === user.preferredLanguage)
        if (!ownTranslation || ownTranslation.processingStatus !== 'completed') {
          setErrorKey('voice.translationUnavailable')
          await onRefresh(conversation.id)
          return
        }
        activeTranslationId = ownTranslation.translationId
        setTranslationId(activeTranslationId)
      }

      const audioState = await generateTranslatedAudio(
        accessToken,
        conversation.familyId,
        voice.id,
        activeTranslationId,
      )
      if (audioState.translatedAudioStatus !== 'completed') {
        setErrorKey('voice.audioUnavailable')
        await onRefresh(conversation.id)
        return
      }
      const audio = await fetchTranslatedAudio(
        accessToken,
        conversation.familyId,
        voice.id,
        activeTranslationId,
      )
      const nextUrl = URL.createObjectURL(audio)
      setTranslatedAudioUrl((currentUrl) => {
        if (currentUrl) URL.revokeObjectURL(currentUrl)
        return nextUrl
      })
      await onRefresh(conversation.id)
    } catch (error) {
      setErrorKey(actionErrorKey(error, 'voice.audioGenerationFailed'))
    } finally {
      setBusyAction(null)
    }
  }

  const prepareOriginalAudio = async () => {
    setBusyAction('originalAudio')
    setOriginalPlaybackError(false)
    setErrorKey(undefined)
    try {
      const audio = await fetchOriginalAudio(accessToken, conversation.familyId, voice.id)
      const nextUrl = URL.createObjectURL(audio)
      setOriginalAudioUrl((currentUrl) => {
        if (currentUrl) URL.revokeObjectURL(currentUrl)
        return nextUrl
      })
    } catch (error) {
      setErrorKey(actionErrorKey(error, 'voice.originalAudioPlaybackFailed'))
    } finally {
      setBusyAction(null)
    }
  }

  const hasTranslation = translation?.processingStatus === 'completed'
    && Boolean(translation.translatedText?.trim())
  const canRequestTranslation = message.senderId !== user.id
    && voice.transcriptionAvailable
    && (!translation || translation.processingStatus === 'failed')
  const transcriptionPending = voice.processingStatus === 'pending'
    || voice.processingStatus === 'processing'
  const senderInitials = initials(message.senderDisplayName)

  return (
    <article className="voice-card">
      <div className="voice-card-heading">
        <div className="voice-sender">
          <span className={`avatar${message.senderId === user.id ? ' avatar-user' : ''}`}>{senderInitials}</span>
          <div>
            <strong>{message.senderId === user.id ? t('common.you') : message.senderDisplayName}</strong>
            <span><time dateTime={message.createdAt}>{formatDateTime(message.createdAt)}</time> · {t('voice.message')}</span>
          </div>
        </div>
        {translation?.processingStatus === 'completed' && (
          <span className="translated-badge"><Check size={12} />{t('voice.translated')}</span>
        )}
      </div>
      <div className="voice-language-row">
        <span className="language-tag">{getLanguageName(voice.originalLanguage, locale)}</span>
        <span className="language-connector" />
        <span className="language-tag language-tag-teal">{getLanguageName(user.preferredLanguage, locale)}</span>
        <span className="auto-translate">{formatDuration(voice.originalAudioDuration)}</span>
      </div>
      <div className="transcript-grid">
        <div className="transcript-block original">
          <span className="transcript-label">{t('voice.originalTranscript')}</span>
          {voice.transcriptionAvailable
            ? <p lang={voice.originalLanguage}>{voice.transcript}</p>
            : <p>{t('voice.transcriptNotReady')}</p>}
        </div>
        <div className="transcript-block translation">
          <span className="transcript-label">{t('voice.inLanguage', {
            language: getLanguageName(user.preferredLanguage, locale),
          })}</span>
          {hasTranslation
            ? <p>{translation?.translatedText}</p>
            : <p>{translation?.processingStatus === 'processing' || translation?.processingStatus === 'pending'
              ? t('voice.translating')
              : translation?.processingStatus === 'failed'
                ? t('voice.translationFailed')
                : t('voice.translationUnavailable')}</p>}
        </div>
      </div>
      <div className="voice-message-status" aria-live="polite">
        <span><Mic size={14} />{t(transcriptionStatusKeys[voice.processingStatus])}</span>
        <span>{voice.originalAudioAvailable ? t('voice.message') : t('voice.originalAudioUnavailable')}</span>
      </div>
      <div className="voice-message-actions">
        {voice.originalAudioAvailable && (
          <button
            type="button"
            className="button-secondary voice-action-button"
            onClick={() => { void prepareOriginalAudio() }}
            disabled={busyAction !== null}
          >
            {busyAction === 'originalAudio'
              ? <LoaderCircle className="button-spinner-dark" size={15} />
              : <Play size={15} />}
            {busyAction === 'originalAudio' ? t('voice.preparingAudio') : t('voice.playOriginalAudio')}
          </button>
        )}
        {transcriptionPending || voice.processingStatus === 'failed' ? (
          <button
            type="button"
            className="button-secondary voice-action-button"
            onClick={() => { void requestTranscription() }}
            disabled={busyAction !== null || voice.processingStatus === 'processing'}
          >
            {busyAction === 'transcribe'
              ? <LoaderCircle className="button-spinner-dark" size={15} />
              : <Mic size={15} />}
            {busyAction === 'transcribe' ? t('voice.transcribing') : t('voice.requestTranscription')}
          </button>
        ) : null}
        {canRequestTranslation && (
          <button
            type="button"
            className="button-secondary voice-action-button"
            onClick={() => { void requestTranslation() }}
            disabled={busyAction !== null}
          >
            {busyAction === 'translate'
              ? <LoaderCircle className="button-spinner-dark" size={15} />
              : <Languages size={15} />}
            {busyAction === 'translate'
              ? t('voice.translating')
              : t('voice.requestTranslation', {
                language: getLanguageName(user.preferredLanguage, locale),
              })}
          </button>
        )}
        {hasTranslation && (
          <button
            type="button"
            className="button-primary voice-action-button"
            onClick={() => { void prepareTranslatedAudio() }}
            disabled={busyAction !== null}
          >
            {busyAction === 'translatedAudio'
              ? <LoaderCircle className="button-spinner" size={15} />
              : <Play size={15} />}
            {busyAction === 'translatedAudio' ? t('voice.preparingAudio') : t('voice.preparePlayback')}
          </button>
        )}
      </div>
      {errorKey && <p className="voice-playback-error" role="alert">{t(errorKey)}</p>}
      {originalPlaybackError && <p className="voice-playback-error" role="alert">{t('voice.originalAudioPlaybackFailed')}</p>}
      {translatedPlaybackError && <p className="voice-playback-error" role="alert">{t('voice.audioGenerationFailed')}</p>}
      {originalAudioUrl && (
        <audio
          ref={originalAudioRef}
          className="selected-audio original-audio"
          src={originalAudioUrl}
          controls
          preload="metadata"
          aria-label={t('voice.originalAudioLabel')}
          onError={() => setOriginalPlaybackError(true)}
        />
      )}
      {translatedAudioUrl && (
        <audio
          ref={translatedAudioRef}
          className="selected-audio"
          src={translatedAudioUrl}
          controls
          preload="metadata"
          aria-label={t('voice.translatedAudioLabel')}
          onError={() => setTranslatedPlaybackError(true)}
        />
      )}
      <div className="voice-card-foot">
        <Headphones size={14} />
        <span>{t('voice.listenIn', { language: getLanguageName(user.preferredLanguage, locale) })}</span>
      </div>
    </article>
  )
}
