"""Personal voice, V1 (ADR 0025, ADR 0041; docs/voice/VOICE_AI_DATABASE_DESIGN.md).

Every table is the user's own: forced RLS `user_id = app_current_user()` on
PostgreSQL (migration 0024). No audio is stored in any row: a spoken consent
clip is an encrypted object in the voice store, named by `spoken_object_key`.

- `voice_consent_records`: append-only. A withdrawal is a new row with
  `granted = false`; the consent in force is the newest row per purpose.
- `voice_profiles`: a voice the owner may build. V1 makes drafts only;
  training and activation come with a provider (V3, V4).
- `voice_settings`: one row per user; a missing row means the defaults.
- `voice_keys`: the user's voice data key, wrapped by `SPIDY_DATA_KEY` as the
  household keys are (ADR 0010), re-wrapped by `data_key rotate` (ADR 0026).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, SmallInteger, String,
    UniqueConstraint, Uuid, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

CONSENT_PURPOSES = ("voice_clone", "voice_clone_cross_border")
PROFILE_STATES = ("draft", "collecting", "ready_to_train", "training", "pending_verification", "active",
                  "inactive", "failed", "deleting", "deleted")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class VoiceConsentRecord(Base):
    __tablename__ = "voice_consent_records"
    __table_args__ = (
        CheckConstraint(_in("purpose", CONSENT_PURPOSES), name="ck_voice_consent_records__purpose"),
        Index("ix_voice_consent_records__user_id_purpose_created_at", "user_id", "purpose", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    statement_version: Mapped[str] = mapped_column(String(32), nullable=False)
    statement_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    typed_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    spoken_object_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_region: Mapped[str | None] = mapped_column(String(32), nullable=True)
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class VoiceProfile(Base):
    __tablename__ = "voice_profiles"
    __table_args__ = (
        CheckConstraint(_in("state", PROFILE_STATES), name="ck_voice_profiles__state"),
        CheckConstraint(_in("tier", ("instant", "professional")), name="ck_voice_profiles__tier"),
        Index("ix_voice_profiles__user_id", "user_id"),
        # At most one active profile per user.
        Index("uq_voice_profiles__user_id_active", "user_id", unique=True,
              postgresql_where=text("state = 'active'"), sqlite_where=text("state = 'active'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    consent_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("voice_consent_records.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    languages: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    tier: Mapped[str] = mapped_column(String(16), nullable=False, default="instant")
    provider_voice_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    verify_failures: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    speaker_match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    transcript_check: Mapped[str] = mapped_column(String(16), nullable=False, default="not_checked")
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class VoiceSettings(Base):
    __tablename__ = "voice_settings"
    __table_args__ = (
        CheckConstraint("speed >= 0.7 AND speed <= 1.3", name="ck_voice_settings__speed"),
        CheckConstraint(_in("latency_mode", ("quality", "balanced", "fastest")), name="ck_voice_settings__latency_mode"),
        CheckConstraint("replay_cache_hours IN (0, 24)", name="ck_voice_settings__replay_cache_hours"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    personal_voice_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_profile_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    speed: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    latency_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="balanced")
    replay_cache_hours: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    language_routes: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class VoiceKey(Base):
    __tablename__ = "voice_keys"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    dek_wrapped: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    dek_key_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


RECORDING_STATUSES = ("analysing", "accepted", "rejected", "deleted")


class VoiceRecording(Base):
    """One take of a script line (V2, ADR 0042). The audio is an encrypted object named by
    `object_key`; only accepted takes are kept, and erasing a take clears the key."""
    __tablename__ = "voice_recordings"
    __table_args__ = (
        CheckConstraint(_in("status", RECORDING_STATUSES), name="ck_voice_recordings__status"),
        UniqueConstraint("profile_id", "sha256", name="uq_voice_recordings__profile_id_sha256"),
        Index("ix_voice_recordings__profile_id", "profile_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    profile_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("voice_profiles.id", ondelete="CASCADE"),
                                                  nullable=False)
    script_line_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    object_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    mime: Mapped[str] = mapped_column(String(40), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    used_for_training: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VoiceQualityReport(Base):
    """The analyser's report on one take; `user_id` is there for RLS."""
    __tablename__ = "voice_quality_reports"
    __table_args__ = (
        CheckConstraint(_in("verdict", ("accepted", "rejected")), name="ck_voice_quality_reports__verdict"),
    )

    recording_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("voice_recordings.id", ondelete="CASCADE"),
                                                    primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    sample_rate: Mapped[int] = mapped_column(Integer, nullable=False)
    channels: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rms_dbfs: Mapped[float] = mapped_column(Float, nullable=False)
    peak_dbfs: Mapped[float] = mapped_column(Float, nullable=False)
    clipped_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    snr_db: Mapped[float] = mapped_column(Float, nullable=False)
    speech_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    single_speaker: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    reasons: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    analyser_version: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


SPEAKER_STATES = ("collecting", "training", "ready", "failed", "removed")


class VoiceSpeaker(Base):
    """Another person who agreed, in her own recorded words, to SPIDY reading the owner's replies in
    her voice (ADR 0052). Her consent recording and takes live on the team's voice server, under
    `engine_speaker`; SPIDY keeps only this record and the takes' metadata."""
    __tablename__ = "voice_speakers"
    __table_args__ = (
        CheckConstraint(_in("state", SPEAKER_STATES), name="ck_voice_speakers__state"),
        UniqueConstraint("engine_speaker", name="uq_voice_speakers__engine_speaker"),
        Index("ix_voice_speakers__user_id", "user_id"),
        # At most one speaker's voice reads a user's replies.
        Index("uq_voice_speakers__user_id_active", "user_id", unique=True,
              postgresql_where=text("active"), sqlite_where=text("active = 1")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    relationship: Mapped[str] = mapped_column(String(40), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    engine_speaker: Mapped[str] = mapped_column(String(48), nullable=False)
    consent_record_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    consent_check: Mapped[str] = mapped_column(String(48), nullable=False)
    attested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cross_border_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="collecting")
    route: Mapped[str | None] = mapped_column(String(32), nullable=True)
    engine_voice: Mapped[str | None] = mapped_column(String(64), nullable=True)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VoiceSpeakerTake(Base):
    """Metadata of one accepted take sent to the voice server. No audio is kept in SPIDY."""
    __tablename__ = "voice_speaker_takes"
    __table_args__ = (
        UniqueConstraint("speaker_id", "sha256", name="uq_voice_speaker_takes__speaker_id_sha256"),
        Index("ix_voice_speaker_takes__speaker_id", "speaker_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    speaker_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("voice_speakers.id", ondelete="CASCADE"),
                                                  nullable=False)
    script_line_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    engine_name: Mapped[str] = mapped_column(String(64), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
