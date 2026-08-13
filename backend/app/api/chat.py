"""Employee question-answering endpoint."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.answer import Answer
from app.models.document import Document
from app.models.query import Query
from app.models.user import User
from app.schemas.chat import AskRequest, AskResponse, CitationOut, RateAnswerRequest
from app.services import conversation_service, eval_service, rag_service

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/ask", response_model=AskResponse)
def ask(
    payload: AskRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AskResponse:
    conversation = conversation_service.get_or_create_conversation(
        db, current_user, "assistant", payload.conversation_id
    )
    history = conversation_service.get_recent_messages(db, conversation)
    result = rag_service.answer_query(db, current_user, payload.question, history)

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

    # Persist the turn to the user's conversation history (separate from the
    # queries/answers analytics store). Store citations as JSON-safe dicts.
    conversation_service.append_message(db, conversation, "user", payload.question)
    conversation_service.append_message(
        db,
        conversation,
        "assistant",
        result.answer.answer_text,
        extra={
            "query_id": str(result.query.id),
            "citations": [c.model_dump(mode="json") for c in citations],
            "escalated": bool(result.escalation),
        },
    )
    db.commit()

    return AskResponse(
        query_id=result.query.id,
        conversation_id=conversation.id,
        answer_text=result.answer.answer_text,
        insufficient_evidence=result.answer.insufficient_evidence,
        escalation_id=result.escalation.id if result.escalation else None,
        citations=citations,
    )


@router.post("/{query_id}/rate", status_code=status.HTTP_204_NO_CONTENT)
def rate_answer(
    query_id: uuid.UUID,
    payload: RateAnswerRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.get(Query, query_id)
    if query is None or query.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Query not found")
    answer = db.query(Answer).filter(Answer.query_id == query_id).first()
    if answer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Answer not found")

    answer.rating = payload.rating
    answer.rating_comment = payload.comment
    answer.rated_at = datetime.now(timezone.utc)
    db.commit()

    if payload.rating == "up":
        eval_service.promote_to_golden_set(db, query_id, current_user.id)
