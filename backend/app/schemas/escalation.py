"""Escalation (HR queue) request and response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class EscalationOut(BaseModel):
    id: uuid.UUID
    representative_question: str
    status: str
    linked_query_count: int
    created_at: datetime
    resolved_at: Optional[datetime] = None
    hr_response_text: Optional[str] = None


class ResolveEscalationRequest(BaseModel):
    hr_response_text: str = Field(min_length=1)
