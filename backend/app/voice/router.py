"""Personal voice routes, V1 and V2 (ADR 0025, ADR 0041, ADR 0042; docs/voice/VOICE_AI_API_SPECIFICATION.md §1-§3).

Every route is the caller's own, under `/me/voice`, and never reached through
a household. Another user's profile is a 404. Writes are device-signed (L1).

- The feature is off unless `SPIDY_VOICE_ENABLED` is set (D-V2: synthetic
  voices only until the data gate). `GET /me/voice/consent` always answers,
  with `enabled`; every other route is a 404 `voice_not_enabled` when off.
- With no `voice_clone` consent in force, every route but consent is a 409
  `voice_consent_required`.
- Audio comes as base64 PCM WAV in JSON, as document scans do (DIS-19).
- V2: takes of the script lines, analysed while the request waits (DIS-20),
  the progress meter, and deleting a voice with takes as the L3 proposal
  `voice_profile_delete` (app/voice/tools.py).

Not built yet: training (V3), verification and activation (V4), speaking
(V5), settings and usage (V5, V6).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.router import get_tool_registry
from app.agent.service import create_proposal
from app.auth.deps import get_current_user
from app.compliance.service import Trace
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.device import Device
from app.db.models.user import User
from app.db.models.voice import CONSENT_PURPOSES, VoiceConsentRecord, VoiceProfile, VoiceRecording
from app.db.session import get_db
from app.schemas.agent import PendingActionOut
from app.security import fieldcrypt
from app.security.signing import verify_device_signature
from app.tools import ToolContext, ToolRegistry
from app.voice import consent as consents
from app.voice import recordings as takes
from app.voice.audio import AudioUnreadable, analyse, read_wav
from app.voice.provider import get_voice_provider
from app.voice.script import CATEGORIES, SCRIPTS
from app.voice.store import LocalEncryptedStore, consent_key, get_store, recording_key

MAX_CONSENT_CLIP_BYTES = 2 * 1024 * 1024
CONSENT_CLIP_SECONDS = (2.0, 20.0)  # Target
PROFILE_LIMIT = 2  # Target (API spec §2)
LIVE_STATES = ("draft", "collecting", "ready_to_train", "training", "pending_verification", "active", "inactive", "failed")

router = APIRouter(prefix="/me/voice", tags=["voice"])


# --------------------------------------------------------------------------- guards

def _enabled() -> None:
    if not get_settings().voice_enabled:
        raise ProblemException(404, "Personal voice is not turned on for this server", code="voice_not_enabled")


def _own_device(device: Device, user: User) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


async def _consented(db: AsyncSession, user: User) -> VoiceConsentRecord:
    _enabled()
    record = await consents.granted(db, user.id)
    if record is None:
        raise ProblemException(409, "Give your voice consent first", code="voice_consent_required")
    return record


def _provider_out() -> dict:
    info = get_voice_provider().info
    return {"name": info.name, "is_mock": info.is_mock, "region": info.region, "languages": list(info.languages)}


# --------------------------------------------------------------------------- consent

class SpokenClip(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mime_type: Literal["audio/wav"] = "audio/wav"
    base64: str = Field(min_length=16, max_length=3_000_000)


class ConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(max_length=32)
    purpose: Literal["voice_clone", "voice_clone_cross_border"]
    typed_name: str | None = Field(default=None, max_length=200)
    spoken: SpokenClip | None = None


@router.get("/consent")
async def get_consent(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    out = {"enabled": get_settings().voice_enabled, "statement": consents.STATEMENT.as_dict(),
           "synthetic_only": True}  # D-V2, until the data gate (W59)
    if out["enabled"]:
        out.update(await consents.summary(db, user.id))
        out["provider"] = _provider_out()
    return out


def _decode(b64: str, limit: int, what: str = "The spoken clip") -> bytes:
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise ProblemException(422, f"{what} is not valid base64", code="invalid_audio") from None
    if len(data) > limit:
        raise ProblemException(413, f"{what} is larger than {limit // (1024 * 1024)} MB", code="recording_too_large")
    return data


@router.post("/consent", status_code=201)
async def give_consent(
    payload: ConsentIn, request: Request, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _enabled()
    _own_device(device, user)
    statement = consents.STATEMENT
    if payload.version != statement.version:
        raise ProblemException(422, "The consent statement has changed: read the new one", code="consent_version_stale",
                               extra={"version": statement.version})
    provider = get_voice_provider().info
    record = VoiceConsentRecord(
        id=uuid.uuid4(), user_id=user.id, purpose=payload.purpose, granted=True, statement_version=statement.version,
        statement_sha256=statement.sha256, device_id=device.id, ip_hash=_ip_hash(request), created_at=utcnow())
    clip: bytes | None = None
    if payload.purpose == "voice_clone":
        expected = await consents.account_name(db, user.id)
        if expected is None:
            raise ProblemException(422, "Add yourself to your household first, so your name can be checked",
                                   code="consent_name_unknown")
        if not payload.typed_name or consents.normalise_name(payload.typed_name) != consents.normalise_name(expected):
            raise ProblemException(422, "The name typed does not match the account holder's name",
                                   code="consent_name_mismatch")
        if payload.spoken is None:
            raise ProblemException(422, "Record the spoken consent line", code="spoken_consent_required")
        store = get_store()  # before any work: 503 when the server has no voice store
        clip = _decode(payload.spoken.base64, MAX_CONSENT_CLIP_BYTES)
        try:
            report = analyse(read_wav(clip), min_seconds=CONSENT_CLIP_SECONDS[0], max_seconds=CONSENT_CLIP_SECONDS[1])
        except AudioUnreadable:
            raise ProblemException(415, "The spoken clip must be PCM WAV", code="unsupported_audio") from None
        if report.verdict != "accepted":
            raise ProblemException(422, "The spoken clip could not be used: record it again", code="recording_unusable",
                                   extra={"quality": report.as_dict()})
        record.typed_name = payload.typed_name.strip()
        record.spoken_object_key = consent_key(user.id, record.id)
    else:
        if await consents.granted(db, user.id) is None:
            raise ProblemException(409, "Give the voice consent first", code="voice_consent_required")
        if not provider.cross_border:
            raise ProblemException(422, "The current voice provider keeps nothing outside this server",
                                   code="cross_border_not_needed")
        record.provider, record.provider_region = provider.name, provider.region
    db.add(record)
    await db.flush()
    if clip is not None:
        await store.put(db, user.id, record.spoken_object_key, clip)
    await db.commit()
    return {"id": str(record.id), "purpose": record.purpose, "granted": True, "at": record.created_at.isoformat()}


def _ip_hash(request: Request) -> str | None:
    """A keyed hash of the address, not the address (API spec §1)."""
    host = request.client.host if request.client else None
    if not host:
        return None
    return hashlib.sha256(fieldcrypt.key_provider().hmac_key() + b"voice-ip|" + host.encode()).hexdigest()


@router.delete("/consent/{purpose}")
async def withdraw_consent(
    purpose: str, user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Withdrawing either purpose switches every voice off at once. Withdrawing `voice_clone` also
    erases the audio of every take (database design §4); the rows stay as metadata. No provider
    holds anything yet (the fake provider trains nothing), so there is no `voice.delete` job."""
    _enabled()
    _own_device(device, user)
    if purpose not in CONSENT_PURPOSES:
        raise ProblemException(404, "Unknown consent purpose", code="not_found")
    now = utcnow()
    record = await consents.current(db, user.id, purpose)
    if record is not None and record.granted:
        db.add(VoiceConsentRecord(user_id=user.id, purpose=purpose, granted=False,
                                  statement_version=record.statement_version, statement_sha256=record.statement_sha256,
                                  device_id=device.id, created_at=now))
    deactivated = []
    for profile in (await db.scalars(select(VoiceProfile).where(
            VoiceProfile.user_id == user.id, VoiceProfile.state.notin_(("inactive", "deleting", "deleted"))))).all():
        profile.state, profile.deactivated_at, profile.updated_at = "inactive", now, now
        deactivated.append(str(profile.id))
    erased = await takes.erase(db, _store_if_configured(), user.id) if purpose == "voice_clone" else 0
    await db.commit()
    return {"purpose": purpose, "granted": False, "deactivated_profiles": deactivated, "recordings_erased": erased}


