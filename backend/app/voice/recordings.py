"""Personal voice, V2: takes of the script lines, their quality, the progress meter (ADR 0042).

- A take is a PCM WAV of one script line, sent as base64 in JSON (DIS-19) and
  analysed while the request waits (DIS-20): the energy analyser is pure
  Python and takes well under a second for a 30-second take, so no
  `voice.analyse` job is needed yet. A take is accepted or rejected with the
  reasons; only accepted takes are kept as audio. A rejected take keeps its
  row and report (no audio), so the owner sees why.
- The same bytes twice in one profile are refused (`recording_duplicate`).
- Progress counts accepted speech and the script categories it covers. A
  profile is `draft` with no takes, `collecting` with some, and
  `ready_to_train` once both targets are met. Training is V3.
- Takes can be added or deleted only while the profile is `draft`,
  `collecting` or `ready_to_train`; later states are locked.
- Erasing takes (consent withdrawn, profile deleted) removes their objects
  and clears `object_key`; the rows stay as metadata (database design §4).
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.db.models.voice import VoiceProfile, VoiceQualityReport, VoiceRecording
from app.voice.audio import QualityReport
from app.voice.script import CATEGORIES, SCRIPTS
from app.voice.store import EncryptedStore

log = logging.getLogger(__name__)

MAX_TAKE_BYTES = 10 * 1024 * 1024  # API spec §3
TAKE_SECONDS = (2.0, 30.0)  # Target
TARGET_SECONDS = 180  # Target: 3 minutes of accepted speech
MIN_CATEGORIES = 8  # Target: of the 10 script categories
OPEN_STATES = ("draft", "collecting", "ready_to_train")
LINES = {line["id"]: line for lines in SCRIPTS.values() for line in lines}


@dataclass
class Progress:
    accepted_takes: int
    accepted_seconds: float
    categories: set[str]
    takes: int

    @property
    def ready(self) -> bool:
        return self.accepted_seconds >= TARGET_SECONDS and len(self.categories) >= MIN_CATEGORIES

    def as_dict(self) -> dict:
        return {"accepted_seconds": round(self.accepted_seconds, 1), "target_seconds": TARGET_SECONDS,
                "categories_covered": len(self.categories), "categories_needed": MIN_CATEGORIES,
                "categories_total": len(CATEGORIES), "accepted_takes": self.accepted_takes,
                "covered": sorted(self.categories, key=CATEGORIES.index)}


async def progress(db: AsyncSession, profile_id: uuid.UUID) -> Progress:
    rows = (await db.execute(select(VoiceRecording.status, VoiceRecording.duration_ms, VoiceRecording.script_line_id)
                             .where(VoiceRecording.profile_id == profile_id,
                                    VoiceRecording.status != "deleted"))).all()
    accepted = [r for r in rows if r.status == "accepted"]
    categories = {LINES[r.script_line_id]["category"] for r in accepted if r.script_line_id in LINES}
    return Progress(accepted_takes=len(accepted), accepted_seconds=sum(r.duration_ms for r in accepted) / 1000,
                    categories=categories, takes=len(rows))


async def settle_state(db: AsyncSession, profile: VoiceProfile) -> Progress:
    """Moves an open profile between draft, collecting and ready_to_train from its takes."""
    current = await progress(db, profile.id)
    if profile.state in OPEN_STATES:
        state = "ready_to_train" if current.ready else "collecting" if current.takes else "draft"
        if state != profile.state:
            profile.state, profile.updated_at = state, utcnow()
    return current


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def new_rows(user_id: uuid.UUID, profile_id: uuid.UUID, recording_id: uuid.UUID, script_line_id: str | None,
             digest: str, report: QualityReport, object_key: str | None) -> tuple[VoiceRecording, VoiceQualityReport]:
    now = utcnow()
    recording = VoiceRecording(
        id=recording_id, user_id=user_id, profile_id=profile_id, script_line_id=script_line_id, object_key=object_key,
        sha256=digest, mime="audio/wav", duration_ms=int(round(report.duration_s * 1000)), status=report.verdict,
        used_for_training=False, created_at=now)
    quality = VoiceQualityReport(
        recording_id=recording_id, user_id=user_id, sample_rate=report.sample_rate, channels=report.channels,
        rms_dbfs=report.rms_dbfs, peak_dbfs=report.peak_dbfs, clipped_ratio=report.clipped_ratio,
        snr_db=report.snr_db, speech_ratio=report.speech_ratio, single_speaker=report.single_speaker,
        verdict=report.verdict, reasons=",".join(report.reasons), analyser_version=report.analyser_version,
        created_at=now)
    return recording, quality


def recording_out(recording: VoiceRecording, quality: VoiceQualityReport | None) -> dict:
    line = LINES.get(recording.script_line_id or "")
    return {
        "id": str(recording.id), "status": recording.status, "script_line_id": recording.script_line_id,
        "category": line["category"] if line else None, "duration_s": round(recording.duration_ms / 1000, 1),
        "kept": recording.object_key is not None,
        "quality": None if quality is None else {
            "sample_rate": quality.sample_rate, "rms_dbfs": round(quality.rms_dbfs, 1),
            "peak_dbfs": round(quality.peak_dbfs, 1), "clipped_ratio": round(quality.clipped_ratio, 4),
            "snr_db": round(quality.snr_db, 1), "speech_ratio": round(quality.speech_ratio, 2),
            "single_speaker": quality.single_speaker, "verdict": quality.verdict,
            "reasons": [r for r in quality.reasons.split(",") if r], "analyser_version": quality.analyser_version},
        "created_at": recording.created_at.isoformat() if recording.created_at else None,
    }


async def list_takes(db: AsyncSession, profile_id: uuid.UUID) -> list[dict]:
    rows = (await db.execute(
        select(VoiceRecording, VoiceQualityReport)
        .outerjoin(VoiceQualityReport, VoiceQualityReport.recording_id == VoiceRecording.id)
        .where(VoiceRecording.profile_id == profile_id, VoiceRecording.status != "deleted")
        .order_by(VoiceRecording.created_at))).all()
    return [recording_out(r, q) for r, q in rows]


async def erase(db: AsyncSession, store: EncryptedStore | None, user_id: uuid.UUID,
                profile_ids: list[uuid.UUID] | None = None) -> int:
    """Deletes the audio of every take of the user (or of the given profiles) and keeps the rows as
    metadata. The objects go before the commit: a failed commit leaves keys to clear again, never audio."""
    query = select(VoiceRecording).where(VoiceRecording.user_id == user_id, VoiceRecording.status != "deleted")
    if profile_ids is not None:
        query = query.where(VoiceRecording.profile_id.in_(profile_ids))
    now = utcnow()
    rows = (await db.scalars(query)).all()
    keys = [r.object_key for r in rows if r.object_key]
    if keys and store is not None:
        await store.delete_many(keys)
    for recording in rows:
        recording.object_key, recording.status, recording.deleted_at = None, "deleted", now
    return len(rows)
