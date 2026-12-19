import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

USAGE_KINDS = ("agent_turn", "document_read", "embedding", "stt")


class UsageRecord(Base):
    """One model call, metered by the Model Gateway (blueprint §7.5, §12.3
    `core.usage_records`, §21.3; ADR 0030).

    An AI action (one agent turn or one document read) is every row with the
    same `execution_id`: the run id of the turn or the read. `cost_usd` is
    computed from the list price of `model_id` on the day of the call; when
    the model's price is not in the table, the highest listed price is used
    and `price_known` is false. Rows are only ever added (no update or delete
    policy under RLS). `tenant_id` is NULL for a call made before the account
    has a household; the row is then the user's own.
    """

    __tablename__ = "usage_records"
    __table_args__ = (
        CheckConstraint("kind IN ('agent_turn', 'document_read', 'embedding', 'stt', 'speech', 'live_voice')", name="ck_usage_records__kind"),
        Index("ix_usage_records__tenant_id_occurred_at", "tenant_id", "occurred_at"),
        Index("ix_usage_records__user_id_occurred_at", "user_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("family_groups.id", ondelete="CASCADE"), nullable=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    model_id: Mapped[str] = mapped_column(String(64), nullable=False)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False, default=Decimal("0"))
    price_known: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
