"""An employee's question. Either answered from docs or escalated to HR."""

from __future__ import annotations

import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.config import settings
from app.db.base import Base

QUERY_STATUSES = ("answered", "escalated")


class Query(Base):
    __tablename__ = "queries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    question_text = Column(Text, nullable=False)
    question_embedding = Column(Vector(settings.embedding_dim), nullable=False)
    status = Column(String, nullable=False)
    escalation_id = Column(
        UUID(as_uuid=True), ForeignKey("escalations.id"), nullable=True, index=True
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    answer = relationship(
        "Answer",
        back_populates="query",
        uselist=False,
        cascade="all, delete-orphan",
    )
    escalation = relationship(
        "Escalation",
        back_populates="linked_queries",
        foreign_keys=[escalation_id],
    )
