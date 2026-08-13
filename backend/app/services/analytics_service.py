"""HR analytics: safe aggregation functions plus a tool-calling agent over them.

The LLM is given ONLY these bounded functions as tools — never raw SQL — so it
cannot run an unbounded or unsafe query no matter what it is asked.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional, get_args

from langchain.agents import AgentExecutor, create_openai_functions_agent
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import StructuredTool
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.analytics import QueryTopic
from app.models.escalation import Escalation
from app.models.query import Query

logger = logging.getLogger(__name__)

TopicLiteral = Literal[
    "PTO/Leave",
    "Benefits/Insurance",
    "Payroll/Compensation",
    "Onboarding",
    "Performance Review",
    "Policy/Compliance",
    "IT/Access",
    "Workplace/Culture",
    "Termination/Offboarding",
    "Other",
]
FIXED_TOPICS: tuple = get_args(TopicLiteral)

_MAX_LIMIT = 20
_MAX_DAYS = 365

_classifier_llm = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- Topic tagging ----------------------------------------------------------


class _TopicLabel(BaseModel):
    topic: TopicLiteral


def _get_classifier_llm():
    global _classifier_llm
    if _classifier_llm is None:
        llm = ChatOpenAI(
            model=settings.openai_chat_model, temperature=0, api_key=settings.openai_api_key
        )
        _classifier_llm = llm.with_structured_output(_TopicLabel)
    return _classifier_llm


def _classify_topic(query_text: str) -> str:
    system = (
        "Classify the employee HR question into exactly one topic from the allowed set. "
        "Choose 'Other' if none clearly fit."
    )
    try:
        result = _get_classifier_llm().invoke(
            [SystemMessage(content=system), HumanMessage(content=query_text)]
        )
        return result.topic
    except Exception:
        logger.exception("Topic classification failed; defaulting to 'Other'")
        return "Other"


def backfill_topics(db: Session, batch_limit: int = 500) -> int:
    """Tag any queries that do not yet have a topic. Cheap no-op once caught up."""
    tagged_ids = db.query(QueryTopic.query_id)
    untagged = db.query(Query).filter(~Query.id.in_(tagged_ids)).limit(batch_limit).all()
    for query in untagged:
        db.add(QueryTopic(query_id=query.id, topic=_classify_topic(query.question_text)))
    if untagged:
        db.commit()
    return len(untagged)


# --- Aggregations (all parameters server-capped) ----------------------------


def top_query_topics(
    db: Session, since_days: Optional[int] = 30, limit: int = 5
) -> List[Dict[str, Any]]:
    backfill_topics(db)
    limit = max(1, min(limit, _MAX_LIMIT))
    query = db.query(QueryTopic.topic, func.count(QueryTopic.id).label("count"))
    if since_days:
        since = _now() - timedelta(days=min(since_days, _MAX_DAYS))
        query = query.join(Query, Query.id == QueryTopic.query_id).filter(Query.created_at >= since)
    rows = (
        query.group_by(QueryTopic.topic)
        .order_by(func.count(QueryTopic.id).desc())
        .limit(limit)
        .all()
    )
    return [{"topic": topic, "count": count} for topic, count in rows]


def escalation_rate(db: Session, period_days: int = 30) -> Dict[str, Any]:
    period_days = max(1, min(period_days, _MAX_DAYS))
    since = _now() - timedelta(days=period_days)
    total = db.query(func.count(Query.id)).filter(Query.created_at >= since).scalar() or 0
    escalated = (
        db.query(func.count(Query.id))
        .filter(Query.created_at >= since, Query.escalation_id.isnot(None))
        .scalar()
        or 0
    )
    rate = round(100.0 * escalated / total, 1) if total else 0.0
    return {
        "period_days": period_days,
        "total_queries": total,
        "escalated": escalated,
        "rate_pct": rate,
    }


def most_common_unanswered_topics(db: Session, limit: int = 5) -> List[Dict[str, Any]]:
    backfill_topics(db)
    limit = max(1, min(limit, _MAX_LIMIT))
    rows = (
        db.query(QueryTopic.topic, func.count(QueryTopic.id).label("count"))
        .join(Query, Query.id == QueryTopic.query_id)
        .filter(Query.escalation_id.isnot(None))
        .group_by(QueryTopic.topic)
        .order_by(func.count(QueryTopic.id).desc())
        .limit(limit)
        .all()
    )
    return [{"topic": topic, "count": count} for topic, count in rows]


def resolution_time_stats(db: Session, period_days: int = 30) -> Dict[str, Any]:
    period_days = max(1, min(period_days, _MAX_DAYS))
    since = _now() - timedelta(days=period_days)
    rows = (
        db.query(Escalation.created_at, Escalation.resolved_at)
        .filter(
            Escalation.status == "resolved",
            Escalation.resolved_at.isnot(None),
            Escalation.created_at >= since,
        )
        .all()
    )
    durations = sorted(
        (resolved - created).total_seconds() / 3600.0
        for created, resolved in rows
        if created and resolved
    )
    if not durations:
        return {"resolved_count": 0, "avg_hours": None, "median_hours": None, "p90_hours": None}

    def percentile(fraction: float) -> float:
        index = min(len(durations) - 1, int(round(fraction * (len(durations) - 1))))
        return round(durations[index], 1)

    return {
        "resolved_count": len(durations),
        "avg_hours": round(sum(durations) / len(durations), 1),
        "median_hours": percentile(0.5),
        "p90_hours": percentile(0.9),
    }


def summary(db: Session) -> Dict[str, Any]:
    """Deterministic, LLM-free snapshot for the HR dashboard tiles."""
    return {
        "top_topics": top_query_topics(db, since_days=30, limit=3),
        "escalation_rate": escalation_rate(db, period_days=30),
        "resolution_time": resolution_time_stats(db, period_days=30),
    }


# --- Tool-calling agent -----------------------------------------------------

_AGENT_SYSTEM_PROMPT = (
    "You are an HR analytics assistant for HR Vichar. Answer ONLY using the provided "
    "tools, which query this organization's own HR-chatbot usage data. Never invent "
    "numbers and never call anything other than these tools. If a question cannot be "
    "answered with them, say so plainly. Cite the concrete figures the tools return, "
    "and keep answers to 3-6 sentences (a short bullet list is fine)."
)


class _TopTopicsArgs(BaseModel):
    since_days: int = Field(30, description="Look-back window in days (max 365)")
    limit: int = Field(5, description="Maximum number of topics to return (max 20)")


class _PeriodArgs(BaseModel):
    period_days: int = Field(30, description="Look-back window in days (max 365)")


class _LimitArgs(BaseModel):
    limit: int = Field(5, description="Maximum number of topics to return (max 20)")


def build_analytics_agent(db: Session) -> AgentExecutor:
    """Build an agent whose only tools are the bounded aggregations above."""

    tools = [
        StructuredTool.from_function(
            func=lambda since_days=30, limit=5: top_query_topics(db, since_days, limit),
            name="top_query_topics",
            description="Most frequent employee question topics over a recent window.",
            args_schema=_TopTopicsArgs,
        ),
        StructuredTool.from_function(
            func=lambda period_days=30: escalation_rate(db, period_days),
            name="escalation_rate",
            description="Share of employee questions that had to be escalated to HR.",
            args_schema=_PeriodArgs,
        ),
        StructuredTool.from_function(
            func=lambda limit=5: most_common_unanswered_topics(db, limit),
            name="most_common_unanswered_topics",
            description="Topics most often escalated (i.e. the docs couldn't answer them).",
            args_schema=_LimitArgs,
        ),
        StructuredTool.from_function(
            func=lambda period_days=30: resolution_time_stats(db, period_days),
            name="resolution_time_stats",
            description="How long HR takes to resolve escalations (avg/median/p90 hours).",
            args_schema=_PeriodArgs,
        ),
    ]

    llm = ChatOpenAI(
        model=settings.openai_chat_model, temperature=0, api_key=settings.openai_api_key
    )
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", _AGENT_SYSTEM_PROMPT),
            ("human", "{input}"),
            MessagesPlaceholder("agent_scratchpad"),
        ]
    )
    agent = create_openai_functions_agent(llm, tools, prompt)
    return AgentExecutor(
        agent=agent, tools=tools, max_iterations=4, return_intermediate_steps=True
    )


def summarize_tool_calls(intermediate_steps) -> List[str]:
    names = []
    for action, _observation in intermediate_steps:
        name = getattr(action, "tool", None)
        if name:
            names.append(name)
    return names
