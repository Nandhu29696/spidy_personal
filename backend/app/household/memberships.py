"""Who can open a household, and changing that (blueprint §5.13.1 PM-13,
§10.7 `roles.manage`; ADR 0033).

The owner sees every account with an active membership and may change an
invited account's role (adult or viewer) or end its access. Both are L4,
like the invitation that let the account in: the owner approves the
`household_access` action on a signed device with a passkey step-up
(app/tools/household.py). Ending access keeps the person record and its
documents; removing the person is `member_remove` (ADR 0032).

The household must be in RLS scope for every function here.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import as_aware_utc
from app.db.models.compliance import FamilyGroup, FamilyMember
from app.db.models.membership import INVITABLE, OWNER, Membership, Role, role_id
from app.household.invites import role_code


@dataclass
class AccessError(Exception):
    status: int
    code: str
    message: str


def _who(membership: Membership, member: FamilyMember | None, role: str) -> str:
    if member is not None:
        return member.full_name
    joined = as_aware_utc(membership.created_at) if membership.created_at else None
    return f"the {role} account" + (f" that joined on {joined.day} {joined:%B %Y}" if joined else "")


async def list_access(db: AsyncSession, household_id: uuid.UUID, me: uuid.UUID) -> list[dict]:
    rows = (await db.execute(
        select(Membership, Role.code).join(Role, Role.id == Membership.role_id)
        .where(Membership.tenant_id == household_id, Membership.status == "active")
        .order_by((Membership.role_id != OWNER), Membership.created_at, Membership.id))).all()  # owner first
    names = {m.id: m.full_name for m in (await db.scalars(
        select(FamilyMember).where(FamilyMember.tenant_id == household_id))).all()}
    return [{"id": str(m.id), "role": role, "member_id": str(m.member_id) if m.member_id else None,
             "member": names.get(m.member_id), "you": m.user_id == me,
             "joined_at": as_aware_utc(m.created_at).isoformat() if m.created_at else None,
             # The owner's own access cannot be changed here (one owner per household).
             "changeable": m.role_id != OWNER and m.user_id != me}
            for m, role in rows]


@dataclass(frozen=True)
class AccessPlan:
    membership: Membership
    old: str
    new: str | None  # None: end the account's access
    who: str
    named: bool  # `who` is a person's name, not a description of the account
    household: str

    @property
    def whose_access(self) -> str:
        return f"{self.who}'s access" if self.named else f"the access of {self.who}"


async def plan_change(db: AsyncSession, household_id: uuid.UUID, membership_id: uuid.UUID, new: str | None,
                      me: uuid.UUID) -> AccessPlan:
    """Raises AccessError unless the change can be made now."""
    if new is not None and new not in INVITABLE:
        raise AccessError(422, "role_not_allowed", "An invited account can be an adult or a viewer")
    membership = await db.get(Membership, membership_id)
    if membership is None or membership.tenant_id != household_id or membership.status != "active":
        raise AccessError(404, "membership_not_found", "That account has no access to this household")
    if membership.role_id == OWNER or membership.user_id == me:
        raise AccessError(409, "cannot_change_owner", "The owner's own access cannot be changed")
    old = role_code(membership.role_id) or "unknown"
    if new == old:
        raise AccessError(409, "role_unchanged", f"That account is already {'an' if old == 'adult' else 'a'} {old}")
    member = await db.get(FamilyMember, membership.member_id) if membership.member_id else None
    household = await db.get(FamilyGroup, household_id)
    return AccessPlan(membership=membership, old=old, new=new, who=_who(membership, member, old), named=member is not None,
                      household=household.name if household else "the household")


def describe(plan: AccessPlan) -> str:
    """The sentence the owner approves."""
    where = f"“{plan.household}”"
    if plan.new is None:
        return (f"End {plan.whose_access} to {where}? That account can no longer open the household. "
                "Their person record and documents stay. You can invite them again later.")
    sees = ("only the chores and lists assigned to them" if plan.new == "viewer"
            else "their own records, shared tasks, lists, calendar and spending")
    return f"Change {plan.whose_access} to {where} from {plan.old} to {plan.new}? They will see {sees}."


async def apply_change(db: AsyncSession, household_id: uuid.UUID, membership_id: uuid.UUID, new: str | None,
                       me: uuid.UUID, now: datetime) -> dict:
    """Checks again (things change between proposal and approval), then changes."""
    plan = await plan_change(db, household_id, membership_id, new, me)
    membership = plan.membership
    if new is None:
        membership.status = "removed"
    else:
        membership.role_id = role_id(new)
    membership.updated_at = now
    await db.flush()
    return {"membership_id": str(membership.id), "from": plan.old, "to": new, "access": "ended" if new is None else "changed"}
