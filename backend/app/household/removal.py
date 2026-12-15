"""Removing a family member, and deleting an account (blueprint §5.13.1 PM-15 and
PM-19, §10.9, §12.9 DC1; ADR 0032).

Both are L4: they run only from an approved PendingAction, on a signed device,
with a passkey step-up (ADR 0016). The tools in `app/tools/household.py` call
these functions; nothing else does.

- **A member** is removed at once with their document records. An account
  linked to that person loses its access to the household.
- **An account** is closed at once (status `deleted`, every session and device
  revoked, its access to other households ended, the other accounts in the
  households it owns shut out) and erased 30 days later by the `account_purge`
  job, which deletes the user row: `ON DELETE CASCADE` takes everything the
  account owns with it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.service import UAE_TZ
from app.core.time import as_aware_utc
from app.db.membership import access_for
from app.db.models.compliance import Document, FamilyGroup, FamilyMember
from app.db.models.device import Device
from app.db.models.membership import OWNER, Invitation, Membership
from app.db.models.pending_action import PendingAction
from app.db.models.refresh_token import RefreshToken
from app.db.models.user import User
from app.db.tenancy import set_context

GRACE = timedelta(days=30)  # §12.9 DC1: soft delete at once, hard delete after 30 days


class RemovalError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


# --------------------------------------------------------------------------- a member


@dataclass(frozen=True)
class MemberPlan:
    member: FamilyMember
    documents: int
    linked_accounts: int  # other accounts that are this person and lose access


async def plan_member_removal(db: AsyncSession, household_id: uuid.UUID, member_id: uuid.UUID,
                              requester_id: uuid.UUID) -> MemberPlan:
    """Checks, in the household's scope. Raises RemovalError."""
    member = await db.get(FamilyMember, member_id)
    if member is None or member.tenant_id != household_id:
        raise RemovalError("member_not_found", "That person is not in this household.")
    access = await access_for(db, requester_id, household_id)
    if access is not None and access.member_id == member.id:
        raise RemovalError("cannot_remove_yourself", "You cannot remove yourself. To leave SPIDY, delete your account.")
    owner_link = await db.scalar(select(Membership.id).where(
        Membership.tenant_id == household_id, Membership.member_id == member.id, Membership.role_id == OWNER))
    if owner_link is not None:
        raise RemovalError("cannot_remove_owner", "The household's owner cannot be removed.")
    documents = await db.scalar(select(func.count()).select_from(Document).where(
        Document.tenant_id == household_id, Document.member_id == member.id)) or 0
    linked = await db.scalar(select(func.count()).select_from(Membership).where(
        Membership.tenant_id == household_id, Membership.member_id == member.id, Membership.status == "active",
        Membership.user_id != requester_id)) or 0
    return MemberPlan(member=member, documents=documents, linked_accounts=linked)


async def remove_member(db: AsyncSession, household_id: uuid.UUID, member_id: uuid.UUID, requester_id: uuid.UUID,
                        now: datetime) -> dict:
    """Removes the person and their documents now. The caller commits."""
    plan = await plan_member_removal(db, household_id, member_id, requester_id)
    await db.execute(update(Membership).where(
        Membership.tenant_id == household_id, Membership.member_id == member_id, Membership.status != "removed",
    ).values(status="removed").execution_options(synchronize_session=False))
    await db.execute(update(Invitation).where(
        Invitation.tenant_id == household_id, Invitation.member_id == member_id, Invitation.status == "pending",
    ).values(status="revoked", revoked_at=now).execution_options(synchronize_session=False))
    await db.execute(delete(Document).where(Document.tenant_id == household_id, Document.member_id == member_id)
                     .execution_options(synchronize_session=False))
    await db.delete(plan.member)
    await db.flush()
    return {"member_id": str(member_id), "documents_removed": plan.documents, "accounts_removed": plan.linked_accounts}


# --------------------------------------------------------------------------- an account


PURGE_AT = time(3, 45)  # the daily `account_purge` schedule, Asia/Dubai (migration 0019)


def erase_on(deleted_at: datetime) -> date:
    """The UAE date of the first daily purge run at least GRACE after `deleted_at`."""
    due = (as_aware_utc(deleted_at) + GRACE).astimezone(UAE_TZ)
    return due.date() if due.time() <= PURGE_AT else due.date() + timedelta(days=1)


@dataclass(frozen=True)
class AccountPlan:
    owned: list[FamilyGroup]
    others_shut_out: int  # other accounts in the households this account owns
    joined: list[uuid.UUID]  # households this account was invited into


