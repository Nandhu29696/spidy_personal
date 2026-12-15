"""Train a consenting speaker's voice from the app (ADR 0052), on the team's voice server.

Routes under `/me/voice/speakers`, the caller's own. Writes are device-signed (L1).

Safeguards:
- off unless the personal voice is on, the account is in SPIDY_VOICE_ENGINE_USERS and the
  voice server's admin token is set (404 `voice_not_enabled` otherwise);
- a speaker is added only with a recording of HER reading the consent line, which the voice
  server checks with Whisper before it stores anything; the owner also attests that she
  agreed and that she is the one speaking;
- when the voice server is outside the UAE, the owner must accept that transfer for her;
- her audio is analysed here and only accepted takes are forwarded; SPIDY keeps no audio,
  only each take's hash and length;
- removing a speaker withdraws her consent on the voice server and deletes every file of
  hers there; SPIDY keeps a tombstone without her full name.
"""

from __future__ import annotations

import base64
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.device import Device
from app.db.models.user import User
from app.db.models.voice import VoiceSpeaker, VoiceSpeakerTake
from app.db.session import get_db
from app.security.signing import verify_device_signature
from app.voice import consent as consents
from app.voice import recordings as takes
from app.voice.audio import AudioUnreadable, analyse, read_wav
from app.voice.engine_admin import EngineAdmin, EngineAdminError, get_engine_admin
from app.voice.provider import get_voice_provider
from app.voice.script import SCRIPTS
from app.voice.selfhosted import VoiceEngineError

router = APIRouter(prefix="/me/voice/speakers", tags=["voice"])

SPEAKER_LIMIT = 2
CONSENT_CLIP_BYTES = 4 * 1024 * 1024
CONSENT_SECONDS = (3.0, 30.0)
LANGUAGES = ("en", "ta", "hi")
LIVE = ("collecting", "training", "ready", "failed")
PREVIEW = {"en": "Hello. This is how SPIDY will sound when it reads your replies.",
           "hi": "नमस्ते। SPIDY आपके जवाब इसी आवाज़ में पढ़ेगा।",
           "ta": "வணக்கம். SPIDY உங்கள் பதில்களை இந்தக் குரலில் படிக்கும்."}


# --------------------------------------------------------------------------- guards

def _allowed(user: User) -> bool:
    s = get_settings()
    emails = {e.strip().lower() for e in s.voice_engine_users.split(",") if e.strip()}
    return bool(s.voice_enabled and user.email.lower() in emails)


def _admin(user: User) -> EngineAdmin:
    admin = get_engine_admin() if _allowed(user) else None
    if admin is None:
        raise ProblemException(404, "Training a voice in the app is not turned on for this account",
                               code="voice_not_enabled")
    return admin


def _own_device(device: Device, user: User) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


def _engine_error(e: EngineAdminError) -> ProblemException:
    if e.status == 422:
        return ProblemException(422, str(e), code="voice_server_refused")
    if e.status == 403:
        return ProblemException(409, "Her consent is no longer in force on the voice server",
                                code="voice_consent_revoked")
    if e.status == 409:
        return ProblemException(409, str(e), code="voice_route_unavailable")
    return ProblemException(503, "The voice server is not available right now", code="voice_engine_unavailable")


async def _speaker(db: AsyncSession, user: User, speaker_id: uuid.UUID) -> VoiceSpeaker:
    sp = await db.scalar(select(VoiceSpeaker).where(VoiceSpeaker.id == speaker_id, VoiceSpeaker.user_id == user.id,
                                                    VoiceSpeaker.state != "removed"))
    if sp is None:
        raise ProblemException(404, "No such voice", code="voice_speaker_not_found")
    return sp


async def _recorded(db: AsyncSession, sp: VoiceSpeaker) -> tuple[int, int]:
    row = (await db.execute(select(func.count(), func.coalesce(func.sum(VoiceSpeakerTake.duration_ms), 0))
                            .where(VoiceSpeakerTake.speaker_id == sp.id))).one()
    return int(row[0]), int(row[1])


