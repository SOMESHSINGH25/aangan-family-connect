import { ArrowRight, CalendarDays, Languages, MessageCircle, UsersRound } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useI18n } from '../i18n'
import type { TranslationKey } from '../i18n/types'
import { FamilyApiError } from '../services/familyService'
import { getLanguageName } from '../services/languages'
import type { AppPath, AppUser, FamilyMember, FamilySummary } from '../types'

type MyFamilyPageProps = {
  user: AppUser
  families: FamilySummary[]
  family: FamilySummary | undefined
  selectedFamilyId: string
  members: FamilyMember[]
  familiesLoading: boolean
  familiesError: boolean
  membersLoading: boolean
  membersError: boolean
  onSelectFamily: (familyId: string) => void
  onRetryFamilies: () => void
  onRetryMembers: () => void
  onCreateFamily: (name: string) => Promise<void>
  onRenameFamily: (familyId: string, name: string) => Promise<void>
  onNavigate: (path: AppPath) => void
}

function apiErrorKey(error: unknown, fallback: TranslationKey): TranslationKey {
  if (!(error instanceof FamilyApiError)) return fallback
  if (error.status === 0) return 'auth.networkError'
  if (error.status === 401) return 'errors.sessionExpired'
  if (error.status === 403) return 'members.noPermission'
  if (error.status === 404) return 'family.familiesLoadError'
  if (error.status === 422) return 'family.nameRequired'
  return fallback
}

function memberRoleKey(role: FamilyMember['role']): TranslationKey {
  if (role === 'owner') return 'members.ownerRole'
  return role === 'admin' ? 'members.adminRole' : 'members.memberRole'
}

