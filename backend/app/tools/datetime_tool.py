from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.service import UAE_TZ
from app.tools.base import SimpleToolSpec, ToolContext, ToolResult


async def _handle(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    # SPIDY serves families in the UAE: every time it reads, stores or says is UAE time.
    now = datetime.now(UAE_TZ)
    data = {
        "iso": now.isoformat(),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M"),
        "weekday": now.strftime("%A"),
    }
    return ToolResult(
        ok=True,
        data=data,
        spoken_hint=f"It's {data['time']} in the UAE on {data['weekday']}, {data['date']}.",
    )


DATETIME_NOW_TOOL = SimpleToolSpec(
    tool_id="datetime_now",
    description="Get the current date, time and day of the week in the UAE (Asia/Dubai).",
    input_schema={"type": "object", "properties": {}},
    risk_level=0,
    handler=_handle,
)