def _out(sp: VoiceSpeaker, count: int, ms: int) -> dict:
    return {"id": str(sp.id), "display_name": sp.display_name, "relationship": sp.relationship,
            "language": sp.language, "state": sp.state, "route": sp.route, "active": sp.active,
            "failure_reason": sp.failure_reason, "consent_check": sp.consent_check,
            "takes": count, "recorded_seconds": round(ms / 1000, 1),
            "created_at": sp.created_at.isoformat() if sp.created_at else None, "label": "AI voice"}


async def _full_out(db: AsyncSession, sp: VoiceSpeaker) -> dict:
    return _out(sp, *(await _recorded(db, sp)))


def _decode(b64: str, limit: int, what: str) -> bytes:
    try:
        data = base64.b64decode(b64, validate=True)
    except ValueError:
        raise ProblemException(422, f"{what} is not valid base64", code="invalid_audio") from None
    if len(data) > limit:
        raise ProblemException(413, f"{what} is larger than {limit // (1024 * 1024)} MB", code="recording_too_large")
    return data


def _checked(data: bytes, seconds: tuple[float, float], what: str):
    try:
        report = analyse(read_wav(data), min_seconds=seconds[0], max_seconds=seconds[1])
    except AudioUnreadable:
        raise ProblemException(415, f"{what} must be PCM WAV", code="unsupported_audio") from None
    if report.verdict != "accepted":
        raise ProblemException(422, f"{what} could not be used: record it again", code="recording_unusable",
                               extra={"quality": report.as_dict()})
    return report


# --------------------------------------------------------------------------- routes

