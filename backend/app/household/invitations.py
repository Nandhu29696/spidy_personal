"""Invitation routes (blueprint §14.10, §5.13.1 PM-13; ADR 0024).

Owner side, under the household (`household.invite`, owner only):
- `POST /households/{hid}/invitations` proposes the L4 `household_invite`
  action. Nothing is created until the owner approves it on a signed device
  with a passkey step-up (POST /actions/{id}/authorize).
- `GET /households/{hid}/invitations` lists them, with the link token while
  one is open.
- `DELETE /households/{hid}/invitations/{id}` cancels an open one at once:
  cancelling only takes access away.

Accounts already in (`roles.manage`, owner only; ADR 0033):
- `GET /households/{hid}/memberships` lists every account that can open it.
- `PATCH /households/{hid}/memberships/{id}` proposes a role change and
  `DELETE` proposes ending the account's access: both L4 `household_access`.

Invitee side, signed in with their own account:
- `GET /invitations/{token}` shows what they are invited to.
- `POST /invitations/{token}/accept` (device-signed) makes them a member.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.router import get_tool_registry
from app.agent.service import create_proposal
from app.auth.deps import get_current_user
from app.compliance.service import Trace
from app.core.problems import ProblemException
from app.core.time import as_aware_utc, is_past, utcnow
from app.db.models.compliance import FamilyGroup, FamilyMember
from app.db.models.device import Device
from app.db.models.membership import Invitation
from app.db.models.user import User
from app.db.session import get_db
from app.db.tenancy import set_user_context
from app.household import invites, memberships
from app.household.access import need
from app.schemas.agent import PendingActionOut
from app.security.signing import verify_device_signature
from app.tools import ToolContext, ToolRegistry

router = APIRouter(tags=["household"])
can_invite = need("household.invite")
can_manage_roles = need("roles.manage")


class InvitationIn(BaseModel):
    role: Literal["adult", "viewer"]
    member_id: uuid.UUID | None = None


def _problem(e: invites.InviteError) -> ProblemException:
    return ProblemException(e.status, e.message, code=e.code)


def _same_owner(device: Device, user: User) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.post("/households/{household_id}/invitations", status_code=202, response_model=PendingActionOut)
async def propose_invitation(
    payload: InvitationIn, household: FamilyGroup = Depends(can_invite), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
    tools: ToolRegistry = Depends(get_tool_registry),
) -> PendingActionOut:
    _same_owner(device, user)
    try:  # the precise refusal now, rather than a proposal that cannot run
        await invites.check_offer(db, household.id, payload.role, payload.member_id)
    except invites.InviteError as e:
        raise _problem(e) from None
    args = {"household_id": str(household.id), "role": payload.role,
            "member_id": str(payload.member_id) if payload.member_id else None}
    trace = Trace(db, user.id)
    trace.add("listener", "heard", "App asked to invite another account", {"via": "app", "role": payload.role})
    pending, _, error = await create_proposal(tools.get("household_invite"), "household_invite", args,
                                              ToolContext(user_id=user.id, device_id=device.id), db, trace)
    await db.commit()
    if error is not None:
        raise ProblemException(409, error.get("message", "This invitation cannot be made"), code=error.get("error", "conflict"))
    await db.refresh(pending)
    return PendingActionOut.model_validate(pending)


def _state(invitation: Invitation) -> str:
    if invitation.status == "pending" and is_past(invitation.expires_at):
        return "expired"
    return invitation.status


@router.get("/households/{household_id}/invitations")
async def list_invitations(household: FamilyGroup = Depends(can_invite), db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (await db.scalars(select(Invitation).where(Invitation.tenant_id == household.id)
                             .order_by(Invitation.created_at.desc()).limit(20))).all()
    names = {m.id: m.full_name for m in (await db.scalars(
        select(FamilyMember).where(FamilyMember.tenant_id == household.id))).all()}
    out = []
    for i in rows:
        state = _state(i)
        out.append({"id": str(i.id), "role": invites.role_code(i.role_id), "status": state,
                    "member_id": str(i.member_id) if i.member_id else None, "member": names.get(i.member_id),
                    "expires_at": as_aware_utc(i.expires_at).isoformat(),
                    "accepted_at": as_aware_utc(i.accepted_at).isoformat() if i.accepted_at else None,
                    "created_at": as_aware_utc(i.created_at).isoformat() if i.created_at else None,
                    # The link only while it can still be used.
                    "token": invites.token_for(i) if state == "pending" else None})
    return out


@router.delete("/households/{household_id}/invitations/{invitation_id}")
async def cancel_invitation(
    invitation_id: uuid.UUID, household: FamilyGroup = Depends(can_invite), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    invitation = await db.get(Invitation, invitation_id)
    if invitation is None or invitation.tenant_id != household.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found")
    if _state(invitation) != "pending":
        raise ProblemException(409, "Only an open invitation can be cancelled", code="invitation_closed")
    invitation.status, invitation.revoked_at = "revoked", utcnow()
    Trace(db, user.id).add("guardian", "invitation_cancelled", "Owner cancelled a household invitation",
                           {"invitation_id": str(invitation.id)})
    await db.commit()
    return {"id": str(invitation.id), "status": "revoked"}


# --------------------------------------------------------------------------- accounts already in


class MembershipPatch(BaseModel):
    role: Literal["adult", "viewer"]


@router.get("/households/{household_id}/memberships")
async def list_memberships(
    household: FamilyGroup = Depends(can_manage_roles), user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await memberships.list_access(db, household.id, user.id)


async def _propose_access(household: FamilyGroup, membership_id: uuid.UUID, role: str | None, user: User,
                          device: Device, db: AsyncSession, tools: ToolRegistry) -> PendingActionOut:
    _same_owner(device, user)
    try:  # the precise refusal now, rather than a proposal that cannot run
        await memberships.plan_change(db, household.id, membership_id, role, user.id)
    except memberships.AccessError as e:
        raise ProblemException(e.status, e.message, code=e.code) from None
    args = {"household_id": str(household.id), "membership_id": str(membership_id), "role": role}
    trace = Trace(db, user.id)
    trace.add("listener", "heard", "App asked to change who can open the household",
              {"via": "app", "role": role or "none"})
    pending, _, error = await create_proposal(tools.get("household_access"), "household_access", args,
                                              ToolContext(user_id=user.id, device_id=device.id), db, trace)
    await db.commit()
    if error is not None:
        raise ProblemException(409, error.get("message", "This change cannot be made"), code=error.get("error", "conflict"))
    await db.refresh(pending)
    return PendingActionOut.model_validate(pending)


@router.patch("/households/{household_id}/memberships/{membership_id}", status_code=202, response_model=PendingActionOut)
async def change_role(
    membership_id: uuid.UUID, payload: MembershipPatch, household: FamilyGroup = Depends(can_manage_roles),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db), tools: ToolRegistry = Depends(get_tool_registry),
) -> PendingActionOut:
    """L4 (ADR 0033): never changes here. Returns the PendingAction."""
    return await _propose_access(household, membership_id, payload.role, user, device, db, tools)


@router.delete("/households/{household_id}/memberships/{membership_id}", status_code=202, response_model=PendingActionOut)
async def end_access(
    membership_id: uuid.UUID, household: FamilyGroup = Depends(can_manage_roles),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db), tools: ToolRegistry = Depends(get_tool_registry),
) -> PendingActionOut:
    """L4 (ADR 0033): the account can no longer open the household; the person record stays."""
    return await _propose_access(household, membership_id, None, user, device, db, tools)


# --------------------------------------------------------------------------- the invitee


@router.get("/invitations/{token}")
async def preview_invitation(token: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    user_id = user.id
    try:
        invitation = await invites.open_invitation(db, user_id, token)
        return await invites.summary(db, invitation)
    except invites.InviteError as e:
        raise _problem(e) from None
    finally:
        await set_user_context(db, user_id)  # leave the invited household's scope


@router.post("/invitations/{token}/accept")
async def accept_invitation(
    token: str, user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    user_id = user.id  # a rollback expires `user`
    try:
        invitation = await invites.open_invitation(db, user_id, token)
        out = await invites.summary(db, invitation)
        await invites.accept(db, user_id, invitation)
    except invites.InviteError as e:
        await db.rollback()
        await set_user_context(db, user_id)
        raise _problem(e) from None
    Trace(db, user_id).add("guardian", "joined_household",
                           f"Joined “{out['household']}” as {out['role']}",
                           {"household_id": out["household_id"], "role": out["role"]})
    await db.commit()
    await set_user_context(db, user_id)
    return {**out, "joined": True}
