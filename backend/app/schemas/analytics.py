"""HR analytics request and response schemas."""

from __future__ import annotations

from typing import Any, Dict, List

from pydantic import BaseModel, Field


class AnalyticsAskRequest(BaseModel):
    question: str = Field(min_length=1)


class AnalyticsAskResponse(BaseModel):
    answer: str
    tool_calls: List[str] = []


class AnalyticsSummary(BaseModel):
    top_topics: List[Dict[str, Any]]
    escalation_rate: Dict[str, Any]
    resolution_time: Dict[str, Any]
