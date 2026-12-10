"""Household invitations (blueprint §5.13.1 PM-13, §14.10; ADR 0024).

An owner invites another account into the household as an `adult` or a
`viewer`, optionally linked to the person record they are. Because that
exposes official-document data, the invitation is L4: it exists only after the
owner approves the `household_invite` action on a signed device with a passkey
step-up (app/tools/household.py). The invitee then accepts it with their own
account, which creates their `active` membership.

The link carries a token: the invitation id and the household id, sealed with
an HMAC under a key derived from the server's JWT secret. No token is stored,
so a database read reveals none, and the owner can show the link again while
it is pending. The token is what lets an account that is not yet a member put
that one household in RLS scope, only to preview or accept the invitation.

Limits: 7 days to accept, one use, at most 3 invited accounts (members and
pending invitations) per household, one account per person record.
"""

import base64
import binascii
import hashlib
import hmac
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.outbox import emit
from app.core.time import as_aware_utc, is_past, utcnow
from app.db.models.compliance import FamilyGroup, FamilyMember
from app.db.models.membership import INVITABLE, OWNER, ROLES, Invitation, Membership, role_id
from app.db.tenancy import set_context

INVITATION_TTL = timedelta(days=7)
MAX_INVITED = 3  # the Family plan: the owner plus 3 invited accounts (§21; ADR 0024)
_MAC_BYTES = 16


@dataclass
class InviteError(Exception):
    status: int
    code: str
    message: str


# --------------------------------------------------------------------------- the token


def _key() -> bytes:
    return hashlib.sha256(b"spidy-invitation-key/v1:" + get_settings().jwt_secret.encode()).digest()


def _mac(raw: bytes) -> bytes:
    return hmac.new(_key(), b"spidy-invitation/v1:" + raw, hashlib.sha256).digest()[:_MAC_BYTES]


def token_for(invitation: Invitation) -> str:
    raw = invitation.id.bytes + invitation.tenant_id.bytes
    return base64.urlsafe_b64encode(raw + _mac(raw)).rstrip(b"=").decode()


