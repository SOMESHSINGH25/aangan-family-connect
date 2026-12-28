import { MessageBubble } from './MessageBubble'
import { VoiceMessageCard } from './VoiceMessageCard'
import type { Message } from '../types'
import { MessagesSquare } from 'lucide-react'
import { useI18n } from '../i18n'

type ConversationPanelProps = {
  messages: Message[]
  audioUrl?: string
  messageCount: number
  showVoiceMessage: boolean
  targetLanguage: Message['languageCode']
  emptyTitle: string
  emptyText: string
}

export function ConversationPanel({ messages, audioUrl, messageCount, showVoiceMessage, targetLanguage, emptyTitle, emptyText }: ConversationPanelProps) {
  const { t, formatNumber } = useI18n()
  return (
    <section className="conversation-panel">
      <div className="section-heading">
        <div><span className="section-kicker">{t('conversation.timelineKicker')}</span><h2>{t('conversation.timeline')}</h2></div>
        <span className="conversation-date">{t('common.today')} <span>·</span> {t(messageCount === 1 ? 'common.messagesOne' : 'common.messagesMany', { count: formatNumber(messageCount) })}</span>
      </div>
      {messages.length > 0 ? <div className="timeline">
        {messages.map((message, index) => (
          <div className="timeline-entry" key={message.id}>
            <span className={`timeline-dot${message.sent ? ' sent-dot' : ''}`} />
            <MessageBubble message={message} />
            {showVoiceMessage && index === 0 && !message.sent && <div className="timeline-voice"><VoiceMessageCard audioUrl={audioUrl} targetLanguage={targetLanguage} /></div>}
          </div>
        ))}
      </div> : <div className="timeline-empty"><span><MessagesSquare size={22} /></span><strong>{emptyTitle}</strong><p>{emptyText}</p></div>}
    </section>
  )
}
