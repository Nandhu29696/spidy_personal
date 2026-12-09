from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.tools.base import SimpleToolSpec, ToolContext, ToolResult


async def _handle(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    # §19.2 spec says "timezone from device" — no device-timezone plumbing
    # exists yet (that's a client-supplied value once the mobile app exists),
    # so this always answers in UTC. Known gap, not a silent wrong answer.
    now = datetime.now(timezone.utc)
    data = {
        "iso": now.isoformat(),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M"),
        "weekday": now.strftime("%A"),
    }
    return ToolResult(
        ok=True,
        data=data,
        spoken_hint=f"It's {data['time']} UTC on {data['weekday']}, {data['date']}.",
    )


DATETIME_NOW_TOOL = SimpleToolSpec(
    tool_id="datetime_now",
    description="Get the current date, time and day of the week (UTC).",
    input_schema={"type": "object", "properties": {}},
    risk_level=0,
    handler=_handle,
)
