import { Clock3, Inbox, LoaderCircle, Mail, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { useI18n } from '../i18n'
import type { TranslationKey } from '../i18n/types'
import { InvitationApiError } from '../services/invitationService'
import type { RecipientInvitation, Invitation } from '../types'

type InvitationsPageProps = {
  invitations: RecipientInvitation[]
  loading: boolean
  error: boolean
  familyRefreshError: boolean
  onRetry: () => void
  onAccept: (invitationId: string) => Promise<void>
  onDecline: (invitationId: string) => Promise<void>
}

function statusKey(status: Invitation['status']): TranslationKey {
  if (status === 'pending') return 'common.pending'
  return `invitations.status.${status}`
}

function actionErrorKey(error: unknown): TranslationKey {
  if (!(error instanceof InvitationApiError)) return 'invitations.actionError'
  if (error.status === 0) return 'auth.networkError'
  if (error.status === 401) return 'errors.sessionExpired'
  if (error.status === 404 || error.status === 409 || error.status === 410) return 'invitations.unavailable'
  return 'invitations.actionError'
}

export function InvitationsPage({ invitations, loading, error, familyRefreshError, onRetry, onAccept, onDecline }: InvitationsPageProps) {
  const { t, formatDateTime } = useI18n()
  const [busyInvitationId, setBusyInvitationId] = useState('')
  const [busyAction, setBusyAction] = useState<'accept' | 'decline' | ''>('')
  const [actionError, setActionError] = useState<TranslationKey | ''>('')

  const handleAction = async (invitationId: string, action: 'accept' | 'decline') => {
    if (busyInvitationId) return
    setBusyInvitationId(invitationId)
    setBusyAction(action)
    setActionError('')
    try {
      await (action === 'accept' ? onAccept(invitationId) : onDecline(invitationId))
    } catch (requestError) {
      setActionError(actionErrorKey(requestError))
    } finally {
      setBusyInvitationId('')
      setBusyAction('')
    }
  }

  return (
    <div className="page-stack">
      <section className="page-intro-row">
        <div><span className="section-kicker">{t('invitations.kicker')}</span><h1>{t('invitations.title')}</h1><p>{t('invitations.description')}</p></div>
        <span className="count-pill"><Inbox size={16} /> {invitations.length}</span>
      </section>

      {actionError && <p className="inline-notice invite-error" role="alert">{t(actionError)}</p>}
      {familyRefreshError && <p className="inline-notice invite-error" role="alert">{t('members.familyListError')}</p>}
      {loading && <div className="invitation-empty" role="status"><span className="button-spinner" />{t('common.loading')}</div>}
      {error && !loading && <div className="invitation-empty invitation-error-state" role="alert"><p>{t('invitations.loadError')}</p><button className="button-secondary" type="button" onClick={onRetry}>{t('common.retry')}</button></div>}
      {!loading && !error && !invitations.length && (
        <div className="invitation-empty">
          <span className="invitation-empty-icon"><Mail size={21} /></span>
          <h2>{t('invitations.emptyTitle')}</h2>
          <p>{t('invitations.emptyDescription')}</p>
        </div>
      )}
      {!loading && !error && invitations.length > 0 && (
        <section className="invitation-list" aria-label={t('invitations.title')}>
          {invitations.map((invitation) => {
            const busy = busyInvitationId === invitation.id
            return (
              <article className="invitation-card" key={invitation.id}>
                <div className="invitation-card-mark"><Mail size={18} /></div>
                <div className="invitation-card-content">
                  <div className="invitation-card-heading">
                    <h2>{invitation.familyName}</h2>
                    <span className={`pending-status invitation-status-${invitation.status}`}><span /> {t(statusKey(invitation.status))}</span>
                  </div>
                  <p className="invitation-card-inviter"><ShieldCheck size={15} /> {t('invitations.inviter')}: {invitation.invitedByName}</p>
                  <div className="invitation-card-meta">
                    <span>{t('invitations.role')}: {t(invitation.role === 'admin' ? 'members.adminRole' : 'members.memberRole')}</span>
                    <span><Clock3 size={14} /> {t('invitations.expires')}: {formatDateTime(invitation.expiresAt)}</span>
                  </div>
                  {invitation.status === 'pending' && (
                    <div className="invitation-card-actions">
                      <button className="button-primary" type="button" disabled={Boolean(busyInvitationId)} onClick={() => { void handleAction(invitation.id, 'accept') }}>
                        {busy && busyAction === 'accept' && <LoaderCircle className="invitation-action-spinner" size={16} />}{busy && busyAction === 'accept' ? t('invitations.accepting') : t('invitations.accept')}
                      </button>
                      <button className="button-secondary" type="button" disabled={Boolean(busyInvitationId)} onClick={() => { void handleAction(invitation.id, 'decline') }}>
                        {busy && busyAction === 'decline' && <LoaderCircle className="invitation-action-spinner" size={16} />}{busy && busyAction === 'decline' ? t('invitations.declining') : t('invitations.decline')}
                      </button>
                    </div>
                  )}
                </div>
              </article>
            )
          })}
        </section>
      )}
    </div>
  )
}
