"""Uploaded HR source document (a PDF). Superseded versions are kept, not deleted."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.base import Base


class Document(Base):
    __tablename__ = "documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = Column(String, nullable=False)
    filename = Column(String, nullable=False)
    storage_path = Column(String, nullable=False)
    checksum = Column(String, nullable=False)
    version = Column(Integer, nullable=False, default=1)
    is_active = Column(Boolean, nullable=False, default=True)
    superseded_by_id = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=True)
    uploaded_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Effective date defaults to upload time but HR can backdate/postdate it
    # (e.g. a policy announced today taking effect next quarter).
    effective_date = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Set when HR explicitly retires a policy with no replacement version.
    # Distinct from superseded_by_id, which only applies when a new version exists.
    archived_at = Column(DateTime(timezone=True), nullable=True)

    chunks = relationship(
        "Chunk",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
