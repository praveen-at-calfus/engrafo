"""Notification response schema."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    message: str
    is_read: bool
    escalation_id: Optional[uuid.UUID] = None
    query_id: Optional[uuid.UUID] = None
    created_at: datetime
    # Populated for HR-resolution notifications so the employee sees the answer.
    question_text: Optional[str] = None
    answer_text: Optional[str] = None
