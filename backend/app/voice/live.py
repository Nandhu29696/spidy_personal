"""Live two-way voice with Gemini Live (ADR 0056).

- `GET  /me/voice/live`          whether this person can start a live call, and if not, why.
- `POST /me/voice/live/ticket`   a one-time, 60-second ticket for the socket (device-signed).
- `WS   /me/voice/live/socket`   the call: the ticket goes in the WebSocket protocol header
                                 (`spidy.live`, ticket), never in the address.

The browser streams microphone audio (16 kHz, 16-bit mono PCM, binary frames) to this
server, which relays it to Gemini Live and relays the spoken answer (24 kHz PCM, binary
frames) back, with JSON events for the transcripts, tools and approvals. The Gemini key
never reaches the browser. No audio is stored anywhere; each finished turn is kept as
text in a conversation, as typed chat is.

SPIDY's rules apply to what is said: Live gets the same tools as typed chat; level 0-1
tools run through the registry, level 2+ only become a PendingAction through the same
`create_proposal` path (approving still needs the device-signed tap), and the guard
checks the person's words for the turn before any tool runs.
"""

import asyncio
import base64
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, Protocol
from urllib.parse import urlsplit

import jwt
from fastapi import APIRouter, Depends, HTTPException, WebSocket, status
from starlette.websockets import WebSocketState

from app.agent import arabic, conversations
from app.agent.router import get_tool_registry
from app.agent.service import _SYSTEM_PROMPT, _brief, _remember, create_proposal, sources_of
from app.auth.demo import demo_over
from app.auth.deps import get_current_user
from app.compliance.guard import GuardDecision, check_request
from app.compliance.service import Trace, uae_now_words
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.rate_limit import ai_rate_limit
from app.core.time import utcnow
from app.db.models.device import Device
from app.db.models.user import User
from app.db.session import get_db, get_session_factory
from app.db.tenancy import set_user_context
from app.household import service as hs
from app.household.ai_consent import ai_allowed, require_ai_consent
from app.household.service import mask_card_numbers
from app.providers.gateway import Metered, check_allowance
from app.providers.gemini import get_llm_provider
from app.security.nonce_cache import NonceCache, get_nonce_cache
from app.security.signing import verify_device_signature
from app.tools import ToolContext, ToolRegistry

logger = logging.getLogger("spidy.live")
router = APIRouter(prefix="/me/voice", tags=["voice"])

PROTOCOL = "spidy.live"
TICKET_SECONDS = 60
VOICE_PURPOSE = "voice"  # the person's own "Live voice" consent; never assumed on
VOICE_CHANNEL = "voice"  # conversations held in a live call
IN_MIME = "audio/pcm;rate=16000"
MAX_AUDIO_FRAME = 64 * 1024
GEMINI_LIVE_URL = ("wss://generativelanguage.googleapis.com/ws/"
                   "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")

# A live call is also company: general talk is answered from the model's own knowledge, the family's
# records still only from tools, and the guard and approvals are unchanged.
_LIVE_RULES = (
    " You are in a live spoken conversation, and the user may talk about anything, not only their family or this "
    "app: how their day went, cricket and other sports, films, science, history, cooking, travel, advice or a "
    "joke. Join in like good company: answer from your own knowledge at once, without a tool, and give an opinion "
    "when asked for one, and often end with a short, natural question. If you are not sure of a fact, say so. Do "
    "not steer back to documents or renewals, and do not list what you can do, unless they ask. Only for "
    "something that changes, such as a live score, today's result or a price, call web_research once (news_brief "
    "for news); if it is unavailable, say in a few words that you can't check it live, then keep the talk going "
    "with something you do know about the subject; this replaces any note in the tool result about suggesting a "
    "website. Keep answers to one to three short sentences, longer only if they ask for more, and stop at once "
    "when the user interrupts. The user's own records still come only from tools, never from memory or guesses. "
    "When a tool result says waiting_for_approval, say it is waiting for their approval in the SPIDY app; never "
    "say it is done. When a tool result says refused, say its 'say' text and nothing else about it."
)

