"""Business logic for chat conversations (threads) and their messages.

Ownership is always scoped to the requesting user; missing / foreign / wrong-kind
ids raise 404 (not 403) so ids cannot be enumerated. The `/chat/ask` and
`/analytics/ask` endpoints own the final commit for the ask flow — this service
only flushes there; it commits itself for rename / delete.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.models.conversation import Conversation, ConversationMessage
from app.models.user import User

_TITLE_LEN = 60


def get_or_create_conversation(
    db: Session, user: User, kind: str, conversation_id: Optional[uuid.UUID]
) -> Conversation:
    """Return the owned conversation, or lazily create a fresh one when id is None."""
    if conversation_id is None:
        conv = Conversation(user_id=user.id, kind=kind)
        db.add(conv)
        db.flush()  # assign conv.id
        return conv
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id or conv.kind != kind:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


def get_conversation_owned(
    db: Session, user: User, conversation_id: uuid.UUID
) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


def append_message(
    db: Session,
    conversation: Conversation,
    role: str,
    content: str,
    extra: Optional[dict] = None,
) -> ConversationMessage:
    next_pos = (
        db.query(func.coalesce(func.max(ConversationMessage.position), -1))
        .filter(ConversationMessage.conversation_id == conversation.id)
        .scalar()
    ) + 1
    message = ConversationMessage(
        conversation_id=conversation.id,
        position=next_pos,
        role=role,
        content=content,
        extra=extra,
    )
    db.add(message)
    if role == "user":
        _set_title_if_empty(conversation, content)
    conversation.updated_at = datetime.now(timezone.utc)  # keep list sort fresh
    db.flush()
    return message


def _set_title_if_empty(conversation: Conversation, content: str) -> None:
    if conversation.title is None and content:
        conversation.title = content[:_TITLE_LEN]


def list_conversations(db: Session, user: User, kind: str) -> list[Conversation]:
    return (
        db.query(Conversation)
        .filter(Conversation.user_id == user.id, Conversation.kind == kind)
        .order_by(Conversation.updated_at.desc())
        .all()
    )


def get_messages(
    db: Session, user: User, conversation_id: uuid.UUID
) -> list[ConversationMessage]:
    conv = get_conversation_owned(db, user, conversation_id)
    return (
        db.query(ConversationMessage)
        .filter(ConversationMessage.conversation_id == conv.id)
        .order_by(ConversationMessage.position)
        .all()
    )


def get_recent_messages(
    db: Session, conversation: Conversation, limit: int = 6
) -> list[ConversationMessage]:
    """Last ``limit`` turns of a conversation, oldest first, for LLM context."""
    recent = (
        db.query(ConversationMessage)
        .filter(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.position.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(recent))


def rename_conversation(
    db: Session, user: User, conversation_id: uuid.UUID, title: str
) -> Conversation:
    conv = get_conversation_owned(db, user, conversation_id)
    conv.title = title
    db.commit()
    db.refresh(conv)
    return conv


def delete_conversation(db: Session, user: User, conversation_id: uuid.UUID) -> None:
    conv = get_conversation_owned(db, user, conversation_id)
    db.delete(conv)
    db.commit()
