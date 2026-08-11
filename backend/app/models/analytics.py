"""Topic label attached to a query, powering the HR analytics chatbot.

Kept in its own table so tagging is additive and requires no change to ``Query``.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.db.base import Base


class QueryTopic(Base):
    __tablename__ = "query_topics"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    query_id = Column(UUID(as_uuid=True), ForeignKey("queries.id"), unique=True, nullable=False)
    topic = Column(String, nullable=False, index=True)
    tagged_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
