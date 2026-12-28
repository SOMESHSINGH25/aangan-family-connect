"""Family model tests."""

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Family, FamilyMembership, User


def _user(email: str, display_name: str) -> User:
    return User(
        email=email,
        display_name=display_name,
        password_hash="not-used-in-model-tests",
    )


def test_family_creation_and_user_relationships() -> None:
    with SessionLocal() as db:
        user = _user("creator@example.com", "Creator")
        db.add(user)
        db.flush()

        family = Family(name="  Sharma Family  ", description="Household", creator=user)
        db.add(family)
        db.commit()

        assert family.name == "Sharma Family"
        assert family.created_by == user.id
        assert family.creator is user
        assert family in user.created_families


def test_user_can_create_multiple_families() -> None:
    with SessionLocal() as db:
        user = _user("creator@example.com", "Creator")
        db.add(user)
        db.flush()
        db.add_all([Family(name="Family One", creator=user), Family(name="Family Two", creator=user)])
        db.commit()

        assert len(user.created_families) == 2


def test_empty_family_name_is_rejected() -> None:
    with SessionLocal() as db:
        user = _user("creator@example.com", "Creator")
        db.add(user)
        db.flush()

        try:
            Family(name="   ", creator=user)
        except ValueError:
            pass
        else:
            raise AssertionError("blank family name was accepted")


def test_family_foreign_key_rejects_unknown_creator() -> None:
    from uuid import uuid4
    from sqlalchemy.exc import IntegrityError

    with SessionLocal() as db:
        db.add(Family(name="Orphan Family", created_by=uuid4()))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        else:
            raise AssertionError("unknown creator was accepted")


def test_family_memberships_are_available_from_family_relationship() -> None:
    with SessionLocal() as db:
        user = _user("member@example.com", "Member")
        db.add(user)
        db.flush()
        family = Family(name="Family", creator=user)
        membership = FamilyMembership(family=family, user=user, role="owner")
        db.add(membership)
        db.commit()

        stored = db.scalar(select(Family).where(Family.id == family.id))
        assert stored is not None
        assert stored.memberships[0].user is user
