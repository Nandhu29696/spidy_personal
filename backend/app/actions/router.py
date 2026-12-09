import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.actions import service
from app.agent.router import get_tool_registry
from app.auth.deps import get_current_user
from app.db.models.device import Device
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.agent import ActionResultOut, AuthorizeRequest, PendingActionOut, TraceStepOut
from app.security.signing import verify_device_signature
from app.tools import ToolRegistry

router = APIRouter(prefix="/actions", tags=["actions"])


def _require_matching_device(signed_device: Device, user: User) -> None:
    if signed_device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.post("/{action_id}/authorize", response_model=ActionResultOut)
async def authorize(
    action_id: uuid.UUID,
    body: AuthorizeRequest | None = None,
    user: User = Depends(get_current_user),
    signed_device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
    tools: ToolRegistry = Depends(get_tool_registry),
) -> ActionResultOut:
    _require_matching_device(signed_device, user)
    action, result, trace = await service.authorize_action(
        db,
        user_id=user.id,
        device_id=signed_device.id,
        action_id=action_id,
        tools=tools,
        approved_hash=body.payload_hash if body else None,
    )
    return ActionResultOut(
        action=PendingActionOut.model_validate(action),
        result_spoken_hint=result.spoken_hint,
        trace=[TraceStepOut.model_validate(s) for s in trace.steps],
    )


@router.post("/{action_id}/cancel", response_model=PendingActionOut)
async def cancel(
    action_id: uuid.UUID,
    user: User = Depends(get_current_user),
    signed_device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> PendingActionOut:
    _require_matching_device(signed_device, user)
    action = await service.cancel_action(db, user_id=user.id, action_id=action_id)
    return PendingActionOut.model_validate(action)
