"""Admin-only evaluation dashboard: trigger a run, fetch history."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.deps import require_role
from app.db.session import get_db
from app.models.eval_run import EvalRun
from app.models.user import User
from app.services import eval_service

router = APIRouter(prefix="/eval", tags=["eval"])


class EvalRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_at: datetime
    retrieval_metrics: Dict[str, Any]
    generation_metrics: Dict[str, Any]
    golden_set_size: int
    sample_size: int


@router.get("/runs", response_model=List[EvalRunOut])
def list_runs(db: Session = Depends(get_db), _admin: User = Depends(require_role("admin"))) -> List[EvalRun]:
    return db.query(EvalRun).order_by(EvalRun.run_at.desc()).limit(50).all()


@router.post("/run", response_model=EvalRunOut)
def trigger_run(
    db: Session = Depends(get_db), admin_user: User = Depends(require_role("admin"))
) -> EvalRun:
    return eval_service.run_evaluation(db, admin_user.id)
