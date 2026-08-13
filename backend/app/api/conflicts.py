"""HR/Admin view onto detected cross-document policy conflicts."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.db.session import get_db
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.document_conflict import DocumentConflict
from app.models.user import User
from app.schemas.conflict import ConflictOut

router = APIRouter(prefix="/conflicts", tags=["conflicts"])


def _to_out(db: Session, conflict: DocumentConflict) -> ConflictOut:
    doc_a = db.get(Document, conflict.document_a_id)
    doc_b = db.get(Document, conflict.document_b_id)
    chunk_a = db.get(Chunk, conflict.chunk_a_id)
    chunk_b = db.get(Chunk, conflict.chunk_b_id)
    return ConflictOut(
        id=conflict.id,
        document_a_title=doc_a.title if doc_a else "Document",
        document_b_title=doc_b.title if doc_b else "Document",
        chunk_a_text=chunk_a.text if chunk_a else "",
        chunk_b_text=chunk_b.text if chunk_b else "",
        chunk_a_page=chunk_a.page_number if chunk_a else 0,
        chunk_b_page=chunk_b.page_number if chunk_b else 0,
        similarity=conflict.similarity,
        explanation=conflict.explanation,
        status=conflict.status,
        created_at=conflict.created_at,
        resolved_at=conflict.resolved_at,
    )


@router.get("", response_model=List[ConflictOut])
def list_conflicts(
    status_filter: str = "open",
    db: Session = Depends(get_db),
    _hr: User = Depends(require_role("hr", "admin")),
) -> List[ConflictOut]:
    query = db.query(DocumentConflict)
    if status_filter in ("open", "resolved"):
        query = query.filter(DocumentConflict.status == status_filter)
    conflicts = query.order_by(DocumentConflict.created_at.desc()).all()
    return [_to_out(db, conflict) for conflict in conflicts]


@router.post("/{conflict_id}/resolve", response_model=ConflictOut)
def resolve_conflict(
    conflict_id: uuid.UUID,
    db: Session = Depends(get_db),
    hr_user: User = Depends(require_role("hr", "admin")),
) -> ConflictOut:
    conflict = db.get(DocumentConflict, conflict_id)
    if conflict is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conflict not found")
    conflict.status = "resolved"
    conflict.resolved_at = datetime.now(timezone.utc)
    conflict.resolved_by = hr_user.id
    db.commit()
    db.refresh(conflict)
    return _to_out(db, conflict)
