import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { LoaderCircle, MessagesSquare, Plus, UsersRound } from 'lucide-react'
import { ConversationPanel } from '../components/ConversationPanel'
import { MessageComposer } from '../components/MessageComposer'
import { useI18n } from '../i18n'
import {
  ConversationApiError,
  createDirectConversation,
  fetchMessageHistory,
  getConversation,
  listConversations,
  sendTextMessage,
  uploadVoiceMessage,
  type ConversationMessage,
  type ConversationSummary,
} from '../services/conversationService'
import type { AppUser, FamilyMember, FamilySummary } from '../types'
import { getLanguageName } from '../services/languages'

type ConversationsPageProps = {
  user: AppUser
  accessToken: string
  families: FamilySummary[]
  selectedFamilyId: string
  members: FamilyMember[]
  membersLoading: boolean
  membersError: boolean
  onSelectFamily: (familyId: string) => void
  onRetryMembers: () => void
}

function getConversationName(
  conversation: ConversationSummary,
  userId: string,
  personalFallback: string,
): string {
  if (conversation.kind === 'family') return conversation.familyName
  return conversation.participants.find((participant) => participant.userId !== userId)?.displayName
    ?? personalFallback
}

function getInitials(name: string): string {
  return name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() ?? '').join('')
}

function getPreview(
  message: ConversationMessage | undefined,
  noPreview: string,
  voicePreview: string,
): string {
  if (!message) return noPreview
  return message.kind === 'voice' ? voicePreview : message.body ?? noPreview
}

