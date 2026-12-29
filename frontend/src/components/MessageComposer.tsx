import { AudioLines, FileAudio, Mic, Paperclip, Send, Square, X } from 'lucide-react'
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { useI18n } from '../i18n'
import type { TranslationKey } from '../i18n/types'
import { ConversationApiError, VOICE_MESSAGE_DURATION_ERROR } from '../services/conversationService'
import { hasReachedRecordingLimit, MAX_RECORDING_SECONDS } from '../services/recordingLimits'

type MessageComposerProps = {
  disabled: boolean
  onSendText: (text: string) => Promise<void>
  onSendVoice: (file: File) => Promise<void>
}

function failureKey(error: unknown, fallback: TranslationKey): TranslationKey {
  if (error instanceof ConversationApiError) {
    if (error.status === 401) return 'errors.sessionExpired'
    if (error.status === 0) return 'auth.networkError'
    if (error.message === VOICE_MESSAGE_DURATION_ERROR) return 'composer.recordingTooLong'
  }
  return fallback
}

function pcmWav(samples: Float32Array, sampleRate: number): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buffer)
  const writeText = (offset: number, text: string) => {
    for (let index = 0; index < text.length; index += 1) {
      view.setUint8(offset + index, text.charCodeAt(index))
    }
  }
  writeText(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * 2, true)
  writeText(8, 'WAVE')
  writeText(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeText(36, 'data')
  view.setUint32(40, samples.length * 2, true)
  for (let index = 0; index < samples.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[index]))
    view.setInt16(44 + index * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true)
  }
  return new Blob([buffer], { type: 'audio/wav' })
}

async function convertRecordingToWav(recording: Blob): Promise<File> {
  const AudioContextConstructor = window.AudioContext
  if (!AudioContextConstructor) throw new Error('Audio conversion is unavailable')
  const context = new AudioContextConstructor()
  try {
    const decoded = await context.decodeAudioData(await recording.arrayBuffer())
    if (!decoded.length || decoded.duration <= 0 || decoded.duration > MAX_RECORDING_SECONDS) {
      throw new Error('Recording duration is invalid')
    }
    const sampleRate = 16_000
    const sampleCount = Math.floor(decoded.length * sampleRate / decoded.sampleRate)
    if (!sampleCount) throw new Error('Recording contains no audio')
    const samples = new Float32Array(sampleCount)
    const channels = Array.from({ length: decoded.numberOfChannels }, (_, index) =>
      decoded.getChannelData(index))
    const ratio = decoded.sampleRate / sampleRate
    for (let index = 0; index < sampleCount; index += 1) {
      const sourcePosition = index * ratio
      const start = Math.floor(sourcePosition)
      const fraction = sourcePosition - start
      let value = 0
      for (const channel of channels) {
        const first = channel[start] ?? 0
        const second = channel[Math.min(start + 1, channel.length - 1)] ?? first
        value += first + (second - first) * fraction
      }
      samples[index] = value / channels.length
    }
    return new File(
      [pcmWav(samples, sampleRate)],
      `voice-${Date.now()}.wav`,
      { type: 'audio/wav' },
    )
  } finally {
    await context.close()
  }
}

