"""Personal voice routes, V1 (ADR 0025, ADR 0041; docs/voice/VOICE_AI_API_SPECIFICATION.md §1, §2).

Every route is the caller's own, under `/me/voice`, and never reached through
a household. Another user's profile is a 404. Writes are device-signed (L1).

- The feature is off unless `SPIDY_VOICE_ENABLED` is set (D-V2: synthetic
  voices only until the data gate). `GET /me/voice/consent` always answers,
  with `enabled`; every other route is a 404 `voice_not_enabled` when off.
- With no `voice_clone` consent in force, every route but consent is a 409
  `voice_consent_required`.
- Audio comes as base64 PCM WAV in JSON, as document scans do (DIS-19).

Not in V1: recordings and the quality reports of takes (V2), training (V3),
verification and activation (V4), speaking (V5), settings and usage (V5, V6).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.device import Device
from app.db.models.user import User
from app.db.models.voice import CONSENT_PURPOSES, VoiceConsentRecord, VoiceProfile
from app.db.session import get_db
from app.security import fieldcrypt
from app.security.signing import verify_device_signature
from app.voice import consent as consents
from app.voice.audio import AudioUnreadable, analyse, read_wav
from app.voice.provider import get_voice_provider
from app.voice.script import CATEGORIES, SCRIPTS
from app.voice.store import consent_key, get_store

MAX_CONSENT_CLIP_BYTES = 2 * 1024 * 1024
CONSENT_CLIP_SECONDS = (2.0, 20.0)  # Target
PROFILE_LIMIT = 2  # Target (API spec §2)
TARGET_SECONDS = 180  # Target: 3 minutes of accepted speech before training (V2, V3)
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


def _decode_clip(clip: SpokenClip) -> bytes:
    try:
        data = base64.b64decode(clip.base64, validate=True)
    except (binascii.Error, ValueError):
        raise ProblemException(422, "The spoken clip is not valid base64", code="invalid_audio") from None
    if len(data) > MAX_CONSENT_CLIP_BYTES:
        raise ProblemException(413, "The spoken clip is larger than 2 MB", code="recording_too_large")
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
        clip = _decode_clip(payload.spoken)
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
    """Withdrawing either purpose switches every voice off at once. No provider holds anything yet
    (the fake provider trains nothing), so there is no `voice.delete` job in V1."""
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
    await db.commit()
    return {"purpose": purpose, "granted": False, "deactivated_profiles": deactivated}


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


def profile_out(profile: VoiceProfile) -> dict:
    return {
        "id": str(profile.id), "name": profile.name, "state": profile.state,
        "languages": profile.languages.split(",") if profile.languages else [],
        "provider": profile.provider, "tier": profile.tier,
        "progress": {"accepted_seconds": 0, "target_seconds": TARGET_SECONDS, "categories_covered": 0,
                     "categories_total": len(CATEGORIES)},  # recordings come in V2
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
    return [profile_out(p) for p in rows]


@router.get("/profiles/{profile_id}")
async def get_profile(profile_id: uuid.UUID, user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)) -> dict:
    await _consented(db, user)
    return profile_out(await _profile(db, user, profile_id))


@router.delete("/profiles/{profile_id}")
async def delete_profile(
    profile_id: uuid.UUID, user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """A profile with no recordings and no provider voice holds nothing to lose, so it is deleted at
    once (DIS-19). Once recordings exist (V2) deleting becomes the L3 proposal of the API spec.
    It works without consent in force, so a withdrawn user can still clear their profiles."""
    _enabled()
    _own_device(device, user)
    profile = await _profile(db, user, profile_id)
    if profile.provider_voice_id is not None:
        raise ProblemException(409, "This voice is held by the provider; deleting it needs approval",
                               code="approval_required")
    now = utcnow()
    profile.state, profile.deleted_at, profile.updated_at = "deleted", now, now
    await db.commit()
    return {"id": str(profile.id), "state": "deleted"}
