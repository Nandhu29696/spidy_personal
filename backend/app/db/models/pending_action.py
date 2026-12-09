import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.device import Device
    from app.db.models.user import User


class PendingAction(Base):
    """A Level 3+ tool call awaiting explicit confirmation (§8.1, §19.3,
    §35.2: pending_actions table) — created instead of executing immediately;
    executed only via POST /api/v1/actions/{id}/authorize.

    KNOWN GAP: `args` is plaintext JSON, not the encrypted `args_enc` the
    canonical schema calls for — same envelope-encryption gap as Reminder.
    """

    __tablename__ = "pending_actions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    device_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
    tool_id: Mapped[str] = mapped_column(String(64), nullable=False)
    args: Mapped[dict] = mapped_column(JSON, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    spoken_summary: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Compliance Desk approvals: SHA-256 of the canonical {tool_id, args}. When
    # set, /authorize must echo it in its device-signed body, so an approval is
    # bound to exactly the payload the owner saw (a changed payload can't ride
    # on an old approval). Null for older action kinds, which keep working.
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # What execution produced (ids of created reminders, calendar text, draft).
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    user: Mapped["User"] = relationship(back_populates="pending_actions")
    device: Mapped["Device"] = relationship()
