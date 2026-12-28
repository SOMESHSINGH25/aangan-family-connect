import { ArrowDownLeft, ArrowUpRight, MessagesSquare, Plus } from 'lucide-react'
import { useMemo } from 'react'
import { ConversationPanel } from '../components/ConversationPanel'
import { MessageComposer } from '../components/MessageComposer'
import { useI18n } from '../i18n'
import type { ConversationThread, AppUser, Message } from '../types'
import { getLanguageName } from '../services/languages'

type ConversationsPageProps = {
  user: AppUser
  threads: ConversationThread[]
  messages: Message[]
  activeThreadId: string
  audioFile: File | null
  audioUrl?: string
  onSelectThread: (threadId: string) => void
  onNewConversation: () => void
  onSend: (text: string, fileName?: string) => void
  onAudioChange: (file: File | null) => void
}

export function ConversationsPage({ user, threads, messages, activeThreadId, audioFile, audioUrl, onSelectThread, onNewConversation, onSend, onAudioChange }: ConversationsPageProps) {
  const { locale, t } = useI18n()
  const activeThread = threads.find((thread) => thread.id === activeThreadId) ?? threads[0]
  const visibleMessages = useMemo(() => messages.filter((message) => message.conversationId === activeThread?.id), [activeThread?.id, messages])
  const threadName = (thread: ConversationThread) => thread.nameKey ? t(thread.nameKey) : thread.name
  const threadPreview = (thread: ConversationThread) => thread.previewKey ? t(thread.previewKey) : thread.preview

  return (
    <div className="page-stack">
      <section className="page-intro-row">
        <div><span className="section-kicker">{t('conversation.kicker')}</span><h1>{t('conversation.title')}</h1><p>{t('conversation.description')}</p></div>
        <span className="demo-feature-label"><MessagesSquare size={15} /> {t('conversation.demoLabel')}</span>
      </section>
      <div className="conversation-layout">
        <aside className="thread-panel" aria-label={t('conversation.listLabel')}>
          <div className="thread-panel-heading"><h2>{t('conversation.messages')}</h2><button className="new-thread-button" onClick={onNewConversation} aria-label={t('conversation.new')}><Plus size={18} /></button></div>
          {threads.map((thread) => (
            <button className={`thread-item${activeThread?.id === thread.id ? ' selected' : ''}`} key={thread.id} onClick={() => onSelectThread(thread.id)} aria-current={activeThread?.id === thread.id ? 'page' : undefined}>
              <span className={`thread-avatar${thread.kind === 'family' ? ' thread-avatar-group' : ''}`} aria-hidden="true">{thread.initials}</span>
              <span className="thread-copy"><strong>{threadName(thread)}</strong><small>{threadPreview(thread)}</small><span>{getLanguageName(thread.preferredLanguage, locale)}</span></span>
            </button>
          ))}
          <div className="thread-list-note"><span className="thread-online-dot" /> {t('conversation.deviceOnly')}</div>
        </aside>
        <section className="conversation-view">
          {activeThread ? (
            <>
              <header className="conversation-view-header">
                <span className="thread-avatar">{activeThread.initials}</span>
                <span><strong>{threadName(activeThread)}</strong><small>{activeThread.kind === 'family' ? t('conversation.family') : t('conversation.prefers', { language: getLanguageName(activeThread.preferredLanguage, locale) })}</small></span>
                <span className="conversation-header-language"><ArrowDownLeft size={14} /> {getLanguageName(activeThread.preferredLanguage, locale)} <ArrowUpRight size={14} /> {getLanguageName(user.preferredLanguage, locale)}</span>
              </header>
              <div className="conversation-scroll">
                <ConversationPanel
                  messages={visibleMessages}
                  audioUrl={activeThread.kind === 'direct' ? audioUrl : undefined}
                  messageCount={visibleMessages.length}
                  showVoiceMessage={activeThread.kind === 'direct' && visibleMessages.length > 0}
                  targetLanguage={user.preferredLanguage}
                  emptyTitle={t('conversation.emptyTitle')}
                  emptyText={t('conversation.emptyText', { name: threadName(activeThread) })}
                />
              </div>
              <MessageComposer audioFile={audioFile} onSend={onSend} onAudioChange={onAudioChange} />
            </>
          ) : (
            <div className="empty-conversation"><span><MessagesSquare size={25} /></span><h2>{t('conversation.noThreadTitle')}</h2><p>{t('conversation.noThreadText')}</p></div>
          )}
        </section>
      </div>
      <p className="demo-footnote">{t('conversation.sampleNote')}</p>
    </div>
  )
}
