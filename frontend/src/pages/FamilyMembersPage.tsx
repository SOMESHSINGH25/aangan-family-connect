import { Check, MailPlus, ShieldCheck, UserRound } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useI18n } from '../i18n'
import type { TranslationKey } from '../i18n/types'
import { InvitationApiError } from '../services/invitationService'
import { getLanguageName } from '../services/languages'
import type { AppUser, FamilyMember, FamilySummary, Invitation, InvitationRole } from '../types'

type FamilyMembersPageProps = {
  user: AppUser
  members: FamilyMember[]
  families: FamilySummary[]
  selectedFamilyId: string
  familiesLoading: boolean
  familiesError: boolean
  membersLoading: boolean
  membersError: boolean
  invitations: Invitation[]
  invitationsLoading: boolean
  invitationsError: boolean
  onSelectFamily: (familyId: string) => void
  onRetryFamilies: () => void
  onRetryMembers: () => void
  onRetryInvitations: () => void
  onInvite: (email: string, role: InvitationRole) => Promise<void>
}

function inviteErrorKey(error: unknown): TranslationKey {
  if (!(error instanceof InvitationApiError)) return 'members.inviteError'
  if (error.status === 0) return 'auth.networkError'
  if (error.status === 401) return 'errors.sessionExpired'
  if (error.status === 403) return 'members.noPermission'
  if (error.status === 404) return 'members.inviteFamilyUnavailable'
  if (error.status === 409) return 'members.inviteConflict'
  if (error.status === 422) return 'members.invalidEmail'
  return 'members.inviteError'
}

function statusKey(status: Invitation['status']): TranslationKey {
  if (status === 'pending') return 'common.pending'
  return `invitations.status.${status}`
}

