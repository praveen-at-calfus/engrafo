"""HR escalation queue: list open escalations and resolve them."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.db.session import get_db
from app.models.escalation import Escalation
from app.models.query import Query
from app.models.user import User
from app.schemas.escalation import EscalationOut, ResolveEscalationRequest
from app.services import notification_service

router = APIRouter(prefix="/escalations", tags=["escalations"])


def _linked_count(db: Session, escalation_id: uuid.UUID) -> int:
    return (
        db.query(func.count(Query.id)).filter(Query.escalation_id == escalation_id).scalar() or 0
    )


def _representative_question(db: Session, escalation: Escalation) -> str:
    query = db.get(Query, escalation.representative_query_id)
    return query.question_text if query else ""


@router.get("", response_model=List[EscalationOut])
def list_escalations(
    status_filter: str = "open",
    db: Session = Depends(get_db),
    _hr: User = Depends(require_role("hr", "admin")),
) -> List[EscalationOut]:
    query = db.query(Escalation)
    if status_filter in ("open", "resolved"):
        query = query.filter(Escalation.status == status_filter)
    escalations = query.order_by(Escalation.created_at.desc()).all()
    return [
        EscalationOut(
            id=escalation.id,
            representative_question=_representative_question(db, escalation),
            status=escalation.status,
            linked_query_count=_linked_count(db, escalation.id),
            created_at=escalation.created_at,
            resolved_at=escalation.resolved_at,
            hr_response_text=escalation.hr_response_text,
        )
        for escalation in escalations
    ]


@router.post("/{escalation_id}/resolve", response_model=EscalationOut)
def resolve_escalation(
    escalation_id: uuid.UUID,
    payload: ResolveEscalationRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    hr_user: User = Depends(require_role("hr", "admin")),
) -> EscalationOut:
    try:
        escalation = notification_service.resolve_escalation(
            db, escalation_id, hr_user.id, payload.hr_response_text
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    # In-app notifications are already committed; email is best-effort afterwards.
    payloads = notification_service.collect_resolution_emails(db, escalation)
    background_tasks.add_task(notification_service.send_resolution_emails, payloads)

    return EscalationOut(
        id=escalation.id,
        representative_question=_representative_question(db, escalation),
        status=escalation.status,
        linked_query_count=_linked_count(db, escalation.id),
        created_at=escalation.created_at,
        resolved_at=escalation.resolved_at,
        hr_response_text=escalation.hr_response_text,
    )
