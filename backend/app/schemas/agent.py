import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AttachmentIn(BaseModel):
    """A file sent with one question (ADR 0070). It is read once and never stored."""

    name: str = Field(min_length=1, max_length=255)
    base64: str = Field(min_length=1, max_length=7_000_000)  # 5 MB of file


class PictureOut(BaseModel):
    mime_type: str
    base64: str


class AgentMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    # Optional, chosen by the client so it can open the step stream
    # (GET /agent/runs/{run_id}/events) before the reply arrives.
    run_id: uuid.UUID | None = None
    # The thread this turn goes to (ADR 0034): one of the caller's own, or a
    # new one with `new_conversation`. Naming neither continues the latest.
    conversation_id: uuid.UUID | None = None
    new_conversation: bool = False
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=3)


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
    # The reply without its list of waiting approvals, as the chat keeps it: the app shows each approval's live state.
    answer: str | None = None
    sources: list[dict] = []  # the web pages the answer came from
    pending_action_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    trace: list[TraceStepOut] = []
    pending_action: PendingActionOut | None = None
    conversation_id: uuid.UUID | None = None
    reply_message_id: uuid.UUID | None = None  # SPIDY's stored reply, for POST /me/voice/speak
    # Every approval this turn created (pending_action is the first of them, kept for older clients).
    pending_actions: list[PendingActionOut] = []
    # Pictures SPIDY drew for this reply (ADR 0070): sent once, never stored.
    pictures: list[PictureOut] = []


class AuthorizeRequest(BaseModel):
    # Required when the action has a payload_hash: the approval must name the
    # exact payload the owner saw. The request itself is device-signed.
    payload_hash: str | None = Field(default=None, max_length=64)


class ActionResultOut(BaseModel):
    action: PendingActionOut
    result_spoken_hint: str | None = None
    trace: list[TraceStepOut] = []
