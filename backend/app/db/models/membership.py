"""Household roles and memberships (blueprint §10.7, §12.3; ADR 0022).

- `roles`: the four household roles of §10.7. Global, fixed rows; their ids
  are derived from the code, so the migration, `create_all` (tests, the eval
  script) and the code agree without a lookup.
- `permissions`, `role_permissions`: what each role may do (ADR 0023), seeded
  the same way.
- `memberships`: who belongs to which household, in which role. A household's
  owner has an `active` `owner` membership from the moment it is created;
  migration 0013 gives every existing household one.
- `invitations`: an owner-approved offer of a membership (ADR 0024). Accepting
  one creates the invitee's `active` membership.

RLS (migration 0013): a user reads their own memberships (to find their
households before a household is in scope); everything else needs the
household in scope. Invitations (migration 0015) need the household in scope.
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


def permission_id(code: str) -> uuid.UUID:
    return uuid.uuid5(_ROLE_NAMESPACE, "permission:" + code)


# code -> description. The route checks are in app/household/access.py (ADR 0023).
PERMISSIONS = {
    "household.all_records": "Read and change every record in the household, whoever created it",
    "members.read": "See the family members and their details",
    "members.manage": "Add and change family members",
    "documents.read_all": "See every member's documents",
    "documents.read_own": "See the documents of the member this account is",
    "documents.manage": "Change and delete documents",
    "tasks.read": "See shared tasks and one's own",
    "tasks.write": "Add tasks; change and delete one's own",
    "tasks.assigned": "See and tick the chores assigned to the member this account is",
    "shopping.read": "See shared shopping lists and one's own",
    "shopping.write": "Add lists and items, and tick items, on lists one can see",
    "shopping.tick": "Tick items on lists one can see",
    "calendar.read": "See the shared calendar and one's own events",
    "calendar.write": "Add events; delete one's own",
    "finance.read": "See shared spending and one's own",
    "finance.write": "Record spending and set one's own budgets; delete one's own",
    "memory.own": "Keep and manage one's own memories",
    "notifications.read": "Read one's own notifications",
    "actions.approve": "Approve L3 actions on household records, and every L4 action",
    "household.export": "Export the household's data",
    "household.invite": "Invite another account into the household",
    "roles.manage": "Change members' roles",
}
# §10.7. The owner holds everything; adult and viewer hold what their row allows.
GRANTS = {
    "owner": frozenset(PERMISSIONS),
    "adult": frozenset({
        "documents.read_own", "tasks.read", "tasks.write", "shopping.read", "shopping.write", "calendar.read",
        "calendar.write", "finance.read", "finance.write", "memory.own", "notifications.read",
    }),
    "viewer": frozenset({"tasks.assigned", "shopping.read", "shopping.tick", "notifications.read"}),
    "platform_admin": frozenset(),
}


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("code", name="uq_roles__code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)


@event.listens_for(Role.__table__, "after_create")
def _seed_roles(table, connection, **_kw) -> None:
    connection.execute(table.insert(), [{"id": role_id(c), "code": c, "description": d} for c, d in ROLES.items()])


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("code", name="uq_permissions__code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)


@event.listens_for(Permission.__table__, "after_create")
def _seed_permissions(table, connection, **_kw) -> None:
    connection.execute(table.insert(), [{"id": permission_id(c), "code": c, "description": d}
                                        for c, d in PERMISSIONS.items()])


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    permission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True)


@event.listens_for(RolePermission.__table__, "after_create")
def _seed_grants(table, connection, **_kw) -> None:
    connection.execute(table.insert(), [{"role_id": role_id(r), "permission_id": permission_id(p)}
                                        for r, codes in GRANTS.items() for p in sorted(codes)])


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


# Roles an owner may invite (ADR 0024): one owner per household, and staff are
# never invited into a household.
INVITABLE = ("adult", "viewer")
INVITATION_STATUSES = ("pending", "accepted", "revoked")


class Invitation(Base):
    """An offer of a membership, created only by an owner-approved L4 action
    (§5.13.1, PM-13; ADR 0024). No token is stored: the link is an HMAC of
    the ids (app/household/invites.py). Expiry is `expires_at`, not a status."""

    __tablename__ = "invitations"
    __table_args__ = (
        Index("ix_invitations__tenant_id", "tenant_id"),
        CheckConstraint("status IN ('pending', 'accepted', 'revoked')", name="ck_invitations__status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("family_groups.id", ondelete="CASCADE"), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("roles.id"), nullable=False)
    # The person record the invitee will be (their documents, their chores), if any.
    member_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("family_members.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    invited_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
