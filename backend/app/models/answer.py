"""The answer to a query: either grounded from docs or later filled in by HR."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.base import Base


class Answer(Base):
    __tablename__ = "answers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    query_id = Column(
        UUID(as_uuid=True), ForeignKey("queries.id"), unique=True, nullable=False, index=True
    )
    answer_text = Column(Text, nullable=False)
    insufficient_evidence = Column(Boolean, nullable=False, default=False)
    confidence = Column(Float, nullable=True)
    model_name = Column(String, nullable=True)
    hr_resolved = Column(Boolean, nullable=False, default=False)
    hr_resolved_at = Column(DateTime(timezone=True), nullable=True)
    rating = Column(String, nullable=True)  # "up" | "down"
    rating_comment = Column(Text, nullable=True)
    rated_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    query = relationship("Query", back_populates="answer")
    citations = relationship(
        "Citation",
        back_populates="answer",
        cascade="all, delete-orphan",
    )
