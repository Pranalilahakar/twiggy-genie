from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.agent.genie import clear_session, run_genie_turn
from app.services.auth import get_current_user

router = APIRouter(
    prefix="/api/agent",
    tags=["Genie Agent"],
)


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=64)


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
    result = run_genie_turn(
        user=current_user,
        message=payload.message,
        session_id=payload.session_id,
    )
    return AgentChatResponse(**result)


@router.delete("/sessions/{session_id}")
def delete_agent_session(
    session_id: str,
    current_user=Depends(get_current_user),
):
    deleted = clear_session(user_id=current_user.id, session_id=session_id)
    return {"session_id": session_id, "cleared": deleted}
