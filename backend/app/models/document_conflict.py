"""A detected contradiction between two active documents' chunks."""

from __future__ import annotations

import uuid

from sqlalchemy import Column, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.db.base import Base

CONFLICT_STATUSES = ("open", "resolved")


class DocumentConflict(Base):
    __tablename__ = "document_conflicts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_a_id = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False)
    document_b_id = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False)
    chunk_a_id = Column(UUID(as_uuid=True), ForeignKey("chunks.id"), nullable=False)
    chunk_b_id = Column(UUID(as_uuid=True), ForeignKey("chunks.id"), nullable=False)
    similarity = Column(Float, nullable=False)
    explanation = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="open", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
