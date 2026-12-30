import asyncio
import json
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.conversations import open_conversation
from app.agent.files import check_length, read_files
from app.agent.service import CANCEL_KIND, run_agent_turn
from app.auth.deps import get_current_user
from app.core.rate_limit import ai_rate_limit
from app.db.models.compliance import AgentEvent
from app.db.models.device import Device
from app.db.models.user import User
from app.db.session import get_db, get_session_factory
from app.household.ai_consent import require_ai_consent
from app.providers.embeddings import get_embedding_provider
from app.providers.gateway import Metered, check_allowance
from app.providers.gemini import GeminiProvider, get_llm_provider
from app.schemas.agent import AgentMessageRequest, AgentMessageResponse, PendingActionOut, TraceStepOut
from app.security.signing import verify_device_signature
from app.tools import ToolContext, ToolRegistry, build_default_registry
from app.tools.picture import pictures_on

router = APIRouter(prefix="/agent", tags=["agent"])

_registry = build_default_registry()

# Step stream limits: a run that has not finished in this time is left to
# the activity log; the client reconnects with Last-Event-ID if it needs to.
STREAM_MAX_SECONDS = 90.0
STREAM_POLL_SECONDS = 0.25
_HEARTBEAT_SECONDS = 10.0
_END_KINDS = {"replied"}


@router.post("/message", response_model=AgentMessageResponse, dependencies=[Depends(ai_rate_limit)])
async def send_message(
    payload: AgentMessageRequest,
    user: User = Depends(get_current_user),
    signed_device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
    llm: GeminiProvider = Depends(get_llm_provider),
) -> AgentMessageResponse:
    if signed_device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")
    if payload.run_id is not None:
        used = await db.scalar(select(AgentEvent.id).where(AgentEvent.run_id == payload.run_id).limit(1))
        if used is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "run_id is already in use")

    files = read_files(payload.attachments)
    await require_ai_consent(db, user.id)  # before anything leaves for a model: 403 ai_consent_off (audit F4)
    await check_allowance(db, user.id)  # the monthly AI allowance (ADR 0030): 429 quota_exceeded
    run_id = payload.run_id or uuid.uuid4()
    metered = Metered(llm, db, user_id=user.id, kind="agent_turn", execution_id=run_id)
    embeddings = get_embedding_provider()  # None when off: recall by keywords (ADR 0036)
    embedder = (Metered(embeddings, db, user_id=user.id, kind="embedding", execution_id=run_id)
                if embeddings is not None else None)
    await check_length(metered, files)
    context = ToolContext(user_id=user.id, device_id=signed_device.id, llm=metered, pictures=[])
    conversation = await open_conversation(db, user.id, payload.text, conversation_id=payload.conversation_id,
                                           new=payload.new_conversation)
    result = await run_agent_turn(
        user_text=payload.text, context=context, llm=metered, tools=_registry, db=db, run_id=run_id,
        conversation=conversation, embedder=embedder, files=files,
    )
    return AgentMessageResponse(
        reply=result.reply,
        answer=result.answer,
        sources=result.sources,
        pending_action_id=result.pending_action_id,
        run_id=result.run_id,
        trace=[TraceStepOut.model_validate(step) for step in result.trace],
        pending_action=PendingActionOut.model_validate(result.pending_action) if result.pending_action else None,
        conversation_id=result.conversation_id,
        reply_message_id=result.reply_message_id,
        pending_actions=[PendingActionOut.model_validate(p) for p in result.pending_actions],
        pictures=context.pictures,
    )


@router.get("/options")
async def chat_options(user: User = Depends(get_current_user)) -> dict:
    """What the chat's + menu may offer on this server."""
    return {"pictures": pictures_on()}


@router.post("/runs/{run_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
async def cancel_run(
    run_id: uuid.UUID,
    user: User = Depends(get_current_user),
    signed_device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Stop button (ADR 0058): the running turn stops before its next model call or tool. A tool already
    running finishes; approvals already prepared stay for the user to approve or decline."""
    if signed_device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")
    kinds = set((await db.scalars(select(AgentEvent.kind).where(
        AgentEvent.run_id == run_id, AgentEvent.user_id == user.id))).all())
    if not kinds:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such run")
    if kinds & _END_KINDS:
        raise HTTPException(status.HTTP_409_CONFLICT, "The run has already finished")
    if CANCEL_KIND not in kinds:
        # seq 0: recorded in the activity history, but never sent on the step stream (it reads seq > last).
        db.add(AgentEvent(user_id=user.id, run_id=run_id, seq=0, agent="listener", kind=CANCEL_KIND,
                          title="Stop pressed"))
        await db.commit()
    return {"run_id": str(run_id), "status": "cancelling"}


def _sse(event: str, data: dict, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


@router.get("/runs/{run_id}/events")
async def run_events(
    run_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    session_factory=Depends(get_session_factory),
) -> StreamingResponse:
    """Server-Sent Events: one `step` event per trace step of the caller's own
    run, as the steps are committed, then `end`. Steps of other accounts'
    runs are never returned (the query is scoped to the caller)."""
    user_id = user.id
    scope = {k: v for k, v in db.info.items() if k.startswith("app.")}  # RLS scope (§12.7) for the poll sessions
    try:
        last_seq = int(request.headers.get("last-event-id", "0"))
    except ValueError:
        last_seq = 0

    async def stream():
        nonlocal last_seq
        started = time.monotonic()
        beat = started
        yield ": stream open\n\n"
        while time.monotonic() - started < STREAM_MAX_SECONDS:
            async with session_factory() as session:
                session.info.update(scope)
                rows = (
                    await session.scalars(
                        select(AgentEvent)
                        .where(AgentEvent.user_id == user_id, AgentEvent.run_id == run_id, AgentEvent.seq > last_seq)
                        .order_by(AgentEvent.seq)
                    )
                ).all()
            for row in rows:
                last_seq = row.seq
                yield _sse("step", TraceStepOut.model_validate(row).model_dump(mode="json"), row.seq)
                if row.kind in _END_KINDS:
                    yield _sse("end", {"run_id": str(run_id), "reason": "replied"})
                    return
            if await request.is_disconnected():
                return
            if time.monotonic() - beat > _HEARTBEAT_SECONDS:
                beat = time.monotonic()
                yield ": keep-alive\n\n"
            await asyncio.sleep(STREAM_POLL_SECONDS)
        yield _sse("end", {"run_id": str(run_id), "reason": "timeout"})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def get_tool_registry() -> ToolRegistry:
    return _registry
