"""Document lifecycle: version chains, archiving, and version comparison."""

from __future__ import annotations

import re
import uuid
from typing import List, Literal, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.core.config import settings
from app.models.chunk import Chunk
from app.models.document import Document

_COMPARISON_SYSTEM_PROMPT = (
    "You compare two versions of the same HR policy document. OLD is the version "
    "being replaced, NEW is the current version. List only what actually changed "
    "between them — additions, removals, or modified terms. Do not invent changes "
    "that aren't supported by the text."
)


class PolicyChange(BaseModel):
    change_type: Literal["added", "removed", "modified"]
    summary: str


class PolicyComparison(BaseModel):
    overview: str
    changes: List[PolicyChange]


_comparison_llm = None


def _get_comparison_llm():
    global _comparison_llm
    if _comparison_llm is None:
        llm = ChatOpenAI(
            model=settings.openai_chat_model, temperature=0, api_key=settings.openai_api_key
        )
        _comparison_llm = llm.with_structured_output(PolicyComparison)
    return _comparison_llm


def get_version_chain(db: Session, document_id: uuid.UUID) -> List[Document]:
    """All versions of a document, oldest first, walking superseded_by_id both ways."""
    current = db.get(Document, document_id)
    if current is None:
        return []

    chain = [current]
    node = current
    while True:
        predecessor = db.query(Document).filter(Document.superseded_by_id == node.id).first()
        if predecessor is None:
            break
        chain.insert(0, predecessor)
        node = predecessor

    node = current
    while node.superseded_by_id is not None:
        successor = db.get(Document, node.superseded_by_id)
        if successor is None:
            break
        chain.append(successor)
        node = successor
    return chain


def _document_text(db: Session, document_id: uuid.UUID) -> str:
    chunks = (
        db.query(Chunk)
        .filter(Chunk.document_id == document_id)
        .order_by(Chunk.page_number, Chunk.chunk_index)
        .all()
    )
    return "\n\n".join(f"(page {c.page_number}) {c.text}" for c in chunks)


def compare_versions(db: Session, old_id: uuid.UUID, new_id: uuid.UUID) -> PolicyComparison:
    old_text = _document_text(db, old_id)
    new_text = _document_text(db, new_id)
    human = f"OLD:\n{old_text}\n\nNEW:\n{new_text}"
    return _get_comparison_llm().invoke(
        [SystemMessage(content=_COMPARISON_SYSTEM_PROMPT), HumanMessage(content=human)]
    )


_TITLE_STOPWORDS = {"policy", "policies", "ver", "the", "and", "for"}


def _extract_words(text: str) -> set:
    return set(re.findall(r"[a-z]+", text.lower()))


def find_multiversion_document_matching(db: Session, question: str) -> Optional[Document]:
    """A versioned, currently-active document whose title words appear in the question."""
    question_words = _extract_words(question)
    candidates = db.query(Document).filter(Document.is_active.is_(True), Document.version > 1).all()
    for doc in candidates:
        title_words = _extract_words(doc.title) - _TITLE_STOPWORDS
        if title_words & question_words:
            return doc
    return None


def archive_document(db: Session, document_id: uuid.UUID) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise ValueError("Document not found")
    if not document.is_active:
        raise ValueError("Document is already inactive")
    document.is_active = False
    document.archived_at = func.now()
    db.commit()
    db.refresh(document)
    return document
