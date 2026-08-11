"""Links an answer to the specific chunk (and page) that supports it."""

from __future__ import annotations

import uuid

from sqlalchemy import Column, Float, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class Citation(Base):
    __tablename__ = "citations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    answer_id = Column(UUID(as_uuid=True), ForeignKey("answers.id"), nullable=False, index=True)
    chunk_id = Column(UUID(as_uuid=True), ForeignKey("chunks.id"), nullable=False, index=True)
    page_number = Column(Integer, nullable=False)  # denormalized for the PDF viewer
    similarity_score = Column(Float, nullable=False)
    rank = Column(Integer, nullable=False)

    answer = relationship("Answer", back_populates="citations")
    chunk = relationship("Chunk")
