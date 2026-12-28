import type { TranslationKey } from './i18n/types'

export type Message = {
  id: string
  conversationId: string
  sender: string
  initials: string
  createdAt: string
  languageCode: LanguageCode
  text: string
  sent: boolean
  attachmentName?: string
}

export type NavigationItem = 'My Family' | 'Conversations' | 'Family Members' | 'Settings'

export type AppPath = '/family' | '/conversations' | '/members' | '/invitations' | '/settings' | '/login' | '/register'

export const languageCodes = [
  'en-IN',
  'hi-IN',
  'bn-IN',
  'gu-IN',
  'kn-IN',
  'ml-IN',
  'mr-IN',
  'od-IN',
  'pa-IN',
  'ta-IN',
  'te-IN',
] as const

export type LanguageCode = (typeof languageCodes)[number]

export type PreferredLanguage = {
  code: LanguageCode
}

export type AppUser = {
  id: string
  email: string
  displayName: string
  preferredLanguage: LanguageCode
  interfaceLanguage: LanguageCode
}

export type AuthSession = {
  accessToken: string
  user: AppUser
}

export type FamilyMember = {
  id: string
  displayName: string
  email: string
  preferredLanguage: LanguageCode
  role: 'owner' | 'admin' | 'member'
  initials: string
  joinedAt: string
}

export type FamilySummary = {
  id: string
  name: string
  description: string | null
  currentUserRole: 'owner' | 'admin' | 'member'
}

export type InvitationRole = 'admin' | 'member'

export type InvitationStatus = 'pending' | 'accepted' | 'declined' | 'expired' | 'revoked'

export type Invitation = {
  id: string
  familyId: string
  familyName?: string
  email: string
  role: InvitationRole
  status: InvitationStatus
  expiresAt: string
  acceptedAt: string | null
  createdAt: string
  invitedByName?: string
  invitedByEmail?: string
}

export type RecipientInvitation = Invitation & {
  familyName: string
  invitedByName: string
  invitedByEmail: string
}

export type ConversationThread = {
  id: string
  name: string
  nameKey?: TranslationKey
  initials: string
  preferredLanguage: LanguageCode
  preview: string
  previewKey?: TranslationKey
  kind: 'direct' | 'family'
}
