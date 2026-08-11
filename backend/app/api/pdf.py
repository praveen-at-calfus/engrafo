"""Serves cached, highlighted PDF pages for a citation (auth-gated)."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.user import User
from app.services import pdf_service

router = APIRouter(prefix="/pdf", tags=["pdf"])


@router.get("/highlight/{document_id}/{chunk_id}")
def get_highlighted_page(
    document_id: uuid.UUID,
    chunk_id: uuid.UUID,
    crop: bool = True,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> Response:
    chunk = db.get(Chunk, chunk_id)
    document = db.get(Document, document_id)
    if chunk is None or document is None or chunk.document_id != document_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Citation not found")

    png_path = pdf_service.render_highlighted_page(
        str(document_id), str(chunk_id), document.storage_path, chunk.page_number, chunk.bbox
    )
    if crop and chunk.bbox:
        data = pdf_service.crop_to_highlight(
            png_path, document.storage_path, chunk.page_number, chunk.bbox
        )
    else:
        data = Path(png_path).read_bytes()
    return Response(content=data, media_type="image/png")
