"""Baseline schema.

This is the schema the app had when it still built its tables with
``Base.metadata.create_all`` at startup, before Alembic owned them. Databases
created in that era are stamped at a later revision and never run this; a fresh
database runs it and lands on exactly the same shape, with revisions 0002+
applying everything added since.

Revision ID: 0001
Revises:
Create Date: 2026-08-13
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.core.config import settings

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# The baseline predates the `manager` and `admin` roles (added in 0002).
_BASELINE_ROLES = ("employee", "hr")


def upgrade() -> None:
    # Chunk and question embeddings need pgvector before any table using it.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    dim = settings.embedding_dim

    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("hashed_password", sa.String(), nullable=False),
        sa.Column("role", sa.Enum(*_BASELINE_ROLES, name="user_role"), nullable=False),
        sa.Column("full_name", sa.String(), nullable=True),
        sa.Column("department", sa.String(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "documents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("storage_path", sa.String(), nullable=False),
        sa.Column("checksum", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("superseded_by_id", UUID(as_uuid=True), sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("uploaded_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "chunks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "document_id",
            UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("bbox", JSONB(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column("embedding", Vector(dim), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_chunks_document_id", "chunks", ["document_id"])
    op.create_index(
        "ix_chunks_embedding_hnsw",
        "chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    # queries and escalations reference each other, so the escalation_id foreign
    # key is added after both tables exist.
    op.create_table(
        "queries",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("question_embedding", Vector(dim), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("escalation_id", UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_queries_user_id", "queries", ["user_id"])
    op.create_index("ix_queries_escalation_id", "queries", ["escalation_id"])

    op.create_table(
        "escalations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("representative_query_id", UUID(as_uuid=True), nullable=False),
        sa.Column("canonical_question_embedding", Vector(dim), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("hr_response_text", sa.Text(), nullable=True),
        sa.Column("resolved_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_escalations_status", "escalations", ["status"])
    op.create_index(
        "ix_escalations_embedding_hnsw",
        "escalations",
        ["canonical_question_embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"canonical_question_embedding": "vector_cosine_ops"},
    )
    op.create_foreign_key(
        "fk_escalation_representative_query",
        "escalations", "queries", ["representative_query_id"], ["id"],
    )
    op.create_foreign_key(None, "queries", "escalations", ["escalation_id"], ["id"])

    op.create_table(
        "answers",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("query_id", UUID(as_uuid=True), sa.ForeignKey("queries.id"), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("insufficient_evidence", sa.Boolean(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("model_name", sa.String(), nullable=True),
        sa.Column("hr_resolved", sa.Boolean(), nullable=False),
        sa.Column("hr_resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_answers_query_id", "answers", ["query_id"], unique=True)

    op.create_table(
        "citations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("answer_id", UUID(as_uuid=True), sa.ForeignKey("answers.id"), nullable=False),
        sa.Column("chunk_id", UUID(as_uuid=True), sa.ForeignKey("chunks.id"), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
    )
    op.create_index("ix_citations_answer_id", "citations", ["answer_id"])
    op.create_index("ix_citations_chunk_id", "citations", ["chunk_id"])

    op.create_table(
        "notifications",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("escalation_id", UUID(as_uuid=True), sa.ForeignKey("escalations.id"), nullable=True),
        sa.Column("query_id", UUID(as_uuid=True), sa.ForeignKey("queries.id"), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index("ix_notifications_user_unread", "notifications", ["user_id", "is_read"])

    op.create_table(
        "query_topics",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "query_id", UUID(as_uuid=True), sa.ForeignKey("queries.id"), nullable=False, unique=True
        ),
        sa.Column("topic", sa.String(), nullable=False),
        sa.Column("tagged_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_query_topics_topic", "query_topics", ["topic"])


def downgrade() -> None:
    op.drop_table("query_topics")
    op.drop_table("notifications")
    op.drop_table("citations")
    op.drop_table("answers")
    # Break the queries <-> escalations cycle before dropping either side.
    op.drop_constraint("queries_escalation_id_fkey", "queries", type_="foreignkey")
    op.drop_table("escalations")
    op.drop_table("queries")
    op.drop_table("chunks")
    op.drop_table("documents")
    op.drop_table("users")
    sa.Enum(name="user_role").drop(op.get_bind(), checkfirst=True)
