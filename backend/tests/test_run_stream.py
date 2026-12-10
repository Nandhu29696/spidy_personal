"""Phase 2, P1: client-chosen run ids, the SSE step stream, L2 proposals and
app-only tools."""

import json
import uuid

from httpx import AsyncClient

from app.agent import router as agent_router
from app.agent.service import run_agent_turn
from app.main import app
from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext, ToolRegistry, ToolResult
from app.tools.base import Proposal, SimpleToolSpec
from tests.test_agent import _override_llm, _post_signed, _signup_login_and_register_device


def _events(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.split("\n\n"):
        lines = [line for line in block.splitlines() if not line.startswith(":")]
        event = next((line[7:] for line in lines if line.startswith("event: ")), None)
        data = next((line[6:] for line in lines if line.startswith("data: ")), None)
        if event and data:
            out.append((event, json.loads(data)))
    return out


async def test_run_streams_its_steps_in_order(client: AsyncClient) -> None:
    token, key, device_id = await _signup_login_and_register_device(client, "stream1@example.com")
    _override_llm([LLMResponse(text="Hello.", tool_calls=[])])
    run_id = str(uuid.uuid4())
    sent = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "hi", "run_id": run_id})
    assert sent.status_code == 200, sent.text
    assert sent.json()["run_id"] == run_id

    resp = await client.get(f"/api/v1/agent/runs/{run_id}/events", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = _events(resp.text)
    kinds = [d["kind"] for e, d in events if e == "step"]
    assert kinds == ["heard", "allowed", "thought", "replied"]
    assert events[-1] == ("end", {"run_id": run_id, "reason": "replied"})


async def test_stream_resumes_after_last_event_id(client: AsyncClient) -> None:
    token, key, device_id = await _signup_login_and_register_device(client, "stream2@example.com")
    _override_llm([LLMResponse(text="Hello.", tool_calls=[])])
    run_id = str(uuid.uuid4())
    await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "hi", "run_id": run_id})
    resp = await client.get(f"/api/v1/agent/runs/{run_id}/events",
                            headers={"Authorization": f"Bearer {token}", "Last-Event-ID": "2"})
    assert [d["seq"] for e, d in _events(resp.text) if e == "step"] == [3, 4]


async def test_stream_never_shows_another_accounts_run(client: AsyncClient, monkeypatch) -> None:
    owner_token, key, device_id = await _signup_login_and_register_device(client, "stream3@example.com")
    other_token, _, _ = await _signup_login_and_register_device(client, "stream4@example.com")
    _override_llm([LLMResponse(text="Private.", tool_calls=[])])
    run_id = str(uuid.uuid4())
    await _post_signed(client, "/api/v1/agent/message", key, device_id, owner_token, {"text": "hi", "run_id": run_id})

    monkeypatch.setattr(agent_router, "STREAM_MAX_SECONDS", 0.3)
    monkeypatch.setattr(agent_router, "STREAM_POLL_SECONDS", 0.05)
    resp = await client.get(f"/api/v1/agent/runs/{run_id}/events", headers={"Authorization": f"Bearer {other_token}"})
    events = _events(resp.text)
    assert [e for e, _ in events] == ["end"]
    assert events[0][1]["reason"] == "timeout"
    assert (await client.get(f"/api/v1/agent/runs/{run_id}/events")).status_code == 401


async def test_reused_run_id_is_rejected(client: AsyncClient) -> None:
    token, key, device_id = await _signup_login_and_register_device(client, "stream5@example.com")
    _override_llm([LLMResponse(text="One.", tool_calls=[]), LLMResponse(text="Two.", tool_calls=[])])
    run_id = str(uuid.uuid4())
    first = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "hi", "run_id": run_id})
    again = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "hi", "run_id": run_id})
    assert first.status_code == 200 and again.status_code == 409


# ------------------------------------------------------------- levels and app-only tools


class _Recorder:
    def __init__(self) -> None:
        self.ran: list[dict] = []

    async def handler(self, args, context, db):
        self.ran.append(args)
        return ToolResult(ok=True, data={"ok": True}, spoken_hint="Done.")


async def _prepare(args, context, db):
    return Proposal(args=dict(args), summary="Add it to the shared list?")


class _FakeLLM:
    def __init__(self, responses):
        self._responses = list(responses)
        self.declared: list[list[str]] = []

    async def complete(self, *, system_prompt, history, tools):
        self.declared.append([t.name for t in tools])
        return self._responses.pop(0)


async def test_shared_write_becomes_an_l2_proposal_and_own_write_runs(db_session) -> None:
    from app.db.models.user import User
    from app.db.models.device import Device

    user = User(email="levels@example.com")
    db_session.add(user)
    await db_session.flush()
    device = Device(user_id=user.id, name="d", platform="web", identity_pubkey="k")
    db_session.add(device)
    await db_session.commit()

    rec = _Recorder()
    registry = ToolRegistry()
    registry.register(SimpleToolSpec(
        tool_id="list_add", description="", input_schema={"type": "object"}, risk_level=1, handler=rec.handler,
        prepare=_prepare, level_for=lambda a: 2 if a.get("shared") else 1,
    ))
    registry.register(SimpleToolSpec(
        tool_id="secret_delete", description="", input_schema={"type": "object"}, risk_level=3, handler=rec.handler,
        exposed_to_model=False,
    ))
    context = ToolContext(user_id=user.id, device_id=device.id)

    own = _FakeLLM([LLMResponse(text="", tool_calls=[ToolCall(call_id="c1", name="list_add", args={"item": "milk"})]),
                    LLMResponse(text="Added.", tool_calls=[])])
    result = await run_agent_turn(user_text="add milk", context=context, llm=own, tools=registry, db=db_session)
    assert rec.ran == [{"item": "milk"}] and result.pending_action is None
    assert own.declared[0] == ["list_add"]  # the app-only tool is never declared

    shared = _FakeLLM([LLMResponse(text="", tool_calls=[ToolCall(call_id="c1", name="list_add", args={"item": "eggs", "shared": True})])])
    result = await run_agent_turn(user_text="add eggs for everyone", context=context, llm=shared, tools=registry, db=db_session)
    assert rec.ran == [{"item": "milk"}]  # not run
    assert result.pending_action.level == 2 and result.pending_action.payload_hash

    sneaky = _FakeLLM([LLMResponse(text="", tool_calls=[ToolCall(call_id="c1", name="secret_delete", args={})]),
                       LLMResponse(text="I can't.", tool_calls=[])])
    result = await run_agent_turn(user_text="delete it", context=context, llm=sneaky, tools=registry, db=db_session)
    assert result.pending_action is None and len(rec.ran) == 1
    assert any(s.kind == "rejected" for s in result.trace)
