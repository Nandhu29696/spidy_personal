"""Reminder tools (§14 V1 scope: a reminder with a date, no Important Days
intelligence). `reminder_create` is Level 1 (no confirmation, §8.1);
`reminder_delete` is Level 3 — its handler still just deletes when called,
but the orchestrator (app/agent/service.py) never calls a Level 3+ handler
directly from a model turn. It creates a PendingAction instead and only
invokes this handler from POST /api/v1/actions/{id}/authorize.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.service import UAE_TZ, uae_now_words, uae_today
from app.core.time import as_aware_utc
from app.db.models.reminder import Reminder
from app.household.alarms import create_reminder_task, follow_alarm
from app.tools.base import SimpleToolSpec, ToolContext, ToolResult


async def _create_handler(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    title = (args.get("title") or "").strip()
    due_at_raw = args.get("due_at")
    if not title or not due_at_raw:
        return ToolResult(ok=False, data={"error": "missing_fields"}, spoken_hint="I need a title and a date for that.")

    try:
        due_at = datetime.fromisoformat(str(due_at_raw))
        # A time without an offset is the user's own clock: UAE time, never UTC.
        due_at = due_at.astimezone(UAE_TZ) if due_at.tzinfo else due_at.replace(tzinfo=UAE_TZ)
    except ValueError:
        return ToolResult(ok=False, data={"error": "invalid_due_at"}, spoken_hint="I couldn't understand that date.")

    if due_at.date() < uae_today():
        return ToolResult(ok=False, data={"error": "date_in_past", "now": uae_now_words()},
                          spoken_hint="That date has already passed.")

    # ADR 0008: the reminder is saved as a task in Plan, with this row as its alarm.
    reminder = await create_reminder_task(db, context.user_id, title, as_aware_utc(due_at), args.get("recurrence"))
    await db.commit()
    await db.refresh(reminder)

    data = {"reminder_id": str(reminder.id), "title": title, "due_at": due_at.isoformat()}
    if reminder.task_id is not None:
        data.update({"task_id": str(reminder.task_id), "undo_collection": "tasks", "undo_id": str(reminder.task_id)})
    return ToolResult(ok=True, data=data, spoken_hint=f"Reminder set: {title}. It's in your Plan.")


async def _delete_handler(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    reminder_id_raw = args.get("reminder_id")
    try:
        reminder_id = uuid.UUID(reminder_id_raw)
    except (TypeError, ValueError):
        return ToolResult(ok=False, data={"error": "invalid_reminder_id"}, spoken_hint="I couldn't find that reminder.")

    reminder = await db.scalar(
        select(Reminder).where(Reminder.id == reminder_id, Reminder.user_id == context.user_id)
    )
    if reminder is None or reminder.status == "deleted":
        return ToolResult(ok=False, data={"error": "not_found"}, spoken_hint="I couldn't find that reminder.")

    reminder.status = "deleted"
    await follow_alarm(db, reminder)
    await db.commit()

    return ToolResult(ok=True, data={"reminder_id": str(reminder_id)}, spoken_hint=f"Deleted: {reminder.title}.")


REMINDER_CREATE_TOOL = SimpleToolSpec(
    tool_id="reminder_create",
    description=(
        "Remind the user themself about something at a date/time (ISO 8601). It is saved as a private task "
        "in Plan with an alarm. For anything for another family member, use task_create instead."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "due_at": {"type": "string", "description": "ISO 8601 date-time in UAE time, exactly as the user said it, "
                       "e.g. 2026-12-19T17:00:00+04:00 for 5pm. Never convert it to UTC."},
            "recurrence": {"type": "string", "description": "Optional recurrence rule, e.g. 'yearly'"},
        },
        "required": ["title", "due_at"],
    },
    risk_level=1,
    handler=_create_handler,
    agent="doer",
)

REMINDER_DELETE_TOOL = SimpleToolSpec(
    tool_id="reminder_delete",
    description="Delete an existing reminder by id.",
    input_schema={
        "type": "object",
        "properties": {"reminder_id": {"type": "string"}},
        "required": ["reminder_id"],
    },
    risk_level=3,
    handler=_delete_handler,
    agent="doer",
)
