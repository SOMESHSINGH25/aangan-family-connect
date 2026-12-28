import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { AppShell } from './components/AppShell'
import { AuthPage } from './pages/AuthPage'
import { ConversationsPage } from './pages/ConversationsPage'
import { FamilyMembersPage } from './pages/FamilyMembersPage'
import { MyFamilyPage } from './pages/MyFamilyPage'
import { InvitationsPage } from './pages/InvitationsPage'
import { SettingsPage } from './pages/SettingsPage'
import { useAppRouter, isAppPath } from './hooks/useAppRouter'
import { useAuth } from './hooks/useAuth'
import { I18nProvider, useI18n } from './i18n'
import { demoConversations, demoMessages } from './services/demoData'
import { AuthApiError } from './services/authService'
import {
  FamilyApiError,
  createFamily,
  listFamilies,
  listFamilyMembers,
  renameFamily,
} from './services/familyService'
import {
  acceptInvitation,
  declineInvitation,
  InvitationApiError,
  listFamilyInvitations,
  listInvitationInbox,
  sendInvitation,
} from './services/invitationService'
import type { AppPath, ConversationThread, FamilyMember, FamilySummary, Invitation, InvitationRole, LanguageCode, Message, RecipientInvitation } from './types'
import './App.css'

function getInitialPath(isAuthenticated: boolean): AppPath {
  const currentPath = window.location.pathname
  if (!isAuthenticated) return currentPath === '/register' ? '/register' : '/login'
  if (isAppPath(currentPath) && currentPath !== '/login' && currentPath !== '/register') return currentPath
  return '/family'
}

