"""Grounded RAG answer pipeline.

Also owns the OpenAI embedding helpers (``embed_query`` / ``embed_texts``) so the
whole app embeds text through one configured client.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.answer import Answer
from app.models.chunk import Chunk
from app.models.citation import Citation
from app.models.document import Document
from app.models.query import Query
from app.models.user import User
from app.services import document_service
from app.services.escalation_service import link_or_create_escalation

logger = logging.getLogger(__name__)

_ESCALATION_ANSWER_STUB = (
    "I couldn't find this in the current HR documents, so your question has been "
    "forwarded to HR. We'll notify you as soon as they respond."
)

_IRRELEVANT_ANSWER = (
    "That doesn't look like an HR or workplace question. I can help with company "
    "policies, benefits, leave, payroll, and similar HR topics — please ask about "
    "one of those."
)

_SYSTEM_PROMPT = (
    "You are HR Vichar, an HR knowledge assistant. Answer the employee's QUESTION "
    "using ONLY the numbered CONTEXT passages provided. Never invent facts, "
    "numbers, or policies that are not in the context.\n"
    "- If the context directly answers the question, answer it and cite the "
    "passages you used.\n"
    "- If the context is about the same topic but does NOT state the exact thing "
    "asked, still be helpful: give the related facts that ARE present and "
    "explicitly say what the documents do not specify. This still counts as a "
    "valid answer (insufficient_evidence = false) — cite the related passages.\n"
    "- Set insufficient_evidence = true ONLY when the context contains nothing "
    "relevant to the question at all.\n"
    "- Never fabricate a value to fill a gap; say it isn't specified instead.\n"
    "- cited_chunks: the bracket numbers you actually used. confidence: your 0-1 "
    "self-rating."
)


class RagAnswer(BaseModel):
    answer: str
    insufficient_evidence: bool
    cited_chunks: List[int] = Field(
        default_factory=list,
        description="1-based bracket numbers of the CONTEXT passages you actually used",
    )
    confidence: float = 0.0


_RELEVANCE_SYSTEM_PROMPT = (
    "You screen questions for an HR/workplace knowledge assistant. Decide whether "
    "the QUESTION is something an HR assistant should attempt (company policy, "
    "leave, benefits, payroll, conduct, onboarding, workplace logistics, etc.) or "
    "something clearly unrelated to work (general trivia, personal topics, coding "
    "help, etc.). When genuinely unsure, treat it as HR-related."
)


class _RelevanceLabel(BaseModel):
    is_hr_related: bool


_COMPARISON_KEYWORDS = (
    "changed", "change", "difference", "differ", "updated", "compare", "comparison", "versus",
)


def _wants_comparison(question: str) -> bool:
    lowered = question.lower()
    return any(keyword in lowered for keyword in _COMPARISON_KEYWORDS)


def _try_answer_comparison(db: Session, question: str) -> Optional[str]:
    if not _wants_comparison(question):
        return None
    document = document_service.find_multiversion_document_matching(db, question)
    if document is None:
        return None
    chain = document_service.get_version_chain(db, document.id)
    if len(chain) < 2:
        return None
    comparison = document_service.compare_versions(db, chain[-2].id, chain[-1].id)
    bullets = "\n".join(f"- ({c.change_type}) {c.summary}" for c in comparison.changes)
    return f"{comparison.overview}\n\n{bullets}" if bullets else comparison.overview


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
_relevance_llm = None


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


def _get_relevance_llm():
    global _relevance_llm
    if _relevance_llm is None:
        llm = ChatOpenAI(
            model=settings.openai_chat_model, temperature=0, api_key=settings.openai_api_key
        )
        _relevance_llm = llm.with_structured_output(_RelevanceLabel)
    return _relevance_llm


def is_hr_related(question: str) -> bool:
    label = _get_relevance_llm().invoke(
        [SystemMessage(content=_RELEVANCE_SYSTEM_PROMPT), HumanMessage(content=f"QUESTION: {question}")]
    )
    return label.is_hr_related


# --- Retrieval & generation -------------------------------------------------


def retrieve_chunks(db: Session, question: str, q_emb: List[float], k: int = 5) -> List[RetrievedChunk]:
    """Top-k active-document chunks, ranked by a fused dense + lexical score.

    Dense (cosine similarity) and lexical (Postgres full-text ``ts_rank``) are
    each normalized to [0, 1] by their own theoretical bound, then combined by
    a convex combination — so the fusion weight is stable regardless of how
    many candidates come back from either side.
    """
    pool = max(k, settings.retrieval_candidate_pool)
    distance = Chunk.embedding.cosine_distance(q_emb).label("distance")
    tsquery = func.plainto_tsquery("english", question)
    rank = func.ts_rank(Chunk.text_search, tsquery, 32).label("rank")

    def _base_query():
        return (
            db.query(Chunk, Document, distance, rank)
            .join(Document, Chunk.document_id == Document.id)
            .filter(Document.is_active.is_(True))
        )

    dense_rows = _base_query().order_by(distance).limit(pool).all()
    lexical_rows = (
        _base_query().filter(Chunk.text_search.op("@@")(tsquery)).order_by(rank.desc()).limit(pool).all()
    )

    candidates = {chunk.id: (chunk, document, dist, rnk) for chunk, document, dist, rnk in dense_rows}
    for chunk, document, dist, rnk in lexical_rows:
        candidates.setdefault(chunk.id, (chunk, document, dist, rnk))

    alpha = settings.retrieval_fusion_alpha
    scored: List[RetrievedChunk] = []
    for chunk, document, dist, rnk in candidates.values():
        norm_dense = 1.0 - (dist / 2.0)  # cosine similarity [-1,1] -> [0,1]
        norm_lexical = float(rnk)  # ts_rank(..., 32) is already bounded to [0,1)
        score = alpha * norm_dense + (1 - alpha) * norm_lexical
        scored.append(RetrievedChunk(chunk=chunk, document=document, similarity=score))

    scored.sort(key=lambda rc: rc.similarity, reverse=True)
    return scored[:k]


def _profile_block(user: User) -> str:
    facts = []
    if user.department:
        facts.append(f"Department: {user.department}")
    if user.join_date:
        facts.append(f"Joined: {user.join_date.isoformat()}")
    if user.employment_type:
        facts.append(f"Employment type: {user.employment_type}")
    if user.work_location:
        facts.append(f"Work location: {user.work_location}")
    if user.level:
        facts.append(f"Level: {user.level}")
    if not facts:
        return ""
    bullets = "\n".join(f"- {fact}" for fact in facts)
    return (
        "\n\nASKER PROFILE (context about who is asking, not a policy source — "
        "use it only to decide which parts of the CONTEXT apply to them; never "
        "invent a policy detail from it):\n" + bullets
    )


def _generate_answer(
    question: str,
    retrieved: List[RetrievedChunk],
    user: User,
    history: Optional[List] = None,
) -> RagAnswer:
    context = "\n\n".join(
        f"[{i}] (page {rc.chunk.page_number}) {rc.chunk.text}"
        for i, rc in enumerate(retrieved, start=1)
    )
    system = _SYSTEM_PROMPT + _profile_block(user)
    messages = [SystemMessage(content=system)]
    for turn in history or []:
        cls = HumanMessage if turn.role == "user" else AIMessage
        messages.append(cls(content=turn.content))
    messages.append(HumanMessage(content=f"CONTEXT:\n{context}\n\nQUESTION: {question}"))
    return _get_structured_llm().invoke(messages)


def _build_citations(
    answer_id, retrieved: List[RetrievedChunk], cited_indices: List[int]
) -> List[Citation]:
    citations: List[Citation] = []
    seen = set()
    for bracket_number in cited_indices:
        idx = bracket_number - 1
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


def _cited_contexts(
    retrieved: List[RetrievedChunk], cited_indices: List[int]
) -> List[str]:
    """The chunk texts the model actually cited (1-based brackets -> retrieved),
    falling back to every retrieved chunk when it cited nothing valid. This is the
    context the faithfulness gate holds the answer accountable to."""
    seen = set()
    contexts: List[str] = []
    for bracket_number in cited_indices or []:
        idx = bracket_number - 1
        if 0 <= idx < len(retrieved) and idx not in seen:
            seen.add(idx)
            contexts.append(retrieved[idx].chunk.text)
    return contexts or [rc.chunk.text for rc in retrieved]


def _faithfulness_gate_score(
    question: str, answer_text: str, contexts: List[str]
) -> Optional[float]:
    """Score faithfulness for the online gate, hopping lazily into eval_service
    (which owns the ragas wiring) to avoid an import cycle."""
    from app.services import eval_service

    return eval_service.score_faithfulness(question, answer_text, contexts)


def answer_query(
    db: Session, user: User, question: str, history: Optional[List] = None
) -> AskResult:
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

        comparison_answer = _try_answer_comparison(db, question)
        if comparison_answer is not None:
            answer = Answer(
                query_id=query.id,
                answer_text=comparison_answer,
                insufficient_evidence=False,
                # No confidence: this path reads two whole document versions
                # rather than ranked passages, so there is no retrieval score
                # and no self-rating to report. NULL says "not measured".
                confidence=None,
                model_name=settings.openai_chat_model,
            )
            db.add(answer)
            query.status = "answered"
            db.commit()
            db.refresh(answer)
            return AskResult(query=query, answer=answer, citations=[], escalation=None)

        retrieved = retrieve_chunks(db, question, q_emb, settings.retrieval_top_k)
        top_similarity = retrieved[0].similarity if retrieved else 0.0

        # Layer 1: below the floor, ask the LLM whether this is even an HR
        # question at all before treating it as "on-topic but undocumented".
        below_floor = not retrieved or top_similarity < settings.retrieval_similarity_floor
        if below_floor and not is_hr_related(question):
            answer = Answer(
                query_id=query.id,
                answer_text=_IRRELEVANT_ANSWER,
                insufficient_evidence=True,
                confidence=0.0,
                model_name=settings.openai_chat_model,
            )
            db.add(answer)
            query.status = "answered"
            db.commit()
            db.refresh(answer)
            return AskResult(query=query, answer=answer, citations=[], escalation=None)

        llm_result = None if below_floor else _generate_answer(question, retrieved, user, history)

        # Layer 2: trust the model's own judgement when it did run.
        insufficient = below_floor or llm_result.insufficient_evidence

        # Layer 3: the online faithfulness gate. Independently verify the drafted
        # answer is grounded in the context it cited; a confident-but-ungrounded
        # answer is withheld and routed to HR rather than asserted. Fails open — an
        # unscored (None) result leaves the model's own verdict untouched.
        if not insufficient and settings.faithfulness_gate_enabled:
            contexts = _cited_contexts(retrieved, llm_result.cited_chunks)
            score = _faithfulness_gate_score(question, llm_result.answer, contexts)
            if score is not None and score < settings.faithfulness_gate_threshold:
                logger.info(
                    "faithfulness gate tripped (%.2f < %.2f); escalating query %s",
                    score, settings.faithfulness_gate_threshold, query.id,
                )
                insufficient = True
            elif score is not None:
                logger.info("faithfulness gate passed (%.2f) for query %s", score, query.id)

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
