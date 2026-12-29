"""Authenticated conversation and persistent text-message API tests."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.db.base import utc_now
from app.db.session import SessionLocal
from app.main import app
from app.models import Conversation, ConversationMessage, ConversationParticipant, FamilyMembership, User


client = TestClient(app)


def _register(email: str, display_name: str | None = None) -> str:
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "a-strong-password",
            "display_name": display_name or email.split("@", maxsplit=1)[0],
        },
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _create_family(token: str, name: str = "Family") -> UUID:
    response = client.post(
        "/api/families",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": name},
    )
    assert response.status_code == 201
    return UUID(response.json()["id"])


def _user_id(email: str) -> UUID:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        return user.id


def _add_membership(family_id: UUID, email: str, *, membership_status: str = "active") -> UUID:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        db.add(
            FamilyMembership(
                family_id=family_id,
                user_id=user.id,
                role="member",
                status=membership_status,
            )
        )
        db.commit()
        return user.id


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _family_conversation_id(token: str) -> UUID:
    response = client.get("/api/conversations", headers=_auth(token))
    assert response.status_code == 200
    family_conversations = [
        item for item in response.json() if item["kind"] == "family"
    ]
    assert len(family_conversations) == 1
    return UUID(family_conversations[0]["id"])


def test_authenticated_listing_returns_family_conversation_and_requires_auth() -> None:
    owner_token = _register("conversation-list-owner@example.com", "Owner")
    family_id = _create_family(owner_token, "Listing Family")

    response = client.get("/api/conversations", headers=_auth(owner_token))

    assert response.status_code == 200
    assert len(response.json()) == 1
    conversation = response.json()[0]
    assert conversation["family_id"] == str(family_id)
    assert conversation["family_name"] == "Listing Family"
    assert conversation["kind"] == "family"
    assert len(conversation["participants"]) == 1
    assert conversation["participants"][0]["user_id"] == str(_user_id("conversation-list-owner@example.com"))
    assert client.get("/api/conversations").status_code == 401


def test_family_conversation_created_with_family_and_reused_by_detail() -> None:
    owner_token = _register("conversation-family-owner@example.com", "Owner")
    family_id = _create_family(owner_token, "Atomic Family")
    conversation_id = _family_conversation_id(owner_token)

    detail = client.get(
        f"/api/conversations/{conversation_id}",
        headers=_auth(owner_token),
    )
    with SessionLocal() as db:
        family_conversations = (
            db.query(Conversation)
            .filter(
                Conversation.family_id == family_id,
                Conversation.kind == "family",
            )
            .all()
        )

    assert detail.status_code == 200
    assert detail.json()["id"] == str(conversation_id)
    assert len(family_conversations) == 1


def test_direct_conversation_is_created_once_and_listed_for_both_participants() -> None:
    owner_token = _register("conversation-direct-owner@example.com", "Owner")
    other_token = _register("conversation-direct-other@example.com", "Other")
    family_id = _create_family(owner_token)
    other_id = _add_membership(family_id, "conversation-direct-other@example.com")

    first = client.post(
        f"/api/families/{family_id}/conversations/direct",
        headers=_auth(owner_token),
        json={"participant_id": str(other_id)},
    )
    repeated = client.post(
        f"/api/families/{family_id}/conversations/direct",
        headers=_auth(other_token),
        json={"participant_id": str(_user_id("conversation-direct-owner@example.com"))},
    )

    assert first.status_code == 201
    assert repeated.status_code == 200
    assert repeated.json()["id"] == first.json()["id"]
    assert first.json()["kind"] == "direct"
    assert {item["user_id"] for item in first.json()["participants"]} == {
        str(other_id),
        str(_user_id("conversation-direct-owner@example.com")),
    }

    with SessionLocal() as db:
        direct_conversations = (
            db.query(Conversation)
            .filter(Conversation.family_id == family_id, Conversation.kind == "direct")
            .all()
        )
        participants = (
            db.query(ConversationParticipant)
            .filter(ConversationParticipant.conversation_id == UUID(first.json()["id"]))
            .all()
        )
    assert len(direct_conversations) == 1
    assert len(participants) == 2
    assert UUID(first.json()["id"]) in {
        UUID(item["id"])
        for item in client.get("/api/conversations", headers=_auth(owner_token)).json()
    }
    assert UUID(first.json()["id"]) in {
        UUID(item["id"])
        for item in client.get("/api/conversations", headers=_auth(other_token)).json()
    }


def test_direct_conversation_rejects_self_and_nonmember_participants() -> None:
    owner_token = _register("conversation-direct-self@example.com", "Owner")
    outsider_token = _register("conversation-direct-outsider@example.com", "Outsider")
    family_id = _create_family(owner_token)

    self_response = client.post(
        f"/api/families/{family_id}/conversations/direct",
        headers=_auth(owner_token),
        json={"participant_id": str(_user_id("conversation-direct-self@example.com"))},
    )
    outsider_response = client.post(
        f"/api/families/{family_id}/conversations/direct",
        headers=_auth(owner_token),
        json={"participant_id": str(_user_id("conversation-direct-outsider@example.com"))},
    )

    assert self_response.status_code == 422
    assert outsider_response.status_code == 404
    assert client.get("/api/conversations", headers=_auth(outsider_token)).json() == []


def test_direct_conversation_rejects_inactive_actor_or_target_membership() -> None:
    owner_token = _register("conversation-inactive-owner@example.com", "Owner")
    suspended_token = _register("conversation-inactive-target@example.com", "Suspended")
    family_id = _create_family(owner_token)
    family_conversation_id = _family_conversation_id(owner_token)
    suspended_id = _add_membership(
        family_id,
        "conversation-inactive-target@example.com",
        membership_status="suspended",
    )

    inactive_target = client.post(
        f"/api/families/{family_id}/conversations/direct",
        headers=_auth(owner_token),
        json={"participant_id": str(suspended_id)},
    )
    with SessionLocal() as db:
        owner_id = db.query(User).filter(User.email == "conversation-inactive-owner@example.com").one().id
        membership = db.query(FamilyMembership).filter(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == owner_id,
        ).one()
        membership.status = "suspended"
        db.commit()

    inactive_actor = client.post(
        f"/api/families/{family_id}/conversations/direct",
        headers=_auth(owner_token),
        json={"participant_id": str(suspended_id)},
    )

    assert inactive_target.status_code == 404
    assert inactive_actor.status_code == 404
    assert client.get("/api/conversations", headers=_auth(suspended_token)).json() == []
    assert client.get(
        f"/api/conversations/{family_conversation_id}",
        headers=_auth(owner_token),
    ).status_code == 404


def test_text_message_is_trimmed_persisted_and_returned_with_authenticated_sender() -> None:
    owner_token = _register("conversation-message-owner@example.com", "Owner")
    family_id = _create_family(owner_token)
    conversation_id = _family_conversation_id(owner_token)

    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        headers=_auth(owner_token),
        json={"body": "  A persistent hello.  "},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["body"] == "A persistent hello."
    assert body["kind"] == "text"
    assert body["sender_id"] == str(_user_id("conversation-message-owner@example.com"))
    assert body["sender_display_name"] == "Owner"
    assert body["voice_message_id"] is None
    with SessionLocal() as db:
        stored = db.get(ConversationMessage, UUID(body["id"]))
        conversation = db.get(Conversation, conversation_id)
        assert stored is not None
        assert stored.body == "A persistent hello."
        assert stored.sender_id == _user_id("conversation-message-owner@example.com")
        assert conversation is not None
        assert conversation.family_id == family_id
        assert conversation.updated_at == stored.created_at


def test_sender_identity_cannot_be_supplied_by_request() -> None:
    owner_token = _register("conversation-forged-sender@example.com", "Owner")
    _register("conversation-forged-other@example.com", "Other")
    _create_family(owner_token)
    conversation_id = _family_conversation_id(owner_token)
    forged_sender_id = _user_id("conversation-forged-other@example.com")

    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        headers=_auth(owner_token),
        json={"body": "Sender is authenticated", "sender_id": str(forged_sender_id)},
    )

    assert response.status_code == 422
    with SessionLocal() as db:
        assert db.query(ConversationMessage).count() == 0


@pytest.mark.parametrize("body", ["", " ", " \t\n "])
def test_empty_or_whitespace_text_message_is_rejected(body: str) -> None:
    owner_token = _register(f"conversation-empty-{uuid4()}@example.com", "Owner")
    _create_family(owner_token)
    conversation_id = _family_conversation_id(owner_token)

    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        headers=_auth(owner_token),
        json={"body": body},
    )

    assert response.status_code == 422


def test_text_message_length_is_bounded() -> None:
    owner_token = _register("conversation-long-message@example.com", "Owner")
    _create_family(owner_token)
    conversation_id = _family_conversation_id(owner_token)

    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        headers=_auth(owner_token),
        json={"body": "x" * 5001},
    )

    assert response.status_code == 422


def test_message_history_is_chronological_and_cursor_paginated() -> None:
    owner_token = _register("conversation-pagination@example.com", "Owner")
    _create_family(owner_token)
    conversation_id = _family_conversation_id(owner_token)
    posted_ids: list[str] = []
    for body in ("first", "second", "third"):
        response = client.post(
            f"/api/conversations/{conversation_id}/messages",
            headers=_auth(owner_token),
            json={"body": body},
        )
        assert response.status_code == 201
        posted_ids.append(response.json()["id"])

    base_time = utc_now()
    with SessionLocal() as db:
        for index, message_id in enumerate(posted_ids):
            message = db.get(ConversationMessage, UUID(message_id))
            assert message is not None
            message.created_at = base_time + timedelta(seconds=index)
        db.commit()

    latest_page = client.get(
        f"/api/conversations/{conversation_id}/messages",
        headers=_auth(owner_token),
        params={"limit": 2},
    )
    assert latest_page.status_code == 200
    latest_items = latest_page.json()["items"]
    assert [item["body"] for item in latest_items] == ["second", "third"]
    assert [item["id"] for item in latest_items] == posted_ids[1:]
    assert latest_page.json()["next_cursor"] == posted_ids[1]

    earlier_page = client.get(
        f"/api/conversations/{conversation_id}/messages",
        headers=_auth(owner_token),
        params={"limit": 2, "before": latest_page.json()["next_cursor"]},
    )
    assert earlier_page.status_code == 200
    assert [item["body"] for item in earlier_page.json()["items"]] == ["first"]
    assert earlier_page.json()["next_cursor"] is None


def test_history_rejects_invalid_cursor_and_unbounded_limit() -> None:
    owner_token = _register("conversation-invalid-cursor@example.com", "Owner")
    _create_family(owner_token)
    conversation_id = _family_conversation_id(owner_token)
    headers = _auth(owner_token)

    invalid_cursor = client.get(
        f"/api/conversations/{conversation_id}/messages",
        headers=headers,
        params={"before": str(uuid4())},
    )
    invalid_limit = client.get(
        f"/api/conversations/{conversation_id}/messages",
        headers=headers,
        params={"limit": 101},
    )

    assert invalid_cursor.status_code == 400
    assert invalid_limit.status_code == 422


def test_family_conversation_access_is_hidden_from_nonmembers() -> None:
    owner_token = _register("conversation-family-access-owner@example.com", "Owner")
    outsider_token = _register("conversation-family-access-outsider@example.com", "Outsider")
    _create_family(owner_token)
    conversation_id = _family_conversation_id(owner_token)
    outsider_headers = _auth(outsider_token)

    assert client.get(
        f"/api/conversations/{conversation_id}",
        headers=outsider_headers,
    ).status_code == 404
    assert client.get(
        f"/api/conversations/{conversation_id}/messages",
        headers=outsider_headers,
    ).status_code == 404
    assert client.post(
        f"/api/conversations/{conversation_id}/messages",
        headers=outsider_headers,
        json={"body": "No access"},
    ).status_code == 404


def test_direct_conversation_is_private_from_other_family_members() -> None:
    owner_token = _register("conversation-private-owner@example.com", "Owner")
    participant_token = _register("conversation-private-member@example.com", "Participant")
    other_member_token = _register("conversation-private-third@example.com", "Third")
    family_id = _create_family(owner_token)
    participant_id = _add_membership(
        family_id, "conversation-private-member@example.com"
    )
    _add_membership(family_id, "conversation-private-third@example.com")

    created = client.post(
        f"/api/families/{family_id}/conversations/direct",
        headers=_auth(owner_token),
        json={"participant_id": str(participant_id)},
    )
    conversation_id = created.json()["id"]
    outsider_headers = _auth(other_member_token)

    assert client.get(
        f"/api/conversations/{conversation_id}",
        headers=outsider_headers,
    ).status_code == 404
    assert client.get(
        f"/api/conversations/{conversation_id}/messages",
        headers=outsider_headers,
    ).status_code == 404
    assert client.post(
        f"/api/conversations/{conversation_id}/messages",
        headers=outsider_headers,
        json={"body": "Private"},
    ).status_code == 404
    listed = client.get("/api/conversations", headers=outsider_headers)
    assert listed.status_code == 200
    assert all(item["kind"] != "direct" for item in listed.json())
    assert client.get(
        f"/api/conversations/{conversation_id}",
        headers=_auth(participant_token),
    ).status_code == 200


def test_conversations_are_isolated_between_families() -> None:
    first_token = _register("conversation-isolation-first@example.com", "First")
    second_token = _register("conversation-isolation-second@example.com", "Second")
    first_family_id = _create_family(first_token, "First Family")
    second_family_id = _create_family(second_token, "Second Family")
    second_conversation_id = _family_conversation_id(second_token)
    first_headers = _auth(first_token)

    listed = client.get("/api/conversations", headers=first_headers)
    assert listed.status_code == 200
    assert {item["family_id"] for item in listed.json()} == {str(first_family_id)}
    assert client.get(
        f"/api/conversations/{second_conversation_id}",
        headers=first_headers,
    ).status_code == 404
    assert client.get(
        f"/api/conversations/{second_conversation_id}/messages",
        headers=first_headers,
    ).status_code == 404
    assert client.post(
        f"/api/families/{second_family_id}/conversations/direct",
        headers=first_headers,
        json={"participant_id": str(_user_id("conversation-isolation-second@example.com"))},
    ).status_code == 404