function AppContent() {
  const auth = useAuth()
  const { t, setLocale } = useI18n()
  const { path, navigate } = useAppRouter(getInitialPath(Boolean(auth.session)))
  const [messages, setMessages] = useState(demoMessages)
  const [members, setMembers] = useState<FamilyMember[]>([])
  const [membersFamilyId, setMembersFamilyId] = useState('')
  const [membersLoading, setMembersLoading] = useState(false)
  const [membersError, setMembersError] = useState(false)
  const [threads, setThreads] = useState(demoConversations)
  const [families, setFamilies] = useState<FamilySummary[]>([])
  const [selectedFamilyId, setSelectedFamilyId] = useState('')
  const [familiesLoading, setFamiliesLoading] = useState(false)
  const [familiesError, setFamiliesError] = useState(false)
  const [invitations, setInvitations] = useState<Invitation[]>([])
  const [invitationsLoading, setInvitationsLoading] = useState(false)
  const [invitationsError, setInvitationsError] = useState(false)
  const [recipientInvitations, setRecipientInvitations] = useState<RecipientInvitation[]>([])
  const [inboxLoading, setInboxLoading] = useState(false)
  const [inboxError, setInboxError] = useState(false)
  const [activeThreadId, setActiveThreadId] = useState('amma')
  const [audioFile, setAudioFile] = useState<File | null>(null)
  const [audioUrl, setAudioUrl] = useState<string>()
  const audioUrlRef = useRef<string | undefined>(undefined)
  const familyRequestId = useRef(0)
  const memberRequestId = useRef(0)
  const [notificationsEnabled, setNotificationsEnabled] = useState(() => window.localStorage.getItem('aangan-demo-notifications') !== 'false')
  const accessToken = auth.session?.accessToken
  const selectedFamily = families.find((family) => family.id === selectedFamilyId)
  const canManageInvitations = selectedFamily?.currentUserRole === 'owner'
    || selectedFamily?.currentUserRole === 'admin'

  const refreshFamilies = useCallback(async (preferredFamilyId?: string) => {
    const requestId = ++familyRequestId.current
    if (!accessToken) {
      setFamilies([])
      setSelectedFamilyId('')
      setMembers([])
      setMembersFamilyId('')
      setFamiliesLoading(false)
      setFamiliesError(false)
      return
    }
    setFamiliesLoading(true)
    setFamiliesError(false)
    try {
      const loadedFamilies = await listFamilies(accessToken)
      if (familyRequestId.current !== requestId) return
      setFamilies(loadedFamilies)
      setSelectedFamilyId((current) => {
        if (preferredFamilyId && loadedFamilies.some((family) => family.id === preferredFamilyId)) {
          return preferredFamilyId
        }
        return loadedFamilies.some((family) => family.id === current)
          ? current
          : loadedFamilies[0]?.id ?? ''
      })
    } catch {
      if (familyRequestId.current === requestId) setFamiliesError(true)
    } finally {
      if (familyRequestId.current === requestId) setFamiliesLoading(false)
    }
  }, [accessToken])

  const refreshMembers = useCallback(async (familyId = selectedFamilyId) => {
    const requestId = ++memberRequestId.current
    if (!accessToken || !familyId) {
      setMembers([])
      setMembersFamilyId('')
      setMembersLoading(false)
      setMembersError(false)
      return
    }
    setMembers([])
    setMembersFamilyId('')
    setMembersLoading(true)
    setMembersError(false)
    try {
      const loadedMembers = await listFamilyMembers(accessToken, familyId)
      if (memberRequestId.current === requestId) {
        setMembers(loadedMembers)
        setMembersFamilyId(familyId)
      }
    } catch {
      if (memberRequestId.current === requestId) setMembersError(true)
    } finally {
      if (memberRequestId.current === requestId) setMembersLoading(false)
    }
  }, [accessToken, selectedFamilyId])

  const refreshInbox = useCallback(async () => {
    if (!accessToken) {
      setRecipientInvitations([])
      setInboxLoading(false)
      setInboxError(false)
      return
    }
    setInboxLoading(true)
    setInboxError(false)
    try {
      setRecipientInvitations(await listInvitationInbox(accessToken))
    } catch {
      setInboxError(true)
    } finally {
      setInboxLoading(false)
    }
  }, [accessToken])

  const refreshFamilyInvitations = useCallback(async () => {
    if (!accessToken || !selectedFamilyId || !canManageInvitations) {
      setInvitations([])
      setInvitationsLoading(false)
      setInvitationsError(false)
      return
    }
    setInvitationsLoading(true)
    setInvitationsError(false)
    try {
      setInvitations(await listFamilyInvitations(accessToken, selectedFamilyId))
    } catch {
      setInvitationsError(true)
    } finally {
      setInvitationsLoading(false)
    }
  }, [accessToken, canManageInvitations, selectedFamilyId])

  useEffect(() => {
    void refreshFamilies()
    void refreshInbox()
  }, [path, refreshFamilies, refreshInbox])

  useEffect(() => {
    if (path === '/family' || path === '/members') void refreshMembers()
  }, [path, refreshMembers])

  useEffect(() => {
    void refreshFamilyInvitations()
  }, [refreshFamilyInvitations])

  useEffect(() => {
    return () => {
      if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
    }
  }, [])

  useEffect(() => {
    const interfaceLanguage = auth.session?.user.interfaceLanguage
    if (interfaceLanguage) setLocale(interfaceLanguage)
  }, [auth.session?.user.interfaceLanguage, setLocale])

  useEffect(() => {
    if (!auth.isRestoring && !auth.session && path !== '/login' && path !== '/register') navigate('/login', true)
    if (auth.session && (path === '/login' || path === '/register')) navigate('/family', true)
  }, [auth.isRestoring, auth.session, navigate, path])

  const handleSignIn = async (email: string, password: string) => {
    await auth.signIn(email, password)
    navigate('/family', true)
  }

  const handleSignUp = async (displayName: string, email: string, password: string, interfaceLanguage: LanguageCode) => {
    await auth.signUp(displayName, email, password, interfaceLanguage)
    navigate('/family', true)
  }

  const handleAudioChange = useCallback((file: File | null) => {
    if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
    const url = file ? URL.createObjectURL(file) : undefined
    audioUrlRef.current = url
    setAudioFile(file)
    setAudioUrl(url)
  }, [])

  const handleSignOut = () => {
    auth.signOut()
    setFamilies([])
    setSelectedFamilyId('')
    setMembers([])
    setMembersFamilyId('')
    setMembersError(false)
    setMessages(demoMessages)
    setThreads(demoConversations)
    setActiveThreadId('amma')
    handleAudioChange(null)
    navigate('/login', true)
  }

  const handleInvite = async (email: string, role: InvitationRole) => {
    if (!accessToken) throw new InvitationApiError(401)
    if (!selectedFamilyId) throw new InvitationApiError(404)
    await sendInvitation(accessToken, selectedFamilyId, email, role)
    await refreshFamilyInvitations()
  }

  const handleAcceptInvitation = async (invitationId: string) => {
    if (!accessToken) throw new InvitationApiError(401)
    const accepted = await acceptInvitation(accessToken, invitationId)
    setRecipientInvitations((current) => current.map((invitation) => invitation.id === invitationId
      ? { ...invitation, status: 'accepted' }
      : invitation))
    await Promise.all([refreshFamilies(accepted.familyId), refreshInbox()])
    setSelectedFamilyId(accepted.familyId)
    await refreshMembers(accepted.familyId)
  }

  const handleDeclineInvitation = async (invitationId: string) => {
    if (!accessToken) throw new InvitationApiError(401)
    const declined = await declineInvitation(accessToken, invitationId)
    setRecipientInvitations((current) => current.map((invitation) => invitation.id === invitationId
      ? declined
      : invitation))
    await refreshInbox()
  }

  const handleSaveSettings = async (displayName: string, preferredLanguage: LanguageCode, interfaceLanguage: LanguageCode, notifications: boolean) => {
    await auth.updateProfile({ displayName, preferredLanguage, interfaceLanguage })
    window.localStorage.setItem('aangan-demo-notifications', String(notifications))
    setNotificationsEnabled(notifications)
  }

  const handleCreateFamily = async (name: string) => {
    if (!accessToken) throw new FamilyApiError(401)
    const created = await createFamily(accessToken, name)
    await refreshFamilies(created.id)
    setSelectedFamilyId(created.id)
    await refreshMembers(created.id)
  }

  const handleRenameFamily = async (familyId: string, name: string) => {
    if (!accessToken) throw new FamilyApiError(401)
    const updated = await renameFamily(accessToken, familyId, name)
    setFamilies((current) => current.map((family) => family.id === updated.id ? updated : family))
  }

  const handleSendMessage = (text: string, fileName?: string) => {
    const activeThread = threads.find((thread) => thread.id === activeThreadId)
    const user = auth.session?.user
    if (!activeThread || !user) return
    const newMessage: Message = {
      id: `local-${Date.now()}`,
      conversationId: activeThread.id,
      sender: user.displayName,
      initials: user.displayName.slice(0, 1).toUpperCase(),
      createdAt: new Date().toISOString(),
      languageCode: user.preferredLanguage,
      text,
      sent: true,
      attachmentName: fileName,
    }
    setMessages((current) => [...current, newMessage])
  }

  const startNewConversation = () => {
    const newThread: ConversationThread = {
      id: `local-thread-${Date.now()}`,
      name: t('conversation.newThreadName'),
      nameKey: 'conversation.newThreadName',
      initials: '+',
      preferredLanguage: auth.session?.user.preferredLanguage ?? 'en-IN',
      preview: t('conversation.newThreadPreview'),
      previewKey: 'conversation.newThreadPreview',
      kind: 'family',
    }
    setThreads((current) => [...current, newThread])
    setActiveThreadId(newThread.id)
  }

  if (auth.isRestoring) {
    return <main className="auth-page auth-restoring" aria-live="polite"><span className="button-spinner" />{t('auth.restoreLoading')}</main>
  }

  const restoreMessage = auth.restoreError instanceof AuthApiError && auth.restoreError.status === 0
    ? t('auth.networkError')
    : auth.restoreError instanceof AuthApiError && auth.restoreError.status === 401
      ? t('errors.sessionExpired')
      : auth.restoreError
        ? t('errors.profileLoad')
        : undefined

  if (!auth.session || path === '/login' || path === '/register') {
    return (
      <AuthPage
        mode={path === '/register' ? 'register' : 'login'}
        initialError={restoreMessage}
        onLogin={handleSignIn}
        onRegister={handleSignUp}
        onSwitch={(mode) => navigate(mode === 'register' ? '/register' : '/login')}
      />
    )
  }

  const user = auth.session.user
  const selectedMembers = membersFamilyId === selectedFamilyId ? members : []
  let page: ReactNode
  if (path === '/family') {
    page = (
      <MyFamilyPage
        user={user}
        families={families}
        family={selectedFamily}
        selectedFamilyId={selectedFamilyId}
        members={selectedMembers}
        familiesLoading={familiesLoading}
        familiesError={familiesError}
        membersLoading={membersLoading}
        membersError={membersError}
        onSelectFamily={setSelectedFamilyId}
        onRetryFamilies={() => { void refreshFamilies() }}
        onRetryMembers={() => { void refreshMembers() }}
        onCreateFamily={handleCreateFamily}
        onRenameFamily={handleRenameFamily}
        onNavigate={navigate}
      />
    )
  } else if (path === '/conversations') {
    page = (
      <ConversationsPage
        user={user}
        threads={threads}
        messages={messages}
        activeThreadId={activeThreadId}
        audioFile={audioFile}
        audioUrl={audioUrl}
        onSelectThread={setActiveThreadId}
        onNewConversation={startNewConversation}
        onSend={handleSendMessage}
        onAudioChange={handleAudioChange}
      />
    )
  } else if (path === '/members') {
    page = (
      <FamilyMembersPage
        user={user}
        members={selectedMembers}
        families={families}
        selectedFamilyId={selectedFamilyId}
        familiesLoading={familiesLoading}
        familiesError={familiesError}
        membersLoading={membersLoading}
        membersError={membersError}
        invitations={invitations}
        invitationsLoading={invitationsLoading}
        invitationsError={invitationsError}
        onSelectFamily={setSelectedFamilyId}
        onRetryFamilies={() => { void refreshFamilies() }}
        onRetryMembers={() => { void refreshMembers() }}
        onRetryInvitations={() => { void refreshFamilyInvitations() }}
        onInvite={handleInvite}
      />
    )
  } else if (path === '/invitations') {
    page = (
      <InvitationsPage
        invitations={recipientInvitations}
        loading={inboxLoading}
        error={inboxError}
        familyRefreshError={familiesError}
        onRetry={() => { void refreshInbox() }}
        onAccept={handleAcceptInvitation}
        onDecline={handleDeclineInvitation}
      />
    )
  } else {
    page = <SettingsPage user={user} notificationsEnabled={notificationsEnabled} onSave={handleSaveSettings} />
  }

  return (
    <AppShell activePath={path} user={user} onNavigate={navigate} onSignOut={handleSignOut}>
      {page}
    </AppShell>
  )
}

function App() {
  return <I18nProvider><AppContent /></I18nProvider>
}

export default App
