import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.device import Device
    from app.db.models.oauth_account import OAuthAccount
    from app.db.models.passkey import Passkey
    from app.db.models.pending_action import PendingAction
    from app.db.models.refresh_token import RefreshToken
    from app.db.models.reminder import Reminder


class User(Base):
    """SPIDY Account identity (§11.2, §35.2: users table)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    # Nullable: passkey-only or social-login-only accounts may never set a password
    # (§35.1 "email + passkey; password fallback").
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")  # active | deleted
    # When the account was deleted (L4; ADR 0032). The account_purge job erases it 30 days later.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # "Sign out everywhere" (ADR 0038): access tokens issued before this are refused.
    sessions_revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # A judge-demo account ends at this time (ADR 0048); None for every real account.
    demo_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locale: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    tier: Mapped[str] = mapped_column(String(32), nullable=False, default="free")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    devices: Mapped[list["Device"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    passkeys: Mapped[list["Passkey"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    oauth_accounts: Mapped[list["OAuthAccount"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    reminders: Mapped[list["Reminder"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    pending_actions: Mapped[list["PendingAction"]] = relationship(back_populates="user", cascade="all, delete-orphan")
