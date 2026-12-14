"""Admin API: lets SPIDY's backend collect a consented speaker's recordings and train a voice.

Off unless VOICE_REMOTE_TRAINING=true. It uses its own secret, VOICE_ADMIN_TOKEN (at least
32 characters, different from VOICE_API_TOKEN), so the token that only speaks cannot train.
When it is off every route answers 404, so the server does not reveal that it exists.

Safety:
- a speaker is created only with a recording of them reading the consent line, and that
  recording must pass the Whisper transcript check (VOICE_CONSENT_CHECK=optional skips it,
  for tests and wiring checks only);
- recordings are accepted only while the speaker's consent is in force;
- revoking stops any job at once; with purge=true every file of the speaker is deleted;
- the audit log records events, sizes and counts, never audio or text.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import importlib.util
import io
import os
import re
import shutil
import tempfile
import time
from collections import deque
from pathlib import Path

import soundfile as sf
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import consent, jobs, voices
from .config import get_settings

router = APIRouter(prefix="/v1/admin")
_hits: deque[float] = deque()
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_SPEAKER = re.compile(r"[a-z0-9][a-z0-9-]{1,47}")


def check_settings() -> None:
    s = get_settings()
    if not s.remote_training:
        return
    if not s.admin_token or len(s.admin_token) < 32:
        raise RuntimeError("VOICE_REMOTE_TRAINING is on: set VOICE_ADMIN_TOKEN to a random secret of at least "
                           "32 characters (python -m spidy_voice token)")
    if s.admin_token == s.api_token:
        raise RuntimeError("VOICE_ADMIN_TOKEN must be different from VOICE_API_TOKEN")


def admin_auth(request: Request) -> str:
    s = get_settings()
    if not s.remote_training:
        raise HTTPException(404, "Not Found")
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else ""
    if not s.admin_token or not hmac.compare_digest(token.encode(), s.admin_token.encode()):
        raise HTTPException(401, "missing or wrong admin token")
    if request.method == "GET":  # status reads (job polling) are cheap and not rate-limited
        return "admin:" + hashlib.sha256(token.encode()).hexdigest()[:12]
    now = time.monotonic()
    while _hits and now - _hits[0] > 60:
        _hits.popleft()
    if len(_hits) >= 120:
        raise HTTPException(429, "too many requests; try again in a minute")
    _hits.append(now)
    return "admin:" + hashlib.sha256(token.encode()).hexdigest()[:12]


def _audit(event: dict) -> None:
    from .server import _audit as write

    write(event)


def _speaker(s: str) -> str:
    if not _SPEAKER.fullmatch(s):
        raise HTTPException(422, "speaker ids use lowercase letters, digits and - (2-48)")
    return s


def _wav(b64: str, what: str) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024
    if len(b64) > limit * 4 // 3 + 8:
        raise HTTPException(413, f"{what} is larger than {get_settings().max_upload_mb} MB")
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(422, f"{what} is not valid base64") from e
    try:
        info = sf.info(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001 - soundfile raises several types for junk input
        raise HTTPException(422, f"{what} is not a readable WAV file") from e
    if info.format != "WAV" or info.duration < 1 or info.duration > 600:
        raise HTTPException(422, f"{what} must be a WAV file of 1 s to 10 min")
    return data


def _raw_dir(speaker: str) -> Path:
    return consent.speaker_dir(speaker) / "raw"


def _summary(speaker: str) -> dict:
    try:
        c = consent.load(speaker)
    except consent.ConsentError as e:
        raise HTTPException(404, "speaker not found") from e
    raw = _raw_dir(speaker)
    files = sorted(raw.glob("*.wav")) if raw.is_dir() else []
    seconds = 0.0
    for f in files:
        try:
            seconds += sf.info(str(f)).duration
        except Exception:  # noqa: BLE001
            pass
    sid = c.data["speaker_id"]
    return {"speaker": sid, "consent_active": c.active, "revoked_at": c.data.get("revoked_at"),
            "consent_check": c.data["transcript_check"]["status"], "record_sha256": c.record_sha256,
            "recordings": len(files), "recorded_seconds": round(seconds, 1),
            "voices": [v for v in voices.list_all() if v["speaker"] == sid],
            "active_job": jobs.active_for(sid)}


# ----------------------------------------------------------------------------- routes

@router.get("/capabilities")
def capabilities(_: str = Depends(admin_auth)) -> dict:
    return {"routes": jobs.capabilities(),
            "consent": {"statement": consent.STATEMENT, "spoken_line": consent.SPOKEN_LINE,
                        "version": consent.STATEMENT_VERSION,
                        "check": "required" if _consent_check_required() else "optional"},
            "max_upload_mb": get_settings().max_upload_mb}


def _consent_check_required() -> bool:
    return os.environ.get("VOICE_CONSENT_CHECK", "required").strip().lower() != "optional"


class SpeakerIn(BaseModel):
    speaker: str = Field(..., max_length=48)
    full_name: str = Field(..., min_length=2, max_length=120)
    owner: str = Field(..., min_length=1, max_length=120)
    relationship: str = Field(..., min_length=2, max_length=40)
    consent_wav_b64: str


@router.post("/speakers", status_code=201)
async def create_speaker(body: SpeakerIn, who: str = Depends(admin_auth)) -> dict:
    sid = _speaker(body.speaker)
    data = _wav(body.consent_wav_b64, "consent recording")
    check = _consent_check_required()
    if check and not importlib.util.find_spec("faster_whisper"):
        raise HTTPException(503, "the voice server cannot check consent recordings: install faster-whisper")
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "consent.wav"
        p.write_bytes(data)
        try:
            c = await run_in_threadpool(consent.create, sid, full_name=body.full_name.strip(),
                                        owner=body.owner.strip(), relationship=body.relationship.strip(),
                                        audio=p, language="en", check_transcript=check)
        except consent.ConsentError as e:
            _audit({"event": "consent_refused", "speaker": sid, "client": who})
            raise HTTPException(422, str(e)) from e
    _audit({"event": "consent_created", "speaker": sid, "client": who,
            "check": c.data["transcript_check"]["status"]})
    return {"speaker": sid, "record_sha256": c.record_sha256,
            "consent_check": c.data["transcript_check"]["status"],
            "score": c.data["transcript_check"]["score"]}


@router.get("/speakers/{speaker}")
def get_speaker(speaker: str, _: str = Depends(admin_auth)) -> dict:
    return _summary(_speaker(speaker))


class RecordingIn(BaseModel):
    name: str = Field(..., max_length=64)
    wav_b64: str


@router.post("/speakers/{speaker}/recordings", status_code=201)
def add_recording(speaker: str, body: RecordingIn, who: str = Depends(admin_auth)) -> dict:
    sid = _speaker(speaker)
    if not _NAME.fullmatch(body.name):
        raise HTTPException(422, "recording names use lowercase letters, digits, - and _")
    try:
        consent.require(sid)
    except consent.ConsentError as e:
        raise HTTPException(403, str(e)) from e
    data = _wav(body.wav_b64, "recording")
    raw = _raw_dir(sid)
    raw.mkdir(parents=True, exist_ok=True)
    (raw / f"{body.name}.wav").write_bytes(data)
    seconds = round(sf.info(io.BytesIO(data)).duration, 2)
    _audit({"event": "recording_added", "speaker": sid, "client": who, "audio_s": seconds})
    return {"name": body.name, "seconds": seconds}


@router.delete("/speakers/{speaker}/recordings/{name}", status_code=204)
def delete_recording(speaker: str, name: str, who: str = Depends(admin_auth)) -> None:
    sid = _speaker(speaker)
    if not _NAME.fullmatch(name):
        raise HTTPException(422, "bad recording name")
    (_raw_dir(sid) / f"{name}.wav").unlink(missing_ok=True)
    _audit({"event": "recording_deleted", "speaker": sid, "client": who})


class TrainIn(BaseModel):
    route: str = Field(..., max_length=32)
    voice: str = Field(..., max_length=48)
    language: str = Field("en", max_length=8)


@router.post("/speakers/{speaker}/train", status_code=202)
def train(speaker: str, body: TrainIn, who: str = Depends(admin_auth)) -> dict:
    sid = _speaker(speaker)
    try:
        job = jobs.submit(sid, body.route, body.voice, body.language)
    except jobs.JobError as e:
        raise HTTPException(e.status, str(e)) from e
    except consent.ConsentError as e:
        raise HTTPException(403, str(e)) from e
    except voices.VoiceError as e:
        raise HTTPException(422, str(e)) from e
    _audit({"event": "train_submitted", "speaker": sid, "client": who, "route": body.route, "job": job["id"]})
    return job


@router.get("/jobs/{job_id}")
def get_job(job_id: str, _: str = Depends(admin_auth)) -> dict:
    try:
        return jobs.load(job_id)
    except jobs.JobError as e:
        raise HTTPException(e.status, str(e)) from e


class RevokeIn(BaseModel):
    purge: bool = True


@router.post("/speakers/{speaker}/revoke")
def revoke(speaker: str, body: RevokeIn, who: str = Depends(admin_auth)) -> dict:
    sid = _speaker(speaker)
    try:
        consent.revoke(sid)
    except consent.ConsentError:
        if not body.purge:
            raise HTTPException(404, "speaker not found") from None
    jobs.cancel_for(sid)
    removed = 0
    if body.purge:
        for v in [v for v in voices.list_all() if v["speaker"] == sid]:
            jobs._remove_voice(v["name"])
            removed += 1
        shutil.rmtree(consent.speaker_dir(sid), ignore_errors=True)
    _audit({"event": "consent_revoked", "speaker": sid, "client": who, "purged": body.purge,
            "voices_removed": removed})
    return {"speaker": sid, "revoked": True, "purged": body.purge, "voices_removed": removed}

