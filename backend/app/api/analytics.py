"""HR analytics: dashboard summary and the natural-language analytics chatbot."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.db.session import get_db
from app.models.user import User
from app.schemas.analytics import AnalyticsAskRequest, AnalyticsAskResponse, AnalyticsSummary
from app.services import analytics_service, conversation_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
def analytics_summary(
    db: Session = Depends(get_db), _hr: User = Depends(require_role("hr", "admin"))
) -> AnalyticsSummary:
    return AnalyticsSummary(**analytics_service.summary(db))


@router.post("/ask", response_model=AnalyticsAskResponse)
def ask_analytics(
    payload: AnalyticsAskRequest,
    db: Session = Depends(get_db),
    _hr: User = Depends(require_role("hr", "admin")),
) -> AnalyticsAskResponse:
    agent = analytics_service.build_analytics_agent(db)
    try:
        result = agent.invoke({"input": payload.question})
    except Exception as exc:  # surface a clean error rather than a 500 traceback
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Analytics agent failed: {exc}",
        )
    answer = result.get("output", "")
    tool_calls = analytics_service.summarize_tool_calls(result.get("intermediate_steps", []))

    # Persist the turn to the HR user's analytics conversation history.
    conversation = conversation_service.get_or_create_conversation(
        db, _hr, "analytics", payload.conversation_id
    )
    conversation_service.append_message(db, conversation, "user", payload.question)
    conversation_service.append_message(
        db, conversation, "assistant", answer, extra={"tool_calls": tool_calls}
    )
    db.commit()

    return AnalyticsAskResponse(
        answer=answer,
        tool_calls=tool_calls,
        conversation_id=conversation.id,
    )
