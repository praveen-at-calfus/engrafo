"""Declarative base shared by every ORM model.

All model modules import this exact ``Base``, so importing them all (see
``app.main``) leaves ``Base.metadata`` describing the whole schema — which is
what Alembic's autogenerate compares the database against. Nothing creates
tables from this metadata at runtime; ``backend/migrations/`` owns that.
"""

from __future__ import annotations

from sqlalchemy.orm import declarative_base

Base = declarative_base()
