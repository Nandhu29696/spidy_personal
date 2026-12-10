"""Which households a user may act in (blueprint §11.9, §14.3; ADR 0022).

A user is admitted to a household through an `active` membership in an
admitted role. Until route permissions exist (`core.permissions`, the
invitation flow), only the `owner` role is admitted: an `adult` or `viewer`
membership, or one that is `invited` or `removed`, opens nothing. That keeps
every route as strict as before while the household is now found through
`memberships`, not `family_groups.owner_user_id`.

Every lookup here runs in the user's scope: RLS lets a user read their own
memberships (migration 0013) before any household is in scope.
"""

import uuid

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.compliance import FamilyGroup
from app.db.models.membership import OWNER, Membership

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


async def is_admitted(db: AsyncSession, user_id: uuid.UUID, household_id: uuid.UUID) -> bool:
    found = await db.scalar(select(Membership.id).where(_admitted(user_id), Membership.tenant_id == household_id))
    return found is not None


def owner_membership(household: FamilyGroup, member_id: uuid.UUID | None = None) -> Membership:
    """The `owner` membership a new household starts with. Add it with the
    household in scope (RLS: writes need `tenant_id` = the scoped household)."""
    return Membership(tenant_id=household.id, user_id=household.owner_user_id, role_id=OWNER,
                      member_id=member_id, status="active")
