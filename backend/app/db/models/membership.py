"""Household roles and memberships (blueprint §10.7, §12.3; ADR 0022).

- `roles`: the four household roles of §10.7. Global, fixed rows; their ids
  are derived from the code, so the migration, `create_all` (tests, the eval
  script) and the code agree without a lookup.
- `memberships`: who belongs to which household, in which role. A household's
  owner has an `active` `owner` membership from the moment it is created;
  migration 0013 gives every existing household one.

RLS (migration 0013): a user reads their own memberships (to find their
households before a household is in scope); everything else needs the
household in scope.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, Uuid, event, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_ROLE_NAMESPACE = uuid.UUID("5b1f0c1e-7d43-4c55-9a51-2f6a3c0d0e11")


def role_id(code: str) -> uuid.UUID:
    return uuid.uuid5(_ROLE_NAMESPACE, code)


# code -> description (§10.7)
ROLES = {
    "owner": "The sponsor or main account holder: everything in the household",
    "adult": "An invited adult with an account: their own records, shared lists and calendar",
    "viewer": "A limited account: assigned lists and chores only",
    "platform_admin": "SPIDY operations staff: no household content by default",
}
OWNER = role_id("owner")
STATUSES = ("invited", "active", "removed")


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("code", name="uq_roles__code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)


@event.listens_for(Role.__table__, "after_create")
def _seed_roles(table, connection, **_kw) -> None:
    connection.execute(table.insert(), [{"id": role_id(c), "code": c, "description": d} for c, d in ROLES.items()])


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_memberships__tenant_id_user_id"),
        Index("ix_memberships__user_id", "user_id"),
        CheckConstraint("status IN ('invited', 'active', 'removed')", name="ck_memberships__status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("family_groups.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("roles.id"), nullable=False)
    # The person record this account is, when there is one (the owner's own "self" member).
    member_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("family_members.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    invited_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