_REASONS = {
    "live_voice_off": (404, "Live voice is not turned on on this server."),
    "ai_consent_off": (403, "AI processing outside the UAE is off, so live voice is paused. You can turn it on in "
                            "Privacy. Everything else still works."),
    "voice_consent_off": (403, "Live voice is off. Turn on Live voice in Privacy: your voice goes to Google to "
                               "understand you, and nothing is recorded."),
    "busy": (409, "A live call is already open for this account. End it first."),
}

# People with a call open in this process: one call at a time each.
_active: set[uuid.UUID] = set()


def _server_on() -> bool:
    s = get_settings()
    return s.live_voice == "gemini" and bool(s.gemini_api_key)


async def voice_consented(db, user_id: uuid.UUID) -> bool:
    row = await hs.consent_state(db, user_id, VOICE_PURPOSE)
    return bool(row and row.granted)


async def _why_not(db, user_id: uuid.UUID) -> str | None:
    if not _server_on():
        return "live_voice_off"
    if not await ai_allowed(db, user_id):
        return "ai_consent_off"
    if not await voice_consented(db, user_id):
        return "voice_consent_off"
    if user_id in _active:
        return "busy"
    return None


@router.get("/live")
async def live_status(user: User = Depends(get_current_user), db=Depends(get_db)) -> dict:
    s = get_settings()
    why = await _why_not(db, user.id)
    return {"available": why is None, "reason": why, "model": s.live_model if _server_on() else None,
            "max_seconds": s.live_max_seconds}


@router.post("/live/ticket", dependencies=[Depends(ai_rate_limit)])
async def live_ticket(user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
                      db=Depends(get_db)) -> dict:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")
    if _server_on():
        await require_ai_consent(db, user.id)  # the person's voice leaves for Google: 403 ai_consent_off
    why = await _why_not(db, user.id)
    if why is not None:
        code, detail = _REASONS[why]
        raise ProblemException(code, detail, code=why)
    await check_allowance(db, user.id)  # 429 quota_exceeded
    s = get_settings()
    now = int(time.time())
    ticket = jwt.encode({"type": "live_voice", "sub": str(user.id), "device_id": str(device.id),
                         "jti": uuid.uuid4().hex, "iat": now, "exp": now + TICKET_SECONDS},
                        s.jwt_secret, algorithm=s.jwt_algorithm)
    return {"ticket": ticket, "protocol": PROTOCOL, "path": "/api/v1/me/voice/live/socket",
            "expires_in": TICKET_SECONDS, "max_seconds": s.live_max_seconds}


# ---------------------------------------------------------------- Gemini Live
class Upstream(Protocol):
    async def send(self, message: dict) -> None: ...

    async def receive(self) -> dict | None: ...  # None once the model side has closed

    async def close(self) -> None: ...


class LiveUnavailable(Exception):
    pass


class _GeminiLive:
    def __init__(self, ws: Any) -> None:
        self._ws = ws

    async def send(self, message: dict) -> None:
        await self._ws.send(json.dumps(message, ensure_ascii=False, default=str))

    async def receive(self) -> dict | None:
        import websockets

        try:
            raw = await self._ws.recv()
        except websockets.ConnectionClosed:
            return None
        return json.loads(raw)

    async def close(self) -> None:
        await self._ws.close()


async def connect_gemini(setup: dict) -> Upstream:
    """Opens a Gemini Live session. The key goes in a header, never in the address."""
    import websockets

    ws = await websockets.connect(GEMINI_LIVE_URL, additional_headers={"x-goog-api-key": get_settings().gemini_api_key},
                                  max_size=None, open_timeout=15)
    try:
        await ws.send(json.dumps({"setup": setup}, ensure_ascii=False))
        first = json.loads(await asyncio.wait_for(ws.recv(), 15))
    except Exception:
        await ws.close()
        raise
    if "setupComplete" not in first:
        await ws.close()
        raise LiveUnavailable("Gemini Live refused the session setup")
    return _GeminiLive(ws)


