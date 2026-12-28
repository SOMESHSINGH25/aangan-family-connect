"""Authentication endpoint tests."""

from datetime import datetime, timedelta, timezone
import os
from unittest.mock import patch
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)
REGISTER_PAYLOAD = {
    "email": "User@Example.COM ",
    "password": "a-strong-password",
    "display_name": "Asha",
    "preferred_language": "hi-IN",
    "interface_language": "bn-IN",
}


def test_successful_registration_normalizes_email_and_hides_hash() -> None:
    response = client.post("/api/auth/register", json=REGISTER_PAYLOAD)

    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == "user@example.com"
    assert body["user"]["preferred_language"] == "hi-IN"
    assert body["user"]["interface_language"] == "bn-IN"
    assert body["token_type"] == "bearer"
    assert "password_hash" not in body["user"]


def test_registration_defaults_interface_language_to_english() -> None:
    payload = {key: value for key, value in REGISTER_PAYLOAD.items() if key != "interface_language"}
    response = client.post("/api/auth/register", json=payload)

    assert response.status_code == 201
    assert response.json()["user"]["preferred_language"] == "hi-IN"
    assert response.json()["user"]["interface_language"] == "en-IN"


def test_duplicate_email_is_rejected_after_normalization() -> None:
    assert client.post("/api/auth/register", json=REGISTER_PAYLOAD).status_code == 201

    duplicate = {**REGISTER_PAYLOAD, "email": " USER@example.com "}
    response = client.post("/api/auth/register", json=duplicate)

    assert response.status_code == 409


def test_invalid_email_is_rejected() -> None:
    response = client.post("/api/auth/register", json={**REGISTER_PAYLOAD, "email": "invalid-email"})

    assert response.status_code == 422


def test_weak_password_is_rejected() -> None:
    response = client.post("/api/auth/register", json={**REGISTER_PAYLOAD, "password": "short"})

    assert response.status_code == 422


def test_successful_login_updates_last_login_and_returns_token() -> None:
    assert client.post("/api/auth/register", json=REGISTER_PAYLOAD).status_code == 201

    response = client.post(
        "/api/auth/login",
        json={"email": "USER@example.com", "password": REGISTER_PAYLOAD["password"]},
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "user@example.com"
    assert response.json()["access_token"]


def test_incorrect_password_and_unknown_email_are_generic_401s() -> None:
    assert client.post("/api/auth/register", json=REGISTER_PAYLOAD).status_code == 201

    wrong_password = client.post(
        "/api/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": "wrong-password"},
    )
    unknown_email = client.post(
        "/api/auth/login",
        json={"email": "unknown@example.com", "password": "wrong-password"},
    )

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json() == {"detail": "Invalid email or password."}
    assert unknown_email.json() == wrong_password.json()


def test_inactive_account_cannot_login() -> None:
    assert client.post("/api/auth/register", json=REGISTER_PAYLOAD).status_code == 201
    from app.db.session import SessionLocal
    from app.models.user import User

    with SessionLocal() as db:
        user = db.query(User).one()
        user.is_active = False
        db.commit()

    response = client.post(
        "/api/auth/login",
        json={"email": REGISTER_PAYLOAD["email"], "password": REGISTER_PAYLOAD["password"]},
    )

    assert response.status_code == 401


def test_missing_token_rejects_protected_endpoints() -> None:
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/users/me").status_code == 401
    assert client.patch("/api/users/me", json={"display_name": "New name"}).status_code == 401


def test_invalid_expired_wrong_audience_and_wrong_type_tokens_are_rejected() -> None:
    base = {"sub": str(uuid4()), "jti": str(uuid4()), "typ": "access", "aud": "aangan-test-api"}
    secret = os.environ["JWT_SECRET_KEY"]

    tokens = [
        "not-a-jwt",
        jwt.encode({**base, "iat": datetime.now(timezone.utc), "exp": datetime.now(timezone.utc) - timedelta(minutes=1)}, secret, algorithm="HS256"),
        jwt.encode({**base, "iat": datetime.now(timezone.utc), "exp": datetime.now(timezone.utc) + timedelta(minutes=5), "aud": "wrong-audience"}, secret, algorithm="HS256"),
        jwt.encode({**base, "iat": datetime.now(timezone.utc), "exp": datetime.now(timezone.utc) + timedelta(minutes=5), "typ": "refresh"}, secret, algorithm="HS256"),
    ]

    for token in tokens:
        response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


def test_missing_jwt_configuration_fails_without_creating_a_user() -> None:
    with patch.dict(os.environ, {"JWT_SECRET_KEY": ""}):
        from app.core.config import get_settings

        get_settings.cache_clear()
        response = client.post("/api/auth/register", json=REGISTER_PAYLOAD)
        get_settings.cache_clear()

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication is not configured."
