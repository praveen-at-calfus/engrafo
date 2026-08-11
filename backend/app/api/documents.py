"""HR document upload and listing."""

from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.db.session import get_db
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.user import User
from app.schemas.document import DocumentOut
from app.services import ingestion_service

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
    )


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def upload_document(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    replaces_document_id: Optional[uuid.UUID] = Form(None),
    db: Session = Depends(get_db),
    hr_user: User = Depends(require_role("hr")),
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
    )
    return _to_out(db, document)


@router.get("", response_model=List[DocumentOut])
def list_documents(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    _hr: User = Depends(require_role("hr")),
) -> List[DocumentOut]:
    query = db.query(Document)
    if not include_inactive:
        query = query.filter(Document.is_active.is_(True))
    documents = query.order_by(Document.uploaded_at.desc()).all()
    return [_to_out(db, document) for document in documents]
