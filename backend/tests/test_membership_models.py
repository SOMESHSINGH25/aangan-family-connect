"""Family membership model tests."""

import pytest
from sqlalchemy.exc import IntegrityError

from app.db.session import SessionLocal
from app.models import Family, FamilyMembership, User


def _user(email: str, display_name: str) -> User:
    return User(email=email, display_name=display_name, password_hash="not-used-in-model-tests")


def _family_with_users(db):
    owner = _user("owner@example.com", "Owner")
    member = _user("member@example.com", "Member")
    other = _user("other@example.com", "Other")
    family = Family(name="Family", creator=owner)
    db.add_all([owner, member, other, family])
    db.flush()
    return family, owner, member, other


def test_multiple_memberships_and_different_roles_across_families() -> None:
    with SessionLocal() as db:
        family_one, owner, member, _other = _family_with_users(db)
        family_two = Family(name="Second Family", creator=member)
        db.add(family_two)
        db.flush()
        db.add_all(
            [
                FamilyMembership(family=family_one, user=owner, role="owner"),
                FamilyMembership(family=family_one, user=member, role="admin"),
                FamilyMembership(family=family_two, user=member, role="owner"),
            ]
        )
        db.commit()

        assert len(family_one.memberships) == 2
        assert len(member.family_memberships) == 2
        assert {membership.role for membership in member.family_memberships} == {"admin", "owner"}


def test_duplicate_membership_is_rejected() -> None:
    with SessionLocal() as db:
        family, owner, _member, _other = _family_with_users(db)
        db.add(FamilyMembership(family=family, user=owner, role="owner"))
        db.commit()
        db.add(FamilyMembership(family=family, user=owner, role="admin"))

        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize("role", ["invalid", "OWNER", ""])
def test_invalid_role_is_rejected(role: str) -> None:
    with SessionLocal() as db:
        family, _owner, member, _other = _family_with_users(db)
        with pytest.raises(ValueError):
            FamilyMembership(family=family, user=member, role=role)


@pytest.mark.parametrize("status", ["invalid", "ACTIVE", ""])
def test_invalid_status_is_rejected(status: str) -> None:
    with SessionLocal() as db:
        family, _owner, member, _other = _family_with_users(db)
        with pytest.raises(ValueError):
            FamilyMembership(family=family, user=member, status=status)


def test_membership_reactivation_reuses_existing_row() -> None:
    with SessionLocal() as db:
        family, _owner, member, _other = _family_with_users(db)
        membership = FamilyMembership(family=family, user=member, status="removed")
        db.add(membership)
        db.commit()
        membership_id = membership.id

        membership.status = "active"
        db.commit()

        assert membership.id == membership_id
        assert membership.status == "active"


def test_foreign_keys_reject_unknown_family_and_user() -> None:
    from uuid import uuid4

    with SessionLocal() as db:
        db.add(FamilyMembership(family_id=uuid4(), user_id=uuid4()))
        with pytest.raises(IntegrityError):
            db.commit()


def test_restrict_prevents_deleting_referenced_user_or_family() -> None:
    with SessionLocal() as db:
        family, owner, member, _other = _family_with_users(db)
        db.add(FamilyMembership(family=family, user=member))
        db.commit()

        db.delete(member)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.delete(family)
        with pytest.raises(IntegrityError):
            db.commit()
