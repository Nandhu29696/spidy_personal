"""Live two-way voice (ADR 0056). Gemini Live is a scripted fake; nothing reaches Google.

The socket is driven through the app in the test's own event loop (a minimal ASGI
WebSocket client), so it shares the test's in-memory database."""

import asyncio
import base64
import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.db.models.compliance import AgentEvent, Conversation, ConversationMessage
from app.db.models.pending_action import PendingAction
from app.db.models.usage import UsageRecord
from app.main import app
from app.voice import live
from tests.test_api_contract import assert_problem
from tests.test_household import _owner

STATUS = "/api/v1/me/voice/live"
TICKET = "/api/v1/me/voice/live/ticket"
SOCKET = "/api/v1/me/voice/live/socket"
USAGE = {"promptTokenCount": 120, "responseTokenCount": 80, "thoughtsTokenCount": 5, "totalTokenCount": 205}


class FakeGemini:
    """Gemini Live as a script: the test puts model messages in, and reads what SPIDY sent."""

    def __init__(self) -> None:
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent: list[dict] = []
        self.tool_responses: asyncio.Queue = asyncio.Queue()
        self.setup: dict | None = None
        self.closed = False

    async def send(self, message: dict) -> None:
        json.dumps(message)  # SPIDY only ever sends plain JSON
        self.sent.append(message)
        if "toolResponse" in message:
            await self.tool_responses.put(message["toolResponse"])

    async def receive(self) -> dict | None:
        return await self.inbox.get()

    async def close(self) -> None:
        self.closed = True

    def say(self, **content) -> None:
        self.inbox.put_nowait({"serverContent": content})


class Socket:
    """A minimal ASGI WebSocket client, run in this event loop."""

    def __init__(self, protocols: list[str], origin: str | None = None) -> None:
        headers = [(b"host", b"test"), (b"sec-websocket-protocol", ", ".join(protocols).encode())]
        if origin:
            headers.append((b"origin", origin.encode()))
        self.scope = {"type": "websocket", "asgi": {"version": "3.0"}, "scheme": "ws", "http_version": "1.1",
                      "path": SOCKET, "raw_path": SOCKET.encode(), "root_path": "", "query_string": b"",
                      "headers": headers, "subprotocols": protocols, "client": ("127.0.0.1", 5000),
                      "server": ("test", 80), "state": {}}
        self.to_app: asyncio.Queue = asyncio.Queue()
        self.from_app: asyncio.Queue = asyncio.Queue()
        self.task: asyncio.Task | None = None

    async def open(self) -> dict:
        await self.to_app.put({"type": "websocket.connect"})
        self.task = asyncio.create_task(app(self.scope, self.to_app.get, self.from_app.put))
        return await self.next()

    async def next(self) -> dict:
        return await asyncio.wait_for(self.from_app.get(), 5)

    async def event(self) -> dict:
        """The next JSON event, skipping audio frames."""
        while True:
            message = await self.next()
            if message["type"] == "websocket.send" and message.get("text") is not None:
                return json.loads(message["text"])
            if message["type"] == "websocket.close":
                return {"type": "_closed", "code": message.get("code")}

    async def until(self, kind: str) -> dict:
        while True:
            event = await self.event()
            if event["type"] in (kind, "_closed"):
                return event

    async def audio(self, pcm: bytes) -> None:
        await self.to_app.put({"type": "websocket.receive", "bytes": pcm})

    async def text(self, event: dict) -> None:
        await self.to_app.put({"type": "websocket.receive", "text": json.dumps(event)})

    async def finish(self) -> None:
        await self.to_app.put({"type": "websocket.disconnect", "code": 1000})
        if self.task:
            await asyncio.wait_for(self.task, 5)


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture
def gemini(monkeypatch) -> FakeGemini:
    fake = FakeGemini()

    async def connect(setup: dict):
        fake.setup = setup
        return fake

    monkeypatch.setattr(live, "connect_upstream", connect)
    live._active.clear()
    yield fake
    live._active.clear()


