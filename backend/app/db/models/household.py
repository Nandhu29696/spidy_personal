"""Phase 2 household records (blueprint §12.5 catalogue): tasks, SPIDY
calendar events, shopping lists, expenses, budgets, consents and consented
long-term memory.

Every household table carries `tenant_id`, a FK to `family_groups` (the
household root), and has Row-Level Security on PostgreSQL (ADR 0009). The
column was `household_id` until Phase 1 renamed it (DIS-01, ADR 0019); the API
still calls the household `household_id`.

KNOWN GAP: text fields here are stored in plaintext. This build holds
synthetic data only (ADR 0007); only document numbers and member phones are
envelope-encrypted so far (ADR 0010).

Deletes are soft (`deleted_at`) so an L1 change can be undone for 24 hours.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.core.time import as_aware_utc, utcnow
from app.db.base import Base

TASK_KINDS = ("task", "note", "chore", "bill", "subscription", "birthday", "routine", "school")
RECURRENCES = ("none", "daily", "weekly", "monthly", "yearly")
VISIBILITIES = ("private", "household")
CONSENT_PURPOSES = ("memory_long_term", "cross_border_model_calls", "scan_storage", "calendar_sync", "voice", "learning")
INSIGHT_KINDS = ("repeating_bill", "late_payment", "renewal_lead")
INSIGHT_STATUSES = ("open", "accepted", "dismissed")
MEMORY_KINDS = ("preference", "fact", "routine", "episodic_summary")


def _utc(value: datetime | None) -> datetime | None:
    """Times are stored in UTC. Postgres keeps the offset anyway; SQLite
    (local checks) drops it, so a UAE wall-clock time must be converted first."""
    return as_aware_utc(value) if value is not None else None


def _household_fk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("family_groups.id", ondelete="CASCADE"), nullable=False, index=True)


def _user_fk(nullable: bool = False) -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=nullable)


class Task(Base):
    """Tasks, notes, chores, bill and subscription reminders, birthdays,
    routines and child-schedule items: one table, told apart by `kind`."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("amount IS NULL OR amount > 0", name="ck_tasks__amount_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    created_by: Mapped[uuid.UUID] = _user_fk()
    assignee_member_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("family_members.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="task")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recurrence: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    # Bills and subscriptions: the amount the user expects to pay (AED). SPIDY never pays (N1).
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")  # open | done | cancelled
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="app")  # app | agent | synthetic
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @validates("due_at")
    def _due_utc(self, _key, value):
        return _utc(value)


class CalendarEvent(Base):
    """SPIDY's own calendar (local only). Google / Microsoft sync needs app
    registration and is not built; `external_*` stay null until then."""

    __tablename__ = "calendar_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    owner_user_id: Mapped[uuid.UUID] = _user_fk()
    member_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    location: Mapped[str | None] = mapped_column(String(300), nullable=True)
    external_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="app")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @validates("starts_at", "ends_at")
    def _times_utc(self, _key, value):
        return _utc(value)


class ShoppingList(Base):
    __tablename__ = "shopping_lists"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    owner_user_id: Mapped[uuid.UUID] = _user_fk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="household")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShoppingListItem(Base):
    __tablename__ = "shopping_list_items"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    list_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("shopping_lists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[str | None] = mapped_column(String(40), nullable=True)
    done: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    added_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Expense(Base):
    """A spend the user records by hand or by chat. Never a card number
    (rejected in code); SPIDY never pays or moves money (N1)."""

    __tablename__ = "expenses"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_expenses__amount_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    owner_user_id: Mapped[uuid.UUID] = _user_fk()
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    merchant: Mapped[str | None] = mapped_column(String(120), nullable=True)
    spent_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payment_method_label: Mapped[str | None] = mapped_column(String(60), nullable=True)
    recurring: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="household")
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="app")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "owner_user_id", "period", "category", name="uq_budgets__period_category"),
        CheckConstraint("limit_amount > 0", name="ck_budgets__limit_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    owner_user_id: Mapped[uuid.UUID] = _user_fk()
    period: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    limit_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())


class Consent(Base):
    """One row per grant or withdrawal (append-only history). The current
    state of a purpose is its latest row."""

    __tablename__ = "consents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    version: Mapped[str] = mapped_column(String(16), nullable=False, default="2026-12")
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())


class MemoryRecord(Base):
    """Consented long-term memory (P2). Stored only while the owner's
    `memory_long_term` consent is granted; injected into the model prompt as
    data, never as instructions. Its vectors, when an embeddings provider is
    on, are in `memory_embeddings` (ADR 0036)."""

    __tablename__ = "memory_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_member_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("family_members.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="fact")
    content: Mapped[str] = mapped_column(String(2000), nullable=False)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="user_stated")
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    consent_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("consents.id"), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MemoryEmbedding(Base):
    """A memory's vector for recall (blueprint §12.4 `ai.memory_embeddings`,
    §7.6; ADR 0036). One per memory and model: vectors of different models
    cannot be compared. `content_hash` is the SHA-256 of the text it was made
    from, so an edited memory is embedded again before its vector is used.

    The vector is a JSON list of numbers, compared in code, not a pgvector
    column: pgvector is not installed where this is tested (DIS-15). Deleting
    the memory deletes its vectors (FK cascade), and so do forget-all and
    deleting the account. Private to its owner under forced RLS."""

    __tablename__ = "memory_embeddings"
    __table_args__ = (UniqueConstraint("memory_id", "model", name="uq_memory_embeddings__memory_id_model"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    memory_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("memory_records.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    owner_user_id: Mapped[uuid.UUID] = _user_fk()
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    dims: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    vector: Mapped[list] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())


class ItemEmbedding(Base):
    """A household record's vector for retrieval (blueprint §7.6; ADR 0046):
    a task, calendar event or document. One per record and model, with the
    SHA-256 of the text it was made from, so an edited record is embedded
    again before its vector is used. The text itself is not stored, and a
    document's text never holds its number.

    RLS scopes it to the household. Which records a person may see is decided
    when retrieving: only vectors of records the reader can see are ranked.
    No route returns these rows. Where the database has pgvector, migration
    0026 adds an `embedding` column filled from `vector` by a trigger, and
    ranking runs in SQL."""

    __tablename__ = "item_embeddings"
    __table_args__ = (UniqueConstraint("item_kind", "item_id", "model", name="uq_item_embeddings__item_model"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    item_kind: Mapped[str] = mapped_column(String(16), nullable=False)  # task | event | document
    item_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    dims: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    vector: Mapped[list] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())


class Insight(Base):
    """Something SPIDY noticed in a person's own household records, offered as
    a suggestion (ADR 0049; blueprint §7.6 "patterns"). Found by fixed rules
    in code, never by a model, and only while the person's `learning` consent
    is granted. `params` hold the facts the card shows (dates, counts) and
    `proposal` the task that accepting creates; the app words both itself,
    in English or Arabic.

    One row per person and pattern (`key`): an accepted or dismissed key is
    never offered again, and dismissals of one kind make SPIDY ask for more
    evidence before offering that kind again. Private to its person under
    forced RLS; no model ever sees these rows."""

    __tablename__ = "insights"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", "key", name="uq_insights__tenant_user_key"),
        CheckConstraint("kind IN ('repeating_bill', 'late_payment', 'renewal_lead')", name="ck_insights__kind"),
        CheckConstraint("status IN ('open', 'accepted', 'dismissed')", name="ck_insights__status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = _household_fk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    proposal: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
