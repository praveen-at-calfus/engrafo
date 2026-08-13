"""User profile fields, document lifecycle, answer rating, chunk lexical
search, conflict detection, and evaluation tables.

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-13
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("join_date", sa.Date(), nullable=True))
    op.add_column("users", sa.Column("employment_type", sa.String(), nullable=True))
    op.add_column("users", sa.Column("work_location", sa.String(), nullable=True))
    op.add_column("users", sa.Column("level", sa.String(), nullable=True))

    op.add_column(
        "documents",
        sa.Column(
            "effective_date",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.add_column("documents", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("answers", sa.Column("rating", sa.String(), nullable=True))
    op.add_column("answers", sa.Column("rating_comment", sa.Text(), nullable=True))
    op.add_column("answers", sa.Column("rated_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column(
        "chunks",
        sa.Column(
            "text_search",
            TSVECTOR(),
            sa.Computed("to_tsvector('english', text)", persisted=True),
            nullable=True,
        ),
    )
    op.create_index("ix_chunks_text_search", "chunks", ["text_search"], postgresql_using="gin")

    op.create_table(
        "document_conflicts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("document_a_id", UUID(as_uuid=True), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("document_b_id", UUID(as_uuid=True), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("chunk_a_id", UUID(as_uuid=True), sa.ForeignKey("chunks.id"), nullable=False),
        sa.Column("chunk_b_id", UUID(as_uuid=True), sa.ForeignKey("chunks.id"), nullable=False),
        sa.Column("similarity", sa.Float(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_document_conflicts_status", "document_conflicts", ["status"])

    op.create_table(
        "eval_golden_questions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("expected_answer", sa.Text(), nullable=True),
        sa.Column("expected_document_id", UUID(as_uuid=True), sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("expected_chunk_ids", ARRAY(UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("source", sa.String(), nullable=False, server_default="curated"),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "eval_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("run_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("retrieval_metrics", JSONB(), nullable=False, server_default="{}"),
        sa.Column("generation_metrics", JSONB(), nullable=False, server_default="{}"),
        sa.Column("golden_set_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("triggered_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("eval_runs")
    op.drop_table("eval_golden_questions")
    op.drop_index("ix_document_conflicts_status", table_name="document_conflicts")
    op.drop_table("document_conflicts")
    op.drop_index("ix_chunks_text_search", table_name="chunks")
    op.drop_column("chunks", "text_search")
    op.drop_column("answers", "rated_at")
    op.drop_column("answers", "rating_comment")
    op.drop_column("answers", "rating")
    op.drop_column("documents", "archived_at")
    op.drop_column("documents", "effective_date")
    op.drop_column("users", "level")
    op.drop_column("users", "work_location")
    op.drop_column("users", "employment_type")
    op.drop_column("users", "join_date")
