import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.user import User


class Reminder(Base):
    """The alarm of a task (ADR 0008). Originally a stand-alone user reminder
    (§14: V1 = "a reminder with a date"; §35.2: reminders table). Since Phase 2
    the item itself is a Task shown in Plan; see app/household/alarms.py.

    KNOWN GAP: `title` is stored in plaintext. §10.4 requires AES-256-GCM
    envelope encryption for persistent sensitive data (`title_enc` in the
    canonical schema) — not implemented here; see backend/README.md. This
    table intentionally has no other content fields until that's in place.
    """

    __tablename__ = "reminders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recurrence: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")  # active | done | deleted
    created_via: Mapped[str] = mapped_column(String(32), nullable=False, default="agent")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # ADR 0008: a reminder is the alarm of one task, which is what Plan shows.
    # Null for reminders made before a household existed.
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tasks.id", ondelete="SET NULL", name="fk_reminders_task_id_tasks"), nullable=True, index=True
    )

    user: Mapped["User"] = relationship(back_populates="reminders")