export function MyFamilyPage({
  user,
  families,
  family,
  selectedFamilyId,
  members,
  familiesLoading,
  familiesError,
  membersLoading,
  membersError,
  onSelectFamily,
  onRetryFamilies,
  onRetryMembers,
  onCreateFamily,
  onRenameFamily,
  onNavigate,
}: MyFamilyPageProps) {
  const { locale, t, formatDateTime, formatNumber } = useI18n()
  const [createName, setCreateName] = useState('')
  const [createBusy, setCreateBusy] = useState(false)
  const [renameOpen, setRenameOpen] = useState(false)
  const [renameName, setRenameName] = useState('')
  const [renameBusy, setRenameBusy] = useState(false)
  const [notice, setNotice] = useState<TranslationKey | ''>('')
  const noticeIsSuccess = notice === 'family.createSuccess' || notice === 'family.renameSuccess'

  const submitCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const name = createName.trim()
    if (!name) {
      setNotice('family.nameRequired')
      return
    }
    if (name.length > 200) {
      setNotice('family.nameTooLong')
      return
    }
    setCreateBusy(true)
    setNotice('')
    try {
      await onCreateFamily(name)
      setCreateName('')
      setNotice('family.createSuccess')
    } catch (error) {
      setNotice(apiErrorKey(error, 'family.createError'))
    } finally {
      setCreateBusy(false)
    }
  }

  const openRename = () => {
    if (!family) return
    setRenameName(family.name)
    setRenameOpen(true)
    setNotice('')
  }

  const submitRename = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!family) return
    const name = renameName.trim()
    if (!name) {
      setNotice('family.nameRequired')
      return
    }
    if (name.length > 200) {
      setNotice('family.nameTooLong')
      return
    }
    setRenameBusy(true)
    setNotice('')
    try {
      await onRenameFamily(family.id, name)
      setRenameOpen(false)
      setNotice('family.renameSuccess')
    } catch (error) {
      setNotice(apiErrorKey(error, 'family.renameError'))
    } finally {
      setRenameBusy(false)
    }
  }

  if (familiesLoading) {
    return <p className="inline-notice" role="status">{t('common.loading')}</p>
  }
  if (familiesError) {
    return <p className="inline-notice invite-error" role="alert">{t('family.familiesLoadError')} <button className="text-action" type="button" onClick={onRetryFamilies}>{t('common.retry')}</button></p>
  }

  if (!family) {
    return (
      <div className="page-stack">
        <section className="family-empty-panel">
          <span className="eyebrow"><span className="eyebrow-dot" />{t('family.heroKicker')}</span>
          <h1>{t('family.noFamilyTitle')}</h1>
          <p>{t('family.noFamilyText')}</p>
          <form className="family-name-form" onSubmit={(event) => { void submitCreate(event) }}>
            <label>{t('family.nameLabel')}<input value={createName} onChange={(event) => { setCreateName(event.target.value); setNotice('') }} maxLength={200} placeholder={t('family.namePlaceholder')} required /></label>
            <button className="button-primary" type="submit" disabled={createBusy}>{createBusy ? t('family.creatingFamily') : t('family.createFamily')}</button>
          </form>
          {notice && <p className={`inline-notice${notice === 'family.createSuccess' ? '' : ' invite-error'}`} role={notice === 'family.createSuccess' ? 'status' : 'alert'}>{t(notice)}</p>}
        </section>
      </div>
    )
  }

  const languageCount = new Set(members.map((member) => member.preferredLanguage)).size
  const recentMembers = [...members]
    .sort((left, right) => Date.parse(right.joinedAt) - Date.parse(left.joinedAt))
    .slice(0, 3)

  return (
    <div className="page-stack">
      {families.length > 1 && <label className="settings-field family-selector">{t('family.familySelect')}<select value={selectedFamilyId} onChange={(event) => onSelectFamily(event.target.value)}>{families.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
      <section className="family-hero">
        <div className="family-hero-copy">
          <span className="eyebrow"><span className="eyebrow-dot" /> {t('family.heroKicker')}</span>
          <h1>{family.name}</h1>
          <p>{family.description || t('family.description')}</p>
          <div className="family-hero-meta">
            <span><UsersRound size={16} /> {membersLoading ? t('common.loading') : t(members.length === 1 ? 'common.membersOne' : 'common.membersMany', { count: formatNumber(members.length) })}</span>
            <span className="family-meta-dot" />
            <span><Languages size={16} /> {membersLoading ? t('common.loading') : t(languageCount === 1 ? 'common.languagesOne' : 'common.languagesMany', { count: formatNumber(languageCount) })}</span>
          </div>
        </div>
        <div className="family-hero-actions">
          <span className="home-illustration"><span className="home-sun" /><span className="home-roof" /><span className="home-body">आ</span></span>
          {family.currentUserRole === 'owner' && <button className="button-secondary family-rename-button" onClick={openRename}>{t('family.renameFamily')}</button>}
          <button className="button-primary" onClick={() => onNavigate('/conversations')}><MessageCircle size={17} /> {t('family.startConversation')} <ArrowRight size={15} /></button>
        </div>
      </section>
      {notice && !renameOpen && <p className={`inline-notice${noticeIsSuccess ? '' : ' invite-error'}`} role={noticeIsSuccess ? 'status' : 'alert'}>{t(notice)}</p>}

      <section className="content-section">
        <div className="section-title-row"><div><span className="section-kicker">{t('family.peopleKicker')}</span><h2>{t('family.members')}</h2></div><button className="text-action" onClick={() => onNavigate('/members')}>{t('family.viewAll')} <ArrowRight size={15} /></button></div>
        {membersLoading && <p className="inline-notice" role="status">{t('common.loading')}</p>}
        {membersError && <p className="inline-notice invite-error" role="alert">{t('family.membersLoadError')} <button className="text-action" type="button" onClick={onRetryMembers}>{t('common.retry')}</button></p>}
        {!membersLoading && !membersError && members.length === 0 && <p className="inline-notice">{t('family.noMembers')}</p>}
        {!membersLoading && !membersError && members.length > 0 && (
          <div className="family-member-grid">
            {members.map((member, index) => (
              <article className="family-member-card" key={member.id}>
                <span className={`large-avatar avatar-tone-${index % 4}`}>{member.initials}</span>
                <div className="member-card-main"><h3>{member.displayName}{member.id === user.id && <span className="you-tag">{t('family.youTag')}</span>}</h3><span>{getLanguageName(member.preferredLanguage, locale)} · {t(memberRoleKey(member.role))}</span></div>
                {member.id === user.id && <span className="profile-self-tag">{t('family.youSelf')}</span>}
              </article>
            ))}
            {family.currentUserRole === 'owner' || family.currentUserRole === 'admin'
              ? <button className="invite-placeholder" onClick={() => onNavigate('/members')}><span>+</span><strong>{t('family.inviteSomeone')}</strong><small>{t('family.roomAtHome')}</small></button>
              : null}
          </div>
        )}
      </section>

      <section className="content-section recent-activity-section">
        <div className="section-title-row"><div><span className="section-kicker">{t('family.activityKicker')}</span><h2>{t('family.recentActivity')}</h2></div></div>
        {membersLoading ? <p className="inline-notice" role="status">{t('common.loading')}</p> : recentMembers.length ? <div className="activity-list">
          {recentMembers.map((member) => (
            <div className="activity-row" key={member.id}>
              <span className="activity-mark"><CalendarDays size={17} /></span>
              <span className="activity-copy"><strong>{t('family.memberJoined', { name: member.displayName })}</strong><span>{member.email}</span></span>
              <span className="activity-time">{formatDateTime(member.joinedAt)}</span>
            </div>
          ))}
        </div> : <p className="inline-notice">{t('family.noMembers')}</p>}
      </section>

      {renameOpen && (
        <div className="family-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !renameBusy) setRenameOpen(false) }}>
          <section className="family-name-modal" role="dialog" aria-modal="true" aria-labelledby="family-rename-title">
            <h2 id="family-rename-title">{t('family.renameTitle')}</h2>
            <p>{t('family.renameDescription')}</p>
            <form className="family-name-form" onSubmit={(event) => { void submitRename(event) }}>
              <label>{t('family.nameLabel')}<input autoFocus value={renameName} onChange={(event) => { setRenameName(event.target.value); setNotice('') }} maxLength={200} required /></label>
              {notice && <p className="inline-notice invite-error" role="alert">{t(notice)}</p>}
              <div className="family-form-actions">
                <button className="button-secondary" type="button" onClick={() => setRenameOpen(false)} disabled={renameBusy}>{t('common.cancel')}</button>
                <button className="button-primary" type="submit" disabled={renameBusy}>{renameBusy ? t('family.savingName') : t('family.saveName')}</button>
              </div>
            </form>
          </section>
        </div>
      )}
    </div>
  )
}
