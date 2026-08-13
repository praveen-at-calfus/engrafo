"""Best-effort scan for contradictions between a newly ingested document and
the rest of the active knowledge base.

Bounded by construction: only the new document's own chunks are compared
against others (not a full N-by-N corpus scan), and only the highest-similarity
candidate pairs are sent to the LLM.
"""

from __future__ import annotations

import logging
import uuid
from typing import List, Tuple

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.document_conflict import DocumentConflict

logger = logging.getLogger(__name__)

_CANDIDATES_PER_CHUNK = 3
_MAX_PAIRS_PER_INGEST = 10

_CONFLICT_SYSTEM_PROMPT = (
    "You compare two HR policy passages from different documents that cover the "
    "same topic. Decide whether they genuinely CONTRADICT each other (state "
    "different rules, numbers, or entitlements for the same situation) as "
    "opposed to simply being about the same topic without conflicting."
)


class ConflictJudgement(BaseModel):
    conflicting: bool
    explanation: str


_conflict_llm = None


def _get_conflict_llm():
    global _conflict_llm
    if _conflict_llm is None:
        llm = ChatOpenAI(
            model=settings.openai_chat_model, temperature=0, api_key=settings.openai_api_key
        )
        _conflict_llm = llm.with_structured_output(ConflictJudgement)
    return _conflict_llm


def _find_candidate_pairs(db: Session, document_id: uuid.UUID) -> List[Tuple[Chunk, Chunk, float]]:
    new_chunks = db.query(Chunk).filter(Chunk.document_id == document_id).all()
    pairs: List[Tuple[Chunk, Chunk, float]] = []
    for chunk in new_chunks:
        distance = Chunk.embedding.cosine_distance(chunk.embedding).label("distance")
        rows = (
            db.query(Chunk, distance)
            .join(Document, Chunk.document_id == Document.id)
            .filter(Document.is_active.is_(True), Chunk.document_id != document_id)
            .order_by(distance)
            .limit(_CANDIDATES_PER_CHUNK)
            .all()
        )
        for other_chunk, dist in rows:
            similarity = 1.0 - dist
            if similarity >= settings.conflict_similarity_floor:
                pairs.append((chunk, other_chunk, similarity))
    pairs.sort(key=lambda pair: pair[2], reverse=True)
    return pairs[:_MAX_PAIRS_PER_INGEST]


def scan_for_conflicts(db: Session, document_id: uuid.UUID) -> int:
    """Run the scan and persist any confirmed conflicts. Returns count created."""
    pairs = _find_candidate_pairs(db, document_id)
    created = 0
    for chunk_a, chunk_b, similarity in pairs:
        human = f"PASSAGE A:\n{chunk_a.text}\n\nPASSAGE B:\n{chunk_b.text}"
        judgement = _get_conflict_llm().invoke(
            [SystemMessage(content=_CONFLICT_SYSTEM_PROMPT), HumanMessage(content=human)]
        )
        if judgement.conflicting:
            db.add(
                DocumentConflict(
                    document_a_id=chunk_a.document_id,
                    document_b_id=chunk_b.document_id,
                    chunk_a_id=chunk_a.id,
                    chunk_b_id=chunk_b.id,
                    similarity=similarity,
                    explanation=judgement.explanation,
                    status="open",
                )
            )
            created += 1
    db.commit()
    return created


def scan_for_conflicts_background(document_id: uuid.UUID) -> None:
    """Entry point for a FastAPI BackgroundTasks call: owns its own session."""
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        created = scan_for_conflicts(db, document_id)
        if created:
            logger.info("document %s: found %d new conflict(s)", document_id, created)
    except Exception:
        logger.exception("conflict scan failed for document %s", document_id)
        db.rollback()
    finally:
        db.close()
