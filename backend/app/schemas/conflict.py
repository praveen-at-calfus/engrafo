"""Document conflict response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ConflictOut(BaseModel):
    id: uuid.UUID
    document_a_title: str
    document_b_title: str
    chunk_a_text: str
    chunk_b_text: str
    chunk_a_page: int
    chunk_b_page: int
    similarity: float
    explanation: str
    status: str
    created_at: datetime
    resolved_at: Optional[datetime] = None
