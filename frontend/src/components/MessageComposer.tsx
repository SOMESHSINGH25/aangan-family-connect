import { AudioLines, Check, FileAudio, Mic, Paperclip, Send, X } from 'lucide-react'
import { useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { useI18n } from '../i18n'

type MessageComposerProps = {
  audioFile: File | null
  onSend: (text: string, fileName?: string) => void
  onAudioChange: (file: File | null) => void
}

export function MessageComposer({ audioFile, onSend, onAudioChange }: MessageComposerProps) {
  const { t } = useI18n()
  const [caption, setCaption] = useState('')
  const [recording, setRecording] = useState(false)
  const [sending, setSending] = useState(false)
  const [sent, setSent] = useState(false)
  const [fileError, setFileError] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  const handleFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return
    if (file.type && !file.type.startsWith('audio/')) {
      setFileError(t('errors.audioType'))
      event.target.value = ''
      return
    }
    onAudioChange(file)
    setFileError('')
    setSent(false)
  }

  const removeAudio = () => {
    onAudioChange(null)
    setFileError('')
    if (inputRef.current) inputRef.current.value = ''
  }

  const handleSend = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (sending || (!caption.trim() && !audioFile)) return
    setSending(true)
    setSent(false)
    window.setTimeout(() => {
      onSend(caption.trim() || (audioFile ? t('composer.voiceAttachment', { file: audioFile.name }) : ''), audioFile?.name)
      setCaption('')
      setSending(false)
      setSent(true)
      window.setTimeout(() => setSent(false), 2400)
    }, 850)
  }

  return (
    <section className="composer-wrap">
      <form className="composer" onSubmit={handleSend}>
        {audioFile && (
          <div className="file-preview">
            <FileAudio size={16} /><span title={audioFile.name}>{audioFile.name}</span>
            <button type="button" onClick={removeAudio} aria-label={t('composer.removeAudio')}><X size={15} /></button>
          </div>
        )}
        <div className="composer-input-row">
          <button type="button" className="attach-button" aria-label={t('composer.attach')} onClick={() => inputRef.current?.click()}><Paperclip size={18} /></button>
          <input ref={inputRef} className="visually-hidden" type="file" accept="audio/*" onChange={handleFile} aria-label={t('composer.chooseAudio')} />
          <textarea
            value={caption}
            onChange={(event) => { setCaption(event.target.value); setSent(false) }}
            placeholder={t('composer.placeholder')}
            aria-label={t('composer.captionLabel')}
            rows={1}
          />
          <button type="button" className={`mic-button${recording ? ' recording' : ''}`} onClick={() => setRecording((value) => !value)} aria-label={t(recording ? 'composer.stopRecording' : 'composer.startRecording')} aria-pressed={recording}>
            {recording ? <AudioLines size={18} /> : <Mic size={18} />}
          </button>
          <button className="send-button" type="submit" disabled={sending || (!caption.trim() && !audioFile)} aria-label={t('composer.send')}>
            {sent ? <Check size={17} /> : <Send size={16} />}
            <span>{sending ? t('composer.sending') : sent ? t('composer.added') : t('composer.send')}</span>
          </button>
        </div>
        {recording && <div className="recording-note"><span className="recording-dot" /> {t('composer.recordingNote')}</div>}
        {fileError && <p className="inline-notice" role="alert">{fileError}</p>}
      </form>
      <p className="composer-hint">{t('composer.localNote')}</p>
    </section>
  )
}
