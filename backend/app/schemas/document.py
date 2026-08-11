"""Document response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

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
