"""Document response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    filename: str
    version: int
    is_active: bool
    page_count: int
    chunk_count: int
    uploaded_at: datetime
    effective_date: datetime
    archived_at: Optional[datetime] = None
    superseded_by_id: Optional[uuid.UUID] = None


class CompareVersionsRequest(BaseModel):
    old_document_id: uuid.UUID
    new_document_id: uuid.UUID


class PolicyChangeOut(BaseModel):
    change_type: Literal["added", "removed", "modified"]
    summary: str


class CompareVersionsResponse(BaseModel):
    overview: str
    changes: List[PolicyChangeOut]
