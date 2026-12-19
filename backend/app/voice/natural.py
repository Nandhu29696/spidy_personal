"""SPIDY's natural speaking voice (ADR 0055): a reply read by a Gemini TTS model.

- `GET  /me/voice/natural`  says whether the natural voice is on for this server and caller.
- `POST /me/voice/natural`  speaks ONE of SPIDY's own replies, named by its message id.

Like the personal voice (app/voice/speak.py), it takes a message id, never free
text, and only SPIDY's replies in the caller's own conversations. Unlike it, the
voice is a stock synthetic voice, not a real person's, so the "repeats the user's
words" check does not apply.

It is a model call like chat: the reply text goes to Google, so it needs the AI
consent, counts against the monthly allowance and the hourly AI limit, and is
metered as kind "speech". The message id is the action id, so reading the same
reply again is one action, and a recent reading is replayed from memory instead
of being billed again. No recording of the person is made or stored.

When Google refuses a reading (its quota or an overload), the route does not wait:
it tries the second model once, and if that is refused too, the natural voice
pauses for five minutes. While it is paused a reading is refused at once with
`voice_paused`, so the app reads the reply in the device voice without a wait.
Replays from memory still work during a pause.
"""

import base64
import logging
import time
import uuid
from collections import OrderedDict

import httpx
from fastapi import HTTPException

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.rate_limit import ai_rate_limit
from app.db.models.compliance import ConversationMessage
from app.db.models.user import User
from app.db.session import get_db
from app.household.ai_consent import ai_allowed, require_ai_consent
from app.providers.gateway import Metered, check_allowance
from app.providers.gemini import GeminiProvider, ProviderUnavailable, get_llm_provider

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me/voice", tags=["voice"])

AI_LABEL = "AI voice"
MAX_CHARS = 1500
_CACHE_SIZE = 32
_cache: OrderedDict[tuple, tuple[str, str, str]] = OrderedDict()

# After Google refuses both models, readings pause instead of making each one wait (see above).
PAUSE_SECONDS = 300
_REFUSED = (429, 503)
_paused_until = 0.0


def reset_cache() -> None:
    """For tests: forget cached readings and any pause."""
    global _paused_until
    _cache.clear()
    _paused_until = 0.0


def _models(s) -> list[str]:
    fallback = (s.speech_fallback_model or "").strip()
    return [s.speech_model] + ([fallback] if fallback and fallback != s.speech_model else [])


def _on() -> bool:
    s = get_settings()
    return s.speech_provider == "gemini" and bool(s.gemini_api_key)


@router.get("/natural")
async def natural_status(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    s = get_settings()
    available = _on() and await ai_allowed(db, user.id)
    return {"available": available, "label": AI_LABEL, "provider": "gemini" if _on() else None,
            "voice": s.speech_voice if available else None}


class NaturalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: uuid.UUID


@router.post("/natural", dependencies=[Depends(ai_rate_limit)])
async def natural_speak(body: NaturalIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
                        llm: GeminiProvider = Depends(get_llm_provider)) -> dict:
    s = get_settings()
    if s.speech_provider != "gemini":
        raise ProblemException(404, "The natural voice is not turned on on this server", code="speech_off")
    msg = await db.scalar(select(ConversationMessage).where(
        ConversationMessage.id == body.message_id, ConversationMessage.user_id == user.id))
    if msg is None or msg.role != "model":
        raise ProblemException(404, "No such reply from SPIDY", code="message_not_found")

    await require_ai_consent(db, user.id)  # the AI switch covers replays too: 403 ai_consent_off
    key = (msg.id, s.speech_voice)
    if key in _cache:
        _cache.move_to_end(key)
        mime, audio64, model = _cache[key]
        return _out(msg.id, mime, audio64, s, model, cached=True)

    global _paused_until
    wait = _paused_until - time.monotonic()
    if wait > 0:
        raise _paused(wait)
    await check_allowance(db, user.id)  # 429 quota_exceeded
    metered = Metered(llm, db, user_id=user.id, kind="speech", execution_id=msg.id)
    refused, failure = 0, None
    models = _models(s)
    for model in models:
        try:
            audio, mime, _usage = await metered.speech(text=msg.text[:MAX_CHARS], voice=s.speech_voice, model=model)
            break
        except (HTTPException, httpx.TimeoutException, httpx.TransportError) as exc:
            failure = exc
            refused += isinstance(exc, ProviderUnavailable) and exc.upstream_status in _REFUSED
            logger.warning("natural voice: %s failed (%s)", model, getattr(exc, "upstream_status", type(exc).__name__))
    else:
        if refused == len(models):  # every model was refused: stop asking for a while
            _paused_until = time.monotonic() + PAUSE_SECONDS
            raise _paused(PAUSE_SECONDS) from failure
        raise ProblemException(503, "The AI voice is unavailable right now. Nothing was changed.",
                               code="model_unavailable") from failure
    await db.commit()  # the meter row
    audio64 = base64.b64encode(audio).decode()
    _cache[key] = (mime, audio64, model)
    while len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return _out(msg.id, mime, audio64, s, model, cached=False)


def _paused(seconds: float) -> ProblemException:
    wait = max(1, int(seconds))
    return ProblemException(503, "The AI voice is busy at Google, so it is paused for a few minutes. "
                                 "Replies are read in the device voice meanwhile.",
                            code="voice_paused", headers={"Retry-After": str(wait)}, extra={"retry_after": wait})


def _out(message_id: uuid.UUID, mime: str, audio64: str, s, model: str, *, cached: bool) -> dict:
    return {"message_id": str(message_id), "mime_type": mime, "base64": audio64, "ai_generated": True,
            "label": AI_LABEL, "provider": "gemini", "voice": s.speech_voice, "model": model,
            "cached": cached}
