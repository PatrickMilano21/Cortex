"""FastAPI router for Chat with Digest endpoints.

Provides SSE streaming chat, conversation CRUD, episodic events CRUD, and stats.

Mounted at /api/chat/ in the main app.
"""
from __future__ import annotations

import asyncio
import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from config import SESSION_BUDGET_USD, CHAT_DEFAULT_MODEL
from data.database import DigestDatabase
from summarize.cost_tracker import CostTracker


router = APIRouter(prefix="/api/chat", tags=["chat"])


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    conversation_id: int | None = None
    message: str = Field(..., min_length=1, max_length=10000)
    model: Literal["haiku", "sonnet"] = CHAT_DEFAULT_MODEL


class ConversationResponse(BaseModel):
    id: int
    title: str = ""
    model: str = "haiku"
    metadata: dict = {}
    summary: dict | None = None
    message_count: int = 0
    created_at: str = ""
    updated_at: str = ""


class ConversationListResponse(BaseModel):
    count: int
    conversations: list[ConversationResponse]


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    sources_used: list[dict] = []
    model_used: str = ""
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: str = ""


class MessageListResponse(BaseModel):
    count: int
    messages: list[MessageResponse]


class EndConversationResponse(BaseModel):
    status: str
    summary: dict | None = None


class EventResponse(BaseModel):
    id: int
    type: str
    topic: str
    domain: str = ""
    outcome: str = ""
    context: str = ""
    confidence: float = 1.0
    source_type: str = ""
    source_id: int = 0
    superseded_by: int | None = None
    created_at: str = ""


class EventListResponse(BaseModel):
    count: int
    events: list[EventResponse]


class ChatStatsResponse(BaseModel):
    conversations: int = 0
    messages: int = 0
    total_cost: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    active_events: int = 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Track conversations with active SSE streams to prevent auto-end during streaming
_streaming_conversations: set[int] = set()


def _db(request: Request) -> DigestDatabase:
    return request.app.state.db


def _chat_db(request: Request) -> DigestDatabase:
    """Separate DB connection for async chat (avoids Python 3.12 cache bug)."""
    return request.app.state.chat_db


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/chat")
async def chat(request: Request, body: ChatRequest):
    """Stream a chat response via Server-Sent Events (async).

    If conversation_id is None, creates a new conversation.
    Auto-ends the previous conversation if starting a new one.
    Uses separate chat_db connection for writes; main db for reads.
    Detects client disconnect to stop streaming into the void.

    SSE events:
      - event: sources  data: {sources: [...]}
      - event: text     data: {content: "..."}
      - event: done     data: {message: {...}}
      - event: error    data: {error: "..."}
    """
    from chat.engine import chat_stream
    from chat.memory import end_conversation

    db = _db(request)
    chat_db = _chat_db(request)
    pm = request.app.state.profile_manager

    # Auto-end previous conversation if starting new one (sync Haiku call → thread)
    if body.conversation_id is None:
        convs = db.list_conversations(limit=1)
        if (convs and convs[0]["message_count"] > 0
                and not convs[0].get("summary")
                and convs[0]["id"] not in _streaming_conversations):
            cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
            await asyncio.to_thread(
                end_conversation, convs[0]["id"], db, cost_tracker=cost_tracker,
            )

    # Create or reuse conversation
    if body.conversation_id is not None:
        conv = db.get_conversation(body.conversation_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation_id = body.conversation_id
    else:
        title = body.message[:80]
        conversation_id = chat_db.create_conversation(title, body.model)

    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    stats = db.get_chat_stats()
    cost_tracker.total_cost = stats.get("total_cost", 0.0)

    async def event_generator():
        _streaming_conversations.add(conversation_id)
        try:
            async for event in chat_stream(
                conversation_id, body.message, chat_db,
                profile_manager=pm,
                model=body.model,
                cost_tracker=cost_tracker,
            ):
                # Client disconnect detection — stop streaming into the void
                if await request.is_disconnected():
                    break
                event_type = event.get("type", "text")
                data = json.dumps(event)
                yield f"event: {event_type}\ndata: {data}\n\n"
        finally:
            _streaming_conversations.discard(conversation_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Conversation-Id": str(conversation_id),
        },
    )


@router.get("/conversations", response_model=ConversationListResponse)
def list_conversations(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
):
    """List conversations (newest first)."""
    db = _db(request)
    rows = db.list_conversations(limit=limit)
    convs = [ConversationResponse(**r) for r in rows]
    return ConversationListResponse(count=len(convs), conversations=convs)


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation(request: Request, conversation_id: int):
    """Get a single conversation by ID."""
    db = _db(request)
    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ConversationResponse(**conv)


@router.get("/conversations/{conversation_id}/messages", response_model=MessageListResponse)
def get_messages(
    request: Request,
    conversation_id: int,
    limit: int = Query(20, ge=1, le=100),
):
    """Get messages for a conversation."""
    db = _db(request)
    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    msgs = db.get_conversation_messages(conversation_id, limit=limit)
    messages = [MessageResponse(**m) for m in msgs]
    return MessageListResponse(count=len(messages), messages=messages)


@router.delete("/conversations/{conversation_id}")
def delete_conversation(request: Request, conversation_id: int):
    """Delete a conversation and all its messages."""
    db = _db(request)
    deleted = db.delete_conversation(conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"deleted": True, "id": conversation_id}


@router.post("/conversations/{conversation_id}/end", response_model=EndConversationResponse)
async def end_conversation_endpoint(request: Request, conversation_id: int):
    """End a conversation and generate summary (if 4+ messages).

    Runs the sync Haiku summary call in a thread to avoid blocking.
    """
    from chat.memory import end_conversation

    db = _db(request)
    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    summary = await asyncio.to_thread(
        end_conversation, conversation_id, db, cost_tracker=cost_tracker,
    )

    return EndConversationResponse(
        status="summarized" if summary else "ended",
        summary=summary,
    )


# ---------------------------------------------------------------------------
# Episodic Events
# ---------------------------------------------------------------------------

@router.get("/events", response_model=EventListResponse)
def list_events(
    request: Request,
    type: str | None = Query(None),
    domain: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
):
    """List episodic events with optional filters."""
    db = _db(request)
    events = db.list_episodic_events(event_type=type, domain=domain, limit=limit)
    items = [EventResponse(**e) for e in events]
    return EventListResponse(count=len(items), events=items)


@router.delete("/events/{event_id}")
def delete_event(request: Request, event_id: int):
    """Delete an episodic event."""
    db = _db(request)
    deleted = db.delete_episodic_event(event_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Event not found")
    return {"deleted": True, "id": event_id}


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------

@router.get("/stats", response_model=ChatStatsResponse)
def chat_stats(request: Request):
    """Get chat system statistics."""
    db = _db(request)
    stats = db.get_chat_stats()
    return ChatStatsResponse(**stats)
