import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AgentMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    # Optional, chosen by the client so it can open the step stream
    # (GET /agent/runs/{run_id}/events) before the reply arrives.
    run_id: uuid.UUID | None = None


class TraceStepOut(BaseModel):
    seq: int
    agent: str
    kind: str
    title: str
    detail: dict
    duration_ms: int | None = None
    created_at: datetime | None = None
    run_id: uuid.UUID | None = None

    model_config = {"from_attributes": True}


class PendingActionOut(BaseModel):
    id: uuid.UUID
    tool_id: str
    args: dict
    level: int
    spoken_summary: str
    status: str
    expires_at: datetime
    payload_hash: str | None = None
    result: dict | None = None

    model_config = {"from_attributes": True}


class AgentMessageResponse(BaseModel):
    reply: str
    pending_action_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    trace: list[TraceStepOut] = []
    pending_action: PendingActionOut | None = None


class AuthorizeRequest(BaseModel):
    # Required when the action has a payload_hash: the approval must name the
    # exact payload the owner saw. The request itself is device-signed.
    payload_hash: str | None = Field(default=None, max_length=64)


class ActionResultOut(BaseModel):
    action: PendingActionOut
    result_spoken_hint: str | None = None
    trace: list[TraceStepOut] = []
