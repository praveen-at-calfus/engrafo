"""Chat conversation (thread) management: list, create, read, rename, delete."""

from __future__ import annotations

import uuid
from typing import List, Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.conversation import (
    ConversationMessageOut,
    ConversationOut,
    CreateConversationRequest,
    RenameRequest,
)
from app.services import conversation_service

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=List[ConversationOut])
def list_conversations(
    kind: Literal["assistant", "analytics"] = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[ConversationOut]:
    return conversation_service.list_conversations(db, current_user, kind)


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: CreateConversationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ConversationOut:
    conv = conversation_service.get_or_create_conversation(
        db, current_user, payload.kind, None
    )
    if payload.title:
        conv.title = payload.title
    db.commit()
    db.refresh(conv)
    return conv


@router.get("/{conversation_id}/messages", response_model=List[ConversationMessageOut])
def get_messages(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[ConversationMessageOut]:
    return conversation_service.get_messages(db, current_user, conversation_id)


@router.patch("/{conversation_id}", response_model=ConversationOut)
def rename_conversation(
    conversation_id: uuid.UUID,
    payload: RenameRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ConversationOut:
    return conversation_service.rename_conversation(
        db, current_user, conversation_id, payload.title
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conversation_service.delete_conversation(db, current_user, conversation_id)
