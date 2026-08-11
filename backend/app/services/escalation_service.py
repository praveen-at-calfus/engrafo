"""Escalation de-duplication: link near-identical questions to one open escalation."""

from __future__ import annotations

import logging
from typing import List, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.escalation import Escalation
from app.models.query import Query

logger = logging.getLogger(__name__)


def find_similar_open_escalation(
    db: Session,
    q_emb: List[float],
    threshold: Optional[float] = None,
    limit: Optional[int] = None,
) -> Optional[Escalation]:
    """Return the closest OPEN escalation above ``threshold`` similarity, else None."""
    threshold = settings.escalation_dedup_threshold if threshold is None else threshold
    limit = settings.escalation_dedup_candidates if limit is None else limit

    distance = Escalation.canonical_question_embedding.cosine_distance(q_emb).label("distance")
    candidates = (
        db.query(Escalation, distance)
        .filter(Escalation.status == "open")
        .order_by(distance)
        .limit(limit)
        .all()
    )

    for escalation, dist in candidates:
        similarity = 1.0 - dist
        # Log every candidate score (even below threshold) for later tuning.
        logger.info(
            "escalation dedup candidate id=%s similarity=%.4f threshold=%.2f",
            escalation.id,
            similarity,
            threshold,
        )
        if similarity >= threshold:
            return escalation
    return None


def link_or_create_escalation(db: Session, query: Query, q_emb: List[float]) -> Escalation:
    """Link ``query`` to a matching open escalation, or create a new one.

    Assumes ``query`` has already been flushed so ``query.id`` is available.
    """
    existing = find_similar_open_escalation(db, q_emb)
    if existing is not None:
        return existing

    escalation = Escalation(
        representative_query_id=query.id,
        canonical_question_embedding=q_emb,
        status="open",
    )
    db.add(escalation)
    db.flush()
    return escalation
