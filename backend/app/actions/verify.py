"""Read-back check after an approved action runs.

A tool saying "ok" is not proof. For the actions that create records, SPIDY reads what was saved back from
the database and compares it with what the owner approved. The result is one of:

- "verified": every record the owner approved is there, as approved;
- "unverified": something is missing or different, so SPIDY must not say it is done;
- "not_checked": SPIDY has no read-back for this action yet, and says so instead of claiming a check.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.words import count
from app.db.models.household import CalendarEvent, Task
from app.db.models.reminder import Reminder


@dataclass
class Verification:
    status: str  # verified | unverified | not_checked
    summary: str
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"status": self.status, "summary": self.summary, **({"problems": self.problems} if self.problems else {})}


def _utc(value: datetime | str) -> datetime:
    when = datetime.fromisoformat(value) if isinstance(value, str) else value
    return when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when.astimezone(timezone.utc)


def _ids(values) -> list[uuid.UUID]:
    out = []
    for value in values or []:
        try:
            out.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    return out


async def _renewal_pack(db: AsyncSession, user_id: uuid.UUID, approved: dict, result: dict) -> Verification:
    wanted = approved.get("reminders") or []
    ids = _ids(result.get("reminder_ids"))
    rows = (await db.scalars(select(Reminder).where(Reminder.id.in_(ids), Reminder.user_id == user_id))).all() \
        if ids else []
    found = {row.id: row for row in rows}
    problems: list[str] = []
    if len(ids) != len(wanted):
        problems.append(f"{count(len(wanted), 'reminder')} approved, {len(ids)} reported created")
    for item, rid in zip(wanted, ids):
        row = found.get(rid)
        if row is None:
            problems.append(f"reminder '{item.get('title', '')[:60]}' was not found")
        elif row.status != "active":
            problems.append(f"reminder '{row.title[:60]}' is {row.status}, not active")
        elif row.title != str(item.get("title", ""))[:500]:
            problems.append(f"reminder title differs from the approved '{item.get('title', '')[:60]}'")
        elif _utc(row.due_at).replace(microsecond=0) != _utc(item["due_at"]).replace(microsecond=0):
            problems.append(f"reminder '{row.title[:60]}' has a different date")
    if problems:
        return Verification("unverified", "SPIDY couldn't confirm every reminder was saved as approved.", problems)
    return Verification("verified", f"Read back {count(len(rows), 'reminder')}: titles and dates match the approval.")


async def _task(db: AsyncSession, user_id: uuid.UUID, approved: dict, result: dict) -> Verification:
    ids = _ids([result.get("task_id")])
    task = await db.get(Task, ids[0]) if ids else None
    if task is None or task.created_by != user_id or task.deleted_at is not None:
        return Verification("unverified", "SPIDY couldn't find the task it was asked to add.", ["task not found"])
    problems = []
    if task.title != approved.get("title"):
        problems.append("title differs")
    if str(task.assignee_member_id or "") != str(approved.get("member_id") or ""):
        problems.append("assigned to a different family member")
    if problems:
        return Verification("unverified", "The saved task differs from what was approved.", problems)
    return Verification("verified", "Read back the task: it is in Plan with the approved title and person.")


async def _event(db: AsyncSession, user_id: uuid.UUID, approved: dict, result: dict) -> Verification:
    """A shared calendar event (L2): read the saved row back and compare it with the approved payload."""
    ids = _ids([result.get("event_id")])
    event = await db.get(CalendarEvent, ids[0]) if ids else None
    if event is None or event.owner_user_id != user_id or event.deleted_at is not None:
        return Verification("unverified", "SPIDY couldn't find the calendar event it was asked to add.",
                            ["event not found"])
    problems = []
    if event.title != approved.get("title"):
        problems.append("title differs")
    if approved.get("starts_at") and \
            _utc(event.starts_at).replace(microsecond=0) != _utc(approved["starts_at"]).replace(microsecond=0):
        problems.append("start time differs")
    if sorted(map(str, event.member_ids or [])) != sorted(map(str, approved.get("member_ids") or [])):
        problems.append("different family members")
    if approved.get("visibility") and event.visibility != approved["visibility"]:
        problems.append("shared differently")
    if problems:
        return Verification("unverified", "The saved calendar event differs from what was approved.", problems)
    return Verification("verified", "Read back the event: it is in the family calendar with the approved title, "
                                    "time and people.")


async def _draft(db: AsyncSession, user_id: uuid.UUID, approved: dict, result: dict) -> Verification:
    """An email draft (L2) is kept with the approval, not in a table: compare what will be kept under Done
    with what the owner approved, field by field. SPIDY never sends it to the recipient."""
    kept = result.get("draft") or {}
    problems = [f"{name} differs" for name in ("to", "to_address", "subject", "body")
                if (kept.get(name) or None) != (approved.get(name) or None)]
    if problems:
        return Verification("unverified", "The kept draft differs from what was approved.", problems)
    return Verification("verified", "Checked the kept draft: recipient, subject and text match the approval.")


_CHECKS = {
    "prepare_renewal_pack": _renewal_pack,
    "task_create": _task,
    "calendar_add": _event,
    "email_draft": _draft,
}


async def verify(db: AsyncSession, *, user_id: uuid.UUID, tool_id: str, approved: dict, result: dict) -> Verification:
    check = _CHECKS.get(tool_id)
    if check is None:
        return Verification("not_checked", "No read-back check exists for this action yet.")
    return await check(db, user_id, approved, result)
