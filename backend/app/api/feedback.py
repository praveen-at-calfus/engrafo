"""HR/Admin view onto employee feedback on HR's escalation answers.

When HR resolves an escalation, each linked employee's answer is backfilled with
HR's response (``Answer.hr_resolved``). Employees can then rate that HR answer
helpful / not helpful and optionally leave a comment (the same rating pipeline as
``/chat/{query_id}/rate``). This endpoint surfaces those ratings so HR can see how
their answers to escalations landed."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.db.session import get_db
from app.models.answer import Answer
from app.models.escalation import Escalation
from app.models.query import Query
from app.models.user import User

router = APIRouter(prefix="/feedback", tags=["feedback"])


class HRAnswerFeedbackOut(BaseModel):
    query_id: uuid.UUID
    question_text: str
    answer_text: str  # HR's response, backfilled onto the answer at resolution
    responder_name: Optional[str] = None  # the HR user who resolved the escalation
    rating: Optional[str] = None  # "up" | "down" | None (awaiting feedback)
    rating_comment: Optional[str] = None
    rated_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None


@router.get("/hr-answers", response_model=List[HRAnswerFeedbackOut])
def hr_answer_feedback(
    db: Session = Depends(get_db), _hr: User = Depends(require_role("hr", "admin"))
) -> List[HRAnswerFeedbackOut]:
    """HR-answered escalations and the feedback each employee left, if any.

    One row per linked employee (each has their own answer row), rated answers
    first (most recent first), then answers still awaiting a response.
    """
    rows = (
        db.query(Query, Answer)
        .join(Answer, Answer.query_id == Query.id)
        .filter(Answer.hr_resolved.is_(True))
        .order_by(
            Answer.rated_at.desc().nullslast(),
            Answer.hr_resolved_at.desc().nullslast(),
        )
        .all()
    )

    # Resolve HR responder names once per escalation to avoid a per-row lookup.
    resolver_names: dict = {}

    def _responder_name(escalation_id: Optional[uuid.UUID]) -> Optional[str]:
        if escalation_id is None:
            return None
        if escalation_id not in resolver_names:
            name = None
            escalation = db.get(Escalation, escalation_id)
            if escalation is not None and escalation.resolved_by is not None:
                responder = db.get(User, escalation.resolved_by)
                if responder is not None:
                    name = responder.full_name or responder.email
            resolver_names[escalation_id] = name
        return resolver_names[escalation_id]

    return [
        HRAnswerFeedbackOut(
            query_id=query.id,
            question_text=query.question_text,
            answer_text=answer.answer_text,
            responder_name=_responder_name(query.escalation_id),
            rating=answer.rating,
            rating_comment=answer.rating_comment,
            rated_at=answer.rated_at,
            resolved_at=answer.hr_resolved_at,
        )
        for query, answer in rows
    ]
