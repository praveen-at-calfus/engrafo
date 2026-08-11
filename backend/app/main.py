"""Engrafo FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import settings
from app.db.base import Base
from app.db.session import engine

# Import every model module so Base.metadata is fully populated before create_all.
from app.models import (  # noqa: F401
    analytics,
    answer,
    chunk,
    citation,
    document,
    escalation,
    notification,
    query,
    user,
)
from app.api import analytics as analytics_api
from app.api import auth, chat, documents, escalations, notifications, pdf

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("engrafo")


def init_database() -> None:
    """Enable pgvector and create any missing tables (MVP: no Alembic)."""
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_storage_dirs()
    init_database()
    logger.info("Engrafo backend started")
    yield


app = FastAPI(title="Engrafo", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(escalations.router)
app.include_router(notifications.router)
app.include_router(pdf.router)
app.include_router(analytics_api.router)


@app.get("/health", tags=["health"])
def health() -> dict:
    return {"status": "ok"}
