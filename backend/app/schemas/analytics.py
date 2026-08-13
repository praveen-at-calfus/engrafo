"""HR analytics request and response schemas."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class AnalyticsAskRequest(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: Optional[uuid.UUID] = None


class AnalyticsAskResponse(BaseModel):
    answer: str
    tool_calls: List[str] = []
    conversation_id: uuid.UUID


class AnalyticsSummary(BaseModel):
    top_topics: List[Dict[str, Any]]
    escalation_rate: Dict[str, Any]
    resolution_time: Dict[str, Any]