def read_token(token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """(invitation id, household id) if the token is genuine, else None."""
    try:
        blob = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except (binascii.Error, ValueError):
        return None
    if len(blob) != 32 + _MAC_BYTES:
        return None
    raw, mac = blob[:32], blob[32:]
    if not hmac.compare_digest(mac, _mac(raw)):
        return None
    return uuid.UUID(bytes=raw[:16]), uuid.UUID(bytes=raw[16:])


# --------------------------------------------------------------------------- making one


def _open(now=None):
    return (Invitation.status == "pending") & (Invitation.expires_at > (now or utcnow()))


async def check_offer(db: AsyncSession, household_id: uuid.UUID, role: str, member_id: uuid.UUID | None) -> FamilyMember | None:
    """Raises InviteError unless the household may offer this membership now.
    The household must be in scope. Returns the linked person record."""
    if role not in INVITABLE:
        raise InviteError(422, "role_not_invitable", "Only an adult or a viewer can be invited")
    member = None
    if member_id is not None:
        member = await db.get(FamilyMember, member_id)
        if member is None or member.tenant_id != household_id:
            raise InviteError(404, "member_not_found", "That family member is not in this household")
        if await db.scalar(select(Membership.id).where(
                Membership.tenant_id == household_id, Membership.member_id == member_id, Membership.status == "active")):
            raise InviteError(409, "member_has_account", f"{member.full_name} already has an account in this household")
        if await db.scalar(select(Invitation.id).where(
                Invitation.tenant_id == household_id, Invitation.member_id == member_id, _open())):
            raise InviteError(409, "member_already_invited", f"{member.full_name} already has an open invitation")
    seats = await db.scalar(select(func.count()).select_from(Membership).where(
        Membership.tenant_id == household_id, Membership.status == "active", Membership.role_id != OWNER))
    seats += await db.scalar(select(func.count()).select_from(Invitation).where(
        Invitation.tenant_id == household_id, _open()))
    if seats >= MAX_INVITED:
        raise InviteError(409, "household_full", f"A household can have up to {MAX_INVITED} invited accounts")
    return member


async def create(db: AsyncSession, *, household_id: uuid.UUID, role: str, member_id: uuid.UUID | None,
                 invited_by: uuid.UUID) -> Invitation:
    """Checks again (things change between proposal and approval) and adds the invitation."""
    await check_offer(db, household_id, role, member_id)
    invitation = Invitation(tenant_id=household_id, role_id=role_id(role), member_id=member_id, status="pending",
                            invited_by=invited_by, expires_at=utcnow() + INVITATION_TTL)
    db.add(invitation)
    await db.flush()
    return invitation


def describe(role: str, member: FamilyMember | None, household: FamilyGroup | None) -> str:
    """The sentence the owner approves: who gets in, and what they will see."""
    where = f"“{household.name}”" if household else "your household"
    who = f", linked to {member.full_name}" if member else ""
    sees = ({"adult": f"{member.full_name}'s documents, " if member else "their own records, "}.get(role, "")
            + ("shared tasks, lists, calendar and spending" if role == "adult" else "only the chores and lists assigned to them"))
    return (f"Invite another account into {where} as {'an adult' if role == 'adult' else 'a viewer'}{who}? "
            f"They will see {sees}. The link works once, for 7 days.")


# --------------------------------------------------------------------------- the invitee


async def open_invitation(db: AsyncSession, user_id: uuid.UUID, token: str) -> Invitation:
    """The invitation behind a genuine token, with its household put in scope.
    Raises InviteError when the token is not genuine or the invitation is closed."""
    ids = read_token(token)
    if ids is None:
        raise InviteError(404, "invitation_not_found", "This invitation link is not valid")
    invitation_id, household_id = ids
    # The token is the only thing that admits a non-member to this scope, and
    # only for the invitation and the rows below (ADR 0024).
    await set_context(db, user_id, household_id)
    invitation = await db.get(Invitation, invitation_id)
    if invitation is None or invitation.tenant_id != household_id:
        raise InviteError(404, "invitation_not_found", "This invitation link is not valid")
    if invitation.status != "pending" or is_past(invitation.expires_at):
        raise InviteError(410, "invitation_closed", "This invitation has been used, cancelled or has expired")
    return invitation


async def summary(db: AsyncSession, invitation: Invitation) -> dict:
    household = await db.get(FamilyGroup, invitation.tenant_id)
    member = await db.get(FamilyMember, invitation.member_id) if invitation.member_id else None
    return {"household_id": str(invitation.tenant_id), "household": household.name if household else None,
            "role": role_code(invitation.role_id), "member_id": str(member.id) if member else None,
            "member": member.full_name if member else None,
            "expires_at": as_aware_utc(invitation.expires_at).isoformat(), "synthetic": bool(household and household.synthetic)}


async def accept(db: AsyncSession, user_id: uuid.UUID, invitation: Invitation) -> Membership:
    """Turns an open invitation into the user's active membership. One use."""
    household_id = invitation.tenant_id
    existing = await db.scalar(select(Membership).where(
        Membership.tenant_id == household_id, Membership.user_id == user_id))
    if existing is not None and existing.status == "active":
        raise InviteError(409, "already_member", "You are already in this household")
    if invitation.member_id and await db.scalar(select(Membership.id).where(
            Membership.tenant_id == household_id, Membership.member_id == invitation.member_id,
            Membership.status == "active")):
        raise InviteError(409, "member_has_account", "That family member already has an account in this household")
    # Claim the invitation first: of two accepts at once, only one updates it.
    now = utcnow()
    claimed = await db.execute(update(Invitation).where(Invitation.id == invitation.id, _open(now))
                               .values(status="accepted", accepted_by=user_id, accepted_at=now)
                               .execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        raise InviteError(410, "invitation_closed", "This invitation has been used, cancelled or has expired")
    if existing is not None:  # a removed (or never activated) membership comes back with the new role
        existing.role_id, existing.member_id, existing.status = invitation.role_id, invitation.member_id, "active"
        existing.invited_by, existing.updated_at = invitation.invited_by, now
        membership = existing
    else:
        membership = Membership(tenant_id=household_id, user_id=user_id, role_id=invitation.role_id,
                                member_id=invitation.member_id, status="active", invited_by=invitation.invited_by)
        db.add(membership)
    await db.flush()
    # The owner is told, through the outbox and the worker (W71; ADR 0033).
    household = await db.get(FamilyGroup, household_id)
    emit(db, tenant_id=household_id, user_id=household.owner_user_id if household else invitation.invited_by,
         aggregate="invitation", aggregate_id=invitation.id, type="invitation.accepted",
         payload={"invitation_id": str(invitation.id)})
    return membership


def role_code(role_uuid: uuid.UUID) -> str | None:
    return next((code for code in ROLES if role_id(code) == role_uuid), None)