# Tests replace this with a scripted model; nothing in tests reaches Google.
connect_upstream: Callable[[dict], Awaitable[Upstream]] = connect_gemini


def tool_llm():
    """The model a tool may call (web_research), metered per turn; None without a key."""
    try:
        return get_llm_provider()
    except HTTPException:
        return None


def setup_message(tools: ToolRegistry) -> dict:
    s = get_settings()
    return {
        "model": f"models/{s.live_model}",
        "generationConfig": {"responseModalities": ["AUDIO"],
                             "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": s.live_voice_name}}}},
        "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT.format(today=uae_now_words()) + _LIVE_RULES}]},
        "tools": [{"functionDeclarations": [
            {"name": spec.tool_id, "description": spec.description, "parameters": spec.input_schema}
            for spec in tools.model_tools()]}],
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
    }


# ---------------------------------------------------------------- the socket
async def _refuse(ws: WebSocket, code: str, detail: str) -> None:
    await ws.send_text(json.dumps({"type": "error", "code": code, "message": detail}))
    await ws.close(code=1008)


def _origin_allowed(origin: str, host: str | None, allowed: list[str]) -> bool:
    """A browser page may open the call only from SPIDY's own site: one of the configured origins, or,
    when none are configured (the web app on the same origin as the API), the same host the socket is on.
    No Origin at all means a native app, not a web page; the one-time ticket still applies."""
    if not origin:
        return True
    if allowed:
        return origin in allowed
    return bool(host) and urlsplit(origin).netloc.lower() == host.lower()


@router.websocket("/live/socket")
async def live_socket(ws: WebSocket, session_factory=Depends(get_session_factory),
                      nonce_cache: NonceCache = Depends(get_nonce_cache), tools: ToolRegistry = Depends(get_tool_registry),
                      llm=Depends(tool_llm)) -> None:
    s = get_settings()
    offered = [p.strip() for p in ws.scope.get("subprotocols") or []]
    tickets = [p for p in offered if p != PROTOCOL]
    origin = (ws.headers.get("origin") or "").rstrip("/")
    if PROTOCOL not in offered or len(tickets) != 1 or not _origin_allowed(origin, ws.headers.get("host"), s.cors_origin_list):
        await ws.close(code=1008)  # before accepting: the browser sees a refused handshake
        return
    try:
        claims = jwt.decode(tickets[0], s.jwt_secret, algorithms=[s.jwt_algorithm])
        if claims.get("type") != "live_voice":
            raise ValueError("not a live voice ticket")
        user_id, device_id = uuid.UUID(claims["sub"]), uuid.UUID(claims["device_id"])
        fresh = await nonce_cache.claim(f"live-ticket:{claims['jti']}", TICKET_SECONDS + 30)
    except Exception:  # noqa: BLE001 — a bad, expired or reused ticket, or the nonce store is down: refuse
        fresh = False
    if not fresh:
        await ws.close(code=1008)
        return

    async with session_factory() as db:
        await set_user_context(db, user_id)
        user = await db.get(User, user_id)
        device = await db.get(Device, device_id)
        await ws.accept(subprotocol=PROTOCOL)
        if (user is None or user.status != "active" or demo_over(user) or device is None
                or device.user_id != user_id or device.revoked_at is not None):
            return await _refuse(ws, "signed_out", "Sign in again to talk live.")
        try:
            await require_ai_consent(db, user_id)  # checked again: it may have changed since the ticket
        except ProblemException:
            return await _refuse(ws, "ai_consent_off", _REASONS["ai_consent_off"][1])
        why = await _why_not(db, user_id)
        if why is not None:
            return await _refuse(ws, why, _REASONS[why][1])
        try:
            await check_allowance(db, user_id)
        except ProblemException as exc:
            return await _refuse(ws, "quota_exceeded", str(exc.detail))

        _active.add(user_id)
        try:
            try:
                upstream = await connect_upstream(setup_message(tools))
            except Exception as exc:  # noqa: BLE001 — never echo the provider's error (it may name the request)
                logger.warning("gemini live unavailable: %s", type(exc).__name__)
                return await _refuse(ws, "model_unavailable", "Live voice is not available right now. Try again soon.")
            bridge = LiveBridge(db=db, ws=ws, upstream=upstream, tools=tools, llm=llm, user_id=user_id,
                                device_id=device_id, max_seconds=s.live_max_seconds, model=s.live_model)
            await bridge.run()
        finally:
            _active.discard(user_id)


