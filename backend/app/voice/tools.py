"""The app-only L3 action of personal voice V2 (API spec §4, ADR 0042).

`voice_profile_delete`: deleting a voice that holds recordings erases them for
good, so it is a proposal approved on a signed device (L3), as forgetting all
memories is. A voice with no takes is deleted at once by the route itself.
Never shown to the model or to MCP clients (`exposed_to_model=False`).
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.time import utcnow
from app.db.models.voice import VoiceProfile
from app.tools.base import Proposal, SimpleToolSpec, ToolContext, ToolResult
from app.voice import recordings
from app.voice.store import LocalEncryptedStore


async def _own_profile(db: AsyncSession, user_id: uuid.UUID, profile_id: str) -> VoiceProfile | None:
    try:
        pid = uuid.UUID(str(profile_id))
    except ValueError:
        return None
    return await db.scalar(select(VoiceProfile).where(VoiceProfile.id == pid, VoiceProfile.user_id == user_id,
                                                      VoiceProfile.state.notin_(("deleting", "deleted"))))


def _minutes(seconds: float) -> str:
    if seconds < 60:
        return f"{round(seconds)} seconds"
    minutes = round(seconds / 60, 1)
    return f"{minutes:g} minute{'s' if minutes != 1 else ''}"


async def _prepare(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    profile = await _own_profile(db, context.user_id, args.get("profile_id", ""))
    if profile is None:
        return Proposal(args=None, error={"error": "not_found"})
    now = await recordings.progress(db, profile.id)
    kept = now.accepted_takes  # rejected takes keep no audio
    takes = f"{kept} recording{'s' if kept != 1 else ''}"
    return Proposal(
        args={"profile_id": str(profile.id), "name": profile.name, "recordings": kept,
              "accepted_seconds": round(now.accepted_seconds, 1)},
        summary=(f"Delete the voice \"{profile.name}\" and its {takes} ({_minutes(now.accepted_seconds)} of accepted "
                 "speech)? The recordings are erased and cannot be recovered."))


async def _delete(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    profile = await _own_profile(db, context.user_id, args.get("profile_id", ""))
    if profile is None:
        return ToolResult(ok=False, data={"error": "not_found"}, spoken_hint="That voice is already gone.")
    if profile.provider_voice_id is not None:  # cannot happen before V3 trains a voice
        return ToolResult(ok=False, data={"error": "provider_delete_unavailable"},
                          spoken_hint="This voice is held by the provider; deleting it there comes with training.")
    root = get_settings().voice_store_dir
    erased = await recordings.erase(db, LocalEncryptedStore(root) if root else None, context.user_id, [profile.id])
    now = utcnow()
    profile.state, profile.deleted_at, profile.updated_at = "deleted", now, now
    await db.commit()
    return ToolResult(ok=True, data={"profile_id": str(profile.id), "deleted": True, "recordings_erased": erased},
                      spoken_hint=f"Deleted the voice \"{profile.name}\" and erased its recordings.")


VOICE_PROFILE_DELETE_TOOL = SimpleToolSpec(
    tool_id="voice_profile_delete",
    description="Delete a personal voice and erase its recordings (app only).",
    input_schema={"type": "object", "properties": {"profile_id": {"type": "string"}}, "required": ["profile_id"]},
    risk_level=3,
    handler=_delete,
    agent="guardian",
    prepare=_prepare,
    approval_ttl_seconds=300,
    exposed_to_model=False,
)
