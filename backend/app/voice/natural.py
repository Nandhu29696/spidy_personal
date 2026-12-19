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
"""

import base64
import uuid
from collections import OrderedDict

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
from app.providers.gemini import GeminiProvider, get_llm_provider

router = APIRouter(prefix="/me/voice", tags=["voice"])

AI_LABEL = "AI voice"
MAX_CHARS = 1500
_CACHE_SIZE = 32
_cache: OrderedDict[tuple, tuple[str, str]] = OrderedDict()


def reset_cache() -> None:
    _cache.clear()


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
    key = (msg.id, s.speech_model, s.speech_voice)
    if key in _cache:
        _cache.move_to_end(key)
        mime, audio64 = _cache[key]
        return _out(msg.id, mime, audio64, s, cached=True)

    await check_allowance(db, user.id)  # 429 quota_exceeded
    metered = Metered(llm, db, user_id=user.id, kind="speech", execution_id=msg.id)
    audio, mime, _usage = await metered.speech(text=msg.text[:MAX_CHARS], voice=s.speech_voice, model=s.speech_model)
    await db.commit()  # the meter row
    audio64 = base64.b64encode(audio).decode()
    _cache[key] = (mime, audio64)
    while len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return _out(msg.id, mime, audio64, s, cached=False)


def _out(message_id: uuid.UUID, mime: str, audio64: str, s, *, cached: bool) -> dict:
    return {"message_id": str(message_id), "mime_type": mime, "base64": audio64, "ai_generated": True,
            "label": AI_LABEL, "provider": "gemini", "voice": s.speech_voice, "model": s.speech_model,
            "cached": cached}
