"""Speak SPIDY's replies in the personal voice (ADR 0051; the V5 "speaking replies" slice).

- `GET  /me/voice/speak`  says whether the personal voice is available to the caller.
- `POST /me/voice/speak`  speaks ONE of SPIDY's own replies, named by its message id.

Safeguards from ADR 0025 that apply here:
- it takes the id of a reply message, never free text, so the voice cannot be
  made to say arbitrary words;
- only SPIDY's replies (`role = model`) in the caller's own conversations;
- a reply that repeats the user's own recent words (8 or more consecutive words,
  or 40% of its 4-word phrases) is refused;
- only the accounts listed in SPIDY_VOICE_ENGINE_USERS can use it;
- the voice is the speaker's voice the owner chose in the app (ADR 0052), else the
  server's SPIDY_VOICE_ENGINE_VOICE;
- the answer is labelled AI-generated, and the app shows that label.
The audio comes back base64 in JSON, as other audio in this API does (DIS-19).
"""

from __future__ import annotations

import base64
import re
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.db.models.compliance import ConversationMessage
from app.db.models.user import User
from app.db.session import get_db
from app.voice.provider import get_voice_provider
from app.voice.selfhosted import VoiceEngineError
from app.voice.speakers import active_voice

router = APIRouter(prefix="/me/voice", tags=["voice"])

AI_LABEL = "AI voice"


def _allowed_emails() -> set[str]:
    return {e.strip().lower() for e in get_settings().voice_engine_users.split(",") if e.strip()}


async def _voice_for(db: AsyncSession, user: User) -> tuple[str, str] | None:
    """(voice name, language) that reads this user's replies, or None when there is none."""
    s = get_settings()
    if not (s.voice_enabled and user.email.lower() in _allowed_emails()):
        return None
    if s.voice_provider == "selfhosted" and not s.voice_engine_url:
        return None
    chosen = await active_voice(db, user.id)
    if chosen is not None and chosen.engine_voice:
        return chosen.engine_voice, chosen.language
    if s.voice_engine_voice:
        return s.voice_engine_voice, s.voice_engine_language
    return ("fake-voice", "en") if s.voice_provider == "fake" else None


def _words(text: str) -> list[str]:
    return re.findall(r"[\w']+", text.lower())


def repeats_user(reply: str, said: str) -> bool:
    """True when the reply parrots the user's words (ADR 0025: 8+ consecutive words, or 40% overlap)."""
    a, b = _words(reply), _words(said)
    if len(a) >= 8 and len(b) >= 8:
        theirs = {tuple(b[i:i + 8]) for i in range(len(b) - 7)}
        if any(tuple(a[i:i + 8]) in theirs for i in range(len(a) - 7)):
            return True
    if len(a) >= 10 and len(b) >= 4:
        theirs4 = {tuple(b[i:i + 4]) for i in range(len(b) - 3)}
        mine4 = [tuple(a[i:i + 4]) for i in range(len(a) - 3)]
        return sum(g in theirs4 for g in mine4) / len(mine4) >= 0.4
    return False


@router.get("/speak")
async def speak_status(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    chosen = await _voice_for(db, user)
    ok = chosen is not None
    out: dict = {"available": ok, "label": AI_LABEL}
    if ok:
        info = get_voice_provider().info
        out.update(provider=info.name, is_mock=info.is_mock, region=info.region, cross_border=info.cross_border)
    return out


class SpeakIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: uuid.UUID
    speed: float = Field(default=1.0, ge=0.7, le=1.3)


@router.post("/speak")
async def speak(body: SpeakIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    chosen = await _voice_for(db, user)
    if chosen is None:
        raise ProblemException(404, "The personal voice is not turned on for this account", code="voice_not_enabled")
    msg = await db.scalar(select(ConversationMessage).where(
        ConversationMessage.id == body.message_id, ConversationMessage.user_id == user.id))
    if msg is None or msg.role != "model":
        raise ProblemException(404, "No such reply from SPIDY", code="message_not_found")
    said = None
    if msg.conversation_id is not None:
        said = await db.scalar(
            select(ConversationMessage.text)
            .where(ConversationMessage.conversation_id == msg.conversation_id, ConversationMessage.user_id == user.id,
                   ConversationMessage.role == "user", ConversationMessage.created_at <= msg.created_at)
            .order_by(ConversationMessage.created_at.desc()).limit(1))
    if said and repeats_user(msg.text, said):
        raise ProblemException(422, "This reply repeats your own words, so it is not read in the personal voice",
                               code="voice_speak_refused")

    provider = get_voice_provider()
    voice, language = chosen
    try:
        if getattr(provider, "supports_mp3", False):
            audio = await provider.synthesize(voice, msg.text, speed=body.speed, fmt="mp3", language=language)
            mime = "audio/mpeg"
        else:
            audio = await provider.synthesize(voice, msg.text, speed=body.speed)
            mime = "audio/wav"
    except VoiceEngineError as e:
        if e.status == 403:
            raise ProblemException(409, "The speaker's consent is no longer in force on the voice server",
                                   code="voice_consent_revoked") from e
        raise ProblemException(503, "The personal voice is not available right now; the device voice can read it",
                               code="voice_engine_unavailable") from e
    return {"message_id": str(msg.id), "mime_type": mime, "base64": base64.b64encode(audio).decode(),
            "ai_generated": True, "label": AI_LABEL, "provider": provider.info.name, "is_mock": provider.info.is_mock}
