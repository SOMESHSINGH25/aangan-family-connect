"""Family invitation API tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from threading import Barrier
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base, utc_now
from app.db.session import SessionLocal, get_db
from app.main import app
from app.models import Family, FamilyInvitation, FamilyMembership, User
from app.services.invitations import hash_invitation_token


client = TestClient(app)


def _register(email: str, display_name: str) -> str:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "a-strong-password", "display_name": display_name},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _user(email: str) -> User:
    with SessionLocal() as db:
        return db.query(User).filter(User.email == email).one()


def _create_family(owner_email: str) -> tuple[str, UUID]:
    token = _register(owner_email, owner_email.split("@")[0].title())
    response = client.post(
        "/api/families",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": f"{owner_email} Family"},
    )
    assert response.status_code == 201
    return token, UUID(response.json()["id"])


def _add_membership(family_id: UUID, email: str, role: str, status: str = "active") -> None:
    user = _user(email)
    with SessionLocal() as db:
        db.add(
            FamilyMembership(
                family_id=family_id,
                user_id=user.id,
                role=role,
                status=status,
            )
        )
        db.commit()


def _direct_invitation(
    family_id: UUID,
    invited_by_email: str,
    email: str,
    *,
    role: str = "member",
    status: str = "pending",
    expires_at=None,
) -> str:
    raw_token = secrets_token()
    with SessionLocal() as db:
        db.add(
            FamilyInvitation(
                family_id=family_id,
                invited_by=_user(invited_by_email).id,
                email=email,
                token_hash=hash_invitation_token(raw_token),
                role=role,
                status=status,
                expires_at=expires_at or utc_now() + timedelta(days=7),
                accepted_at=utc_now() if status == "accepted" else None,
            )
        )
        db.commit()
    return raw_token


def secrets_token() -> str:
    return f"test-token-{uuid4()}"


def test_owner_can_create_member_and_admin_invitations_with_hashed_token() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    headers = {"Authorization": f"Bearer {owner_token}"}

    member_response = client.post(
        f"/api/families/{family_id}/invitations",
        headers=headers,
        json={"email": "Relative@Example.COM", "role": "member"},
    )
    admin_response = client.post(
        f"/api/families/{family_id}/invitations",
        headers=headers,
        json={"email": "admin-relative@example.com", "role": "admin"},
    )

    assert member_response.status_code == 201
    assert admin_response.status_code == 201
    member_body = member_response.json()
    assert member_body["email"] == "relative@example.com"
    assert member_body["role"] == "member"
    assert member_body["token"]
    assert member_body["invitation_link"].startswith("http://localhost:5173/invitations/accept?token=")
    assert "token_hash" not in member_body

    with SessionLocal() as db:
        invitation = db.query(FamilyInvitation).filter(FamilyInvitation.email == "relative@example.com").one()
        assert invitation.token_hash == hash_invitation_token(member_body["token"])
        assert invitation.token_hash != member_body["token"]
        assert invitation.expires_at - invitation.created_at >= timedelta(days=6, hours=23)


def test_admin_can_create_member_but_not_admin_invitation() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    _register("admin@example.com", "Admin")
    _add_membership(family_id, "admin@example.com", "admin")
    admin_token = client.post(
        "/api/auth/login", json={"email": "admin@example.com", "password": "a-strong-password"}
    ).json()["access_token"]

    member = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "member@example.com", "role": "member"},
    )
    admin = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "admin2@example.com", "role": "admin"},
    )

    assert member.status_code == 201
    assert admin.status_code == 403
    assert owner_token


def test_member_cannot_invite_and_owner_role_is_not_accepted() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    _register("member@example.com", "Member")
    _add_membership(family_id, "member@example.com", "member")
    member_token = client.post(
        "/api/auth/login", json={"email": "member@example.com", "password": "a-strong-password"}
    ).json()["access_token"]

    forbidden = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"email": "new@example.com", "role": "member"},
    )
    invalid_owner_role = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "new2@example.com", "role": "owner"},
    )

    assert forbidden.status_code == 403
    assert invalid_owner_role.status_code == 422


def test_invitation_email_validation_and_existing_membership_rules() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    _register("active@example.com", "Active")
    _register("suspended@example.com", "Suspended")
    _add_membership(family_id, "active@example.com", "member", "active")
    _add_membership(family_id, "suspended@example.com", "member", "suspended")
    headers = {"Authorization": f"Bearer {owner_token}"}

    invalid = client.post(
        f"/api/families/{family_id}/invitations", headers=headers, json={"email": "not-email", "role": "member"}
    )
    active = client.post(
        f"/api/families/{family_id}/invitations", headers=headers, json={"email": "active@example.com", "role": "member"}
    )
    suspended = client.post(
        f"/api/families/{family_id}/invitations", headers=headers, json={"email": "suspended@example.com", "role": "member"}
    )

    assert invalid.status_code == 422
    assert active.status_code == 409
    assert suspended.status_code == 409


def test_duplicate_pending_invitation_is_rejected_and_expired_or_revoked_can_be_replaced() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    headers = {"Authorization": f"Bearer {owner_token}"}
    first = client.post(
        f"/api/families/{family_id}/invitations", headers=headers, json={"email": "duplicate@example.com", "role": "member"}
    )
    duplicate = client.post(
        f"/api/families/{family_id}/invitations", headers=headers, json={"email": "duplicate@example.com", "role": "member"}
    )
    assert first.status_code == 201
    assert duplicate.status_code == 409

    with SessionLocal() as db:
        invitation = db.query(FamilyInvitation).filter(FamilyInvitation.email == "duplicate@example.com").one()
        invitation.status = "expired"
        db.commit()
    replacement = client.post(
        f"/api/families/{family_id}/invitations", headers=headers, json={"email": "duplicate@example.com", "role": "member"}
    )
    assert replacement.status_code == 201

    with SessionLocal() as db:
        invitation = db.query(FamilyInvitation).filter(FamilyInvitation.email == "revoked@example.com").first()
        if invitation is None:
            db.add(
                FamilyInvitation(
                    family_id=family_id,
                    invited_by=_user("owner@example.com").id,
                    email="revoked@example.com",
                    token_hash=hash_invitation_token(secrets_token()),
                    role="member",
                    status="revoked",
                    expires_at=utc_now() + timedelta(days=7),
                )
            )
            db.commit()
    revoked_replacement = client.post(
        f"/api/families/{family_id}/invitations", headers=headers, json={"email": "revoked@example.com", "role": "member"}
    )
    assert revoked_replacement.status_code == 201


def test_owner_and_admin_can_list_but_member_cannot_and_hashes_are_hidden() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    _register("admin@example.com", "Admin")
    _register("member@example.com", "Member")
    _add_membership(family_id, "admin@example.com", "admin")
    _add_membership(family_id, "member@example.com", "member")
    admin_token = client.post(
        "/api/auth/login", json={"email": "admin@example.com", "password": "a-strong-password"}
    ).json()["access_token"]
    member_token = client.post(
        "/api/auth/login", json={"email": "member@example.com", "password": "a-strong-password"}
    ).json()["access_token"]
    client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "invitee@example.com", "role": "member"},
    )

    owner_list = client.get(f"/api/families/{family_id}/invitations", headers={"Authorization": f"Bearer {owner_token}"})
    admin_list = client.get(f"/api/families/{family_id}/invitations", headers={"Authorization": f"Bearer {admin_token}"})
    member_list = client.get(f"/api/families/{family_id}/invitations", headers={"Authorization": f"Bearer {member_token}"})

    assert owner_list.status_code == 200
    assert admin_list.status_code == 200
    assert member_list.status_code == 403
    assert "token_hash" not in owner_list.text
    assert "token" not in owner_list.text


def test_listing_persists_expired_pending_status_and_inaccessible_family_is_hidden() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    other_token = _register("other@example.com", "Other")
    other_family_response = client.post(
        "/api/families",
        headers={"Authorization": f"Bearer {other_token}"},
        json={"name": "Other Family"},
    )
    assert other_family_response.status_code == 201
    expired_token = _direct_invitation(
        family_id,
        "owner@example.com",
        "expired@example.com",
        expires_at=utc_now() - timedelta(minutes=1),
    )
    response = client.get(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert response.status_code == 200
    assert response.json()[0]["status"] == "expired"
    assert expired_token
    with SessionLocal() as db:
        assert db.query(FamilyInvitation).filter(FamilyInvitation.email == "expired@example.com").one().status == "expired"

    other_token = client.post(
        "/api/auth/login", json={"email": "other@example.com", "password": "a-strong-password"}
    ).json()["access_token"]
    assert client.get(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {other_token}"},
    ).status_code == 404


def test_invitation_listing_uses_default_and_maximum_limits() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    owner_id = _user("owner@example.com").id
    with SessionLocal() as db:
        db.add_all(
            [
                FamilyInvitation(
                    family_id=family_id,
                    invited_by=owner_id,
                    email=f"invitee-{index}@example.com",
                    token_hash=hash_invitation_token(f"listing-token-{index}"),
                    role="member",
                    status="pending",
                    expires_at=utc_now() + timedelta(days=7),
                )
                for index in range(120)
            ]
        )
        db.commit()

    headers = {"Authorization": f"Bearer {owner_token}"}
    default_response = client.get(f"/api/families/{family_id}/invitations", headers=headers)
    maximum_response = client.get(f"/api/families/{family_id}/invitations?limit=100", headers=headers)
    invalid_limit = client.get(f"/api/families/{family_id}/invitations?limit=101", headers=headers)

    assert default_response.status_code == 200
    assert maximum_response.status_code == 200
    assert invalid_limit.status_code == 422
    assert len(default_response.json()) == 50
    assert len(maximum_response.json()) == 100


@pytest.mark.parametrize("value", ["0", "-1", "not-an-integer"])
def test_invalid_invitation_expiration_configuration_fails_clearly(value: str) -> None:
    from app.core.config import get_settings

    with patch.dict(os.environ, {"INVITATION_EXPIRATION_DAYS": value}):
        get_settings.cache_clear()
        with pytest.raises(ValueError, match="INVITATION_EXPIRATION_DAYS"):
            get_settings()
    get_settings.cache_clear()


def test_acceptance_rechecks_expiration_after_locking_and_persists_expired_status() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    recipient_token = _register("expiring@example.com", "Expiring")
    created = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "expiring@example.com", "role": "member"},
    )
    raw_token = created.json()["token"]
    recipient = _user("expiring@example.com")

    with SessionLocal() as db:
        invitation = db.query(FamilyInvitation).filter(FamilyInvitation.family_id == family_id).one()
        before_expiry = invitation.expires_at - timedelta(seconds=1)
        after_expiry = invitation.expires_at + timedelta(seconds=1)
        from app.services.invitations import ExpiredInvitationError, accept_invitation

        with patch("app.services.invitations.utc_now", side_effect=[before_expiry, after_expiry]):
            with pytest.raises(ExpiredInvitationError):
                accept_invitation(db, recipient, raw_token)

        db.expire_all()
        stored = db.query(FamilyInvitation).filter(FamilyInvitation.family_id == family_id).one()
        assert stored.status == "expired"
        assert db.query(FamilyMembership).filter(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == recipient.id,
        ).count() == 0
    assert recipient_token


def test_acceptance_reloads_invitation_after_initial_unlocked_lookup() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    recipient_token = _register("reload@example.com", "Reload")
    raw_token = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "reload@example.com", "role": "member"},
    ).json()["token"]
    recipient = _user("reload@example.com")

    with SessionLocal() as db:
        original_scalar = db.scalar
        invitation_reads = 0

        def scalar_with_stale_second_read(statement):
            nonlocal invitation_reads
            result = original_scalar(statement)
            if isinstance(result, FamilyInvitation):
                invitation_reads += 1
                if invitation_reads == 2:
                    return None
            return result

        from app.services.invitations import InvalidInvitationError, accept_invitation

        with patch.object(db, "scalar", side_effect=scalar_with_stale_second_read):
            with pytest.raises(InvalidInvitationError):
                accept_invitation(db, recipient, raw_token)

        assert invitation_reads == 2
        assert db.query(FamilyMembership).filter(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == recipient.id,
        ).count() == 0
    assert recipient_token


def test_correct_user_accepts_invitation_and_token_cannot_be_reused() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    recipient_token = _register("relative@example.com", "Relative")
    created = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "relative@example.com", "role": "admin"},
    )
    raw_token = created.json()["token"]

    accepted = client.post(
        "/api/invitations/accept",
        headers={"Authorization": f"Bearer {recipient_token}"},
        json={"token": raw_token},
    )
    reused = client.post(
        "/api/invitations/accept",
        headers={"Authorization": f"Bearer {recipient_token}"},
        json={"token": raw_token},
    )

    assert accepted.status_code == 200
    assert accepted.json()["family_id"] == str(family_id)
    assert accepted.json()["membership"]["role"] == "admin"
    assert reused.status_code == 400
    with SessionLocal() as db:
        invitation = db.query(FamilyInvitation).filter(FamilyInvitation.family_id == family_id).one()
        assert invitation.status == "accepted"
        assert invitation.accepted_at is not None


def test_acceptance_rejects_wrong_email_invalid_expired_accepted_and_revoked_tokens() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    wrong_token = _register("wrong@example.com", "Wrong")
    _register("right@example.com", "Right")
    created = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "right@example.com", "role": "member"},
    )
    wrong_email = client.post(
        "/api/invitations/accept", headers={"Authorization": f"Bearer {wrong_token}"}, json={"token": created.json()["token"]}
    )
    assert wrong_email.status_code == 403

    with SessionLocal() as db:
        db.query(FamilyInvitation).filter(FamilyInvitation.family_id == family_id).one().status = "revoked"
        db.commit()

    expired = _direct_invitation(
        family_id, "owner@example.com", "right@example.com", expires_at=utc_now() - timedelta(minutes=1)
    )
    revoked = _direct_invitation(family_id, "owner@example.com", "revoked-user@example.com", status="revoked")
    accepted = _direct_invitation(family_id, "owner@example.com", "accepted-user@example.com", status="accepted")
    right_token = client.post(
        "/api/auth/login", json={"email": "right@example.com", "password": "a-strong-password"}
    ).json()["access_token"]
    for token in (expired, revoked, accepted, "not-a-real-token"):
        response = client.post(
            "/api/invitations/accept",
            headers={"Authorization": f"Bearer {right_token}"},
            json={"token": token},
        )
        assert response.status_code == 400


def test_acceptance_rejects_inactive_family_and_existing_membership_states() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    _register("active@example.com", "Active")
    _register("suspended@example.com", "Suspended")
    _register("removed@example.com", "Removed")
    for email, membership_status in (("active@example.com", "active"), ("suspended@example.com", "suspended"), ("removed@example.com", "removed")):
        _add_membership(family_id, email, "member", membership_status)
    invitation_tokens = {
        email: _direct_invitation(family_id, "owner@example.com", email)
        for email in ("active@example.com", "suspended@example.com", "removed@example.com")
    }
    for email, raw_token in invitation_tokens.items():
        recipient_token = client.post(
            "/api/auth/login", json={"email": email, "password": "a-strong-password"}
        ).json()["access_token"]
        invitation = client.post(
            "/api/invitations/accept",
            headers={"Authorization": f"Bearer {recipient_token}"},
            json={"token": raw_token},
        )
        assert invitation.status_code == 409

    inactive_owner_token, inactive_family_id = _create_family("inactive-owner@example.com")
    with SessionLocal() as db:
        family = db.get(Family, inactive_family_id)
        family.is_active = False
        db.commit()
    _register("inactive-recipient@example.com", "Inactive Recipient")
    # Create the invitation before deactivating the family was not possible through the API, so insert it directly.
    raw_token = _direct_invitation(inactive_family_id, "inactive-owner@example.com", "inactive-recipient@example.com")
    recipient_token = client.post(
        "/api/auth/login", json={"email": "inactive-recipient@example.com", "password": "a-strong-password"}
    ).json()["access_token"]
    response = client.post(
        "/api/invitations/accept",
        headers={"Authorization": f"Bearer {recipient_token}"},
        json={"token": raw_token},
    )
    assert response.status_code == 400
    assert inactive_owner_token


def test_acceptance_state_conflicts_and_atomic_failure_do_not_create_membership() -> None:
    owner_token, family_id = _create_family("owner@example.com")
    recipient_token = _register("recipient@example.com", "Recipient")
    raw_token = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "recipient@example.com", "role": "member"},
    ).json()["token"]
    recipient = _user("recipient@example.com")
    with SessionLocal() as db:
        with pytest.raises(RuntimeError):
            from unittest.mock import patch
            from app.services.invitations import accept_invitation

            with patch.object(db, "commit", side_effect=RuntimeError("simulated failure")):
                accept_invitation(db, recipient, raw_token)
        assert db.query(FamilyMembership).filter(FamilyMembership.family_id == family_id, FamilyMembership.user_id == recipient.id).count() == 0
        assert db.query(FamilyInvitation).filter(FamilyInvitation.family_id == family_id).one().status == "pending"
    assert recipient_token


def test_membership_in_another_family_is_unaffected_by_acceptance() -> None:
    owner_token, first_family_id = _create_family("owner@example.com")
    second_owner_token, second_family_id = _create_family("second-owner@example.com")
    recipient_token = _register("recipient@example.com", "Recipient")
    _add_membership(second_family_id, "recipient@example.com", "member")
    raw_token = client.post(
        f"/api/families/{first_family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "recipient@example.com", "role": "member"},
    ).json()["token"]

    response = client.post(
        "/api/invitations/accept",
        headers={"Authorization": f"Bearer {recipient_token}"},
        json={"token": raw_token},
    )

    assert response.status_code == 200
    with SessionLocal() as db:
        memberships = db.query(FamilyMembership).filter(FamilyMembership.user_id == _user("recipient@example.com").id).all()
        assert {membership.family_id for membership in memberships} == {first_family_id, second_family_id}
        assert all(membership.status == "active" for membership in memberships)
    assert second_owner_token


def test_recipient_inbox_is_authenticated_and_hides_token_material() -> None:
    owner_token, family_id = _create_family("inbox-owner@example.com")
    recipient_token = _register("inbox-recipient@example.com", "Recipient")
    created = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "inbox-recipient@example.com", "role": "admin"},
    )
    assert created.status_code == 201

    response = client.get(
        "/api/invitations",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )
    owner_inbox = client.get(
        "/api/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["family_name"] == "inbox-owner@example.com Family"
    assert response.json()[0]["invited_by_name"] == "Inbox-Owner"
    assert response.json()[0]["role"] == "admin"
    assert response.json()[0]["status"] == "pending"
    assert "token" not in response.text
    assert "token_hash" not in response.text
    assert owner_inbox.json() == []
    assert client.get("/api/invitations").status_code == 401


def test_id_acceptance_checks_recipient_and_cannot_be_repeated() -> None:
    owner_token, family_id = _create_family("id-accept-owner@example.com")
    wrong_token = _register("not-the-recipient@example.com", "Wrong")
    recipient_token = _register("id-recipient@example.com", "Recipient")
    created = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "id-recipient@example.com", "role": "member"},
    )
    invitation_id = created.json()["id"]

    wrong_user = client.post(
        f"/api/invitations/{invitation_id}/accept",
        headers={"Authorization": f"Bearer {wrong_token}"},
    )
    accepted = client.post(
        f"/api/invitations/{invitation_id}/accept",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )
    repeated = client.post(
        f"/api/invitations/{invitation_id}/accept",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )

    assert wrong_user.status_code == 404
    assert accepted.status_code == 200
    assert accepted.json()["family_id"] == str(family_id)
    assert accepted.json()["membership"]["role"] == "member"
    assert repeated.status_code == 409
    with SessionLocal() as db:
        invitation = db.get(FamilyInvitation, UUID(invitation_id))
        assert invitation.status == "accepted"
        assert db.query(FamilyMembership).filter(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == _user("id-recipient@example.com").id,
        ).count() == 1


@pytest.mark.parametrize("accept_by_id", [False, True])
def test_accepted_invitation_is_visible_in_both_family_memberships(accept_by_id: bool) -> None:
    owner_token, family_id = _create_family("visible-owner@example.com")
    recipient_token = _register("visible-recipient@example.com", "Recipient")
    created = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "visible-recipient@example.com", "role": "member"},
    )
    invitation_id = created.json()["id"]

    if accept_by_id:
        accepted = client.post(
            f"/api/invitations/{invitation_id}/accept",
            headers={"Authorization": f"Bearer {recipient_token}"},
        )
    else:
        accepted = client.post(
            "/api/invitations/accept",
            headers={"Authorization": f"Bearer {recipient_token}"},
            json={"token": created.json()["token"]},
        )

    owner_families = client.get(
        "/api/families", headers={"Authorization": f"Bearer {owner_token}"}
    )
    recipient_families = client.get(
        "/api/families", headers={"Authorization": f"Bearer {recipient_token}"}
    )
    owner_members = client.get(
        f"/api/families/{family_id}/members",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    recipient_members = client.get(
        f"/api/families/{family_id}/members",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )

    assert accepted.status_code == 200
    assert accepted.json()["family_id"] == str(family_id)
    assert [family["id"] for family in recipient_families.json()] == [str(family_id)]
    assert owner_families.json()[0]["id"] == str(family_id)
    for response in (owner_members, recipient_members):
        body = response.json()
        assert response.status_code == 200
        assert len(body) == 2
        recipient = next(member for member in body if member["email"] == "visible-recipient@example.com")
        assert recipient["role"] == "member"
        assert recipient["status"] == "active"
        assert recipient["preferred_language"] == "en-IN"


def test_id_acceptance_marks_expired_invitation_without_membership() -> None:
    _owner_token, family_id = _create_family("expired-id-owner@example.com")
    recipient_token = _register("expired-id-recipient@example.com", "Recipient")
    _direct_invitation(
        family_id,
        "expired-id-owner@example.com",
        "expired-id-recipient@example.com",
        expires_at=utc_now() - timedelta(seconds=1),
    )
    with SessionLocal() as db:
        invitation = db.query(FamilyInvitation).filter(
            FamilyInvitation.family_id == family_id
        ).one()
        invitation_id = invitation.id

    response = client.post(
        f"/api/invitations/{invitation_id}/accept",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )

    assert response.status_code == 410
    with SessionLocal() as db:
        invitation = db.get(FamilyInvitation, invitation_id)
        assert invitation.status == "expired"
        assert db.query(FamilyMembership).filter(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == _user("expired-id-recipient@example.com").id,
        ).count() == 0


def test_recipient_can_decline_only_pending_unexpired_invitation() -> None:
    owner_token, family_id = _create_family("decline-owner@example.com")
    wrong_token = _register("decline-wrong@example.com", "Wrong")
    recipient_token = _register("decline-recipient@example.com", "Recipient")
    created = client.post(
        f"/api/families/{family_id}/invitations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"email": "decline-recipient@example.com", "role": "member"},
    )
    invitation_id = created.json()["id"]

    wrong_user = client.post(
        f"/api/invitations/{invitation_id}/decline",
        headers={"Authorization": f"Bearer {wrong_token}"},
    )
    declined = client.post(
        f"/api/invitations/{invitation_id}/decline",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )
    repeated = client.post(
        f"/api/invitations/{invitation_id}/decline",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )
    inbox = client.get(
        "/api/invitations",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )

    assert wrong_user.status_code == 404
    assert declined.status_code == 200
    assert declined.json()["status"] == "declined"
    assert repeated.status_code == 409
    assert inbox.json()[0]["status"] == "declined"
    with SessionLocal() as db:
        assert db.query(FamilyMembership).filter(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == _user("decline-recipient@example.com").id,
        ).count() == 0


def test_decline_expiry_is_persisted() -> None:
    owner_token, family_id = _create_family("expired-decline-owner@example.com")
    recipient_token = _register("expired-decline-recipient@example.com", "Recipient")
    expired = _direct_invitation(
        family_id,
        "expired-decline-owner@example.com",
        "expired-decline-recipient@example.com",
        expires_at=utc_now() - timedelta(seconds=1),
    )
    with SessionLocal() as db:
        expired_id = db.query(FamilyInvitation).filter(
            FamilyInvitation.token_hash == hash_invitation_token(expired)
        ).one().id
    expired_response = client.post(
        f"/api/invitations/{expired_id}/decline",
        headers={"Authorization": f"Bearer {recipient_token}"},
    )
    with SessionLocal() as db:
        assert db.get(FamilyInvitation, expired_id).status == "expired"

    assert expired_response.status_code == 410


def test_concurrent_accept_and_decline_leave_one_terminal_state(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite:///{tmp_path / 'invitation_race.db'}"
    race_engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=race_engine)
    race_sessions = sessionmaker(bind=race_engine, expire_on_commit=False)

    def override_get_db():
        db = race_sessions()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setitem(app.dependency_overrides, get_db, override_get_db)
    try:
        owner_response = client.post(
            "/api/auth/register",
            json={
                "email": "concurrent-owner@example.com",
                "password": "a-strong-password",
                "display_name": "Owner",
            },
        )
        recipient_response = client.post(
            "/api/auth/register",
            json={
                "email": "concurrent-recipient@example.com",
                "password": "a-strong-password",
                "display_name": "Recipient",
            },
        )
        owner_token = owner_response.json()["access_token"]
        recipient_token = recipient_response.json()["access_token"]
        family_response = client.post(
            "/api/families",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={"name": "Concurrent Family"},
        )
        family_id = family_response.json()["id"]
        created = client.post(
            f"/api/families/{family_id}/invitations",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={"email": "concurrent-recipient@example.com", "role": "member"},
        )
        invitation_id = created.json()["id"]
        start = Barrier(2)

        def perform_action(action: str):
            start.wait(timeout=10)
            return client.post(
                f"/api/invitations/{invitation_id}/{action}",
                headers={"Authorization": f"Bearer {recipient_token}"},
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            accept_future = executor.submit(perform_action, "accept")
            decline_future = executor.submit(perform_action, "decline")
            accept_response = accept_future.result(timeout=35)
            decline_response = decline_future.result(timeout=35)

        assert sorted((accept_response.status_code, decline_response.status_code)) == [200, 409]
        with race_sessions() as db:
            invitation = db.get(FamilyInvitation, UUID(invitation_id))
            assert invitation.status in {"accepted", "declined"}
            recipient = db.query(User).filter(User.email == "concurrent-recipient@example.com").one()
            membership_count = db.query(FamilyMembership).filter(
                FamilyMembership.family_id == UUID(family_id),
                FamilyMembership.user_id == recipient.id,
            ).count()
            assert membership_count == (1 if invitation.status == "accepted" else 0)
    finally:
        app.dependency_overrides.pop(get_db, None)
        race_engine.dispose()