@router.get("/options")
async def options(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    """What the app needs to add a speaker: routes the voice server can run, the consent text,
    the script, and whether her voice data leaves the UAE."""
    admin = get_engine_admin() if _allowed(user) else None
    if admin is None:
        return {"available": False}
    try:
        caps = await admin.capabilities()
    except EngineAdminError as e:
        return {"available": False, "reason": "voice_engine_unavailable", "detail": str(e)[:200]}
    s = get_settings()
    owner = await consents.account_name(db, user.id) or user.email.split("@")[0]
    return {"available": True, "is_mock": admin.is_mock, "owner_name": owner, "routes": caps["routes"],
            "consent": caps["consent"], "languages": list(LANGUAGES),
            "script": {k: v for k, v in SCRIPTS.items()}, "speaker_limit": SPEAKER_LIMIT,
            "take_seconds": list(takes.TAKE_SECONDS),
            "server": {"region": s.voice_engine_region if not admin.is_mock else "mock",
                       "cross_border": bool(s.voice_engine_cross_border and not admin.is_mock)}}


class Clip(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mime_type: Literal["audio/wav"] = "audio/wav"
    base64: str = Field(min_length=16, max_length=6_000_000)


class SpeakerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str = Field(min_length=1, max_length=80)
    full_name: str = Field(min_length=2, max_length=120)
    relationship: str = Field(min_length=2, max_length=40)
    language: Literal["en", "ta", "hi"] = "en"
    attest: Literal[True]  # "She agreed, and the consent recording is her own voice."
    accept_transfer: bool = False
    consent: Clip


@router.post("", status_code=201)
async def add_speaker(payload: SpeakerIn, user: User = Depends(get_current_user),
                      device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    admin = _admin(user)
    _own_device(device, user)
    live = await db.scalar(select(func.count()).select_from(VoiceSpeaker).where(
        VoiceSpeaker.user_id == user.id, VoiceSpeaker.state.in_(LIVE)))
    if live >= SPEAKER_LIMIT:
        raise ProblemException(409, f"You can keep up to {SPEAKER_LIMIT} voices; remove one first",
                               code="voice_speaker_limit")
    s = get_settings()
    if s.voice_engine_cross_border and not admin.is_mock and not payload.accept_transfer:
        raise ProblemException(422, "Her recordings will be kept on a server outside the UAE: accept that first",
                               code="cross_border_required", extra={"region": s.voice_engine_region})
    clip = _decode(payload.consent.base64, CONSENT_CLIP_BYTES, "The consent recording")
    _checked(clip, CONSENT_SECONDS, "The consent recording")
    owner = await consents.account_name(db, user.id) or user.email.split("@")[0]
    engine_speaker = "s" + uuid.uuid4().hex[:16]
    try:
        made = await admin.create_speaker(engine_speaker, full_name=payload.full_name.strip(), owner=owner,
                                          relationship=payload.relationship.strip(), consent_wav=clip)
    except EngineAdminError as e:
        if e.status == 422:
            raise ProblemException(422, "The voice server did not hear the consent line in that recording. "
                                   "Ask her to read it again, exactly as written.", code="consent_not_heard",
                                   extra={"detail": str(e)[:300]}) from e
        raise _engine_error(e) from e
    now = utcnow()
    sp = VoiceSpeaker(id=uuid.uuid4(), user_id=user.id, display_name=payload.display_name.strip(),
                      full_name=payload.full_name.strip(), relationship=payload.relationship.strip(),
                      language=payload.language, engine_speaker=engine_speaker,
                      consent_record_sha256=made.get("record_sha256") or "",
                      consent_check=str(made.get("consent_check") or "unknown")[:48], attested_at=now,
                      cross_border_accepted=payload.accept_transfer, device_id=device.id, state="collecting",
                      active=False, created_at=now, updated_at=now)
    db.add(sp)
    await db.commit()
    return _out(sp, 0, 0)


@router.get("")
async def list_speakers(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    _admin(user)
    rows = (await db.scalars(select(VoiceSpeaker).where(VoiceSpeaker.user_id == user.id, VoiceSpeaker.state.in_(LIVE))
                             .order_by(VoiceSpeaker.created_at))).all()
    return [await _full_out(db, sp) for sp in rows]


@router.get("/{speaker_id}")
async def get_speaker(speaker_id: uuid.UUID, user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)) -> dict:
    _admin(user)
    sp = await _speaker(db, user, speaker_id)
    out = await _full_out(db, sp)
    out["take_list"] = [{"id": str(t.id), "script_line_id": t.script_line_id,
                         "seconds": round(t.duration_ms / 1000, 1)}
                        for t in (await db.scalars(select(VoiceSpeakerTake).where(VoiceSpeakerTake.speaker_id == sp.id)
                                                   .order_by(VoiceSpeakerTake.created_at))).all()]
    return out


class TakeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    script_line_id: str | None = Field(default=None, max_length=32)
    audio: Clip


@router.post("/{speaker_id}/takes", status_code=201)
async def add_take(speaker_id: uuid.UUID, payload: TakeIn, user: User = Depends(get_current_user),
                   device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    """Analysed while the request waits; only an accepted take is sent to the voice server."""
    admin = _admin(user)
    _own_device(device, user)
    sp = await _speaker(db, user, speaker_id)
    if sp.state == "training":
        raise ProblemException(409, "Wait for training to finish before adding takes", code="voice_training")
    if payload.script_line_id is not None and payload.script_line_id not in takes.LINES:
        raise ProblemException(422, "Unknown script line", code="script_line_unknown")
    data = _decode(payload.audio.base64, takes.MAX_TAKE_BYTES, "The recording")
    report = _checked(data, takes.TAKE_SECONDS, "The recording")
    digest = takes.sha256(data)
    if await db.scalar(select(VoiceSpeakerTake.id).where(VoiceSpeakerTake.speaker_id == sp.id,
                                                         VoiceSpeakerTake.sha256 == digest)):
        raise ProblemException(409, "This recording was already sent", code="recording_duplicate")
    take = VoiceSpeakerTake(id=uuid.uuid4(), user_id=user.id, speaker_id=sp.id, script_line_id=payload.script_line_id,
                            sha256=digest, duration_ms=int(round(report.duration_s * 1000)), created_at=utcnow())
    take.engine_name = f"t{take.id.hex[:20]}"
    try:
        await admin.add_recording(sp.engine_speaker, take.engine_name, data)
    except EngineAdminError as e:
        raise _engine_error(e) from e
    db.add(take)
    await db.commit()
    return {"take": {"id": str(take.id), "script_line_id": take.script_line_id,
                     "seconds": round(take.duration_ms / 1000, 1), "quality": report.as_dict()},
            "speaker": await _full_out(db, sp)}


@router.delete("/{speaker_id}/takes/{take_id}", status_code=204)
async def delete_take(speaker_id: uuid.UUID, take_id: uuid.UUID, user: User = Depends(get_current_user),
                      device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> Response:
    admin = _admin(user)
    _own_device(device, user)
    sp = await _speaker(db, user, speaker_id)
    take = await db.scalar(select(VoiceSpeakerTake).where(VoiceSpeakerTake.id == take_id,
                                                          VoiceSpeakerTake.speaker_id == sp.id))
    if take is None:
        raise ProblemException(404, "No such take", code="recording_not_found")
    try:
        await admin.delete_recording(sp.engine_speaker, take.engine_name)
    except EngineAdminError as e:
        raise _engine_error(e) from e
    await db.delete(take)
    await db.commit()
    return Response(status_code=204)


class TrainIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    route: str = Field(min_length=2, max_length=32)


@router.post("/{speaker_id}/train", status_code=202)
async def train(speaker_id: uuid.UUID, payload: TrainIn, user: User = Depends(get_current_user),
                device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    admin = _admin(user)
    _own_device(device, user)
    sp = await _speaker(db, user, speaker_id)
    if sp.state == "training":
        raise ProblemException(409, "This voice is already training", code="voice_training")
    try:
        routes = {r["route"]: r for r in (await admin.capabilities())["routes"]}
    except EngineAdminError as e:
        raise _engine_error(e) from e
    route = routes.get(payload.route)
    if route is None or not route["available"]:
        raise ProblemException(409, (route or {}).get("unavailable_reason") or "That way of training is not offered",
                               code="voice_route_unavailable")
    if route["languages"] and sp.language not in route["languages"]:
        raise ProblemException(422, f"{payload.route} does not speak this voice's language", code="voice_route_language")
    _, ms = await _recorded(db, sp)
    if ms / 1000 < route["min_seconds"]:
        raise ProblemException(409, "Record more takes first", code="voice_needs_more_audio",
                               extra={"recorded_seconds": round(ms / 1000, 1), "needed_seconds": route["min_seconds"]})
    voice = f"{sp.engine_speaker}-{payload.route}"
    try:
        job = await admin.train(sp.engine_speaker, route=payload.route, voice=voice, language=sp.language)
    except EngineAdminError as e:
        raise _engine_error(e) from e
    sp.state, sp.route, sp.job_id, sp.failure_reason, sp.updated_at = "training", payload.route, job["id"], None, utcnow()
    await db.commit()
    return await _full_out(db, sp)


@router.get("/{speaker_id}/job")
async def job_status(speaker_id: uuid.UUID, user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)) -> dict:
    """Polled by the app while a voice trains. Settles the speaker's state from the job's."""
    admin = _admin(user)
    sp = await _speaker(db, user, speaker_id)
    job: dict | None = None
    if sp.state == "training" and sp.job_id:
        try:
            job = await admin.job(sp.job_id)
        except EngineAdminError as e:
            raise _engine_error(e) from e
        if job["state"] == "succeeded":
            sp.state, sp.engine_voice = "ready", job.get("voice")
            has_active = await db.scalar(select(VoiceSpeaker.id).where(VoiceSpeaker.user_id == user.id,
                                                                       VoiceSpeaker.active.is_(True)))
            if has_active is None:
                sp.active = True
        elif job["state"] in ("failed", "cancelled"):
            sp.state, sp.failure_reason = "failed", (job.get("error") or "training failed")[:500]
        sp.updated_at = utcnow()
        await db.commit()
    out = await _full_out(db, sp)
    out["job"] = {k: job.get(k) for k in ("state", "step", "error", "accepted_seconds")} if job else None
    return out


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speed: float = Field(default=1.0, ge=0.7, le=1.3)


@router.post("/{speaker_id}/preview")
async def preview(speaker_id: uuid.UUID, payload: PreviewIn, user: User = Depends(get_current_user),
                  db: AsyncSession = Depends(get_db)) -> dict:
    """A fixed sentence in the trained voice, so the owner (and she) can hear it before using it."""
    _admin(user)
    sp = await _speaker(db, user, speaker_id)
    if sp.state != "ready" or not sp.engine_voice:
        raise ProblemException(409, "This voice is not trained yet", code="voice_not_ready")
    provider = get_voice_provider()
    text = PREVIEW.get(sp.language, PREVIEW["en"])
    try:
        if getattr(provider, "supports_mp3", False):
            audio = await provider.synthesize(sp.engine_voice, text, speed=payload.speed, fmt="mp3",
                                              language=sp.language)
            mime = "audio/mpeg"
        else:
            audio = await provider.synthesize(sp.engine_voice, text, speed=payload.speed)
            mime = "audio/wav"
    except VoiceEngineError as e:
        raise ProblemException(503, "The voice server could not speak right now", code="voice_engine_unavailable") from e
    return {"mime_type": mime, "base64": base64.b64encode(audio).decode(), "text": text, "ai_generated": True,
            "label": "AI voice", "is_mock": provider.info.is_mock}


@router.post("/{speaker_id}/use")
async def use_for_replies(speaker_id: uuid.UUID, user: User = Depends(get_current_user),
                          device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    _admin(user)
    _own_device(device, user)
    sp = await _speaker(db, user, speaker_id)
    if sp.state != "ready":
        raise ProblemException(409, "This voice is not trained yet", code="voice_not_ready")
    await db.execute(update(VoiceSpeaker).where(VoiceSpeaker.user_id == user.id, VoiceSpeaker.id != sp.id)
                     .values(active=False))
    await db.flush()
    sp.active, sp.updated_at = True, utcnow()
    await db.commit()
    return await _full_out(db, sp)


@router.delete("/{speaker_id}")
async def remove_speaker(speaker_id: uuid.UUID, user: User = Depends(get_current_user),
                         device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    """Withdraws her consent on the voice server and deletes every file of hers there, at once."""
    admin = _admin(user)
    _own_device(device, user)
    sp = await _speaker(db, user, speaker_id)
    try:
        result = await admin.revoke(sp.engine_speaker, purge=True)
    except EngineAdminError as e:
        if e.status != 404:  # already gone on the server: still remove it here
            raise _engine_error(e) from e
        result = {"voices_removed": 0}
    await db.execute(delete(VoiceSpeakerTake).where(VoiceSpeakerTake.speaker_id == sp.id))
    sp.state, sp.active, sp.full_name, sp.engine_voice, sp.job_id = "removed", False, "", None, None
    sp.removed_at = sp.updated_at = utcnow()
    await db.commit()
    return {"id": str(sp.id), "removed": True, "voices_removed": result.get("voices_removed", 0)}


async def active_voice(db: AsyncSession, user_id: uuid.UUID) -> VoiceSpeaker | None:
    """The trained speaker's voice that reads this user's replies, if one is chosen."""
    return await db.scalar(select(VoiceSpeaker).where(VoiceSpeaker.user_id == user_id, VoiceSpeaker.active.is_(True),
                                                      VoiceSpeaker.state == "ready"))
