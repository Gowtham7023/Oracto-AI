"""Service for user-isolated continuous conversation management."""
from __future__ import annotations

from datetime import datetime
import uuid

from sqlalchemy.orm import Session

from app.models.conversation_models import Conversation, ConversationMessage

# Keep the most recent N turns in LLM context to avoid exceeding context windows
MAX_CONTEXT_MESSAGES = 20


def derive_conversation_title(prompt: str) -> str:
    """Create a concise conversation title from the first user prompt."""
    cleaned = " ".join((prompt or "").strip().split())
    if not cleaned:
        return "New Chat"
    if len(cleaned) <= 60:
        return cleaned
    return f"{cleaned[:57].rstrip()}..."


def create_conversation(
    db: Session,
    user_id: int,
    title: str | None = None,
) -> Conversation:
    """Create and persist a new conversation owned by user_id."""
    conv = Conversation(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title=derive_conversation_title(title) if title else "New Chat",
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def get_user_conversation(
    db: Session,
    user_id: int,
    conversation_id: str,
) -> Conversation | None:
    """Fetch a conversation strictly owned by user_id."""
    return (
        db.query(Conversation)
        .filter(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        .first()
    )


def get_or_create_conversation_for_turn(
    db: Session,
    user_id: int,
    conversation_id: str | None,
    first_prompt: str,
) -> Conversation:
    """Resolve an existing user-owned conversation or create a new one.

    Raises ValueError if conversation_id is provided but not found for user_id.
    """
    if conversation_id:
        conv = get_user_conversation(db, user_id, conversation_id)
        if conv is None:
            raise ValueError("Conversation not found.")
        return conv

    conv = Conversation(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title=derive_conversation_title(first_prompt),
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def build_llm_messages(
    db: Session,
    conversation_id: str,
    user_id: int,
    new_prompt: str,
) -> list[dict[str, str]]:
    """Build chronological OpenAI/Anthropic-style messages list with context."""
    rows = (
        db.query(ConversationMessage)
        .filter(
            ConversationMessage.conversation_id == conversation_id,
            ConversationMessage.user_id == user_id,
        )
        .order_by(ConversationMessage.id.desc())
        .limit(MAX_CONTEXT_MESSAGES)
        .all()
    )
    # Reverse to chronological order
    rows.reverse()

    messages: list[dict[str, str]] = [
        {"role": row.role, "content": row.content}
        for row in rows
        if row.role in ("user", "assistant") and row.content
    ]
    messages.append({"role": "user", "content": new_prompt})
    return messages


def save_conversation_turn(
    db: Session,
    conversation: Conversation,
    user_id: int,
    user_prompt: str,
    assistant_output: str,
    request_id: str,
    provider: str,
    model: str,
    complexity: str,
) -> None:
    """Persist a completed user + assistant turn to the conversation."""
    # Update default "New Chat" title on the first real message
    if conversation.title == "New Chat" and user_prompt.strip():
        conversation.title = derive_conversation_title(user_prompt)

    now = datetime.utcnow()
    user_msg = ConversationMessage(
        conversation_id=conversation.id,
        user_id=user_id,
        role="user",
        content=user_prompt,
        created_at=now,
    )
    assistant_msg = ConversationMessage(
        conversation_id=conversation.id,
        user_id=user_id,
        role="assistant",
        content=assistant_output,
        request_id=request_id,
        provider=provider,
        model=model,
        complexity=complexity,
        created_at=now,
    )
    conversation.updated_at = now
    db.add(user_msg)
    db.add(assistant_msg)
    db.commit()


def list_user_conversations(
    db: Session,
    user_id: int,
    limit: int = 50,
) -> list[tuple[Conversation, int]]:
    """List conversations owned by user_id ordered by most recently updated."""
    convs = (
        db.query(Conversation)
        .filter(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
        .limit(limit)
        .all()
    )
    results: list[tuple[Conversation, int]] = []
    for conv in convs:
        count = (
            db.query(ConversationMessage)
            .filter(ConversationMessage.conversation_id == conv.id)
            .count()
        )
        results.append((conv, count))
    return results


def delete_user_conversation(
    db: Session,
    user_id: int,
    conversation_id: str,
) -> bool:
    """Delete a conversation strictly owned by user_id."""
    conv = get_user_conversation(db, user_id, conversation_id)
    if conv is None:
        return False
    db.delete(conv)
    db.commit()
    return True
