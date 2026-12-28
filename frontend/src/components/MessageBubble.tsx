import { CheckCheck } from 'lucide-react'
import { useI18n } from '../i18n'
import { getLanguageName } from '../services/languages'
import type { Message } from '../types'

type MessageBubbleProps = {
  message: Message
}

export function MessageBubble({ message }: MessageBubbleProps) {
  const { locale, t, formatDateTime } = useI18n()
  return (
    <article className={`message-row${message.sent ? ' sent' : ''}`}>
      {!message.sent && <span className="avatar avatar-amma message-avatar">{message.initials}</span>}
      <div className="message-content">
        <div className="message-meta">
          <strong>{message.sent ? t('common.you') : message.sender}</strong>
          <span>{formatDateTime(message.createdAt)}</span>
          <span className="language-tag">{getLanguageName(message.languageCode, locale)}</span>
        </div>
        <div className="text-bubble">{message.text}</div>
        {message.attachmentName && <span className="message-attachment">{message.attachmentName}</span>}
        {message.sent && <div className="message-receipt">{t('message.localReceipt')} <CheckCheck size={13} /></div>}
      </div>
      {message.sent && <span className="avatar avatar-user message-avatar">{message.initials}</span>}
    </article>
  )
}