export function ConversationsPage({
  user,
  accessToken,
  families,
  selectedFamilyId,
  members,
  membersLoading,
  membersError,
  onSelectFamily,
  onRetryMembers,
}: ConversationsPageProps) {
  const { locale, t, formatDateTime } = useI18n()
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [previews, setPreviews] = useState<Record<string, ConversationMessage | undefined>>({})
  const [conversationsLoading, setConversationsLoading] = useState(true)
  const [conversationsError, setConversationsError] = useState(false)
  const [activeConversationId, setActiveConversationId] = useState('')
  const [activeConversation, setActiveConversation] = useState<ConversationSummary>()
  const [messages, setMessages] = useState<ConversationMessage[]>([])
  const [historyCursor, setHistoryCursor] = useState<string | null>(null)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState(false)
  const [olderLoading, setOlderLoading] = useState(false)
  const [conversationPickerOpen, setConversationPickerOpen] = useState(false)
  const [openingMemberId, setOpeningMemberId] = useState('')
  const [memberStartError, setMemberStartError] = useState(false)
  const [messageCount, setMessageCount] = useState(0)
  const conversationRequestId = useRef(0)
  const historyRequestId = useRef(0)
  const detailRequestId = useRef(0)
  const activeConversationIdRef = useRef('')

  const loadConversations = useCallback(async () => {
    const requestId = ++conversationRequestId.current
    setConversationsLoading(true)
    setConversationsError(false)
    try {
      const loaded = await listConversations(accessToken)
      const previewEntries = await Promise.all(loaded.map(async (conversation) => {
        const page = await fetchMessageHistory(accessToken, conversation.id, { limit: 1 })
        return [conversation.id, page.items.at(-1)] as const
      }))
      if (conversationRequestId.current !== requestId) return
      setConversations(loaded)
      setPreviews(Object.fromEntries(previewEntries))
      const currentId = activeConversationIdRef.current
      const nextId = loaded.some((item) => item.id === currentId)
        ? currentId
        : loaded.find((item) => item.kind === 'family' && item.familyId === selectedFamilyId)?.id
          ?? loaded[0]?.id
          ?? ''
      if (nextId !== currentId) {
        setActiveConversation(undefined)
        setMessages([])
        setHistoryCursor(null)
        setHistoryLoading(false)
        setHistoryError(false)
        setMessageCount(0)
      }
      activeConversationIdRef.current = nextId
      setActiveConversationId(nextId)
    } catch (error) {
      if (conversationRequestId.current === requestId) {
        setConversationsError(true)
        if (error instanceof ConversationApiError && error.status === 401) {
          setConversations([])
          setPreviews({})
          activeConversationIdRef.current = ''
          setActiveConversationId('')
          setActiveConversation(undefined)
          setMessages([])
          setHistoryCursor(null)
          setHistoryLoading(false)
          setMessageCount(0)
        }
      }
    } finally {
      if (conversationRequestId.current === requestId) setConversationsLoading(false)
    }
  }, [accessToken, selectedFamilyId])

  const loadLatestMessages = useCallback(async (conversationId: string) => {
    const requestId = ++historyRequestId.current
    setHistoryLoading(true)
    setHistoryError(false)
    try {
      const page = await fetchMessageHistory(accessToken, conversationId, { limit: 50 })
      if (historyRequestId.current !== requestId
        || activeConversationIdRef.current !== conversationId) return
      setMessages(page.items)
      setHistoryCursor(page.nextCursor)
      setMessageCount(page.items.length)
      setPreviews((current) => ({ ...current, [conversationId]: page.items.at(-1) }))
    } catch {
      if (historyRequestId.current === requestId
        && activeConversationIdRef.current === conversationId) {
        setHistoryError(true)
        setMessages([])
        setHistoryCursor(null)
      }
    } finally {
      if (historyRequestId.current === requestId
        && activeConversationIdRef.current === conversationId) {
        setHistoryLoading(false)
      }
    }
  }, [accessToken])

  useEffect(() => {
    void loadConversations()
  }, [loadConversations])

  useEffect(() => {
    const conversationId = activeConversationId
    const requestId = ++detailRequestId.current
    if (!conversationId) return
    void getConversation(accessToken, conversationId)
      .then((detail) => {
        if (detailRequestId.current === requestId) setActiveConversation(detail)
      })
      .catch(() => {
        if (detailRequestId.current === requestId) setHistoryError(true)
      })
    void loadLatestMessages(conversationId)
  }, [accessToken, activeConversationId, loadLatestMessages])

  useEffect(() => {
    if (!messages.some((message) => message.kind === 'voice'
      && message.voiceMessage
      && (message.voiceMessage.processingStatus === 'pending'
        || message.voiceMessage.processingStatus === 'processing'
        || message.voiceMessage.translations.some((translation) =>
          translation.processingStatus === 'pending'
          || translation.processingStatus === 'processing')))) return
    const timer = window.setInterval(() => {
      if (activeConversationIdRef.current) {
        void loadLatestMessages(activeConversationIdRef.current)
      }
    }, 5000)
    return () => window.clearInterval(timer)
  }, [loadLatestMessages, messages])

  const familyConversations = useMemo(
    () => conversations.filter((conversation) => conversation.kind === 'family'),
    [conversations],
  )
  const directConversations = useMemo(
    () => conversations.filter((conversation) => conversation.kind === 'direct'),
    [conversations],
  )
  const otherActiveMembers = members.filter((member) => member.id !== user.id)
  const activeName = activeConversation
    ? getConversationName(activeConversation, user.id, t('conversation.personalConversations'))
    : ''
  const currentOtherMember = activeConversation?.kind === 'direct'
    ? members.find((member) => activeConversation.participants.some(
      (participant) => participant.userId === member.id && member.id !== user.id,
    ))
    : undefined

  const selectConversation = (conversationId: string) => {
    setActiveConversation(undefined)
    setMessages([])
    setHistoryCursor(null)
    setHistoryLoading(false)
    setHistoryError(false)
    setMessageCount(0)
    activeConversationIdRef.current = conversationId
    setActiveConversationId(conversationId)
  }

  const startDirectConversation = async (member: FamilyMember) => {
    if (!selectedFamilyId || openingMemberId) return
    setOpeningMemberId(member.id)
    setMemberStartError(false)
    try {
      const conversation = await createDirectConversation(accessToken, selectedFamilyId, member.id)
      setConversations((current) => [
        conversation,
        ...current.filter((item) => item.id !== conversation.id),
      ])
      setActiveConversation(undefined)
      setMessages([])
      setHistoryCursor(null)
      setHistoryLoading(false)
      setHistoryError(false)
      setMessageCount(0)
      activeConversationIdRef.current = conversation.id
      setActiveConversationId(conversation.id)
      setConversationPickerOpen(false)
    } catch {
      setMemberStartError(true)
    } finally {
      setOpeningMemberId('')
    }
  }

  const loadEarlierMessages = async () => {
    if (!activeConversationId || !historyCursor || olderLoading) return
    setOlderLoading(true)
    try {
      const page = await fetchMessageHistory(accessToken, activeConversationId, {
        limit: 50,
        before: historyCursor,
      })
      if (activeConversationIdRef.current !== activeConversationId) return
      const currentIds = new Set(messages.map((message) => message.id))
      const older = page.items.filter((message) => !currentIds.has(message.id))
      setMessages((current) => [...older, ...current])
      setHistoryCursor(page.nextCursor)
      setMessageCount((count) => count + older.length)
    } catch {
      setHistoryError(true)
    } finally {
      setOlderLoading(false)
    }
  }

  const addPersistedMessage = (conversationId: string, message: ConversationMessage) => {
    if (activeConversationIdRef.current === conversationId) {
      setMessages((current) => current.some((item) => item.id === message.id)
        ? current
        : [...current, message].sort((first, second) =>
          first.createdAt.localeCompare(second.createdAt) || first.id.localeCompare(second.id)))
      setMessageCount((count) => count + 1)
    }
    setPreviews((current) => ({ ...current, [conversationId]: message }))
    setConversations((current) => current.map((item) => item.id === conversationId
      ? { ...item, updatedAt: message.createdAt }
      : item))
  }

  const sendText = async (text: string) => {
    const conversationId = activeConversationIdRef.current
    if (!conversationId) throw new Error('No active conversation')
    const persisted = await sendTextMessage(accessToken, conversationId, text)
    addPersistedMessage(conversationId, persisted)
  }

  const sendVoice = async (file: File) => {
    const conversation = activeConversation
    const conversationId = activeConversationIdRef.current
    if (!conversation || !conversationId) throw new Error('No active conversation')
    const persisted = await uploadVoiceMessage(
      accessToken,
      conversationId,
      file,
      user.preferredLanguage,
    )
    addPersistedMessage(conversationId, persisted)
    await loadLatestMessages(conversationId)
  }

  const refreshHistory = (conversationId: string) => loadLatestMessages(conversationId)

  const renderConversation = (conversation: ConversationSummary) => {
    const name = getConversationName(conversation, user.id, t('conversation.personalConversations'))
    const preview = previews[conversation.id]
    return (
      <button
        className={`thread-item${activeConversationId === conversation.id ? ' selected' : ''}`}
        key={conversation.id}
        onClick={() => selectConversation(conversation.id)}
        aria-current={activeConversationId === conversation.id ? 'page' : undefined}
      >
        <span className={`thread-avatar${conversation.kind === 'family' ? ' thread-avatar-group' : ''}`} aria-hidden="true">
          {conversation.kind === 'family' ? <UsersRound size={18} /> : getInitials(name)}
        </span>
        <span className="thread-copy">
          <strong>{name}</strong>
          <small>{getPreview(preview, t('conversation.noPreview'), t('voice.message'))}</small>
          <span>{formatDateTime(preview?.createdAt ?? conversation.updatedAt)}</span>
        </span>
      </button>
    )
  }

  return (
    <div className="page-stack">
      <section className="page-intro-row">
        <div>
          <span className="section-kicker">{t('conversation.kicker')}</span>
          <h1>{t('conversation.title')}</h1>
          <p>{t('conversation.description')}</p>
        </div>
      </section>
      <div className="conversation-layout">
        <aside className="thread-panel" aria-label={t('conversation.listLabel')}>
          <div className="thread-panel-heading">
            <h2>{t('conversation.messages')}</h2>
            <button
              className="new-thread-button"
              onClick={() => {
                setConversationPickerOpen((open) => !open)
                setMemberStartError(false)
              }}
              aria-label={t('conversation.startPersonal')}
              aria-expanded={conversationPickerOpen}
            >
              <Plus size={18} />
            </button>
          </div>
          {conversationPickerOpen && (
            <section className="conversation-member-picker" aria-label={t('conversation.startPersonal')}>
              <label>
                <span>{t('conversation.selectFamily')}</span>
                <select
                  value={selectedFamilyId}
                  onChange={(event) => onSelectFamily(event.target.value)}
                  disabled={families.length === 0}
                >
                  {families.map((family) => (
                    <option key={family.id} value={family.id}>{family.name}</option>
                  ))}
                </select>
              </label>
              <strong>{t('conversation.chooseMember')}</strong>
              {membersLoading ? (
                <span className="conversation-inline-loading"><LoaderCircle size={15} />{t('common.loading')}</span>
              ) : membersError ? (
                <div className="conversation-picker-error" role="alert">
                  <span>{t('family.membersLoadError')}</span>
                  <button type="button" onClick={onRetryMembers}>{t('common.retry')}</button>
                </div>
              ) : otherActiveMembers.length === 0 ? (
                <p className="conversation-no-members">{t('conversation.noOtherMembers')}</p>
              ) : (
                <div className="conversation-member-options">
                  {otherActiveMembers.map((member) => (
                    <button
                      type="button"
                      key={member.id}
                      disabled={Boolean(openingMemberId)}
                      onClick={() => { void startDirectConversation(member) }}
                    >
                      <span className="avatar">{member.initials}</span>
                      <span><strong>{member.displayName}</strong><small>{getLanguageName(member.preferredLanguage, locale)}</small></span>
                      {openingMemberId === member.id && <LoaderCircle className="button-spinner-dark" size={16} />}
                    </button>
                  ))}
                </div>
              )}
              {memberStartError && <p className="inline-notice inline-notice-error" role="alert">{t('conversation.memberStartError')}</p>}
            </section>
          )}
          {conversationsLoading ? (
            <div className="conversation-list-state"><LoaderCircle className="button-spinner-dark" size={18} />{t('common.loading')}</div>
          ) : conversationsError ? (
            <div className="conversation-list-state conversation-list-error" role="alert">
              <span>{t('conversation.loadError')}</span>
              <button type="button" onClick={() => { void loadConversations() }}>{t('common.retry')}</button>
            </div>
          ) : conversations.length === 0 ? (
            <div className="conversation-list-state">{t('conversation.listEmpty')}</div>
          ) : (
            <>
              {familyConversations.length > 0 && (
                <div className="thread-group">
                  <h3>{t('conversation.familyConversations')}</h3>
                  {familyConversations.map(renderConversation)}
                </div>
              )}
              {directConversations.length > 0 && (
                <div className="thread-group">
                  <h3>{t('conversation.personalConversations')}</h3>
                  {directConversations.map(renderConversation)}
                </div>
              )}
            </>
          )}
        </aside>
        <section className="conversation-view">
          {activeConversation ? (
            <>
              <header className="conversation-view-header">
                <span className={`thread-avatar${activeConversation.kind === 'family' ? ' thread-avatar-group' : ''}`}>
                  {activeConversation.kind === 'family' ? <UsersRound size={18} /> : getInitials(activeName)}
                </span>
                <span className="conversation-header-copy">
                  <strong>{activeName}</strong>
                  <small>
                    {activeConversation.kind === 'family'
                      ? `${t('conversation.family')} · ${activeConversation.familyName}`
                      : currentOtherMember
                        ? t('conversation.prefers', { language: getLanguageName(currentOtherMember.preferredLanguage, locale) })
                        : t('conversation.personalConversations')}
                  </small>
                </span>
                <span className="conversation-header-language">
                  {getLanguageName(user.preferredLanguage, locale)}
                </span>
              </header>
              <div className="conversation-scroll">
                {historyCursor && (
                  <div className="load-older-wrap">
                    <button type="button" className="button-secondary" onClick={() => { void loadEarlierMessages() }} disabled={olderLoading}>
                      {olderLoading ? t('common.loading') : t('conversation.loadOlder')}
                    </button>
                  </div>
                )}
                {historyError && (
                  <div className="inline-notice inline-notice-error" role="alert">
                    <span>{t('conversation.messagesLoadError')}</span>
                    <button type="button" onClick={() => { void loadLatestMessages(activeConversation.id) }}>{t('common.retry')}</button>
                  </div>
                )}
                {historyLoading && messages.length === 0 ? (
                  <div className="conversation-history-loading"><LoaderCircle className="button-spinner-dark" size={20} />{t('common.loading')}</div>
                ) : (
                  <ConversationPanel
                    messages={messages}
                    conversation={activeConversation}
                    user={user}
                    accessToken={accessToken}
                    messageCount={messageCount}
                    loading={historyLoading}
                    onRefresh={refreshHistory}
                  />
                )}
              </div>
              <MessageComposer
                disabled={!activeConversation}
                onSendText={sendText}
                onSendVoice={sendVoice}
              />
            </>
          ) : conversationsLoading ? (
            <div className="empty-conversation"><span><LoaderCircle size={24} /></span><p>{t('common.loading')}</p></div>
          ) : (
            <div className="empty-conversation">
              <span><MessagesSquare size={25} /></span>
              <h2>{t('conversation.noThreadTitle')}</h2>
              <p>{t('conversation.noThreadText')}</p>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
