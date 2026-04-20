"""Conversation and message persistence endpoints.

Lets the chatbot UI:
 - create a conversation when the user signs in / starts a new chat,
 - list past conversations for a user,
 - append messages turn-by-turn,
 - fetch a full transcript to replay in the UI,
 - attach thumbs-up/down feedback to a specific assistant message.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import Conversation, Feedback, Message
from ..schemas import (
    ConversationIn,
    ConversationOut,
    FeedbackIn,
    FeedbackOut,
    MessageIn,
    MessageOut,
)

router = APIRouter(tags=["conversations"])


@router.post("/conversations", response_model=ConversationOut, status_code=201)
def create_conversation(
    payload: ConversationIn,
    db: Session = Depends(get_db),
) -> ConversationOut:
    conv = Conversation(
        customer_email=payload.customer_email,
        title=payload.title or "Nouvelle conversation",
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationOut.model_validate(conv)


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    customer_email: str | None = Query(None, alias="email"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ConversationOut]:
    stmt = select(Conversation)
    if customer_email:
        stmt = stmt.where(Conversation.customer_email == customer_email)
    stmt = stmt.order_by(Conversation.last_message_at.desc()).limit(limit)
    return [ConversationOut.model_validate(c) for c in db.execute(stmt).scalars()]


@router.get("/conversations/{conv_id}", response_model=list[MessageOut])
def get_conversation_messages(
    conv_id: str,
    db: Session = Depends(get_db),
) -> list[MessageOut]:
    conv = db.execute(
        select(Conversation)
        .where(Conversation.id == conv_id)
        .options(selectinload(Conversation.messages))
    ).scalar_one_or_none()
    if not conv:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")
    return [MessageOut.model_validate(m) for m in conv.messages]


@router.post(
    "/conversations/{conv_id}/messages",
    response_model=MessageOut,
    status_code=201,
)
def append_message(
    conv_id: str,
    payload: MessageIn,
    db: Session = Depends(get_db),
) -> MessageOut:
    conv = db.get(Conversation, conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")

    msg = Message(
        conversation_id=conv_id,
        role=payload.role,
        content=payload.content,
        tool_calls=payload.tool_calls,
        tool_name=payload.tool_name,
        tool_call_id=payload.tool_call_id,
    )
    db.add(msg)

    conv.last_message_at = datetime.utcnow()
    if conv.title == "Nouvelle conversation" and payload.role == "user" and payload.content:
        conv.title = (payload.content[:60] + "...") if len(payload.content) > 60 else payload.content
    db.add(conv)
    db.commit()
    db.refresh(msg)
    return MessageOut.model_validate(msg)


@router.post("/feedback", response_model=FeedbackOut, status_code=201)
def post_feedback(
    payload: FeedbackIn,
    db: Session = Depends(get_db),
) -> FeedbackOut:
    msg = db.get(Message, payload.message_id)
    if not msg:
        raise HTTPException(status_code=404, detail=f"Message {payload.message_id} not found")
    fb = Feedback(message_id=msg.id, rating=payload.rating, comment=payload.comment)
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return FeedbackOut.model_validate(fb)
