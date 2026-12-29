import { MessagesSquare } from 'lucide-react'
import { useI18n } from '../i18n'
import type {
  ConversationMessage,
  ConversationSummary,
} from '../services/conversationService'
import type { AppUser } from '../types'
import { MessageBubble } from './MessageBubble'
import { VoiceMessageCard } from './VoiceMessageCard'

type ConversationPanelProps = {
  messages: ConversationMessage[]
  conversation: ConversationSummary
  user: AppUser
  accessToken: string
  messageCount: number
  loading: boolean
  onRefresh: (conversationId: string) => Promise<void>
}

export function ConversationPanel({
  messages,
  conversation,
  user,
  accessToken,
  messageCount,
  loading,
  onRefresh,
}: ConversationPanelProps) {
  const { t, formatNumber } = useI18n()
  const conversationName = conversation.kind === 'family'
    ? conversation.familyName
    : conversation.participants.find((participant) => participant.userId !== user.id)?.displayName
      ?? t('conversation.personalConversations')
  return (
    <section className="conversation-panel" aria-busy={loading}>
      <div className="section-heading">
        <div>
          <span className="section-kicker">{t('conversation.timelineKicker')}</span>
          <h2>{t('conversation.timeline')}</h2>
        </div>
        <span className="conversation-date">
          {t(messageCount === 1 ? 'common.messagesOne' : 'common.messagesMany', {
            count: formatNumber(messageCount),
          })}
        </span>
      </div>
      {messages.length > 0 ? (
        <div className="timeline">
          {messages.map((message) => (
            <div className="timeline-entry" key={message.id}>
              <span className={`timeline-dot${message.senderId === user.id ? ' sent-dot' : ''}`} />
              {message.kind === 'voice' ? (
                <div className="timeline-voice">
                  <VoiceMessageCard
                    message={message}
                    conversation={conversation}
                    user={user}
                    accessToken={accessToken}
                    onRefresh={onRefresh}
                  />
                </div>
              ) : (
                <MessageBubble message={message} currentUserId={user.id} />
              )}
            </div>
          ))}
        </div>
      ) : (
        <div className="timeline-empty">
          <span><MessagesSquare size={22} /></span>
          <strong>{t('conversation.emptyTitle')}</strong>
          <p>{t('conversation.emptyText', { name: conversationName })}</p>
        </div>
      )}
    </section>
  )
}
