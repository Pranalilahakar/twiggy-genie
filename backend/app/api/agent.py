from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from app.agent.session_store import (
    GenieSessionConflictError,
    GenieSessionHistoryTooLargeError,
    GenieSessionStoreError,
    normalize_session_id,
)
from app.agent.genie import clear_session, run_genie_turn
from app.services.auth import get_current_user

router = APIRouter(
    prefix="/api/agent",
    tags=["Genie Agent"],
)


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str
    session_id: str | None = None


class AgentChatResponse(BaseModel):
    session_id: str
    status: str
    reply: str
    tool_calls: list[dict[str, Any]]
    model_used: str | None = None
    error: str | None = None


@router.post("/chat", response_model=AgentChatResponse)
def chat_with_genie(
    payload: AgentChatRequest,
    current_user=Depends(get_current_user),
):
    if not 1 <= len(payload.message) <= 2000:
        raise HTTPException(
            status_code=422,
            detail="message must contain between 1 and 2000 characters.",
        )
    try:
        session_id = normalize_session_id(payload.session_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="session_id must be a canonical 36-character UUIDv4.",
        ) from exc

    try:
        result = run_genie_turn(
            user=current_user,
            message=payload.message,
            session_id=session_id,
        )
    except GenieSessionConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail=(
                "This conversation changed during the request. Check your "
                "cart or orders before starting another turn."
            ),
        ) from exc
    except GenieSessionHistoryTooLargeError as exc:
        raise HTTPException(
            status_code=413,
            detail=(
                "This conversation exceeds the safe history limit. Check "
                "your cart or orders before continuing in a new session."
            ),
        ) from exc
    except GenieSessionStoreError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Genie conversation state is temporarily unavailable. "
                "Check your cart or orders before retrying."
            ),
        ) from exc
    return AgentChatResponse(**result)


@router.delete("/sessions/{session_id}")
def delete_agent_session(
    session_id: str,
    current_user=Depends(get_current_user),
):
    try:
        normalized_session_id = normalize_session_id(session_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="session_id must be a canonical 36-character UUIDv4.",
        ) from exc
    if normalized_session_id is None:
        raise HTTPException(
            status_code=400,
            detail="session_id must be a canonical 36-character UUIDv4.",
        )
    try:
        deleted = clear_session(
            user_id=current_user.id,
            session_id=normalized_session_id,
        )
    except GenieSessionStoreError as exc:
        raise HTTPException(
            status_code=503,
            detail="Genie conversation state could not be cleared.",
        ) from exc
    return {"session_id": normalized_session_id, "cleared": deleted}