export function FamilyMembersPage({
  user,
  members,
  families,
  selectedFamilyId,
  familiesLoading,
  familiesError,
  membersLoading,
  membersError,
  invitations,
  invitationsLoading,
  invitationsError,
  onSelectFamily,
  onRetryFamilies,
  onRetryMembers,
  onRetryInvitations,
  onInvite,
}: FamilyMembersPageProps) {
  const { locale, t, formatNumber, formatDateTime } = useI18n()
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<InvitationRole>('member')
  const [inviteNotice, setInviteNotice] = useState<TranslationKey | ''>('')
  const [isSending, setIsSending] = useState(false)
  const selectedFamily = families.find((family) => family.id === selectedFamilyId)
  const pendingInvitations = invitations.filter((invitation) => invitation.status === 'pending')
  const canManageInvitations = selectedFamily?.currentUserRole === 'owner'
    || selectedFamily?.currentUserRole === 'admin'

  const submitInvite = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!selectedFamily || !canManageInvitations || isSending) return
    const normalizedEmail = email.trim()
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) {
      setInviteNotice('members.invalidEmail')
      return
    }

    setIsSending(true)
    setInviteNotice('')
    try {
      await onInvite(normalizedEmail, role)
      setEmail('')
      setInviteNotice('members.inviteSuccess')
    } catch (error) {
      setInviteNotice(inviteErrorKey(error))
    } finally {
      setIsSending(false)
    }
  }

  return (
    <div className="page-stack">
      <section className="page-intro-row">
        <div><span className="section-kicker">{t('members.kicker')}</span><h1>{t('members.title')}</h1><p>{t('members.description')}</p></div>
        <span className="count-pill"><UserRound size={16} /> {membersLoading || familiesLoading ? t('common.loading') : t(members.length === 1 ? 'common.membersOne' : 'common.membersMany', { count: formatNumber(members.length) })}</span>
      </section>

      <section className="members-list-section">
        <div className="section-title-row"><div><span className="section-kicker">{selectedFamily?.name ?? t('members.peopleKicker')}</span><h2>{t('members.peopleHeading')}</h2></div></div>
        {(membersLoading || familiesLoading) && <p className="inline-notice" role="status">{t('common.loading')}</p>}
        {membersError && <p className="inline-notice invite-error" role="alert">{t('family.membersLoadError')} <button className="text-action" type="button" onClick={onRetryMembers}>{t('common.retry')}</button></p>}
        {!membersLoading && !familiesLoading && !membersError && members.length === 0 && <p className="inline-notice">{t('family.noMembers')}</p>}
        {!membersLoading && !familiesLoading && !membersError && members.length > 0 && <div className="members-list">
          {members.map((member, index) => (
            <article className="member-list-row" key={member.id}>
              <span className={`large-avatar avatar-tone-${index % 4}`}>{member.initials}</span>
              <span className="member-list-name"><strong>{member.displayName}{member.id === user.id && <small className="you-tag">{t('family.youTag')}</small>}</strong><span>{member.email}</span></span>
              <span className="member-language"><span className="language-dot" />{getLanguageName(member.preferredLanguage, locale)}<small>{member.preferredLanguage}</small></span>
              <span className={`role-pill${member.role !== 'member' ? ' role-admin' : ''}`}>{member.role !== 'member' && <ShieldCheck size={13} />}{t(member.role === 'owner' ? 'members.ownerRole' : member.role === 'admin' ? 'members.adminRole' : 'members.memberRole')}</span>
              <span className="member-joined">{formatDateTime(member.joinedAt)}</span>
            </article>
          ))}
        </div>}
      </section>

      <section className="invite-section">
        <div className="invite-section-heading"><span className="invite-icon"><MailPlus size={19} /></span><div><h2>{t('members.inviteHeading')}</h2><p>{t('members.inviteIntro')}</p>{selectedFamily && <span className="family-invite-context">{selectedFamily.name}</span>}</div></div>
        {families.length > 1 && <label className="settings-field family-selector">{t('members.familySelect')}<select value={selectedFamilyId} onChange={(event) => onSelectFamily(event.target.value)}>{families.map((family) => <option key={family.id} value={family.id}>{family.name}</option>)}</select></label>}
        {familiesLoading && <p className="inline-notice" role="status">{t('common.loading')}</p>}
        {familiesError && <p className="inline-notice invite-error" role="alert">{t('members.familyListError')} <button className="text-action" type="button" onClick={onRetryFamilies}>{t('common.retry')}</button></p>}
        {!familiesLoading && !familiesError && !selectedFamily && <p className="local-action-note" role="status">{t('members.noFamily')}</p>}
        {!familiesLoading && !familiesError && selectedFamily && !canManageInvitations && <p className="local-action-note" role="status">{t('members.noPermission')}</p>}
        {selectedFamily && canManageInvitations && (
          <>
            <form className="invite-form" onSubmit={(event) => { void submitInvite(event) }}>
              <label>{t('settings.email')}<input type="email" placeholder={t('auth.emailPlaceholder')} value={email} onChange={(event) => { setEmail(event.target.value); setInviteNotice('') }} maxLength={320} required /></label>
              <label>{t('members.roleLabel')}<select value={role} onChange={(event) => { if (event.target.value === 'admin' || event.target.value === 'member') setRole(event.target.value) }}><option value="member">{t('members.memberRole')}</option><option value="admin">{t('members.adminRole')}</option></select></label>
              <button className="button-primary" type="submit" disabled={isSending}><MailPlus size={16} /> {isSending ? t('members.sending') : t('members.addInvitation')}</button>
            </form>
            <div className="local-action-note"><span className="demo-dot" /> {t('members.inviteNote')}</div>
          </>
        )}
        {inviteNotice && <p className={`inline-notice${inviteNotice === 'members.inviteSuccess' ? '' : ' invite-error'}`} role={inviteNotice === 'members.inviteSuccess' ? 'status' : 'alert'}>{t(inviteNotice)}</p>}
      </section>

      <section className="pending-section">
        <div className="section-title-row"><div><span className="section-kicker">{t('members.kicker')}</span><h2>{t('members.pendingHeading')}</h2></div><span className="pending-count">{formatNumber(pendingInvitations.length)}</span></div>
        {invitationsLoading && <p className="inline-notice" role="status">{t('common.loading')}</p>}
        {invitationsError && <p className="inline-notice invite-error" role="alert">{t('members.invitationListError')} <button className="text-action" type="button" onClick={onRetryInvitations}>{t('common.retry')}</button></p>}
        {!invitationsLoading && !invitationsError && pendingInvitations.length ? <div className="pending-list">{pendingInvitations.map((invitation) => (
          <div className="pending-row" key={invitation.id}>
            <span className="pending-mail-icon"><MailPlus size={17} /></span>
            <span className="pending-email"><strong>{invitation.email}</strong><small>{t('members.roleLabel')}: {t(invitation.role === 'admin' ? 'members.adminRole' : 'members.memberRole')} · {t('members.expiresLabel')}: {formatDateTime(invitation.expiresAt)}</small></span>
            <span className={`pending-status invitation-status-${invitation.status}`}><span /> {t(statusKey(invitation.status))}</span>
          </div>
        ))}</div> : null}
        {!invitationsLoading && !invitationsError && !pendingInvitations.length && canManageInvitations && <div className="pending-empty"><Check size={16} /> {t('members.noInvitations')}</div>}
      </section>
    </div>
  )
}
