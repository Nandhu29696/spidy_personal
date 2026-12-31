import uuid

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import passkeys
from app.compliance.service import Trace, payload_hash
from app.core.outbox import emit
from app.core.time import is_past, utcnow
from app.core.words import count
from app.db.membership import first_household_id
from app.db.models.device import Device
from app.db.models.pending_action import PendingAction
from app.actions.verify import verify
from app.security.integrity import needs_passkey
from app.tools import ToolContext, ToolRegistry, ToolResult


async def get_pending(db: AsyncSession, *, user_id: uuid.UUID, action_id: uuid.UUID) -> PendingAction:
    action = await db.get(PendingAction, action_id)
    if action is None or action.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Action not found")
    if action.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Action is already {action.status}")
    if is_past(action.expires_at):
        action.status = "expired"
        await db.commit()
        raise HTTPException(status.HTTP_410_GONE, "Confirmation window expired")
    return action


async def authorize_action(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    device_id: uuid.UUID,
    action_id: uuid.UUID,
    tools: ToolRegistry,
    approved_hash: str | None = None,
    step_up: str | None = None,
) -> tuple[PendingAction, ToolResult, Trace]:
    """KNOWN GAP (see backend/README.md): real Level 3+ authorization needs a
    BiometricPrompt-bound `confirm_pubkey` signature (SPIDY_BUILD_PLAN.md
    section 8.1) — that key doesn't exist client-side yet. This endpoint is
    reached via the same identity-key device signature as every other
    device-bound request (section 10.6), which proves *which device* is
    asking but not that the owner just passed a fresh biometric check.
    """
    action = await get_pending(db, user_id=user_id, action_id=action_id)
    # Payload-bound (renewal pack) approvals may come from any of the owner's
    # own registered devices — e.g. asked at the desk console, approved on the
    # phone; the router has already checked the signing device belongs to this
    # user. Older action kinds keep the stricter same-device rule.
    if action.payload_hash is None and action.device_id != device_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Action was not requested by this device")

    trace = Trace(db, user_id)
    if action.payload_hash is not None:
        # The approval must name the payload the owner saw, and the stored
        # payload must still hash to it (no edits after proposal).
        if approved_hash != action.payload_hash or payload_hash(action.tool_id, action.args) != action.payload_hash:
            trace.add("guardian", "approval_rejected", "Approval did not match the proposed payload",
                      {"action_id": str(action.id)})
            await db.commit()
            raise HTTPException(status.HTTP_409_CONFLICT, "Approval does not match the proposed action")

    # L4 adds a passkey check with user verification, bound to this action and
    # payload (ADR 0016). A failed check burns its challenge and runs nothing.
    method = None
    # On a family server, so does anything above L1 from an unproven device (ADR 0053).
    trust = await db.scalar(select(Device.trust_level).where(Device.id == device_id, Device.user_id == user_id))
    if action.level >= passkeys.STEP_UP_LEVEL or needs_passkey(action.level, trust):
        method = await passkeys.verify_step_up(db, user_id=user_id, action=action, header=step_up)

    # Claim the action atomically: only one approval can move it out of "pending", so two approvals sent at
    # the same moment (each with its own signature and nonce) can never both run it.
    now = utcnow()
    claimed = await db.execute(
        update(PendingAction).where(PendingAction.id == action.id, PendingAction.status == "pending")
        .values(status="executing", authorized_at=now).execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Action is already being approved")
    action.status, action.authorized_at = "executing", now
    trace.add("guardian", "approved", f"Owner approved {action.tool_id} on a signed device"
              + (" with a passkey check" if method else ""),
              {"action_id": str(action.id), "device_id": str(device_id), "payload_hash": action.payload_hash,
               **({"step_up": method} if method else {})})
    await db.commit()

    context = ToolContext(user_id=user_id, device_id=device_id, approved=True)
    spec = tools.get(action.tool_id)
    try:
        result = await tools.invoke(action.tool_id, action.args, context, db)
    except Exception as exc:  # noqa: BLE001 — record the failure, never leave the action half-claimed
        await db.rollback()
        await db.refresh(action)
        for step in trace.steps:
            await db.refresh(step)
        result = ToolResult(ok=False, data={"error": type(exc).__name__}, spoken_hint="That didn't work; nothing was completed.")

    action.status = "executed" if result.ok else "failed"
    action.executed_at = utcnow()
    check = None
    if result.ok:
        # Read back what was saved; a tool's "ok" alone is never reported as checked.
        check = await verify(db, user_id=user_id, tool_id=action.tool_id, approved=action.args, result=result.data)
        if check.status == "unverified":
            result = ToolResult(ok=True, data=result.data, spoken_hint=(
                "It ran, but SPIDY couldn't confirm everything was saved as you approved. Please check Plan "
                "before relying on it."))
    if result.ok and spec is not None and spec.emits:
        # Committed with the status, so the worker only ever sees an executed action (ADR 0054).
        emit(db, tenant_id=await first_household_id(db, user_id), user_id=user_id, aggregate="pending_action",
             aggregate_id=action.id, type=spec.emits, payload={"action_id": str(action.id)})
    action.result = ({**result.data, **({"verification": check.as_dict()} if check else {})}
                     if action.payload_hash is not None else None)
    trace.add(spec.agent if spec else "doer", "executed" if result.ok else "failed", result.spoken_hint,
              {k: (count(len(v), "item") if isinstance(v, list) else v) for k, v in result.data.items()
               if k != "calendar_ics" and not isinstance(v, dict)})
    if check is not None:
        trace.add("guardian", check.status, check.summary,
                  {"action_id": str(action.id), **({"problems": check.problems} if check.problems else {})})
    await db.commit()
    await db.refresh(action)

    return action, result, trace


async def cancel_action(db: AsyncSession, *, user_id: uuid.UUID, action_id: uuid.UUID) -> PendingAction:
    action = await get_pending(db, user_id=user_id, action_id=action_id)
    action.status = "cancelled"
    Trace(db, user_id).add("guardian", "declined", f"Owner declined {action.tool_id}", {"action_id": str(action.id)})
    await db.commit()
    await db.refresh(action)
    return action
