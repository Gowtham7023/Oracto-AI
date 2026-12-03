"""Conversation management endpoints (authenticated, strictly user-scoped)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.dependencies.auth import get_current_active_user
from app.models.auth_models import User
from app.schemas.conversation_schema import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationMessageResponse,
    ConversationSummaryResponse,
)
from app.services.conversation_service import (
    create_conversation,
    delete_user_conversation,
    get_user_conversation,
    list_user_conversations,
)

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.get("", response_model=list[ConversationSummaryResponse])
def get_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """List saved conversations for the authenticated user."""
    rows = list_user_conversations(db=db, user_id=current_user.id, limit=limit)
    return [
        ConversationSummaryResponse(
            id=conv.id,
            title=conv.title,
            message_count=count,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        for conv, count in rows
    ]


@router.post("", response_model=ConversationSummaryResponse, status_code=status.HTTP_201_CREATED)
def start_new_conversation(
    payload: ConversationCreateRequest | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Create a fresh conversation for the authenticated user."""
    conv = create_conversation(
        db=db,
        user_id=current_user.id,
        title=payload.title if payload else None,
    )
    return ConversationSummaryResponse(
        id=conv.id,
        title=conv.title,
        message_count=0,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation_detail(
    conversation_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Fetch a single conversation and its ordered messages for the authenticated user."""
    conv = get_user_conversation(
        db=db,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
    if conv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    return ConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[
            ConversationMessageResponse(
                id=m.id,
                role=m.role,  # type: ignore[arg-type]
                content=m.content,
                request_id=m.request_id,
                provider=m.provider,
                model=m.model,
                complexity=m.complexity,
                created_at=m.created_at,
            )
            for m in conv.messages
        ],
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Delete a conversation owned by the authenticated user."""
    deleted = delete_user_conversation(
        db=db,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return None
