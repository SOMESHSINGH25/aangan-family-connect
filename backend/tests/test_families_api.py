"""Family creation, listing, and detail API tests."""

from __future__ import annotations

from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.models import Conversation, Family, FamilyMembership, User
from app.schemas.family import FamilyCreateRequest
from app.services.families import create_family


from app.main import app


client = TestClient(app)


def _registered_token(email: str = "asha@example.com", display_name: str = "Asha") -> str:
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


def _registered_user(email: str, display_name: str) -> User:
    _registered_token(email, display_name)
    with SessionLocal() as db:
        return db.query(User).filter(User.email == email).one()


def _create_family_with_membership(
    db, creator: User, name: str, *, active: bool = True, role: str = "owner", status: str = "active"
) -> Family:
    family = Family(name=name, created_by=creator.id, is_active=active)
    db.add(family)
    db.flush()
    db.add(FamilyMembership(family_id=family.id, user_id=creator.id, role=role, status=status))
    db.commit()
    return family


def test_authenticated_creation_returns_owner_and_persists_both_records() -> None:
    token = _registered_token()

    response = client.post(
        "/api/families",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "  Sharma Family  ", "description": "  Household  "},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Sharma Family"
    assert body["description"] == "Household"
    assert body["current_user_role"] == "owner"
    assert body["is_active"] is True

    with SessionLocal() as db:
        family = db.query(Family).one()
        membership = db.query(FamilyMembership).one()
        conversation = db.query(Conversation).one()
        assert membership.family_id == family.id
        assert membership.user_id == family.created_by
        assert membership.role == "owner"
        assert membership.status == "active"
        assert conversation.family_id == family.id
        assert conversation.kind == "family"
        assert conversation.created_by == family.created_by


def test_creation_rolls_back_family_when_membership_insert_fails() -> None:
    user = _registered_user("rollback@example.com", "Rollback")

    with SessionLocal() as db:
        request = FamilyCreateRequest(name="Rollback Family")
        with patch.object(db, "commit", side_effect=RuntimeError("simulated commit failure")):
            with pytest.raises(RuntimeError):
                create_family(db, user, request)

        assert db.query(Family).count() == 0
        assert db.query(FamilyMembership).count() == 0
        assert db.query(Conversation).count() == 0


def test_missing_token_is_rejected_for_all_family_endpoints() -> None:
    assert client.post("/api/families", json={"name": "Family"}).status_code == 401
    assert client.get("/api/families").status_code == 401
    assert client.get(f"/api/families/{uuid4()}").status_code == 401


@pytest.mark.parametrize("name", ["", "   "])
def test_empty_or_whitespace_name_is_rejected(name: str) -> None:
    token = _registered_token()

    response = client.post(
        "/api/families",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": name},
    )

    assert response.status_code == 422


def test_name_and_description_length_limits_are_enforced() -> None:
    token = _registered_token()
    headers = {"Authorization": f"Bearer {token}"}

    long_name = client.post("/api/families", headers=headers, json={"name": "x" * 201})
    long_description = client.post(
        "/api/families",
        headers=headers,
        json={"name": "Valid", "description": "x" * 2001},
    )

    assert long_name.status_code == 422
    assert long_description.status_code == 422


def test_creation_rejects_client_controlled_fields() -> None:
    token = _registered_token()

    response = client.post(
        "/api/families",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Family", "created_by": str(uuid4()), "role": "admin"},
    )

    assert response.status_code == 422


def test_listing_returns_only_active_families_and_memberships_with_roles() -> None:
    token = _registered_token()
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "asha@example.com").one()
        active = _create_family_with_membership(db, user, "Active Family", role="admin")
        _create_family_with_membership(db, user, "Inactive Membership", status="suspended")
        _create_family_with_membership(db, user, "Inactive Family", active=False)

    response = client.get("/api/families", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert [item["name"] for item in body] == ["Active Family"]
    assert body[0]["id"] == str(active.id)
    assert body[0]["current_user_role"] == "admin"


def test_listing_returns_empty_when_user_has_no_active_families() -> None:
    token = _registered_token()
    response = client.get("/api/families", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == []


def test_detail_returns_active_member_view_with_current_role() -> None:
    token = _registered_token()
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "asha@example.com").one()
        family = _create_family_with_membership(db, user, "Member Family", role="member")

    response = client.get(
        f"/api/families/{family.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["current_user_role"] == "member"


def test_detail_hides_nonexistent_inaccessible_and_inactive_families() -> None:
    token = _registered_token()
    other_user = _registered_user("other@example.com", "Other")
    with SessionLocal() as db:
        inaccessible = _create_family_with_membership(db, other_user, "Other Family")
        inactive = _create_family_with_membership(db, other_user, "Inactive Family", active=False)

    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(f"/api/families/{uuid4()}", headers=headers).status_code == 404
    assert client.get(f"/api/families/{inaccessible.id}", headers=headers).status_code == 404
    assert client.get(f"/api/families/{inactive.id}", headers=headers).status_code == 404


def test_owner_can_rename_family_and_description_is_preserved() -> None:
    token = _registered_token()
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/api/families",
        headers=headers,
        json={"name": "First Name", "description": "Family description"},
    )
    family_id = created.json()["id"]

    renamed = client.patch(
        f"/api/families/{family_id}",
        headers=headers,
        json={"name": "  Aangan House  "},
    )
    listed = client.get("/api/families", headers=headers)

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Aangan House"
    assert renamed.json()["description"] == "Family description"
    assert listed.json()[0]["name"] == "Aangan House"


def test_only_active_owner_can_rename_family() -> None:
    owner_token = _registered_token("rename-owner@example.com", "Owner")
    admin_token = _registered_token("rename-admin@example.com", "Admin")
    member_token = _registered_token("rename-member@example.com", "Member")
    outsider_token = _registered_token("rename-outsider@example.com", "Outsider")
    family = client.post(
        "/api/families",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"name": "Original"},
    ).json()
    family_id = family["id"]
    with SessionLocal() as db:
        family_record = db.get(Family, UUID(family_id))
        admin = db.query(User).filter(User.email == "rename-admin@example.com").one()
        member = db.query(User).filter(User.email == "rename-member@example.com").one()
        db.add_all(
            [
                FamilyMembership(family_id=family_record.id, user_id=admin.id, role="admin"),
                FamilyMembership(family_id=family_record.id, user_id=member.id, role="member"),
            ]
        )
        db.commit()

    def rename(token: str):
        return client.patch(
            f"/api/families/{family_id}",
            headers={"Authorization": f"Bearer {token}"},
            json={"name": "Changed"},
        )

    assert rename(admin_token).status_code == 403
    assert rename(member_token).status_code == 403
    assert rename(outsider_token).status_code == 404
    assert client.patch(f"/api/families/{family_id}", json={"name": "No auth"}).status_code == 401
    assert rename(owner_token).status_code == 200


@pytest.mark.parametrize("name", ["", "   "])
def test_family_rename_rejects_empty_name(name: str) -> None:
    token = _registered_token()
    family = client.post(
        "/api/families",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Valid"},
    ).json()

    response = client.patch(
        f"/api/families/{family['id']}",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": name},
    )

    assert response.status_code == 422


def test_invalid_family_uuid_returns_422() -> None:
    token = _registered_token()

    response = client.get("/api/families/not-a-uuid", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 422
