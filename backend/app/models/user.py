"""User account: an employee or an HR member."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Column, Date, DateTime, Enum, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.db.base import Base

USER_ROLES = ("employee", "hr", "manager", "admin")


class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(Enum(*USER_ROLES, name="user_role"), nullable=False)
    full_name = Column(String, nullable=True)
    department = Column(String, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)

    # Profile facts used to personalize RAG answers (e.g. leave accrual by
    # tenure) without changing what documents are retrieved.
    join_date = Column(Date, nullable=True)
    employment_type = Column(String, nullable=True)  # e.g. "full_time", "contract"
    work_location = Column(String, nullable=True)
    level = Column(String, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)
