"""Compliance Desk records: a company, its employees and their identity
documents, plus the agent's observable trace and short-term conversation
memory (docs/competition/SPIDY_TARGET_ARCHITECTURE.md section 2).

KNOWN GAP (same as Reminder / PendingAction): document numbers and names are
stored in plaintext. Fine for the synthetic demo data this build ships with;
field-level encryption is required before any real employee data is stored.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    emirate: Mapped[str] = mapped_column(String(32), nullable=False, default="Dubai")
    # True for the seeded demo company: every screen that shows it says "synthetic".
    synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    # ADR 0010: the household's data key, wrapped by the key-encryption key. Never stored unwrapped.
    dek_wrapped: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    dek_key_version: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nationality: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Household only: "self" | "spouse" | "child" | "parent" | "domestic_worker" |
    # "other", and the family member whose residence sponsors this person's visa.
    relationship: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sponsor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Phase 2 (P6). DC2 contact data, envelope-encrypted (ADR 0010; app/household/sensitive.py).
    phone_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    is_emergency_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())


class EmployeeDocument(Base):
    __tablename__ = "employee_documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)  # passport | residence_visa | emirates_id
    # DC2 (ADR 0010): the number is stored only as AES-256-GCM ciphertext under the
    # household's data key, a keyed hash for exact lookup, and the last 4 characters.
    number_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    number_hmac: Mapped[bytes | None] = mapped_column(LargeBinary(32), nullable=True, index=True)
    number_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    # "manual" | "scan" | "synthetic"
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    # Phase 2 (P4): edits are recorded; deletion is an approved L3 action in the app, and soft.
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentEvent(Base):
    """One observable step of an agent run (who did what, with what result).
    Append-only by convention: nothing in the app updates or deletes rows.
    This is the execution trace judges and users see in the Activity view."""

    __tablename__ = "agent_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    # Which specialist acted: listener | guardian | planner | reader | doer | spidy
    agent: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)  # e.g. tool_call, tool_result, refused, approval
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())


class ConversationMessage(Base):
    """Short-term memory: the last few user/SPIDY text turns, so follow-ups
    like "do it for her too" resolve. Tool payloads are not stored here."""

    __tablename__ = "conversation_messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | model
    text: Mapped[str] = mapped_column(String(4000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
