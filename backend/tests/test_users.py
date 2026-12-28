"""Authenticated user profile tests."""

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def _registered_token() -> str:
    response = client.post(
        "/api/auth/register",
        json={
            "email": "asha@example.com",
            "password": "a-strong-password",
            "display_name": "Asha",
        },
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def test_current_user_is_available_from_both_profile_routes() -> None:
    token = _registered_token()
    headers = {"Authorization": f"Bearer {token}"}

    auth_me = client.get("/api/auth/me", headers=headers)
    users_me = client.get("/api/users/me", headers=headers)

    assert auth_me.status_code == 200
    assert users_me.status_code == 200
    assert auth_me.json() == users_me.json()
    assert "password_hash" not in auth_me.json()


def test_profile_update_changes_only_allowed_fields() -> None:
    token = _registered_token()
    headers = {"Authorization": f"Bearer {token}"}

    response = client.patch(
        "/api/users/me",
        headers=headers,
        json={"display_name": "Asha Sharma", "preferred_language": "hi-IN", "interface_language": "ta-IN"},
    )

    assert response.status_code == 200
    assert response.json()["display_name"] == "Asha Sharma"
    assert response.json()["preferred_language"] == "hi-IN"
    assert response.json()["interface_language"] == "ta-IN"
    assert "password_hash" not in response.json()


def test_language_preferences_update_independently() -> None:
    token = _registered_token()
    headers = {"Authorization": f"Bearer {token}"}

    interface_update = client.patch(
        "/api/users/me",
        headers=headers,
        json={"interface_language": "ta-IN"},
    )
    assert interface_update.status_code == 200
    assert interface_update.json()["interface_language"] == "ta-IN"
    assert interface_update.json()["preferred_language"] == "en-IN"

    preferred_update = client.patch(
        "/api/users/me",
        headers=headers,
        json={"preferred_language": "gu-IN"},
    )
    assert preferred_update.status_code == 200
    assert preferred_update.json()["interface_language"] == "ta-IN"
    assert preferred_update.json()["preferred_language"] == "gu-IN"


def test_profile_update_rejects_unauthorized_fields() -> None:
    token = _registered_token()
    headers = {"Authorization": f"Bearer {token}"}

    response = client.patch(
        "/api/users/me",
        headers=headers,
        json={"email": "attacker@example.com"},
    )

    assert response.status_code == 422


def test_database_persistence_survives_a_new_session() -> None:
    token = _registered_token()
    from app.db.session import SessionLocal
    from app.models.user import User

    with SessionLocal() as db:
        user = db.query(User).one()
        assert user.email == "asha@example.com"
        assert user.password_hash != "a-strong-password"
        assert user.password_hash.startswith("$argon2")
        assert user.preferred_language == "en-IN"
        assert user.interface_language == "en-IN"

    assert client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
