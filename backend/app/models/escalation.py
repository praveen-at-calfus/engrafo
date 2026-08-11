"""An open HR question raised when the RAG engine cannot answer confidently.

Multiple employee queries can link to one escalation (see ``Query.escalation_id``),
so HR answers a recurring question once and every linked employee is notified.
"""

from __future__ import annotations

import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.config import settings
from app.db.base import Base

ESCALATION_STATUSES = ("open", "resolved")


class Escalation(Base):
    __tablename__ = "escalations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # use_alter breaks the queries <-> escalations FK cycle at create_all time.
    representative_query_id = Column(
        UUID(as_uuid=True),
        ForeignKey("queries.id", use_alter=True, name="fk_escalation_representative_query"),
        nullable=False,
    )
    canonical_question_embedding = Column(Vector(settings.embedding_dim), nullable=False)
    status = Column(String, nullable=False, default="open", index=True)
    hr_response_text = Column(Text, nullable=True)
    resolved_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    linked_queries = relationship(
        "Query",
        back_populates="escalation",
        foreign_keys="Query.escalation_id",
    )

    __table_args__ = (
        Index(
            "ix_escalations_embedding_hnsw",
            "canonical_question_embedding",
            postgresql_using="hnsw",
            postgresql_ops={"canonical_question_embedding": "vector_cosine_ops"},
        ),
    )
