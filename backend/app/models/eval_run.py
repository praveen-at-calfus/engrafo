"""Golden Q&A examples and persisted evaluation runs, for the Admin dashboard."""

from __future__ import annotations

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.sql import func

from app.db.base import Base

GOLDEN_QUESTION_SOURCES = ("curated", "feedback")


class EvalGoldenQuestion(Base):
    __tablename__ = "eval_golden_questions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    question_text = Column(Text, nullable=False)
    expected_answer = Column(Text, nullable=True)
    expected_document_id = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=True)
    expected_chunk_ids = Column(ARRAY(UUID(as_uuid=True)), nullable=False, default=list)
    source = Column(String, nullable=False, default="curated")
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    retrieval_metrics = Column(JSONB, nullable=False, default=dict)
    generation_metrics = Column(JSONB, nullable=False, default=dict)
    golden_set_size = Column(Integer, nullable=False, default=0)
    sample_size = Column(Integer, nullable=False, default=0)
    triggered_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
