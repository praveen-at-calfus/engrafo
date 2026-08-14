"""Document ingestion: Markdown extraction, structure-based chunking, embed, store.

Chunking is structure-based: pymupdf4llm renders each PDF page to Markdown, we
split the whole document on its heading structure (LangChain's
``MarkdownHeaderTextSplitter``) so sections stay whole even across page breaks,
then cap each section to ``chunk_size_tokens`` with a recursive token splitter.
Each chunk is attributed to the page where its text begins (see ``_locate_page``).
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import List, Optional, Tuple

import pymupdf4llm
import tiktoken
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.chunk import Chunk
from app.models.document import Document
from app.services import pdf_service
from app.services.rag_service import embed_texts

_ENCODING_NAME = "cl100k_base"
# Split on the heading levels typical of policy PDFs; keep the heading line in the
# section body (strip_headers=False) so the first chunk of a section carries its
# own title as retrieval context, and so section text stays a page substring.
_HEADERS_TO_SPLIT_ON = [("#", "h1"), ("##", "h2"), ("###", "h3"), ("####", "h4")]
_splitter: Optional[RecursiveCharacterTextSplitter] = None
_header_splitter: Optional[MarkdownHeaderTextSplitter] = None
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


def _get_header_splitter() -> MarkdownHeaderTextSplitter:
    global _header_splitter
    if _header_splitter is None:
        _header_splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=_HEADERS_TO_SPLIT_ON, strip_headers=False
        )
    return _header_splitter


def count_tokens(text: str) -> int:
    """Token count under the same encoding the splitter sizes chunks with."""
    global _encoder
    if _encoder is None:
        _encoder = tiktoken.get_encoding(_ENCODING_NAME)
    return len(_encoder.encode(text))


def extract_markdown_pages(pdf_path: str) -> List[Tuple[int, str]]:
    """Return ``(page_number, markdown)`` for every page, page numbers 1-indexed."""
    pages = pymupdf4llm.to_markdown(pdf_path, page_chunks=True)
    return [(i + 1, (page.get("text") or "")) for i, page in enumerate(pages)]


def _concat_markdown(pages_md: List[Tuple[int, str]]) -> str:
    """Raw Markdown for the whole document, for the heading splitter to see."""
    return "\n\n".join((markdown or "") for _, markdown in pages_md)


def _normalized_index(pages_md: List[Tuple[int, str]]) -> Tuple[str, List[int]]:
    """A whitespace-collapsed view of the document plus a parallel page map.

    Returns ``(norm_text, page_of)`` where ``page_of[i]`` is the source page of
    ``norm_text[i]``. Page location searches this normalized text so a chunk that
    contains newlines/reflowed whitespace still matches (the raw Markdown does
    not), and every matched offset maps straight back to a page.
    """
    norm_chars: List[str] = []
    page_of: List[int] = []
    prev_space = False
    for page_number, markdown in pages_md:
        for char in (markdown or ""):
            if char.isspace():
                if prev_space:
                    continue
                norm_chars.append(" ")
                prev_space = True
            else:
                norm_chars.append(char)
                prev_space = False
            page_of.append(page_number)
        if not prev_space:  # page break collapses to a single space
            norm_chars.append(" ")
            page_of.append(page_number)
            prev_space = True
    return "".join(norm_chars), page_of


def _locate_page(
    norm_text: str, page_of: List[int], piece: str, cursor: int
) -> Tuple[int, int]:
    """Find where ``piece`` begins in the normalized text (searching forward from
    ``cursor``) and return ``(page_number, next_cursor)``. Falls back to the
    cursor's page when the piece can't be located, so a reflowed/spanning chunk
    still gets a sensible page."""
    needle = " ".join(piece.split())[:60]
    index = norm_text.find(needle, cursor) if needle else -1
    if index == -1 and needle:
        index = norm_text.find(needle)  # retry from the top (overlap can rewind)
    if index == -1:
        index = min(cursor, max(len(page_of) - 1, 0))
    if 0 <= index < len(page_of):
        page_number = page_of[index]
    else:
        page_number = page_of[-1] if page_of else 1
    return page_number, max(cursor, index + max(len(needle), 1))


def chunk_document(pages_md: List[Tuple[int, str]]) -> List[Tuple[int, str]]:
    """Structure-based chunks over the whole document.

    Sections are split on Markdown headings (so they may span page breaks), then
    capped to ``chunk_size_tokens``. Returns ``(page_number, chunk_text)`` records.
    """
    full_md = _concat_markdown(pages_md)
    if not full_md.strip():
        return []
    norm_text, page_of = _normalized_index(pages_md)

    records: List[Tuple[int, str]] = []
    cursor = 0
    for section in _get_header_splitter().split_text(full_md):
        for piece in _get_splitter().split_text(section.page_content):
            piece = piece.strip()
            if not piece:
                continue
            page_number, cursor = _locate_page(norm_text, page_of, piece, cursor)
            records.append((page_number, piece))
    return records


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

    # Structure-based chunks over the whole document (sections may span pages).
    records = chunk_document(extract_markdown_pages(storage_path))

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
                    token_count=count_tokens(chunk_text),
                    embedding=embedding,
                )
            )

    db.commit()
    db.refresh(document)
    return document
