"""Admin evaluation dashboard: classic IR metrics against a curated golden set,
plus RAGAS generation metrics against real usage.

Retrieval metrics (P@k, R@k, MRR, nDCG, MAP) are hand-rolled — they're plain,
well-known formulas and no library ships a ready-made version worth adding a
dependency for. Generation metrics use ragas: faithfulness and answer_relevancy
need no ground truth, so they run against a live sample of recent grounded
answers; context_precision and context_recall need a reference answer, so they
run only against the curated golden set.
"""

from __future__ import annotations

import math
import uuid
from typing import Dict, List, Optional

from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from ragas import EvaluationDataset, evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import answer_relevancy, context_precision, context_recall, faithfulness
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.answer import Answer
from app.models.chunk import Chunk
from app.models.citation import Citation
from app.models.eval_run import EvalGoldenQuestion, EvalRun
from app.models.query import Query
from app.services import rag_service

_RETRIEVAL_K = 5
_GENERATION_SAMPLE_LIMIT = 20


def _retrieval_metrics_for_question(db: Session, golden: EvalGoldenQuestion) -> Optional[Dict[str, float]]:
    expected = set(golden.expected_chunk_ids or [])
    if not expected:
        return None
    q_emb = rag_service.embed_query(golden.question_text)
    retrieved = rag_service.retrieve_chunks(db, golden.question_text, q_emb, _RETRIEVAL_K)
    hits = [1 if rc.chunk.id in expected else 0 for rc in retrieved]

    precision_at_k = sum(hits) / len(hits) if hits else 0.0
    recall_at_k = sum(hits) / len(expected)
    mrr = next((1.0 / (i + 1) for i, hit in enumerate(hits) if hit), 0.0)

    def dcg(relevances: List[int]) -> float:
        return sum(rel / math.log2(i + 2) for i, rel in enumerate(relevances))

    idcg = dcg(sorted(hits, reverse=True))
    ndcg = dcg(hits) / idcg if idcg > 0 else 0.0

    seen = 0
    precisions_at_hits = []
    for i, hit in enumerate(hits):
        if hit:
            seen += 1
            precisions_at_hits.append(seen / (i + 1))
    average_precision = sum(precisions_at_hits) / len(expected) if precisions_at_hits else 0.0

    return {
        "precision_at_k": precision_at_k,
        "recall_at_k": recall_at_k,
        "mrr": mrr,
        "ndcg": ndcg,
        "map": average_precision,
    }


def compute_retrieval_metrics(db: Session) -> Dict[str, float]:
    goldens = db.query(EvalGoldenQuestion).all()
    per_question = [
        metrics
        for golden in goldens
        if (metrics := _retrieval_metrics_for_question(db, golden)) is not None
    ]
    if not per_question:
        return {}
    keys = ("precision_at_k", "recall_at_k", "mrr", "ndcg", "map")
    return {key: sum(m[key] for m in per_question) / len(per_question) for key in keys}


def _ragas_llm() -> LangchainLLMWrapper:
    return LangchainLLMWrapper(
        ChatOpenAI(model=settings.openai_chat_model, temperature=0, api_key=settings.openai_api_key)
    )


def _ragas_embeddings() -> LangchainEmbeddingsWrapper:
    return LangchainEmbeddingsWrapper(
        OpenAIEmbeddings(model=settings.openai_embedding_model, api_key=settings.openai_api_key)
    )


def _live_generation_samples(db: Session, limit: int) -> List[dict]:
    rows = (
        db.query(Query, Answer)
        .join(Answer, Answer.query_id == Query.id)
        .filter(Answer.insufficient_evidence.is_(False))
        .order_by(Query.created_at.desc())
        .limit(limit)
        .all()
    )
    samples = []
    for query, answer in rows:
        citations = db.query(Citation).filter(Citation.answer_id == answer.id).all()
        contexts = [chunk.text for c in citations if (chunk := db.get(Chunk, c.chunk_id))]
        if contexts:
            samples.append(
                {"user_input": query.question_text, "response": answer.answer_text, "retrieved_contexts": contexts}
            )
    return samples


def _golden_context_samples(db: Session) -> List[dict]:
    goldens = db.query(EvalGoldenQuestion).filter(EvalGoldenQuestion.expected_answer.isnot(None)).all()
    samples = []
    for golden in goldens:
        q_emb = rag_service.embed_query(golden.question_text)
        retrieved = rag_service.retrieve_chunks(db, golden.question_text, q_emb, _RETRIEVAL_K)
        if retrieved:
            samples.append(
                {
                    "user_input": golden.question_text,
                    "retrieved_contexts": [rc.chunk.text for rc in retrieved],
                    "reference": golden.expected_answer,
                }
            )
    return samples


def compute_generation_metrics(db: Session, sample_limit: int = _GENERATION_SAMPLE_LIMIT) -> Dict[str, float]:
    metrics: Dict[str, float] = {}
    llm, embeddings = _ragas_llm(), _ragas_embeddings()

    live_samples = _live_generation_samples(db, sample_limit)
    if live_samples:
        result = evaluate(
            EvaluationDataset.from_list(live_samples),
            metrics=[faithfulness, answer_relevancy],
            llm=llm,
            embeddings=embeddings,
        )
        df = result.to_pandas()
        metrics["faithfulness"] = float(df["faithfulness"].mean())
        metrics["answer_relevancy"] = float(df["answer_relevancy"].mean())

    golden_samples = _golden_context_samples(db)
    if golden_samples:
        result = evaluate(
            EvaluationDataset.from_list(golden_samples),
            metrics=[context_precision, context_recall],
            llm=llm,
            embeddings=embeddings,
        )
        df = result.to_pandas()
        metrics["context_precision"] = float(df["context_precision"].mean())
        metrics["context_recall"] = float(df["context_recall"].mean())

    return metrics


def run_evaluation(db: Session, triggered_by: uuid.UUID) -> EvalRun:
    retrieval_metrics = compute_retrieval_metrics(db)
    generation_metrics = compute_generation_metrics(db)
    golden_set_size = db.query(EvalGoldenQuestion).count()
    sample_size = len(_live_generation_samples(db, _GENERATION_SAMPLE_LIMIT))

    run = EvalRun(
        retrieval_metrics=retrieval_metrics,
        generation_metrics=generation_metrics,
        golden_set_size=golden_set_size,
        sample_size=sample_size,
        triggered_by=triggered_by,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def promote_to_golden_set(db: Session, query_id: uuid.UUID, created_by: uuid.UUID) -> Optional[EvalGoldenQuestion]:
    """Turn a positively-rated, grounded answer into a golden retrieval/generation example."""
    query = db.get(Query, query_id)
    if query is None or query.answer is None or query.answer.insufficient_evidence:
        return None
    chunk_ids = [c.chunk_id for c in db.query(Citation).filter(Citation.answer_id == query.answer.id).all()]
    if not chunk_ids:
        return None
    golden = EvalGoldenQuestion(
        question_text=query.question_text,
        expected_answer=query.answer.answer_text,
        expected_chunk_ids=chunk_ids,
        source="feedback",
        created_by=created_by,
    )
    db.add(golden)
    db.commit()
    db.refresh(golden)
    return golden
