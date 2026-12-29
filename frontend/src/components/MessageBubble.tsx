import { useI18n } from '../i18n'
import type { ConversationMessage } from '../services/conversationService'

type MessageBubbleProps = {
  message: ConversationMessage
  currentUserId: string
}

function initials(displayName: string): string {
  return displayName.trim().split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() ?? '').join('')
}

export function MessageBubble({ message, currentUserId }: MessageBubbleProps) {
  const { t, formatDateTime } = useI18n()
  const sent = message.senderId === currentUserId
  return (
    <article className={`message-row${sent ? ' sent' : ''}`}>
      {!sent && <span className="avatar message-avatar" aria-hidden="true">{initials(message.senderDisplayName)}</span>}
      <div className="message-content">
        <div className="message-meta">
          <strong>{sent ? t('common.you') : message.senderDisplayName}</strong>
          <time dateTime={message.createdAt}>{formatDateTime(message.createdAt)}</time>
        </div>
        <div className="text-bubble">{message.body}</div>
      </div>
      {sent && <span className="avatar avatar-user message-avatar" aria-hidden="true">{initials(message.senderDisplayName)}</span>}
    </article>
  )
}
