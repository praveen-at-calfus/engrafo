"""Document ingestion: extract text per page, chunk, capture bboxes, embed, store."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import List, Optional, Tuple

import fitz  # PyMuPDF
import tiktoken
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.chunk import Chunk
from app.models.document import Document
from app.services import pdf_service
from app.services.rag_service import embed_texts

_ENCODING_NAME = "cl100k_base"
_splitter: Optional[RecursiveCharacterTextSplitter] = None
_encoder = None


def _get_splitter() -> RecursiveCharacterTextSplitter:
    global _splitter
    if _splitter is None:
        _splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
            encoding_name=_ENCODING_NAME,
            chunk_size=settings.chunk_size_tokens,
            chunk_overlap=settings.chunk_overlap_tokens,
        )
    return _splitter


def _count_tokens(text: str) -> int:
    global _encoder
    if _encoder is None:
        _encoder = tiktoken.get_encoding(_ENCODING_NAME)
    return len(_encoder.encode(text))


def extract_pages(pdf_path: str) -> List[Tuple[int, str]]:
    """Return ``(page_number, text)`` for every page, page numbers 1-indexed."""
    doc = fitz.open(pdf_path)
    try:
        return [(i + 1, doc[i].get_text()) for i in range(doc.page_count)]
    finally:
        doc.close()


def chunk_page_text(page_number: int, text: str) -> List[str]:
    """Split one page's text into chunks (each chunk stays on a single page)."""
    text = text.strip()
    if not text:
        return []
    return [chunk for chunk in _get_splitter().split_text(text) if chunk.strip()]


def ingest_document(
    db: Session,
    file_bytes: bytes,
    filename: str,
    title: str,
    uploaded_by: uuid.UUID,
    replaces_document_id: Optional[uuid.UUID] = None,
    effective_date: Optional[datetime] = None,
) -> Document:
    """Persist a PDF, chunk + embed it, and (optionally) retire the version it replaces."""
    settings.ensure_storage_dirs()

    document_id = uuid.uuid4()
    storage_path = str(settings.pdf_dir / f"{document_id}.pdf")
    with open(storage_path, "wb") as handle:
        handle.write(file_bytes)

    document = Document(
        id=document_id,
        title=title,
        filename=filename,
        storage_path=storage_path,
        checksum=hashlib.sha256(file_bytes).hexdigest(),
        version=1,
        is_active=True,
        uploaded_by=uploaded_by,
        **({"effective_date": effective_date} if effective_date else {}),
    )
    db.add(document)
    db.flush()  # the new row must exist before old.superseded_by_id can reference it

    if replaces_document_id is not None:
        old = db.get(Document, replaces_document_id)
        if old is not None:
            old.is_active = False
            old.superseded_by_id = document_id
            document.version = old.version + 1

    # Flatten pages into (page_number, chunk_text) records.
    records: List[Tuple[int, str]] = []
    for page_number, page_text in extract_pages(storage_path):
        for chunk_text in chunk_page_text(page_number, page_text):
            records.append((page_number, chunk_text))

    if records:
        embeddings = embed_texts([text for _, text in records])
        for index, ((page_number, chunk_text), embedding) in enumerate(zip(records, embeddings)):
            bbox = pdf_service.extract_chunk_bbox(storage_path, page_number, chunk_text)
            db.add(
                Chunk(
                    document_id=document_id,
                    chunk_index=index,
                    page_number=page_number,
                    bbox=bbox,
                    text=chunk_text,
                    token_count=_count_tokens(chunk_text),
                    embedding=embedding,
                )
            )

    db.commit()
    db.refresh(document)
    return document