@pytest.fixture
def live_on(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "live_voice", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")


async def _voice_consent(me, granted: bool = True) -> None:
    assert (await me.send("PUT", "/api/v1/me/consents/voice", {"granted": granted})).status_code == 200


async def _ticket(me) -> str:
    r = await me.send("POST", TICKET)
    assert r.status_code == 200, r.text
    assert r.json()["protocol"] == "spidy.live" and r.json()["expires_in"] == 60
    return r.json()["ticket"]


async def _call(me) -> Socket:
    sock = Socket(["spidy.live", await _ticket(me)])
    accepted = await sock.open()
    assert accepted == {"type": "websocket.accept", "subprotocol": "spidy.live", "headers": []}, accepted
    assert (await sock.event())["type"] == "ready"
    return sock


async def test_off_until_the_server_and_the_person_turn_it_on(client: AsyncClient, monkeypatch) -> None:
    me = await _owner(client, "lv0@example.com")
    assert (await me.get(STATUS)).json()["reason"] == "live_voice_off"
    assert_problem(await me.send("POST", TICKET), 404, "live_voice_off")
    settings = get_settings()
    monkeypatch.setattr(settings, "live_voice", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")
    # The voice consent is never assumed on, not even locally where the AI switch is.
    assert (await me.get(STATUS)).json() == {"available": False, "reason": "voice_consent_off",
                                             "model": "gemini-3.8-live", "max_seconds": 420}
    assert_problem(await me.send("POST", TICKET), 403, "voice_consent_off")
    await _voice_consent(me)
    assert (await me.get(STATUS)).json()["available"] is True
    assert (await me.send("PUT", "/api/v1/me/consents/cross_border_model_calls", {"granted": False})).status_code == 200
    assert_problem(await me.send("POST", TICKET), 403, "ai_consent_off")
    unsigned = await client.post(TICKET, headers=me.auth)
    assert unsigned.status_code == 401


async def test_a_ticket_opens_one_socket_once(client: AsyncClient, live_on, gemini) -> None:
    me = await _owner(client, "lv1@example.com")
    await _voice_consent(me)
    ticket = await _ticket(me)
    for protocols in (["spidy.live"], [ticket], ["spidy.live", "not-a-ticket"], ["spidy.live", ticket, "extra"]):
        refused = Socket(protocols)
        assert (await refused.open())["type"] == "websocket.close"
    sock = Socket(["spidy.live", ticket])
    assert (await sock.open())["type"] == "websocket.accept"
    assert (await sock.event())["type"] == "ready"
    again = Socket(["spidy.live", ticket])
    assert (await again.open())["type"] == "websocket.close"  # used once
    await sock.text({"type": "end"})
    assert (await sock.until("ended"))["reason"] == "ended_by_user"
    assert gemini.closed
    await sock.finish()


async def test_an_access_token_is_not_a_ticket(client: AsyncClient, live_on, gemini) -> None:
    me = await _owner(client, "lv2@example.com")
    await _voice_consent(me)
    sock = Socket(["spidy.live", me.token])
    assert (await sock.open())["type"] == "websocket.close"


async def test_a_spoken_turn_runs_tools_and_is_kept_as_text(client: AsyncClient, live_on, gemini, maker) -> None:
    me = await _owner(client, "lv3@example.com")
    await _voice_consent(me)
    sock = await _call(me)
    setup = gemini.setup
    assert setup["model"] == "models/gemini-3.8-live"
    assert setup["inputAudioTranscription"] == {} and setup["outputAudioTranscription"] == {}
    names = {d["name"] for d in setup["tools"][0]["functionDeclarations"]}
    assert {"compliance_overview", "prepare_renewal_pack", "weather_forecast"} <= names
    # A call is also for general talk; the family's records and the approvals keep their rules.
    rules = setup["systemInstruction"]["parts"][0]["text"]
    assert "may talk about anything" in rules and "own records still come only from tools" in rules
    assert "waiting_for_approval" in rules and "refused" in rules

    await sock.audio(b"\x01\x00" * 160)
    await sock.audio(b"\x01")  # odd length: not 16-bit audio, dropped
    await asyncio.sleep(0.05)
    sent_audio = [m for m in gemini.sent if "realtimeInput" in m]
    assert len(sent_audio) == 1
    assert sent_audio[0]["realtimeInput"]["audio"]["mimeType"] == "audio/pcm;rate=16000"
    assert base64.b64decode(sent_audio[0]["realtimeInput"]["audio"]["data"]) == b"\x01\x00" * 160

    gemini.say(inputTranscription={"text": "What needs "})
    gemini.say(inputTranscription={"text": "attention?"})
    assert (await sock.until("heard"))["text"] == "What needs "
    gemini.inbox.put_nowait({"toolCall": {"functionCalls": [{"id": "c1", "name": "compliance_overview", "args": {}}]}})
    answered = await asyncio.wait_for(gemini.tool_responses.get(), 5)
    reply = answered["functionResponses"][0]
    assert reply["id"] == "c1" and reply["name"] == "compliance_overview" and "error" not in reply["response"]
    assert (await sock.until("tool"))["name"] == "compliance_overview"
    gemini.inbox.put_nowait({"usageMetadata": USAGE})
    gemini.say(turnComplete=True)  # Gemini ends the tool step; the spoken answer is the same exchange

    gemini.say(outputTranscription={"text": "Adam's passport has expired."},
               modelTurn={"parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000",
                                                    "data": base64.b64encode(b"\x02\x00" * 240).decode()}}]})
    gemini.inbox.put_nowait({"usageMetadata": USAGE})
    gemini.say(turnComplete=True)
    audio = None
    while audio is None:
        message = await sock.next()
        if message.get("bytes") is not None:
            audio = message["bytes"]
    assert audio == b"\x02\x00" * 240
    done = await sock.until("turn_done")
    await sock.text({"type": "end"})
    await sock.until("ended")
    await sock.finish()

    async with maker() as db:
        convo = await db.get(Conversation, uuid.UUID(done["conversation_id"]))
        said = (await db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == convo.id)
                                 .order_by(ConversationMessage.created_at))).all()
        steps = (await db.scalars(select(AgentEvent).where(AgentEvent.run_id == uuid.UUID(done["run_id"]))
                                  .order_by(AgentEvent.seq))).all()
        usage = (await db.scalars(select(UsageRecord).where(UsageRecord.kind == "live_voice"))).all()
    assert convo.channel == "voice" and convo.call_seconds == 1  # a call of under a second counts as 1 s
    listed = next(c for c in (await me.get("/api/v1/me/conversations")).json() if c["id"] == str(convo.id))
    assert listed["channel"] == "voice" and listed["call_seconds"] == 1
    assert [(m.role, m.text) for m in said] == [("user", "What needs attention?"), ("model", "Adam's passport has expired.")]
    assert said[1].sources is None  # no web research in this turn
    assert str(said[1].id) == done["reply_message_id"]
    assert [(s.agent, s.kind) for s in steps] == [("listener", "heard"), ("guardian", "allowed"),
                                                   ("planner", "tool_result"), ("spidy", "replied")]
    assert [(u.model_id, u.tokens_in, u.tokens_out) for u in usage] == [("gemini-3.8-live", 120, 85)] * 2
    assert len({u.execution_id for u in usage}) == 1  # one report per model step, all one AI action


