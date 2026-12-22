"""notifications_list: what is in the person's own notification feed (Notification agent, L0, read-only).

It reads the in-app feed of the signed-in person in their household, newest
first: the same rows the bell shows, with the same row-level security (a
person's notifications are theirs alone). It marks nothing read and sends
nothing; a message for another family member is a task for them
(`task_create`, a one-tap approval).
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance import service
from app.db.models.jobs import Notification
from app.tools.base import SimpleToolSpec, ToolContext, ToolResult

_MAX_ITEMS = 10


async def _handle(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await service.get_company(db, context.user_id)
    if household is None:
        return ToolResult(ok=False, data={"error": "no_household"}, spoken_hint="You haven't set up your household yet.")
    unread_only = args.get("unread_only", True) is not False
    mine = (Notification.tenant_id == household.id, Notification.user_id == context.user_id)
    unread = await db.scalar(select(func.count()).select_from(Notification).where(*mine, Notification.read_at.is_(None)))
    query = select(Notification).where(*mine)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    rows = (await db.scalars(query.order_by(Notification.created_at.desc(), Notification.id.desc())
                             .limit(_MAX_ITEMS))).all()
    items = [{"title": n.title, "body": n.body, "kind": n.kind, "severity": n.severity, "read": n.read_at is not None,
              "created_at": n.created_at.isoformat() if n.created_at else None} for n in rows]
    if not items:
        hint = "You have no unread notifications." if unread_only else "You have no notifications yet."
    else:
        hint = f"You have {unread} unread notification{'s' if unread != 1 else ''}."
    return ToolResult(ok=True, data={
        "unread": unread,
        "shown": len(items),
        "items": items,
        "note": ("These are the user's own in-app notifications, newest first. Reading them marks nothing read; the "
                 "user can mark them read in the bell."),
    }, spoken_hint=hint)


NOTIFICATIONS_LIST_TOOL = SimpleToolSpec(
    tool_id="notifications_list",
    description=(
        "Read the user's own in-app notifications, newest first: renewal reminders, today's summary, deliveries "
        "and invitations. Unread only by default. Read-only: it marks nothing read and sends nothing."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "unread_only": {"type": "boolean", "description": "Only unread ones. Default true."},
        },
    },
    risk_level=0,
    handler=_handle,
    agent="notifier",
)
