"""Grounded RAG answer pipeline.

Also owns the OpenAI embedding helpers (``embed_query`` / ``embed_texts``) so the
whole app embeds text through one configured client.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.answer import Answer
from app.models.chunk import Chunk
from app.models.citation import Citation
from app.models.document import Document
from app.models.query import Query
from app.models.user import User
from app.services.escalation_service import link_or_create_escalation

logger = logging.getLogger(__name__)

_ESCALATION_ANSWER_STUB = (
    "I couldn't find this in the current HR documents, so your question has been "
    "forwarded to HR. We'll notify you as soon as they respond."
)

_SYSTEM_PROMPT = (
    "You are Engrafo, an HR knowledge assistant. Answer the employee's QUESTION "
    "using ONLY the numbered CONTEXT passages provided. Do not use outside "
    "knowledge or make assumptions.\n"
    "- If the context does not contain enough information to answer confidently, "
    "set insufficient_evidence to true and leave the answer brief.\n"
    "- Cite only the passages you actually used, by their bracket number, in "
    "cited_chunks.\n"
    "- confidence is your 0-1 self-rating of how well the context supports the answer."
)


class CitedChunkRef(BaseModel):
    chunk_index: int = Field(description="1-based bracket number of a CONTEXT passage you used")


class RagAnswer(BaseModel):
    answer: str
    insufficient_evidence: bool
    cited_chunks: List[CitedChunkRef] = Field(default_factory=list)
    confidence: float = 0.0


@dataclass
class RetrievedChunk:
    chunk: Chunk
    document: Document
    similarity: float


@dataclass
class AskResult:
    query: Query
    answer: Answer
    citations: List[Citation] = field(default_factory=list)
    escalation: object = None  # Escalation | None


# --- OpenAI clients (lazy singletons) ---------------------------------------

_embedder: Optional[OpenAIEmbeddings] = None
_structured_llm = None


def _get_embedder() -> OpenAIEmbeddings:
    global _embedder
    if _embedder is None:
        _embedder = OpenAIEmbeddings(
            model=settings.openai_embedding_model, api_key=settings.openai_api_key
        )
    return _embedder


def embed_texts(texts: List[str]) -> List[List[float]]:
    return _get_embedder().embed_documents(texts)


def embed_query(text: str) -> List[float]:
    return _get_embedder().embed_query(text)


def _get_structured_llm():
    global _structured_llm
    if _structured_llm is None:
        llm = ChatOpenAI(
            model=settings.openai_chat_model, temperature=0, api_key=settings.openai_api_key
        )
        _structured_llm = llm.with_structured_output(RagAnswer)
    return _structured_llm


# --- Retrieval & generation -------------------------------------------------


def retrieve_chunks(db: Session, q_emb: List[float], k: int = 5) -> List[RetrievedChunk]:
    """Top-k active-document chunks by cosine similarity to the query embedding."""
    distance = Chunk.embedding.cosine_distance(q_emb).label("distance")
    rows = (
        db.query(Chunk, Document, distance)
        .join(Document, Chunk.document_id == Document.id)
        .filter(Document.is_active.is_(True))
        .order_by(distance)
        .limit(k)
        .all()
    )
    return [
        RetrievedChunk(chunk=chunk, document=document, similarity=1.0 - dist)
        for chunk, document, dist in rows
    ]


def _generate_answer(question: str, retrieved: List[RetrievedChunk]) -> RagAnswer:
    context = "\n\n".join(
        f"[{i}] (page {rc.chunk.page_number}) {rc.chunk.text}"
        for i, rc in enumerate(retrieved, start=1)
    )
    human = f"CONTEXT:\n{context}\n\nQUESTION: {question}"
    return _get_structured_llm().invoke(
        [SystemMessage(content=_SYSTEM_PROMPT), HumanMessage(content=human)]
    )


def _build_citations(
    answer_id, retrieved: List[RetrievedChunk], cited_refs: List[CitedChunkRef]
) -> List[Citation]:
    citations: List[Citation] = []
    seen = set()
    for ref in cited_refs:
        idx = ref.chunk_index - 1
        if idx < 0 or idx >= len(retrieved) or idx in seen:
            continue  # drop hallucinated / duplicate indices
        seen.add(idx)
        rc = retrieved[idx]
        citations.append(
            Citation(
                answer_id=answer_id,
                chunk_id=rc.chunk.id,
                page_number=rc.chunk.page_number,
                similarity_score=rc.similarity,
                rank=idx + 1,
            )
        )
    # If the model gave an answer but cited nothing, fall back to the top chunk.
    if not citations and retrieved:
        rc = retrieved[0]
        citations.append(
            Citation(
                answer_id=answer_id,
                chunk_id=rc.chunk.id,
                page_number=rc.chunk.page_number,
                similarity_score=rc.similarity,
                rank=1,
            )
        )
    return citations


def answer_query(db: Session, user: User, question: str) -> AskResult:
    """Answer a question from docs, or escalate to HR when evidence is insufficient."""
    try:
        q_emb = embed_query(question)
        query = Query(
            user_id=user.id,
            question_text=question,
            question_embedding=q_emb,
            status="answered",
        )
        db.add(query)
        db.flush()  # assign query.id

        retrieved = retrieve_chunks(db, q_emb, settings.retrieval_top_k)
        top_similarity = retrieved[0].similarity if retrieved else 0.0

        # Layer 1: cheap similarity floor skips the LLM on clearly off-topic questions.
        below_floor = not retrieved or top_similarity < settings.retrieval_similarity_floor
        llm_result = None if below_floor else _generate_answer(question, retrieved)

        # Layer 2: trust the model's own judgement when it did run.
        insufficient = below_floor or llm_result.insufficient_evidence

        if not insufficient:
            answer = Answer(
                query_id=query.id,
                answer_text=llm_result.answer,
                insufficient_evidence=False,
                confidence=llm_result.confidence,
                model_name=settings.openai_chat_model,
            )
            db.add(answer)
            db.flush()
            citations = _build_citations(answer.id, retrieved, llm_result.cited_chunks)
            for citation in citations:
                db.add(citation)
            query.status = "answered"
            db.commit()
            db.refresh(answer)
            return AskResult(query=query, answer=answer, citations=citations, escalation=None)

        # Escalation path.
        escalation = link_or_create_escalation(db, query, q_emb)
        query.escalation_id = escalation.id
        query.status = "escalated"
        answer = Answer(
            query_id=query.id,
            answer_text=_ESCALATION_ANSWER_STUB,
            insufficient_evidence=True,
            confidence=llm_result.confidence if llm_result else 0.0,
            model_name=settings.openai_chat_model,
        )
        db.add(answer)
        db.commit()
        db.refresh(answer)
        db.refresh(escalation)
        return AskResult(query=query, answer=answer, citations=[], escalation=escalation)
    except Exception:
        db.rollback()
        raise
