"""Employee question-answering endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.document import Document
from app.models.user import User
from app.schemas.chat import AskRequest, AskResponse, CitationOut
from app.services import rag_service

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/ask", response_model=AskResponse)
def ask(
    payload: AskRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AskResponse:
    result = rag_service.answer_query(db, current_user, payload.question)

    citations = []
    for citation in result.citations:
        document = db.get(Document, citation.chunk.document_id)
        citations.append(
            CitationOut(
                chunk_id=citation.chunk_id,
                document_id=citation.chunk.document_id,
                document_title=document.title if document else "Document",
                page_number=citation.page_number,
                similarity_score=citation.similarity_score,
                rank=citation.rank,
            )
        )
    citations.sort(key=lambda c: c.rank)

    return AskResponse(
        query_id=result.query.id,
        answer_text=result.answer.answer_text,
        insufficient_evidence=result.answer.insufficient_evidence,
        escalation_id=result.escalation.id if result.escalation else None,
        citations=citations,
    )