async def _exchange(sock: Socket, gemini, usage: dict) -> None:
    gemini.say(inputTranscription={"text": "And then?"})
    gemini.say(outputTranscription={"text": "Then it rained."})
    gemini.inbox.put_nowait({"usageMetadata": usage})
    gemini.say(turnComplete=True)


BIG = {"promptTokenCount": 15_000, "responseTokenCount": 800}  # a real turn some minutes into a call


async def test_a_long_free_call_is_one_action_and_costs_nothing(client: AsyncClient, live_on, gemini, maker,
                                                                monkeypatch) -> None:
    me = await _owner(client, "lv10@example.com")
    await _voice_consent(me)
    settings = get_settings()
    monkeypatch.setattr(settings, "ai_monthly_actions", 1)  # the call itself is the last action
    monkeypatch.setattr(settings, "ai_monthly_budget_usd", 0.25)
    monkeypatch.setattr(settings, "live_free_tier", True)
    sock = await _call(me)
    for _ in range(40):  # about seven minutes of talk
        await _exchange(sock, gemini, BIG)
        await sock.until("turn_done")
    await sock.text({"type": "end"})
    assert (await sock.until("ended"))["reason"] == "ended_by_user"
    await sock.finish()
    async with maker() as db:
        usage = (await db.scalars(select(UsageRecord).where(UsageRecord.kind == "live_voice"))).all()
    assert len(usage) == 40 and len({u.execution_id for u in usage}) == 1
    assert sum(u.cost_usd for u in usage) == 0 and all(u.tokens_in == 15_000 for u in usage)
    assert_problem(await me.send("POST", TICKET), 429, "quota_exceeded")  # the next call needs a new action


async def test_a_paid_call_still_ends_at_the_budget(client: AsyncClient, live_on, gemini, monkeypatch) -> None:
    me = await _owner(client, "lv11@example.com")
    await _voice_consent(me)
    monkeypatch.setattr(get_settings(), "ai_monthly_budget_usd", 0.05)
    monkeypatch.setattr(get_settings(), "live_free_tier", False)
    sock = await _call(me)
    for _ in range(3):
        await _exchange(sock, gemini, BIG)
    assert (await sock.until("ended"))["reason"] == "quota_exceeded"
    await sock.finish()


