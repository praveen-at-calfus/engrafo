"""HR document upload and listing."""

from __future__ import annotations

import uuid
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.db.session import get_db
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.user import User
from app.schemas.document import (
    CompareVersionsRequest,
    CompareVersionsResponse,
    DocumentOut,
)
from app.services import conflict_service, document_service, ingestion_service

router = APIRouter(prefix="/documents", tags=["documents"])


def _to_out(db: Session, document: Document) -> DocumentOut:
    chunk_count = (
        db.query(func.count(Chunk.id)).filter(Chunk.document_id == document.id).scalar() or 0
    )
    page_count = (
        db.query(func.count(func.distinct(Chunk.page_number)))
        .filter(Chunk.document_id == document.id)
        .scalar()
        or 0
    )
    return DocumentOut(
        id=document.id,
        title=document.title,
        filename=document.filename,
        version=document.version,
        is_active=document.is_active,
        page_count=page_count,
        chunk_count=chunk_count,
        uploaded_at=document.uploaded_at,
        effective_date=document.effective_date,
        archived_at=document.archived_at,
        superseded_by_id=document.superseded_by_id,
    )


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    replaces_document_id: Optional[uuid.UUID] = Form(None),
    effective_date: Optional[date] = Form(None),
    db: Session = Depends(get_db),
    hr_user: User = Depends(require_role("hr", "admin")),
) -> DocumentOut:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only PDF files are supported"
        )
    file_bytes = file.file.read()
    if not file_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file")

    document = ingestion_service.ingest_document(
        db=db,
        file_bytes=file_bytes,
        filename=file.filename,
        title=title or file.filename,
        uploaded_by=hr_user.id,
        replaces_document_id=replaces_document_id,
        effective_date=effective_date,
    )
    background_tasks.add_task(conflict_service.scan_for_conflicts_background, document.id)
    return _to_out(db, document)


@router.get("", response_model=List[DocumentOut])
def list_documents(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    _hr: User = Depends(require_role("hr", "admin")),
) -> List[DocumentOut]:
    query = db.query(Document)
    if not include_inactive:
        query = query.filter(Document.is_active.is_(True))
    documents = query.order_by(Document.uploaded_at.desc()).all()
    return [_to_out(db, document) for document in documents]


@router.get("/{document_id}/versions", response_model=List[DocumentOut])
def version_chain(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    _hr: User = Depends(require_role("hr", "admin")),
) -> List[DocumentOut]:
    chain = document_service.get_version_chain(db, document_id)
    if not chain:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return [_to_out(db, document) for document in chain]


@router.post("/compare", response_model=CompareVersionsResponse)
def compare_versions(
    payload: CompareVersionsRequest,
    db: Session = Depends(get_db),
    _hr: User = Depends(require_role("hr", "admin")),
) -> CompareVersionsResponse:
    comparison = document_service.compare_versions(
        db, payload.old_document_id, payload.new_document_id
    )
    return CompareVersionsResponse(
        overview=comparison.overview,
        changes=[c.model_dump() for c in comparison.changes],
    )


@router.post("/{document_id}/archive", response_model=DocumentOut)
def archive_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    _hr: User = Depends(require_role("hr", "admin")),
) -> DocumentOut:
    try:
        document = document_service.archive_document(db, document_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return _to_out(db, document)