def _store_if_configured() -> LocalEncryptedStore | None:
    """For erasing: with no store configured, no audio was ever kept."""
    root = get_settings().voice_store_dir
    return LocalEncryptedStore(root) if root else None


# --------------------------------------------------------------------------- script

@router.get("/script")
async def get_script(lang: str = Query("en", max_length=8), user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)) -> dict:
    await _consented(db, user)
    if lang not in SCRIPTS:
        raise ProblemException(404, "There is no script in this language yet (English only before V6)",
                               code="script_language_unavailable")
    return {"lang": lang, "categories": list(CATEGORIES), "lines": SCRIPTS[lang]}


# --------------------------------------------------------------------------- profiles

class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    languages: list[Literal["en", "ar", "hi", "ta"]] = Field(default_factory=lambda: ["en"], min_length=1, max_length=4)


def profile_out(profile: VoiceProfile, progress: takes.Progress | None = None) -> dict:
    progress = progress or takes.Progress(accepted_takes=0, accepted_seconds=0.0, categories=set(), takes=0)
    return {
        "id": str(profile.id), "name": profile.name, "state": profile.state,
        "languages": profile.languages.split(",") if profile.languages else [],
        "provider": profile.provider, "tier": profile.tier,
        "progress": progress.as_dict(),
        "verification": {"speaker_match": profile.speaker_match_score, "transcript_match": profile.transcript_check,
                         "locked_until": profile.locked_until.isoformat() if profile.locked_until else None},
        "created_at": profile.created_at.isoformat() if profile.created_at else None,
        "activated_at": profile.activated_at.isoformat() if profile.activated_at else None,
    }


