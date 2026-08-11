"""Declarative base shared by every ORM model.

All model modules import this exact ``Base`` so that a single
``Base.metadata.create_all(engine)`` sees the full schema.
"""

from __future__ import annotations

from sqlalchemy.orm import declarative_base

Base = declarative_base()
