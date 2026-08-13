"""Auth / user request and response schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr

Role = Literal["employee", "hr", "manager", "admin"]


class UserCreate(BaseModel):
    email: EmailStr
    password: str
    role: Role = "employee"
    full_name: Optional[str] = None
    department: Optional[str] = None
    join_date: Optional[date] = None
    employment_type: Optional[str] = None
    work_location: Optional[str] = None
    level: Optional[str] = None


class UserUpdate(BaseModel):
    role: Optional[Role] = None
    full_name: Optional[str] = None
    department: Optional[str] = None
    join_date: Optional[date] = None
    employment_type: Optional[str] = None
    work_location: Optional[str] = None
    level: Optional[str] = None
    is_active: Optional[bool] = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    role: str
    full_name: Optional[str] = None
    department: Optional[str] = None
    join_date: Optional[date] = None
    employment_type: Optional[str] = None
    work_location: Optional[str] = None
    level: Optional[str] = None
    is_active: bool
    created_at: datetime


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class AccessToken(BaseModel):
    access_token: str
    token_type: str = "bearer"
