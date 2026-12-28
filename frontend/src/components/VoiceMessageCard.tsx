import { Check, Headphones, Pause, Play, Volume2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../i18n'
import { getLanguageName } from '../services/languages'
import { voiceSampleTranslations } from '../services/voiceSampleTranslations'
import type { LanguageCode } from '../types'

type VoiceMessageCardProps = {
  audioUrl?: string
  targetLanguage: LanguageCode
}

export function VoiceMessageCard({ audioUrl, targetLanguage }: VoiceMessageCardProps) {
  const { locale, t, formatDateTime } = useI18n()
  const [playing, setPlaying] = useState(false)
  const [progress, setProgress] = useState(0)
  const [playbackError, setPlaybackError] = useState(false)
  const speechRef = useRef<SpeechSynthesisUtterance | null>(null)
  const translatedText = voiceSampleTranslations[targetLanguage]

  useEffect(() => () => {
    if (speechRef.current) window.speechSynthesis?.cancel()
  }, [])

  const togglePlayback = () => {
    if (!('speechSynthesis' in window)) {
      setPlaybackError(true)
      return
    }
    if (playing) {
      window.speechSynthesis.cancel()
      setPlaying(false)
      setProgress(0)
      return
    }

    setPlaybackError(false)
    const utterance = new SpeechSynthesisUtterance(translatedText)
    utterance.lang = targetLanguage
    utterance.onstart = () => setPlaying(true)
    utterance.onend = () => { setPlaying(false); setProgress(100) }
    utterance.onerror = () => { setPlaying(false); setProgress(0); setPlaybackError(true) }
    speechRef.current = utterance
    setProgress(8)
    window.speechSynthesis.speak(utterance)
  }

  useEffect(() => {
    if (!playing) return
    const timer = window.setInterval(() => setProgress((value) => Math.min(value + 2, 94)), 700)
    return () => window.clearInterval(timer)
  }, [playing])

  return (
    <article className="voice-card">
      <div className="voice-card-heading">
        <div className="voice-sender">
          <span className="avatar avatar-amma">A</span>
          <div><strong>Amma</strong><span>{formatDateTime('2026-12-28T09:41:00+05:30')} · {t('voice.message')}</span></div>
        </div>
        <span className="translated-badge"><Check size={12} /> {t('voice.sampleTranslation')}</span>
      </div>
      <div className="voice-language-row">
        <span className="language-tag">{getLanguageName('hi-IN', locale)}</span><span className="language-connector" /><span className="language-tag language-tag-teal">{getLanguageName(targetLanguage, locale)}</span>
        <span className="auto-translate">{t('voice.automaticallyTranslated')}</span>
      </div>
      <div className="transcript-grid">
        <div className="transcript-block original">
          <span className="transcript-label">{t('voice.originalTranscript')}</span>
          <p>आज तुम्हारी पसंद की खीर बनाई है। जल्दी मिलने आओ बेटा, तुम्हारे बिना घर सूना लगता है।</p>
        </div>
        <div className="transcript-block translation">
          <span className="transcript-label">{t('voice.inLanguage', { language: getLanguageName(targetLanguage, locale) })}</span>
          <p>{translatedText}</p>
        </div>
      </div>
      <div className="audio-player">
        <button className="play-button" onClick={togglePlayback} aria-label={t(playing ? 'voice.pause' : 'voice.play')}>
          {playing ? <Pause size={17} fill="currentColor" /> : <Play size={17} fill="currentColor" />}
        </button>
        <div className="audio-track-wrap">
          <div className="waveform" aria-hidden="true">{Array.from({ length: 34 }, (_, index) => (
            <span key={index} style={{ height: `${7 + ((index * 17 + 13) % 17)}px` }} />
          ))}</div>
          <div className="audio-track"><span style={{ width: `${progress}%` }} /></div>
        </div>
        <span className="audio-duration">{playing ? t('voice.playing') : t('voice.duration')}</span>
        <Volume2 className="volume-icon" size={16} aria-hidden="true" />
      </div>
      {playbackError && <p className="voice-playback-error" role="status">{t('voice.unsupported')}</p>}
      <div className="voice-card-foot"><Headphones size={14} /><span>{t('voice.listenIn', { language: getLanguageName(targetLanguage, locale) })}</span><span className="local-audio-note">{t('voice.deviceSpeech')}</span></div>
      {audioUrl && <audio className="selected-audio" src={audioUrl} controls aria-label={t('voice.uploadedAudio')} />}
    </article>
  )
}
