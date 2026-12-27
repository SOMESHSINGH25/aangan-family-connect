"""Isolated database and authentication configuration for backend tests."""

from __future__ import annotations

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-with-at-least-32-characters"
os.environ["JWT_ACCESS_TOKEN_EXPIRE_MINUTES"] = "15"
os.environ["JWT_AUDIENCE"] = "aangan-test-api"

import pytest

from app.db.base import Base
from app.db.session import engine
from app.models import User  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_database():
    """Reset the in-memory database around every test."""

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