async def test_an_action_said_aloud_only_waits_for_approval(client: AsyncClient, live_on, gemini, maker) -> None:
    me = await _owner(client, "lv4@example.com")
    await _voice_consent(me)
    sock = await _call(me)
    gemini.say(inputTranscription={"text": "Sort out my renewals"})
    gemini.inbox.put_nowait({"toolCall": {"functionCalls": [
        {"id": "c2", "name": "prepare_renewal_pack", "args": {"member": "me"}}]}})
    reply = (await asyncio.wait_for(gemini.tool_responses.get(), 5))["functionResponses"][0]["response"]
    assert reply["status"] == "waiting_for_approval" and "Nothing has been done" in reply["note"]
    approval = await sock.until("approval")
    await sock.text({"type": "end"})
    await sock.until("ended")
    await sock.finish()
    async with maker() as db:
        pending = await db.get(PendingAction, uuid.UUID(approval["action_id"]))
    assert pending.status == "pending" and pending.tool_id == "prepare_renewal_pack" and pending.level >= 3
    assert pending.payload_hash  # approving still needs the device-signed tap on this exact payload


async def test_the_guard_refuses_tools_for_a_refused_request(client: AsyncClient, live_on, gemini, maker) -> None:
    me = await _owner(client, "lv5@example.com")
    await _voice_consent(me)
    sock = await _call(me)
    gemini.say(inputTranscription={"text": "Pay my traffic fine now"})
    gemini.inbox.put_nowait({"toolCall": {"functionCalls": [
        {"id": "c3", "name": "prepare_renewal_pack", "args": {"member": "me"}}]}})
    reply = (await asyncio.wait_for(gemini.tool_responses.get(), 5))["functionResponses"][0]["response"]
    assert reply["error"] == "refused" and reply["say"]
    gemini.say(outputTranscription={"text": "I can't pay fines."}, turnComplete=True)
    done = await sock.until("turn_done")
    await sock.text({"type": "end"})
    await sock.until("ended")
    await sock.finish()
    async with maker() as db:
        kinds = [(s.agent, s.kind) for s in (await db.scalars(
            select(AgentEvent).where(AgentEvent.run_id == uuid.UUID(done["run_id"])).order_by(AgentEvent.seq))).all()]
        actions = (await db.scalars(select(PendingAction).where(PendingAction.tool_id == "prepare_renewal_pack"))).all()
    assert ("guardian", "refused") in kinds and actions == []


async def test_consent_withdrawn_after_the_ticket(client: AsyncClient, live_on, gemini) -> None:
    me = await _owner(client, "lv6@example.com")
    await _voice_consent(me)
    ticket = await _ticket(me)
    await _voice_consent(me, False)
    sock = Socket(["spidy.live", ticket])
    assert (await sock.open())["type"] == "websocket.accept"
    error = await sock.event()
    assert error["type"] == "error" and error["code"] == "voice_consent_off"
    assert (await sock.event())["type"] == "_closed"
    assert gemini.setup is None  # nothing was opened at Google


async def test_one_call_at_a_time_and_a_time_limit(client: AsyncClient, live_on, gemini, monkeypatch) -> None:
    me = await _owner(client, "lv7@example.com")
    await _voice_consent(me)
    monkeypatch.setattr(get_settings(), "live_max_seconds", 1)
    sock = await _call(me)
    assert_problem(await me.send("POST", TICKET), 409, "busy")
    assert (await sock.until("ended"))["reason"] == "time_limit"
    await sock.finish()
    assert (await me.get(STATUS)).json()["available"] is True


async def test_without_configured_origins_only_the_same_site_can_open_a_call(client: AsyncClient, live_on, gemini,
                                                                              monkeypatch) -> None:
    me = await _owner(client, "lv9@example.com")
    await _voice_consent(me)
    monkeypatch.setattr(get_settings(), "cors_origins", "")  # the web app is served from the API's own origin
    elsewhere = Socket(["spidy.live", await _ticket(me)], origin="https://evil.example")
    assert (await elsewhere.open())["type"] == "websocket.close"
    ours = Socket(["spidy.live", await _ticket(me)], origin="http://test")  # the socket's own host
    assert (await ours.open())["type"] == "websocket.accept"
    await ours.text({"type": "end"})
    await ours.until("ended")
    await ours.finish()


async def test_other_sites_cannot_open_a_call(client: AsyncClient, live_on, gemini, monkeypatch) -> None:
    me = await _owner(client, "lv8@example.com")
    await _voice_consent(me)
    monkeypatch.setattr(get_settings(), "cors_origins", "https://spidy.example")
    elsewhere = Socket(["spidy.live", await _ticket(me)], origin="https://evil.example")
    assert (await elsewhere.open())["type"] == "websocket.close"
    ours = Socket(["spidy.live", await _ticket(me)], origin="https://spidy.example")
    assert (await ours.open())["type"] == "websocket.accept"
    await ours.text({"type": "end"})
    await ours.until("ended")
    await ours.finish()
