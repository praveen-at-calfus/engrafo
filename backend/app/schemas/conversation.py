"""Conversation (chat thread) request and response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ConversationOut(BaseModel):
    id: uuid.UUID
    kind: str
    title: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConversationMessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    extra: Optional[dict] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CreateConversationRequest(BaseModel):
    kind: Literal["assistant", "analytics"]
    title: Optional[str] = None


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
