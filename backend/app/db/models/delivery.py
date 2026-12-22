"""Sending after approval (ADR 0054): the person's own verified address, and
one row per send so an approved pack is emailed at most once."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Index, Integer, LargeBinary, String, UniqueConstraint, Uuid, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DeliveryAddress(Base):
    """Where SPIDY may send this person's own approved items. One per channel.
    Usable only once `verified_at` is set; changing the address clears it."""
    __tablename__ = "delivery_addresses"
    __table_args__ = (
        UniqueConstraint("user_id", "channel", name="uq_delivery_addresses__user_id_channel"),
        CheckConstraint("channel IN ('email')", name="ck_delivery_addresses__channel"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="email")
    address: Mapped[str] = mapped_column(String(320), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The pending code: only its hash, when it expires and the tries used.
    code_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    code_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Codes sent in the current hour, for the limit.
    codes_window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    codes_sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Email alerts (ADR 0067): on since this time; None is off. Cleared when the address changes.
    alerts_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AlertEmail(Base):
    """One row per email alert (ADR 0067): the sample when alerts are switched on, a digest of
    new notifications, or one approval waiting. Counts toward the daily limit; `dedupe_key`
    (`approval:<action id>`) stops an approval being emailed twice."""
    __tablename__ = "alert_emails"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_alert_emails__dedupe_key"),
        CheckConstraint("kind IN ('sample', 'digest', 'approval')", name="ck_alert_emails__kind"),
        CheckConstraint("status IN ('sent', 'mock', 'failed')", name="ck_alert_emails__status"),
        Index("ix_alert_emails__user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    masked_to: Mapped[str] = mapped_column(String(320), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CalendarConnection(Base):
    """The person's own Google Calendar (ADR 0054, step 2). The refresh token is
    sealed with the household's data key (`calendar.refresh_token`); a pending
    connect keeps only a hash of its `state`."""
    __tablename__ = "calendar_connections"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", name="uq_calendar_connections__user_id_provider"),
        CheckConstraint("provider IN ('google')", name="ck_calendar_connections__provider"),
        CheckConstraint("status IN ('pending', 'connected', 'needs_reconnect')",
                        name="ck_calendar_connections__status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("family_groups.id", ondelete="CASCADE"),
                                                 nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False, default="google")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    account_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    refresh_token_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    state_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Delivery(Base):
    """One send of one approved action on one channel. `dedupe_key`
    (`email:<action id>`) makes it once, however many jobs or events ask."""
    __tablename__ = "deliveries"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_deliveries__dedupe_key"),
        Index("ix_deliveries__user_id", "user_id"),
        CheckConstraint("status IN ('sent', 'mock', 'failed', 'skipped')", name="ck_deliveries__status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    action_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("pending_actions.id", ondelete="CASCADE"),
                                                 nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    masked_to: Mapped[str] = mapped_column(String(320), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
