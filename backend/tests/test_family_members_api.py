"""Family member listing, role management, and removal API tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import Family, FamilyMembership, User


client = TestClient(app)


def _registered_token(email: str, display_name: str) -> str:
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "a-strong-password",
            "display_name": display_name,
        },
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _user(email: str) -> User:
    with SessionLocal() as db:
        return db.query(User).filter(User.email == email).one()


def _family_with_members(
    owner_email: str,
    members: list[tuple[str, str, str]] | None = None,
    *,
    active: bool = True,
) -> tuple[str, Family]:
    owner = _user(owner_email)
    with SessionLocal() as db:
        family = Family(name=f"{owner_email} Family", created_by=owner.id, is_active=active)
        db.add(family)
        db.flush()
        db.add(FamilyMembership(family_id=family.id, user_id=owner.id, role="owner", status="active"))
        for email, role, membership_status in members or []:
            member = db.query(User).filter(User.email == email).one()
            db.add(
                FamilyMembership(
                    family_id=family.id,
                    user_id=member.id,
                    role=role,
                    status=membership_status,
                )
            )
        db.commit()
        family_id = family.id
    return str(family_id), family


def test_owner_admin_and_member_can_list_active_members_without_hashes() -> None:
    owner_token = _registered_token("owner@example.com", "Owner")
    admin_token = _registered_token("admin@example.com", "Admin")
    member_token = _registered_token("member@example.com", "Member")
    _registered_token("suspended@example.com", "Suspended")
    family_id, _family = _family_with_members(
        "owner@example.com",
        [
            ("admin@example.com", "admin", "active"),
            ("member@example.com", "member", "active"),
            ("suspended@example.com", "member", "suspended"),
        ],
    )

    for token in (owner_token, admin_token, member_token):
        response = client.get(
            f"/api/families/{family_id}/members",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert {item["email"] for item in response.json()} == {
            "owner@example.com",
            "admin@example.com",
            "member@example.com",
        }
        assert all("password_hash" not in item for item in response.json())


def test_member_listing_hides_inaccessible_and_inactive_families() -> None:
    owner_token = _registered_token("owner@example.com", "Owner")
    _registered_token("other@example.com", "Other")
    inaccessible_id, _ = _family_with_members("other@example.com")
    inactive_id, _ = _family_with_members("other@example.com", active=False)

    headers = {"Authorization": f"Bearer {owner_token}"}
    assert client.get(f"/api/families/{inaccessible_id}/members", headers=headers).status_code == 404
    assert client.get(f"/api/families/{inactive_id}/members", headers=headers).status_code == 404


def test_owner_can_promote_member_and_demote_admin() -> None:
    owner_token = _registered_token("owner@example.com", "Owner")
    _registered_token("admin@example.com", "Admin")
    _registered_token("member@example.com", "Member")
    family_id, family = _family_with_members(
        "owner@example.com",
        [("admin@example.com", "admin", "active"), ("member@example.com", "member", "active")],
    )

    promote = client.patch(
        f"/api/families/{family_id}/members/{_user('member@example.com').id}",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"role": "admin"},
    )
    demote = client.patch(
        f"/api/families/{family_id}/members/{_user('admin@example.com').id}",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"role": "member"},
    )

    assert promote.status_code == 200
    assert promote.json()["role"] == "admin"
    assert demote.status_code == 200
    assert demote.json()["role"] == "member"


@pytest.mark.parametrize("role", ["owner", "invalid"])
def test_owner_cannot_promote_to_owner_or_use_invalid_role(role: str) -> None:
    owner_token = _registered_token("owner@example.com", "Owner")
    _registered_token("member@example.com", "Member")
    family_id, _ = _family_with_members("owner@example.com", [("member@example.com", "member", "active")])

    response = client.patch(
        f"/api/families/{family_id}/members/{_user('member@example.com').id}",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"role": role},
    )

    assert response.status_code == (422 if role == "invalid" else 422)


def test_owner_cannot_demote_owner_or_modify_self() -> None:
    owner_token = _registered_token("owner@example.com", "Owner")
    family_id, _ = _family_with_members("owner@example.com")
    owner_id = _user("owner@example.com").id

    response = client.patch(
        f"/api/families/{family_id}/members/{owner_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"role": "member"},
    )

    assert response.status_code == 403


def test_admin_and_member_cannot_change_roles() -> None:
    _registered_token("owner@example.com", "Owner")
    admin_token = _registered_token("admin@example.com", "Admin")
    member_token = _registered_token("member@example.com", "Member")
    _registered_token("target@example.com", "Target")
    family_id, family = _family_with_members(
        "owner@example.com",
        [
            ("admin@example.com", "admin", "active"),
            ("member@example.com", "member", "active"),
            ("target@example.com", "member", "active"),
        ],
    )
    with SessionLocal() as db:
        admin = db.query(User).filter(User.email == "admin@example.com").one()
        membership = db.query(FamilyMembership).filter(
            FamilyMembership.family_id == family.id,
            FamilyMembership.user_id == admin.id,
        ).one()
        membership.role = "admin"
        db.commit()

    target_id = _user("target@example.com").id
    for token in (admin_token, member_token):
        response = client.patch(
            f"/api/families/{family_id}/members/{target_id}",
            headers={"Authorization": f"Bearer {token}"},
            json={"role": "admin"},
        )
        assert response.status_code == 403


def test_role_update_rejects_inactive_or_other_family_memberships() -> None:
    owner_token = _registered_token("owner@example.com", "Owner")
    _registered_token("target@example.com", "Target")
    _registered_token("other@example.com", "Other")
    family_id, _ = _family_with_members("owner@example.com", [("target@example.com", "member", "removed")])
    other_family_id, _ = _family_with_members("other@example.com", [("target@example.com", "member", "active")])
    target_id = _user("target@example.com").id
    headers = {"Authorization": f"Bearer {owner_token}"}

    assert client.patch(
        f"/api/families/{family_id}/members/{target_id}", headers=headers, json={"role": "admin"}
    ).status_code == 404
    assert client.patch(
        f"/api/families/{other_family_id}/members/{target_id}", headers=headers, json={"role": "admin"}
    ).status_code == 404


def test_owner_can_remove_member_and_admin_but_not_self_or_owner() -> None:
    owner_token = _registered_token("owner@example.com", "Owner")
    _registered_token("admin@example.com", "Admin")
    _registered_token("member@example.com", "Member")
    family_id, family = _family_with_members(
        "owner@example.com",
        [("admin@example.com", "admin", "active"), ("member@example.com", "member", "active")],
    )
    headers = {"Authorization": f"Bearer {owner_token}"}

    member_id = _user("member@example.com").id
    admin_id = _user("admin@example.com").id
    owner_id = _user("owner@example.com").id
    assert client.delete(f"/api/families/{family_id}/members/{member_id}", headers=headers).status_code == 204
    assert client.delete(f"/api/families/{family_id}/members/{admin_id}", headers=headers).status_code == 204
    assert client.delete(f"/api/families/{family_id}/members/{owner_id}", headers=headers).status_code == 403

    with SessionLocal() as db:
        removed = db.query(FamilyMembership).filter(
            FamilyMembership.family_id == family.id,
            FamilyMembership.user_id == member_id,
        ).one()
        assert removed.status == "removed"


def test_admin_can_remove_member_but_not_admin_owner_or_self() -> None:
    admin_token = _registered_token("admin@example.com", "Admin")
    _registered_token("owner@example.com", "Owner")
    _registered_token("member@example.com", "Member")
    _registered_token("other-admin@example.com", "Other Admin")
    family_id, _ = _family_with_members(
        "owner@example.com",
        [
            ("admin@example.com", "admin", "active"),
            ("member@example.com", "member", "active"),
            ("other-admin@example.com", "admin", "active"),
        ],
    )
    admin_id = _user("admin@example.com").id
    headers = {"Authorization": f"Bearer {admin_token}"}
    assert client.delete(f"/api/families/{family_id}/members/{_user('member@example.com').id}", headers=headers).status_code == 204
    assert client.delete(f"/api/families/{family_id}/members/{_user('other-admin@example.com').id}", headers=headers).status_code == 403
    assert client.delete(f"/api/families/{family_id}/members/{_user('owner@example.com').id}", headers=headers).status_code == 403
    assert client.delete(f"/api/families/{family_id}/members/{admin_id}", headers=headers).status_code == 403


def test_member_cannot_remove_anyone_and_removed_access_is_lost() -> None:
    member_token = _registered_token("member@example.com", "Member")
    _registered_token("owner@example.com", "Owner")
    family_id, _ = _family_with_members("owner@example.com", [("member@example.com", "member", "active")])
    member_id = _user("member@example.com").id
    owner_id = _user("owner@example.com").id
    headers = {"Authorization": f"Bearer {member_token}"}

    assert client.delete(f"/api/families/{family_id}/members/{owner_id}", headers=headers).status_code == 403

    owner_token = _registered_token("owner2@example.com", "Owner Two")
    # The original owner removes the member; the member must then lose family access.
    owner2_id = _user("owner2@example.com").id
    with SessionLocal() as db:
        family = Family(name="Second Family", created_by=owner2_id)
        db.add(family)
        db.flush()
        db.add_all(
            [
                FamilyMembership(family_id=family.id, user_id=owner2_id, role="owner", status="active"),
                FamilyMembership(family_id=family.id, user_id=member_id, role="member", status="active"),
            ]
        )
        db.commit()
        second_family_id = family.id

    assert client.delete(
        f"/api/families/{second_family_id}/members/{member_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    ).status_code == 204
    assert client.get(
        f"/api/families/{second_family_id}", headers={"Authorization": f"Bearer {member_token}"}
    ).status_code == 404


def test_other_family_membership_remains_unaffected_after_removal() -> None:
    owner_token = _registered_token("owner@example.com", "Owner")
    _registered_token("member@example.com", "Member")
    first_id, _ = _family_with_members("owner@example.com", [("member@example.com", "member", "active")])
    second_id, _ = _family_with_members("owner@example.com", [("member@example.com", "member", "active")])
    member_id = _user("member@example.com").id

    assert client.delete(
        f"/api/families/{first_id}/members/{member_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    ).status_code == 204

    with SessionLocal() as db:
        memberships = db.query(FamilyMembership).filter(FamilyMembership.user_id == member_id).all()
        statuses = {str(membership.family_id): membership.status for membership in memberships}
        assert statuses[first_id] == "removed"
        assert statuses[second_id] == "active"
