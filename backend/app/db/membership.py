"""Which households a user may act in (blueprint §11.9, §14.3; ADR 0022).

A user reaches a household through an `active` membership.

- `/households/{household_id}/...` routes admit any active membership whose
  role holds the route's permission (`access_for`; app/household/access.py;
  ADR 0023).
- The account's *own* household, used by the routes and tools with no
  household in the path (overview, agent, export), is the first one where it
  is `owner` (`first_household`; ADR 0022). Those routes act on the whole
  household, so a non-owner member is not admitted there yet.

Every lookup here runs in the user's scope: RLS lets a user read their own
memberships (migration 0013) before any household is in scope.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.compliance import FamilyGroup
from app.db.models.membership import OWNER, Membership, Permission, Role, RolePermission

ADMITTED_ROLES = frozenset({OWNER})


def _admitted(user_id: uuid.UUID):
    return and_(Membership.user_id == user_id, Membership.status == "active", Membership.role_id.in_(ADMITTED_ROLES))


async def first_household(db: AsyncSession, user_id: uuid.UUID) -> FamilyGroup | None:
    """The user's first household they are admitted to, oldest first."""
    return await db.scalar(
        select(FamilyGroup).join(Membership, Membership.tenant_id == FamilyGroup.id)
        .where(_admitted(user_id)).order_by(FamilyGroup.created_at).limit(1)
    )


async def first_household_id(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    return await db.scalar(
        select(Membership.tenant_id).join(FamilyGroup, FamilyGroup.id == Membership.tenant_id)
        .where(_admitted(user_id)).order_by(FamilyGroup.created_at).limit(1)
    )


def owner_membership(household: FamilyGroup, member_id: uuid.UUID | None = None) -> Membership:
    """The `owner` membership a new household starts with. Add it with the
    household in scope (RLS: writes need `tenant_id` = the scoped household)."""
    return Membership(tenant_id=household.id, user_id=household.owner_user_id, role_id=OWNER,
                      member_id=member_id, status="active")


@dataclass(frozen=True)
class Access:
    """One user's standing in one household: role, the person record they
    are (if linked) and the permission codes the role holds."""

    user_id: uuid.UUID
    household_id: uuid.UUID
    role: str
    member_id: uuid.UUID | None
    permissions: frozenset[str]

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    @property
    def sees_all(self) -> bool:
        return "household.all_records" in self.permissions


async def access_for(db: AsyncSession, user_id: uuid.UUID, household_id: uuid.UUID) -> Access | None:
    """The user's access to the household, or None without an active membership."""
    row = (await db.execute(
        select(Membership.role_id, Membership.member_id, Role.code).join(Role, Role.id == Membership.role_id)
        .where(Membership.user_id == user_id, Membership.tenant_id == household_id, Membership.status == "active")
    )).first()
    if row is None:
        return None
    codes = (await db.scalars(
        select(Permission.code).join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == row.role_id)
    )).all()
    return Access(user_id=user_id, household_id=household_id, role=row.code, member_id=row.member_id,
                  permissions=frozenset(codes))