async def plan_account_deletion(db: AsyncSession, user_id: uuid.UUID) -> AccountPlan:
    owned = list((await db.scalars(select(FamilyGroup).where(FamilyGroup.owner_user_id == user_id)
                                   .order_by(FamilyGroup.created_at))).all())
    joined = list((await db.scalars(select(Membership.tenant_id).where(
        Membership.user_id == user_id, Membership.status == "active", Membership.role_id != OWNER))).all())
    others = 0
    async with _scopes(db, user_id):
        for household in owned:
            await set_context(db, user_id, household.id)
            others += await db.scalar(select(func.count()).select_from(Membership).where(
                Membership.tenant_id == household.id, Membership.user_id != user_id,
                Membership.status == "active")) or 0
    return AccountPlan(owned=owned, others_shut_out=others, joined=joined)


async def close_account(db: AsyncSession, user: User, now: datetime) -> dict:
    """Closes the account now; the purge erases it after GRACE. The caller commits."""
    plan = await plan_account_deletion(db, user.id)
    async with _scopes(db, user.id):
        for household in plan.owned:  # the other accounts are shut out; the data waits for the purge
            await set_context(db, user.id, household.id)
            await db.execute(update(Membership).where(
                Membership.tenant_id == household.id, Membership.user_id != user.id, Membership.status != "removed",
            ).values(status="removed").execution_options(synchronize_session=False))
            await db.execute(update(Invitation).where(
                Invitation.tenant_id == household.id, Invitation.status == "pending",
            ).values(status="revoked", revoked_at=now).execution_options(synchronize_session=False))
        for household_id in plan.joined:  # this account leaves the households it was invited into
            await set_context(db, user.id, household_id)
            await db.execute(update(Membership).where(
                Membership.tenant_id == household_id, Membership.user_id == user.id,
            ).values(status="removed").execution_options(synchronize_session=False))
    await db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
                     .values(revoked_at=now).execution_options(synchronize_session=False))
    await db.execute(update(Device).where(Device.user_id == user.id, Device.revoked_at.is_(None))
                     .values(revoked_at=now).execution_options(synchronize_session=False))
    await db.execute(update(PendingAction).where(PendingAction.user_id == user.id, PendingAction.status == "pending")
                     .values(status="cancelled").execution_options(synchronize_session=False))
    user.status, user.deleted_at = "deleted", now
    await db.flush()
    return {"deleted": True, "erase_on": erase_on(now).isoformat(), "households_closed": len(plan.owned),
            "accounts_shut_out": plan.others_shut_out, "households_left": len(plan.joined)}


def _due(now: datetime):
    """Accounts deleted at least GRACE ago, and judge-demo accounts that have ended (ADR 0048)."""
    deleted = and_(User.status == "deleted", User.deleted_at.is_not(None), User.deleted_at <= now - GRACE)
    demo_ended = and_(User.demo_expires_at.is_not(None), User.demo_expires_at <= now)
    return or_(deleted, demo_ended)


async def purge_due(db: AsyncSession, now: datetime) -> int:
    """Erases accounts deleted at least GRACE ago and demo accounts that have ended.
    Worker scope: on PostgreSQL the worker sees only those accounts (migrations
    0019 and 0028)."""
    due = list((await db.scalars(select(User.id).where(_due(now)))).all())
    if due:
        await db.execute(delete(User).where(User.id.in_(due), _due(now))
                         .execution_options(synchronize_session=False))
        await _erase_voice_objects(due)
    return len(due)


async def _erase_voice_objects(user_ids: list[uuid.UUID]) -> None:
    """The voice rows go with the user (FK cascade); their encrypted objects are in the object store
    (a local folder or Supabase Storage; ADR 0041, ADR 0044)."""
    from app.voice.store import store_if_configured

    store = store_if_configured()
    if store is not None:
        for user_id in user_ids:
            await store.delete_user(user_id)


class _scopes:
    """Puts the session back in the scope it had, after household-by-household work."""

    def __init__(self, db: AsyncSession, user_id: uuid.UUID) -> None:
        self.db, self.user_id = db, user_id

    async def __aenter__(self) -> None:
        self.tenant = self.db.info.get("app.tenant_id") or ""

    async def __aexit__(self, *_exc) -> None:
        await set_context(self.db, self.user_id, uuid.UUID(self.tenant) if self.tenant else None)
