"""Notification preferences and quiet hours (blueprint §12.3, §14.10, §18.5,
§16.9; ADR 0027). `GET` and `PATCH /me/notification-preferences`.

Channels:
- **`in_app`** is the feed (Screen 16). It is always on, because approvals and
  reminders must have somewhere to arrive. The API refuses to turn it off.
- **`push`** is the phone alert. It is on by default, with quiet hours from
  22:00 to 07:00 Asia/Dubai (Target, editable, or off). Push delivery is not
  built yet (W51), so the response says `available: false`.
- **`digest`** is one daily summary instead of single alerts. It is off by
  default and also waits for push.

The delivery rule `push_send_at` is what the push sender (W51) must call
before every alert:
- An alert raised in quiet hours waits until they end.
- An approval that would expire before then is sent at once (§18.5). Its text
  is generic anyway (DC9).
- With the digest on, only approvals are sent singly.

The in-app feed is never held: the user opened the app.
"""

from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.device import Device
from app.db.models.jobs import NotificationPreference
from app.db.models.user import User
from app.db.session import get_db
from app.security.signing import verify_device_signature
from app.worker.cron import ZONES

TIMEZONE = "Asia/Dubai"
_TZ = ZONES[TIMEZONE]
DEFAULT_QUIET = (time(22, 0), time(7, 0))  # Target (§5.13, §18.5)
PUSH_AVAILABLE = False  # W51: no push service yet
HHMM = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"


@dataclass(frozen=True)
class Preferences:
    in_app: bool = True
    push: bool = True
    digest: bool = False
    quiet: tuple[time, time] | None = DEFAULT_QUIET


# --------------------------------------------------------------------------- the rule


def in_quiet_hours(prefs: Preferences, at: datetime) -> bool:
    if prefs.quiet is None:
        return False
    start, end = prefs.quiet
    local = at.astimezone(_TZ).time().replace(tzinfo=None)
    if start < end:
        return start <= local < end
    return local >= start or local < end  # the window crosses midnight


def quiet_ends(prefs: Preferences, at: datetime) -> datetime | None:
    """When the quiet hours that contain `at` end (UTC), or None when `at` is not in them."""
    if not in_quiet_hours(prefs, at):
        return None
    local = at.astimezone(_TZ)
    end = local.replace(hour=prefs.quiet[1].hour, minute=prefs.quiet[1].minute, second=0, microsecond=0)
    if end <= local:
        end += timedelta(days=1)
    return end.astimezone(timezone.utc)


def push_send_at(prefs: Preferences, at: datetime, *, approval: bool = False,
                 expires_at: datetime | None = None) -> datetime | None:
    """When to send a phone alert raised at `at`: `at`, a later time, or None (not at all)."""
    if not prefs.push:
        return None
    if prefs.digest and not approval:
        return None  # it goes into the daily summary
    ends = quiet_ends(prefs, at)
    if ends is None:
        return at
    if approval and expires_at is not None and expires_at <= ends:
        return at  # it would expire before quiet hours end (§18.5)
    return ends


# --------------------------------------------------------------------------- storage


async def load(db: AsyncSession, user_id) -> Preferences:
    rows = {r.channel: r for r in (await db.scalars(
        select(NotificationPreference).where(NotificationPreference.user_id == user_id))).all()}
    prefs = Preferences()
    if (push := rows.get("push")) is not None:
        quiet = (push.quiet_from, push.quiet_to) if push.quiet_from is not None else None
        prefs = replace(prefs, push=push.enabled, quiet=quiet)
    if (digest := rows.get("digest")) is not None:
        prefs = replace(prefs, digest=digest.enabled)
    return prefs


async def _store(db: AsyncSession, user_id, channel: str, enabled: bool, quiet: tuple[time, time] | None = None) -> None:
    row = await db.get(NotificationPreference, (user_id, channel))
    if row is None:
        row = NotificationPreference(user_id=user_id, channel=channel)
        db.add(row)
    row.enabled = enabled
    row.quiet_from, row.quiet_to = quiet if quiet else (None, None)
    row.updated_at = utcnow()


# --------------------------------------------------------------------------- API

router = APIRouter(tags=["notifications"])


def _hhmm(value: time) -> str:
    return value.strftime("%H:%M")


def preferences_out(prefs: Preferences, now: datetime) -> dict:
    ends = quiet_ends(prefs, now)
    return {
        "timezone": TIMEZONE,
        "in_app": {"enabled": True, "can_turn_off": False},
        "push": {
            "enabled": prefs.push, "available": PUSH_AVAILABLE,
            "quiet_hours": {"from": _hhmm(prefs.quiet[0]), "to": _hhmm(prefs.quiet[1])} if prefs.quiet else None,
            "quiet_now": ends is not None,
            "quiet_until": ends.isoformat() if ends else None,
        },
        "digest": {"enabled": prefs.digest, "available": PUSH_AVAILABLE},
    }


class QuietHours(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    start: str = Field(alias="from", pattern=HHMM)
    end: str = Field(alias="to", pattern=HHMM)


class InAppPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None


class PushPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    quiet_hours: QuietHours | None = None  # null turns quiet hours off; leaving it out keeps them


class DigestPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None


class PreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    in_app: InAppPatch | None = None
    push: PushPatch | None = None
    digest: DigestPatch | None = None


def _time(text: str) -> time:
    hour, minute = text.split(":")
    return time(int(hour), int(minute))


@router.get("/me/notification-preferences")
async def get_preferences(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    return preferences_out(await load(db, user.id), utcnow())


@router.patch("/me/notification-preferences")
async def patch_preferences(
    payload: PreferencesPatch, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    """L1 (§10.2): the user's own settings, device-signed, no approval."""
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")
    if payload.in_app is not None and payload.in_app.enabled is False:
        raise ProblemException(422, "The in-app feed cannot be turned off: approvals and reminders arrive there",
                               code="channel_required")
    prefs = await load(db, user.id)
    if payload.push is not None:
        quiet = prefs.quiet
        if "quiet_hours" in payload.push.model_fields_set:
            q = payload.push.quiet_hours
            quiet = (_time(q.start), _time(q.end)) if q is not None else None
            if quiet is not None and quiet[0] == quiet[1]:
                raise ProblemException(422, "Quiet hours must start and end at different times",
                                       code="quiet_hours_empty")
        enabled = prefs.push if payload.push.enabled is None else payload.push.enabled
        prefs = replace(prefs, push=enabled, quiet=quiet)
        await _store(db, user.id, "push", enabled, quiet)
    if payload.digest is not None and payload.digest.enabled is not None:
        prefs = replace(prefs, digest=payload.digest.enabled)
        await _store(db, user.id, "digest", payload.digest.enabled)
    await db.commit()
    return preferences_out(prefs, utcnow())
