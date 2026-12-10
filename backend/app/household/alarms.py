"""Reminders are tasks with an alarm (ADR 0008).

A reminder the user asks for ("remind me…", or an approved renewal pack) is
saved as a private Task, so it shows in Plan with everything else, plus one
`reminders` row linked by `task_id` that holds only the alarm (when to tell
the user). The task is the item; the reminder row follows it:

- task done -> alarm done; task deleted or cancelled -> alarm deleted;
- task title or due date changed -> alarm changed too;
- alarm marked done or deleted (reminder tools, /me/reminders) -> task too.

Plain tasks get no alarm. A user without a household (possible before setup)
still gets a bare reminder row, as before Phase 2.

This module imports models only, so compliance, household and tools code can
all use it without import cycles.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.db.models.compliance import FamilyGroup
from app.db.models.household import RECURRENCES, Task
from app.db.models.reminder import Reminder


async def create_reminder_task(
    db: AsyncSession, user_id: uuid.UUID, title: str, due_at: datetime, recurrence: str | None = None,
) -> Reminder:
    """One task in the user's household plus its alarm. Flushes; the caller commits."""
    household = await db.scalar(
        select(FamilyGroup).where(FamilyGroup.owner_user_id == user_id).order_by(FamilyGroup.created_at)
    )
    task_id = None
    if household is not None:
        task = Task(
            tenant_id=household.id, created_by=user_id, kind="task", title=" ".join(title.split())[:300],
            due_at=due_at, recurrence=recurrence if recurrence in RECURRENCES else "none",
            visibility="private", source="agent",
        )
        db.add(task)
        await db.flush()
        task_id = task.id
    reminder = Reminder(user_id=user_id, title=title[:500], due_at=due_at, recurrence=recurrence,
                        created_via="agent", task_id=task_id)
    db.add(reminder)
    await db.flush()
    return reminder


async def sync_alarms(db: AsyncSession, task: Task) -> None:
    """Make the task's alarms follow it after any change. The caller commits."""
    alarms = (await db.scalars(select(Reminder).where(Reminder.task_id == task.id))).all()
    for alarm in alarms:
        if task.deleted_at is not None or task.status == "cancelled":
            alarm.status = "deleted"
        elif task.status == "done":
            alarm.status = "done"
        else:
            alarm.status = "active"
        alarm.title = task.title[:500]
        if task.due_at is not None:
            alarm.due_at = task.due_at


async def follow_alarm(db: AsyncSession, alarm: Reminder) -> None:
    """The alarm was marked done or deleted directly: the task follows. The caller commits."""
    if alarm.task_id is None:
        return
    task = await db.get(Task, alarm.task_id)
    if task is None or task.deleted_at is not None:
        return
    if alarm.status == "deleted":
        task.deleted_at = utcnow()
    elif alarm.status == "done":
        task.status, task.done_at = "done", utcnow()
    elif alarm.status == "active" and task.status == "done":
        task.status, task.done_at = "open", None
    task.updated_at = utcnow()
