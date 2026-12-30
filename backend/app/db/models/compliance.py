"""The household (family group), its members and their identity documents,
plus the agent's observable trace and short-term conversation memory.

Table names follow the blueprint (§12.5, §12.10; ADR 0019): `family_groups`,
`family_members` and `documents`, each keyed to the household by `tenant_id`
(a family group's tenant id is its own id). They stay in the default schema
until the `core`/`ai`/`personal` schema move.

Document numbers and member phones are envelope-encrypted (ADR 0010); names
and expiry dates are stored plain.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base


class FamilyGroup(Base):
    __tablename__ = "family_groups"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    emirate: Mapped[str] = mapped_column(String(32), nullable=False, default="Dubai")
    # True for the seeded demo household: every screen that shows it says "synthetic".
    synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    # ADR 0010: the household's data key, wrapped by the key-encryption key. Never stored unwrapped.
    dek_wrapped: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    dek_key_version: Mapped[str | None] = mapped_column(String(32), nullable=True)


class FamilyMember(Base):
    __tablename__ = "family_members"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("family_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nationality: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Household only: "self" | "spouse" | "child" | "parent" | "domestic_worker" |
    # "other", and the family member whose residence sponsors this person's visa.
    relationship: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sponsor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("family_members.id", ondelete="SET NULL"), nullable=True
    )
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Phase 2 (P6). DC2 contact data, envelope-encrypted (ADR 0010; app/household/sensitive.py).
    phone_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    is_emergency_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # The household, kept on the row itself so RLS needs no join (ADR 0019).
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("family_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("family_members.id", ondelete="CASCADE"), nullable=False, index=True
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


class Conversation(Base):
    """One chat thread (§12.4 `ai.conversations`; ADR 0034). Private to its
    user (RLS), in the household it was held in, or none for an account with
    no household. The agent reads its memory from the thread's own turns."""

    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations__user_id_last_message_at", "user_id", "last_message_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("family_groups.id", ondelete="CASCADE"), nullable=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="app")
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    # A live voice call (channel "voice", ADR 0056): how long the call lasted. NULL for typed chats.
    call_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ConversationMessage(Base):
    """The user/SPIDY text turns of a conversation; the agent's short-term
    memory is the last few turns of the same conversation, so follow-ups like
    "do it for her too" resolve. Tool payloads are not stored here."""

    __tablename__ = "conversation_messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | model
    text: Mapped[str] = mapped_column(String(4000), nullable=False)
    # SPIDY's reply only: the public web pages a web_research answer came from ([{title, url}], at most 6),
    # so "Sources from the web" still shows after a reload. NULL when the reply used no web research.
    sources: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # SPIDY's reply only: the approvals it asked for. Their state is read from pending_actions, never kept as text.
    action_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
