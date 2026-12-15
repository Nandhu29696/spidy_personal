import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.refresh_token import RefreshToken
    from app.db.models.user import User


class Device(Base):
    """Registered device identity (§11, §35.2: devices table)."""

    __tablename__ = "devices"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)  # android | ios | desktop | web
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    os_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Non-exportable identity key public half — signs every request (§10.3, §10.6).
    identity_pubkey: Mapped[str] = mapped_column(String(4096), nullable=False)
    # Biometric-bound confirmation key public half — signs Level 3+ confirmations (§8, §10.3).
    confirm_pubkey: Mapped[str | None] = mapped_column(String(4096), nullable=True)

    attestation_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    trust_level: Mapped[str] = mapped_column(String(32), nullable=False, default="unverified")
    integrity_last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Signed out on this device (ADR 0038): its access tokens issued before this are refused.
    signed_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship(back_populates="devices")
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(back_populates="device", cascade="all, delete-orphan")

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None
