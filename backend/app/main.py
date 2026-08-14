"""HR Vichar FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import assert_secure, settings

# Import every model module so Base.metadata is fully populated for Alembic.
from app.models import (  # noqa: F401
    analytics,
    answer,
    chunk,
    citation,
    conversation,
    document,
    document_conflict,
    escalation,
    eval_run,
    notification,
    query,
    user,
)
from app.api import analytics as analytics_api
from app.api import eval as eval_api
from app.api import (
    auth,
    chat,
    conflicts,
    conversations,
    documents,
    escalations,
    feedback,
    notifications,
    pdf,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("hr-vichar")


def init_database() -> None:
    """Bring the schema up to the latest migration.

    The first revision also installs the pgvector extension, so this is the only
    schema step the app needs at startup.
    """
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    # alembic.ini's relative script_location resolves against the working
    # directory; pin it to the checkout so uvicorn, the scripts, and a local
    # `python -m app.main` all find the same migrations no matter where they run.
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    command.upgrade(alembic_cfg, "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    assert_secure(settings)
    settings.ensure_storage_dirs()
    init_database()
    logger.info("HR Vichar backend started")
    yield


app = FastAPI(title="HR Vichar", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(conversations.router)
app.include_router(escalations.router)
app.include_router(notifications.router)
app.include_router(pdf.router)
app.include_router(analytics_api.router)
app.include_router(conflicts.router)
app.include_router(feedback.router)
app.include_router(eval_api.router)


@app.get("/health", tags=["health"])
def health() -> dict:
    return {"status": "ok"}
