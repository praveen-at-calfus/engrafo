"""A chat thread and its ordered messages.

Separate from queries/answers (which remain the analytics/escalation source of
truth). This store backs the user-facing multi-conversation chat history for both
the employee assistant and the HR analytics assistant.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.base import Base

CONVERSATION_KINDS = ("assistant", "analytics")
MESSAGE_ROLES = ("user", "assistant")


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)  # "assistant" | "analytics"
    title = Column(String, nullable=True)  # auto from first user message, truncated
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    messages = relationship(
        "ConversationMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationMessage.position",
    )

    __table_args__ = (Index("ix_conversations_user_kind", "user_id", "kind"),)


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position = Column(Integer, nullable=False)  # 0-based ordering within the conversation
    role = Column(String, nullable=False)  # "user" | "assistant"
    content = Column(Text, nullable=False)
    extra = Column(JSONB, nullable=True)  # {"citations": [...], "escalated": bool} | {"tool_calls": [...]}
    # Python-side default so same-transaction turns get distinct timestamps
    # (PostgreSQL func.now() returns transaction-start time and would collide).
    created_at = Column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    conversation = relationship("Conversation", back_populates="messages")
