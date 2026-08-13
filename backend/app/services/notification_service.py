"""HR escalation resolution and the notify + email fan-out to linked employees."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import List, Tuple

from sqlalchemy.orm import Session

from app.models.answer import Answer
from app.models.escalation import Escalation
from app.models.notification import Notification
from app.models.query import Query
from app.models.user import User
from app.services.email_service import send_hr_resolution_email

logger = logging.getLogger(__name__)

_RESOLVED_MESSAGE = "Your previously unanswered question has been answered by HR."


def resolve_escalation(
    db: Session, escalation_id: uuid.UUID, hr_user_id: uuid.UUID, response_text: str
) -> Escalation:
    """Mark an escalation resolved, backfill linked answers, and notify each employee.

    Notifications are created here (synchronously, committed) because they are the
    source of truth; emails are sent afterwards as a best-effort side channel.
    """
    escalation = db.get(Escalation, escalation_id)
    if escalation is None:
        raise ValueError("Escalation not found")
    if escalation.status == "resolved":
        raise ValueError("Escalation is already resolved")

    now = datetime.now(timezone.utc)
    escalation.status = "resolved"
    escalation.hr_response_text = response_text
    escalation.resolved_by = hr_user_id
    escalation.resolved_at = now

    linked_queries = db.query(Query).filter(Query.escalation_id == escalation_id).all()
    # Remember one query per employee so the notification can surface their answer.
    user_to_query: dict = {}
    for query in linked_queries:
        user_to_query.setdefault(query.user_id, query.id)
        answer = db.query(Answer).filter(Answer.query_id == query.id).first()
        if answer is not None:
            answer.answer_text = response_text
            answer.insufficient_evidence = False
            answer.hr_resolved = True
            answer.hr_resolved_at = now

    # One notification per distinct employee, even if they asked more than once.
    for user_id, query_id in user_to_query.items():
        db.add(
            Notification(
                user_id=user_id,
                escalation_id=escalation_id,
                query_id=query_id,
                message=_RESOLVED_MESSAGE,
                is_read=False,
            )
        )

    db.commit()
    db.refresh(escalation)
    return escalation


def collect_resolution_emails(
    db: Session, escalation: Escalation
) -> List[Tuple[str, str, str]]:
    """Build ``(to_email, question, hr_answer)`` payloads, deduped per employee."""
    rows = (
        db.query(Query, User)
        .join(User, Query.user_id == User.id)
        .filter(Query.escalation_id == escalation.id)
        .all()
    )
    by_email: dict = {}
    for query, user in rows:
        by_email.setdefault(user.email, query.question_text)
    return [
        (email, question, escalation.hr_response_text or "")
        for email, question in by_email.items()
    ]


def send_resolution_emails(payloads: List[Tuple[str, str, str]]) -> None:
    """Send resolution emails, logging (not raising) on individual failures."""
    for to_email, question, answer in payloads:
        try:
            send_hr_resolution_email(to_email, question, answer)
        except Exception:
            logger.exception("Failed to send resolution email to %s", to_email)