function formatElapsed(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

export function MessageComposer({ disabled, onSendText, onSendVoice }: MessageComposerProps) {
  const { t } = useI18n()
  const [caption, setCaption] = useState('')
  const [audioFile, setAudioFile] = useState<File | null>(null)
  const [audioUrl, setAudioUrl] = useState<string>()
  const [recording, setRecording] = useState(false)
  const [startingRecording, setStartingRecording] = useState(false)
  const [preparing, setPreparing] = useState(false)
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [sendingText, setSendingText] = useState(false)
  const [uploadingVoice, setUploadingVoice] = useState(false)
  const [errorKey, setErrorKey] = useState<TranslationKey>()
  const inputRef = useRef<HTMLInputElement>(null)
  const recorderRef = useRef<MediaRecorder | undefined>(undefined)
  const streamRef = useRef<MediaStream | undefined>(undefined)
  const chunksRef = useRef<Blob[]>([])
  const audioUrlRef = useRef<string | undefined>(undefined)
  const cancelRecordingRef = useRef(false)
  const conversionIdRef = useRef(0)
  const recordingStartedAtRef = useRef(0)

  const replaceAudio = (file: File | null) => {
    if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
    const url = file ? URL.createObjectURL(file) : undefined
    audioUrlRef.current = url
    setAudioFile(file)
    setAudioUrl(url)
  }

  useEffect(() => {
    if (!recording) return
    const timer = window.setInterval(() => {
      const seconds = Math.floor((Date.now() - recordingStartedAtRef.current) / 1000)
      setRecordingSeconds(Math.min(seconds, MAX_RECORDING_SECONDS))
      if (hasReachedRecordingLimit(seconds)) recorderRef.current?.stop()
    }, 250)
    return () => window.clearInterval(timer)
  }, [recording])

  useEffect(() => () => {
    cancelRecordingRef.current = true
    conversionIdRef.current += 1
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
    streamRef.current?.getTracks().forEach((track) => track.stop())
    if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
  }, [])

  const releaseStream = () => {
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = undefined
    recorderRef.current = undefined
  }

  const handleFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return
    const supportedType = file.type === 'audio/wav' || file.type === 'audio/x-wav'
    if (!file.name.toLowerCase().endsWith('.wav') || !supportedType) {
      setErrorKey('composer.wavOnly')
      event.target.value = ''
      return
    }
    replaceAudio(file)
    setErrorKey(undefined)
  }

  const startRecording = async () => {
    setErrorKey(undefined)
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setErrorKey('composer.recordingUnsupported')
      return
    }
    setStartingRecording(true)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      const preferredMimeType = typeof MediaRecorder.isTypeSupported === 'function'
        ? [
        'audio/webm;codecs=opus',
        'audio/webm',
        'audio/ogg;codecs=opus',
        'audio/ogg',
        ].find((mimeType) => MediaRecorder.isTypeSupported(mimeType))
        : undefined
      const recorder = preferredMimeType
        ? new MediaRecorder(stream, { mimeType: preferredMimeType })
        : new MediaRecorder(stream)
      chunksRef.current = []
      cancelRecordingRef.current = false
      recorderRef.current = recorder
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data)
      }
      recorder.onstop = () => {
        releaseStream()
        if (cancelRecordingRef.current) return
        const conversionId = ++conversionIdRef.current
        setRecording(false)
        setPreparing(true)
        void convertRecordingToWav(new Blob(chunksRef.current, {
          type: recorder.mimeType || 'application/octet-stream',
        }))
          .then((file) => {
            if (conversionIdRef.current === conversionId && !cancelRecordingRef.current) {
              replaceAudio(file)
              setErrorKey(undefined)
            }
          })
          .catch(() => {
            if (conversionIdRef.current === conversionId && !cancelRecordingRef.current) {
              setErrorKey('composer.recordingConversionFailed')
            }
          })
          .finally(() => {
            if (conversionIdRef.current === conversionId) setPreparing(false)
          })
      }
      recorder.onerror = () => {
        setErrorKey('composer.recordingUnsupported')
        setRecording(false)
        releaseStream()
      }
      recorder.start(250)
      recordingStartedAtRef.current = Date.now()
      setRecordingSeconds(0)
      setRecording(true)
    } catch (error) {
      releaseStream()
      setErrorKey(error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'composer.microphoneDenied'
        : 'composer.recordingUnsupported')
    } finally {
      setStartingRecording(false)
    }
  }

  const stopRecording = () => {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
  }

  const cancelRecording = () => {
    cancelRecordingRef.current = true
    conversionIdRef.current += 1
    setRecording(false)
    setPreparing(false)
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
    else releaseStream()
    setRecordingSeconds(0)
  }

  const removeAudio = () => {
    replaceAudio(null)
    setErrorKey(undefined)
    if (inputRef.current) inputRef.current.value = ''
  }

  const handleSendText = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const text = caption.trim()
    if (disabled || sendingText || !text) return
    setSendingText(true)
    setErrorKey(undefined)
    try {
      await onSendText(text)
      setCaption('')
    } catch (error) {
      setErrorKey(failureKey(error, 'composer.textSendError'))
    } finally {
      setSendingText(false)
    }
  }

  const handleUploadVoice = async () => {
    if (disabled || uploadingVoice || !audioFile) return
    setUploadingVoice(true)
    setErrorKey(undefined)
    try {
      await onSendVoice(audioFile)
      replaceAudio(null)
      if (inputRef.current) inputRef.current.value = ''
    } catch (error) {
      setErrorKey(failureKey(error, 'composer.voiceUploadError'))
    } finally {
      setUploadingVoice(false)
    }
  }

  const busy = disabled || startingRecording || recording || preparing || sendingText || uploadingVoice

  return (
    <section className="composer-wrap">
      <form className="composer" onSubmit={(event) => { void handleSendText(event) }}>
        {audioFile && (
          <div className="composer-audio-preview">
            <div className="file-preview">
              <FileAudio size={16} /><span title={audioFile.name}>{audioFile.name}</span>
              <button type="button" onClick={removeAudio} aria-label={t('composer.removeAudio')} disabled={busy}>
                <X size={15} />
              </button>
            </div>
            {audioUrl && <audio src={audioUrl} controls aria-label={t('composer.audioPreview')} />}
            <button type="button" className="button-primary composer-upload-button" onClick={() => { void handleUploadVoice() }} disabled={busy}>
              {uploadingVoice ? <span className="button-spinner" /> : <AudioLines size={16} />}
              {uploadingVoice ? t('composer.uploadingVoice') : t('composer.uploadVoice')}
            </button>
          </div>
        )}
        <div className="composer-input-row">
          <button type="button" className="attach-button" aria-label={t('composer.attach')} onClick={() => inputRef.current?.click()} disabled={busy}>
            <Paperclip size={18} />
          </button>
          <input
            ref={inputRef}
            className="visually-hidden"
            type="file"
            accept=".wav,audio/wav,audio/x-wav"
            onChange={handleFile}
            aria-label={t('composer.chooseAudio')}
            disabled={busy}
          />
          <textarea
            value={caption}
            onChange={(event) => { setCaption(event.target.value); setErrorKey(undefined) }}
            placeholder={t('composer.placeholder')}
            aria-label={t('composer.captionLabel')}
            rows={1}
            disabled={disabled || recording || preparing || sendingText}
          />
          {recording ? (
            <>
              <button type="button" className="mic-button recording" onClick={stopRecording} aria-label={t('composer.stopRecording')}>
                <Square size={16} fill="currentColor" />
              </button>
              <button type="button" className="record-cancel-button" onClick={cancelRecording} aria-label={t('composer.cancelRecording')}>
                <X size={16} />
              </button>
            </>
          ) : (
            <button type="button" className="mic-button" onClick={() => { void startRecording() }} aria-label={t('composer.startRecording')} disabled={busy}>
              {startingRecording || preparing ? <span className="button-spinner-dark" /> : <Mic size={18} />}
            </button>
          )}
          <button className="send-button" type="submit" disabled={busy || !caption.trim()} aria-label={t('composer.send')}>
            {sendingText ? <span className="button-spinner" /> : <Send size={16} />}
            <span>{sendingText ? t('composer.sending') : t('composer.send')}</span>
          </button>
        </div>
        {recording && (
          <div className="recording-note" role="status">
            <span className="recording-dot" />{t('composer.recordingNote')} {formatElapsed(recordingSeconds)} ({t('composer.recordingRemaining').replace('{seconds}', String(MAX_RECORDING_SECONDS - recordingSeconds))})
          </div>
        )}
        {preparing && <div className="recording-note" role="status">{t('composer.preparingRecording')}</div>}
        {errorKey && <p className="inline-notice inline-notice-error" role="alert">{t(errorKey)}</p>}
      </form>
      <p className="composer-hint">{t('composer.voiceHint')} {t('composer.recordingLimit')}</p>
    </section>
  )
}