# ---------------------------------------------------------------- the bridge
class _Turn:
    """One exchange: what the person said, what SPIDY said, and its run in the activity trace.
    Its model use is metered under the call, so a whole call is one AI action (ADR 0071)."""

    def __init__(self, db, user_id: uuid.UUID, llm, call_id: uuid.UUID) -> None:
        self.run_id = uuid.uuid4()
        self.trace = Trace(db, user_id, self.run_id)
        self.metered = Metered(llm, db, user_id=user_id, kind="live_voice", execution_id=call_id)
        self.heard: list[str] = []
        self.said: list[str] = []
        self.checked = False
        self.blocked: GuardDecision | None = None
        # Gemini ends the step that called tools with its own turnComplete, then speaks the
        # answer as a second step: the exchange ends only after that answer.
        self.answer_due = False

    @property
    def heard_text(self) -> str:
        return mask_card_numbers("".join(self.heard).strip())

    @property
    def said_text(self) -> str:
        return "".join(self.said).strip()


class LiveBridge:
    def __init__(self, *, db, ws: WebSocket, upstream: Upstream, tools: ToolRegistry, llm, user_id: uuid.UUID,
                 device_id: uuid.UUID, max_seconds: int, model: str) -> None:
        self.db, self.ws, self.upstream, self.tools, self.llm = db, ws, upstream, tools, llm
        self.user_id, self.device_id, self.max_seconds, self.model = user_id, device_id, max_seconds, model
        self.call_id = uuid.uuid4()
        self.turn: _Turn | None = None
        self.last_metered: Metered | None = None
        self.conversation = None
        self._stop = asyncio.Event()

    async def _send(self, event: dict) -> None:
        if self.ws.application_state == WebSocketState.CONNECTED:
            await self.ws.send_text(json.dumps(event, ensure_ascii=False, default=str))

    async def run(self) -> str:
        started = time.monotonic()
        await self._send({"type": "ready", "max_seconds": self.max_seconds, "model": self.model})
        browser = asyncio.create_task(self._from_browser())
        model = asyncio.create_task(self._from_model())
        done, _ = await asyncio.wait({browser, model}, timeout=self.max_seconds, return_when=asyncio.FIRST_COMPLETED)
        reason = "time_limit"
        for task in done:
            try:
                reason = task.result()
            except Exception as exc:  # noqa: BLE001
                logger.warning("live call failed: %s", type(exc).__name__)
                reason = "error"
            break
        # The browser side never touches the database, so it can be cancelled. The model side is
        # stopped between messages instead: cancelling it inside a database call would lose the turn.
        self._stop.set()
        browser.cancel()
        await asyncio.gather(browser, return_exceptions=True)
        try:
            await asyncio.wait_for(asyncio.shield(model), 15)
        except asyncio.TimeoutError:
            model.cancel()
        await asyncio.gather(model, return_exceptions=True)
        try:
            await self._finish_turn()
            if self.conversation is not None:  # the chat list shows how long the call lasted
                self.conversation.call_seconds = max(1, round(time.monotonic() - started))
                await self.db.commit()
        except Exception as exc:  # noqa: BLE001 — the call is over either way; keep what was committed
            logger.warning("live turn not saved: %s", type(exc).__name__)
            await self.db.rollback()
        try:
            await self.upstream.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            await self._send({"type": "ended", "reason": reason,
                              "conversation_id": str(self.conversation.id) if self.conversation else None})
            await self.ws.close()
        except Exception:  # noqa: BLE001 — the browser already left
            pass
        return reason

    async def _from_browser(self) -> str:
        while True:
            message = await self.ws.receive()
            if message["type"] == "websocket.disconnect":
                return "browser_left"
            chunk = message.get("bytes")
            if chunk is not None:
                if 0 < len(chunk) <= MAX_AUDIO_FRAME and len(chunk) % 2 == 0:
                    await self.upstream.send({"realtimeInput": {"audio": {
                        "data": base64.b64encode(chunk).decode(), "mimeType": IN_MIME}}})
                continue
            try:
                event = json.loads(message.get("text") or "{}")
            except ValueError:
                continue
            if event.get("type") == "end":
                return "ended_by_user"
            if event.get("type") == "mic_off":
                await self.upstream.send({"realtimeInput": {"audioStreamEnd": True}})

    async def _next_from_model(self) -> dict | None:
        """The model's next message, or None once the call is stopping."""
        receive = asyncio.ensure_future(self.upstream.receive())
        stop = asyncio.ensure_future(self._stop.wait())
        done, _ = await asyncio.wait({receive, stop}, return_when=asyncio.FIRST_COMPLETED)
        if receive in done:
            stop.cancel()
            return receive.result() if not self._stop.is_set() else None
        receive.cancel()
        await asyncio.gather(receive, return_exceptions=True)
        return None

    async def _from_model(self) -> str:
        while True:
            if self._stop.is_set():
                return "stopped"
            message = await self._next_from_model()
            if self._stop.is_set():
                return "stopped"
            if message is None or "goAway" in message:
                return "model_closed"
            if "usageMetadata" in message:
                await self._meter(message["usageMetadata"])
            if "toolCall" in message:
                await self._tools(message["toolCall"].get("functionCalls") or [])
            content = message.get("serverContent") or {}
            if "inputTranscription" in content:
                text = str(content["inputTranscription"].get("text") or "")
                if text:
                    self._current().heard.append(text)
                    await self._send({"type": "heard", "text": text})
            if "outputTranscription" in content:
                text = str(content["outputTranscription"].get("text") or "")
                if text:
                    self._current().said.append(text)
                    self._current().answer_due = False
                    await self._send({"type": "said", "text": text})
            for part in (content.get("modelTurn") or {}).get("parts") or []:
                inline = part.get("inlineData") or {}
                if inline.get("data") and str(inline.get("mimeType", "")).startswith("audio/"):
                    self._current().answer_due = False
                    if self.ws.application_state == WebSocketState.CONNECTED:
                        await self.ws.send_bytes(base64.b64decode(inline["data"]))
            if content.get("interrupted"):
                await self._send({"type": "interrupted"})
            if content.get("turnComplete"):
                if self.turn is not None and self.turn.answer_due:
                    self.turn.answer_due = False  # the tool step ended; its spoken answer follows
                    continue
                await self._finish_turn()
                try:
                    await check_allowance(self.db, self.user_id)
                except ProblemException as exc:
                    # The count of actions is checked when a call starts: a call that began as the last
                    # one may finish. A money limit still ends it.
                    if (exc.extra or {}).get("limit") != "actions":
                        return "quota_exceeded"

    def _current(self) -> _Turn:
        if self.turn is None:
            self.turn = _Turn(self.db, self.user_id, self.llm, self.call_id)
        return self.turn

    async def _meter(self, meta: dict) -> None:
        """Each usage report is metered under the turn it belongs to (or the one just finished)."""
        target = self.turn.metered if self.turn is not None else self.last_metered
        if target is None:
            target = self._current().metered
        target.record({"model": self.model, "prompt_tokens": int(meta.get("promptTokenCount") or 0),
                       "output_tokens": int(meta.get("responseTokenCount") or 0) + int(meta.get("thoughtsTokenCount") or 0)},
                      time.perf_counter(), free=get_settings().live_free_tier)
        if self.turn is None:  # late report: no turn will commit it
            await self.db.commit()

    def _check(self, turn: _Turn) -> None:
        """The guard, on the person's words for this turn, once, before any tool runs."""
        if turn.checked:
            return
        turn.checked = True
        heard = turn.heard_text
        turn.trace.add("listener", "heard", heard[:300] or "(speech)", {"live": True})
        decision = check_request(heard) if heard else GuardDecision(blocked=False)
        if decision.blocked:
            turn.blocked = decision
            turn.trace.add("guardian", "refused", f"Blocked: {decision.category}", {"category": decision.category})
        else:
            turn.trace.add("guardian", "allowed", "Request is within SPIDY's allowed actions")

    async def _tools(self, calls: list[dict]) -> None:
        turn = self._current()
        turn.answer_due = True
        self._check(turn)
        responses = []
        for call in calls:
            name, args = str(call.get("name") or ""), call.get("args") or {}
            response = await self._one_tool(turn, name, args if isinstance(args, dict) else {})
            responses.append({"id": call.get("id"), "name": name, "response": response})
        await self.db.commit()
        await self.upstream.send({"toolResponse": {"functionResponses": responses}})

    async def _one_tool(self, turn: _Turn, name: str, args: dict) -> dict:
        if turn.blocked is not None:
            return {"error": "refused", "say": turn.blocked.reply}
        spec = self.tools.get(name)
        if spec is None or not spec.exposed_to_model:
            turn.trace.add("guardian", "rejected", f"Unknown tool {name}")
            return {"error": "unknown_tool"}
        context = ToolContext(user_id=self.user_id, device_id=self.device_id, llm=turn.metered)
        level = spec.effective_level(args)
        if level >= 2:  # never runs in the call: a PendingAction for the device-signed tap
            lang = arabic.language_of(turn.heard_text)
            pending, summary, error = await create_proposal(spec, name, args, context, self.db, turn.trace, level, lang,
                                                              turn.heard_text or "")
            if error is not None:
                return error
            await self.db.commit()
            await self._send({"type": "approval", "action_id": str(pending.id), "summary": summary})
            return {"status": "waiting_for_approval", "summary": summary,
                    "note": "Nothing has been done yet. Tell the user it is waiting for their approval in the app."}
        started = time.perf_counter()
        result = await self.tools.invoke(name, args, context, self.db)
        turn.trace.add(spec.agent, "tool_result",
                       f"{name}: {'ok' if result.ok else result.data.get('error', 'failed')}", _brief(result.data),
                       duration_ms=int((time.perf_counter() - started) * 1000))
        await self._send({"type": "tool", "name": name, "agent": spec.agent, "ok": result.ok})
        return result.data

    async def _finish_turn(self) -> None:
        turn, self.turn = self.turn, None
        if turn is None:
            return
        self.last_metered = turn.metered
        heard, said = turn.heard_text, turn.said_text
        if not heard and not said:  # usage only, e.g. a report between turns
            await self.db.commit()
            return
        self._check(turn)
        turn.trace.add("spidy", "replied", said[:300] or "(no words)", {"total_ms": turn.trace.elapsed_ms(), "live": True})
        if self.conversation is None:
            self.conversation = await conversations.open_conversation(self.db, self.user_id, heard or said, new=True)
            self.conversation.channel = VOICE_CHANNEL
        reply_id = _remember(self.db, self.conversation, heard or "(speech)", said or "(no words)",
                             sources_of(turn.trace.steps, said))
        await self.db.commit()
        await self._send({"type": "turn_done", "run_id": str(turn.run_id), "conversation_id": str(self.conversation.id),
                          "reply_message_id": str(reply_id), "at": utcnow().isoformat()})
