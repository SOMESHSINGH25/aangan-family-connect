"""Authenticated conversation and persistent text-message routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.conversation import (
    ConversationMessagePageResponse,
    ConversationMessageResponse,
    ConversationResponse,
    DirectConversationCreateRequest,
    TextMessageCreateRequest,
)
from app.services.conversations import (
    ConversationConflictError,
    ConversationNotFoundError,
    InvalidMessageCursorError,
    SelfConversationError,
    create_or_get_direct_conversation,
    get_conversation,
    list_conversations,
    list_messages,
    send_text_message,
)


router = APIRouter(tags=["conversations"])


@router.get("/conversations", response_model=list[ConversationResponse])
def conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationResponse]:
    """List conversations available through the authenticated user's active memberships."""

    return list_conversations(db, user.id)


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def conversation_detail(
    conversation_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Return one conversation after enforcing family and participant access."""

    try:
        return get_conversation(db, user.id, conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        ) from exc


@router.post(
    "/families/{family_id}/conversations/direct",
    response_model=ConversationResponse,
)
def direct_conversation(
    family_id: UUID,
    request: DirectConversationCreateRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Get or create the canonical direct conversation with an active family member."""

    try:
        result, created = create_or_get_direct_conversation(
            db, user.id, family_id, request
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation or active family member not found.",
        ) from exc
    except SelfConversationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A direct conversation requires another family member.",
        ) from exc
    except ConversationConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The direct conversation could not be safely resolved.",
        ) from exc

    response.status_code = (
        status.HTTP_201_CREATED if created else status.HTTP_200_OK
    )
    return result


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=ConversationMessagePageResponse,
    response_model_exclude_unset=True,
)
def message_history(
    conversation_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    before: UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationMessagePageResponse:
    """Return a bounded page in chronological order, optionally before a message cursor."""

    try:
        return list_messages(
            db,
            user.id,
            conversation_id,
            limit=limit,
            before=before,
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        ) from exc
    except InvalidMessageCursorError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message cursor does not belong to this conversation.",
        ) from exc


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ConversationMessageResponse,
    response_model_exclude_unset=True,
    status_code=status.HTTP_201_CREATED,
)
def create_text_message(
    conversation_id: UUID,
    request: TextMessageCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationMessageResponse:
    """Persist a text message authored by the authenticated user."""

    try:
        return send_text_message(db, user, conversation_id, request)
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        ) from exc