async def _profile(db: AsyncSession, user: User, profile_id: uuid.UUID) -> VoiceProfile:
    profile = await db.scalar(select(VoiceProfile).where(VoiceProfile.id == profile_id, VoiceProfile.user_id == user.id,
                                                         VoiceProfile.state != "deleted"))
    if profile is None:
        raise ProblemException(404, "Voice profile not found", code="not_found")
    return profile


@router.post("/profiles", status_code=201)
async def create_profile(
    payload: ProfileIn, user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    record = await _consented(db, user)
    _own_device(device, user)
    provider = get_voice_provider().info
    unsupported = [lang for lang in payload.languages if lang not in provider.languages]
    if unsupported:
        raise ProblemException(422, "The voice provider does not speak " + ", ".join(unsupported),
                               code="language_unsupported")
    count = await db.scalar(select(func.count()).select_from(VoiceProfile).where(
        VoiceProfile.user_id == user.id, VoiceProfile.state.in_(LIVE_STATES)))
    if count >= PROFILE_LIMIT:
        raise ProblemException(409, f"You can keep up to {PROFILE_LIMIT} voices", code="voice_profile_limit")
    now = utcnow()
    profile = VoiceProfile(user_id=user.id, consent_id=record.id, name=payload.name.strip(), state="draft",
                           languages=",".join(dict.fromkeys(payload.languages)), provider=provider.name,
                           tier=provider.tiers[0], created_at=now, updated_at=now)
    db.add(profile)
    await db.commit()
    return profile_out(profile)


@router.get("/profiles")
async def list_profiles(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _consented(db, user)
    rows = (await db.scalars(select(VoiceProfile).where(VoiceProfile.user_id == user.id, VoiceProfile.state != "deleted")
                             .order_by(VoiceProfile.created_at))).all()
    return [profile_out(p, await takes.progress(db, p.id)) for p in rows]


@router.get("/profiles/{profile_id}")
async def get_profile(profile_id: uuid.UUID, user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)) -> dict:
    await _consented(db, user)
    profile = await _profile(db, user, profile_id)
    return profile_out(profile, await takes.progress(db, profile.id))


@router.delete("/profiles/{profile_id}")
async def delete_profile(
    profile_id: uuid.UUID, response: Response, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
    tools: ToolRegistry = Depends(get_tool_registry),
) -> dict:
    """A voice that keeps no audio (no accepted take, no provider voice) holds nothing to lose: it
    is deleted at once (200, DIS-19). Once it keeps takes, deleting erases them for good, so it is
    the L3 proposal `voice_profile_delete` (202 with the PendingAction; API spec §4). It works
    without consent in force, so a withdrawn user can still clear their voices."""
    _enabled()
    _own_device(device, user)
    profile = await _profile(db, user, profile_id)
    held = await db.scalar(select(func.count()).select_from(VoiceRecording).where(
        VoiceRecording.profile_id == profile.id, VoiceRecording.object_key.is_not(None)))
    if held or profile.provider_voice_id is not None:
        response.status_code = status.HTTP_202_ACCEPTED
        return await _propose("voice_profile_delete", {"profile_id": str(profile.id)}, user, device, db, tools)
    now = utcnow()
    profile.state, profile.deleted_at, profile.updated_at = "deleted", now, now
    await db.commit()
    return {"id": str(profile.id), "state": "deleted"}


async def _propose(tool_id: str, args: dict, user: User, device: Device, db: AsyncSession,
                   tools: ToolRegistry) -> dict:
    """The PendingAction for an app-only L3 action, as the household routes make them. Nothing runs yet."""
    trace = Trace(db, user.id)
    trace.add("listener", "heard", f"App asked for {tool_id.replace('_', ' ')}", {"via": "app"})
    pending, _, error = await create_proposal(tools.get(tool_id), tool_id, args,
                                              ToolContext(user_id=user.id, device_id=device.id), db, trace)
    await db.commit()
    if error is not None:
        raise ProblemException(404, "Voice profile not found", code=error.get("error", "not_found"))
    await db.refresh(pending)
    return PendingActionOut.model_validate(pending).model_dump(mode="json")


# --------------------------------------------------------------------------- recordings (V2)

class TakeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mime_type: Literal["audio/wav"] = "audio/wav"
    base64: str = Field(min_length=16, max_length=14_000_000)  # 10 MB of audio
    script_line_id: str | None = Field(default=None, max_length=32)


def _open(profile: VoiceProfile) -> None:
    if profile.state not in takes.OPEN_STATES:
        raise ProblemException(409, "This voice takes no more recordings in its current state",
                               code="voice_profile_locked", extra={"state": profile.state})


@router.post("/profiles/{profile_id}/recordings", status_code=201)
async def add_recording(
    profile_id: uuid.UUID, payload: TakeIn, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    """Analysed while the request waits (DIS-20): 201 with the take, its quality report and the
    profile's progress. Only an accepted take's audio is kept, encrypted."""
    await _consented(db, user)
    _own_device(device, user)
    profile = await _profile(db, user, profile_id)
    _open(profile)
    if payload.script_line_id is not None and payload.script_line_id not in takes.LINES:
        raise ProblemException(422, "Unknown script line", code="script_line_unknown")
    store = get_store()
    data = _decode(payload.base64, takes.MAX_TAKE_BYTES, "The recording")
    try:
        report = analyse(read_wav(data), min_seconds=takes.TAKE_SECONDS[0], max_seconds=takes.TAKE_SECONDS[1])
    except AudioUnreadable:
        raise ProblemException(415, "The recording must be PCM WAV", code="unsupported_audio") from None
    digest = takes.sha256(data)
    if await db.scalar(select(VoiceRecording.id).where(VoiceRecording.profile_id == profile.id,
                                                       VoiceRecording.sha256 == digest)):
        raise ProblemException(409, "This recording was already sent", code="recording_duplicate")
    recording_id = uuid.uuid4()
    object_key = recording_key(user.id, profile.id, recording_id) if report.verdict == "accepted" else None
    recording, quality = takes.new_rows(user.id, profile.id, recording_id, payload.script_line_id, digest, report,
                                        object_key)
    db.add(recording)
    await db.flush()
    db.add(quality)
    if object_key is not None:
        await store.put(db, user.id, object_key, data)
    progress = await takes.settle_state(db, profile)
    await db.commit()
    return {"recording": takes.recording_out(recording, quality), "profile": profile_out(profile, progress)}


@router.get("/profiles/{profile_id}/recordings")
async def list_recordings(profile_id: uuid.UUID, user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)) -> list[dict]:
    await _consented(db, user)
    profile = await _profile(db, user, profile_id)
    return await takes.list_takes(db, profile.id)


@router.delete("/profiles/{profile_id}/recordings/{recording_id}", status_code=204)
async def delete_recording(
    profile_id: uuid.UUID, recording_id: uuid.UUID, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> Response:
    """Deletes the take's audio and its row at once (API spec §3): one take is the owner's to redo."""
    await _consented(db, user)
    _own_device(device, user)
    profile = await _profile(db, user, profile_id)
    _open(profile)
    recording = await db.scalar(select(VoiceRecording).where(
        VoiceRecording.id == recording_id, VoiceRecording.profile_id == profile.id,
        VoiceRecording.status != "deleted"))
    if recording is None:
        raise ProblemException(404, "Recording not found", code="not_found")
    if recording.object_key:
        get_store().delete(recording.object_key)
    await db.delete(recording)  # its quality report goes with it (FK cascade)
    await db.flush()
    await takes.settle_state(db, profile)
    await db.commit()
    return Response(status_code=204)
