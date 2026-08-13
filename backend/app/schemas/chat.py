"""Chat / RAG request and response schemas."""

from __future__ import annotations

import uuid
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: Optional[uuid.UUID] = None


class RateAnswerRequest(BaseModel):
    rating: Literal["up", "down"]
    comment: Optional[str] = None


class CitationOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_number: int
    similarity_score: float
    rank: int


class AskResponse(BaseModel):
    query_id: uuid.UUID
    conversation_id: uuid.UUID
    answer_text: str
    insufficient_evidence: bool
    escalation_id: Optional[uuid.UUID] = None
    citations: List[CitationOut] = []
