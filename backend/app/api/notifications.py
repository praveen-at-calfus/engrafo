"""Employee/HR in-app notifications surfaced on login and refresh."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.answer import Answer
from app.models.notification import Notification
from app.models.query import Query
from app.models.user import User
from app.schemas.notification import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/unread", response_model=List[NotificationOut])
def unread_notifications(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> List[NotificationOut]:
    notifications = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .order_by(Notification.created_at.desc())
        .all()
    )
    results = []
    for note in notifications:
        question_text = answer_text = None
        if note.query_id is not None:
            query = db.get(Query, note.query_id)
            if query is not None:
                question_text = query.question_text
                answer = db.query(Answer).filter(Answer.query_id == query.id).first()
                answer_text = answer.answer_text if answer is not None else None
        results.append(
            NotificationOut(
                id=note.id,
                message=note.message,
                is_read=note.is_read,
                escalation_id=note.escalation_id,
                query_id=note.query_id,
                created_at=note.created_at,
                question_text=question_text,
                answer_text=answer_text,
            )
        )
    return results


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(
    notification_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    notification = db.get(Notification, notification_id)
    if notification is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    if notification.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your notification")
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
