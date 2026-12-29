from app.tools.base import ToolContext, ToolRegistry, ToolResult
from app.tools.compliance import (
    COMPLIANCE_OVERVIEW_TOOL,
    PREPARE_RENEWAL_PACK_TOOL,
    RENEWAL_PLAN_TOOL,
)
from app.tools.datetime_tool import DATETIME_NOW_TOOL
from app.tools.household import AGENT_TOOLS, APP_ONLY_TOOLS
from app.tools.email import EMAIL_DRAFT_TOOL
from app.tools.news import NEWS_BRIEF_TOOL
from app.tools.notices import NOTIFICATIONS_LIST_TOOL
from app.tools.picture import PICTURE_CREATE_TOOL
from app.tools.reminders import REMINDER_CREATE_TOOL, REMINDER_DELETE_TOOL
from app.tools.research import WEB_RESEARCH_TOOL
from app.tools.travel import TRIP_CHECK_TOOL
from app.tools.weather import WEATHER_FORECAST_TOOL
from app.voice.tools import VOICE_PROFILE_DELETE_TOOL


def build_default_registry() -> ToolRegistry:
    """The P0 tool set (§19.2), minus route_distance/route_duration/alarm/
    app_launch — not implemented yet, see backend/README.md. web_search is
    built as web_research (docs/programme/DUBAI_DEMO_PLAN.md)."""
    registry = ToolRegistry()
    domain = (COMPLIANCE_OVERVIEW_TOOL, RENEWAL_PLAN_TOOL, PREPARE_RENEWAL_PACK_TOOL)
    for tool in (
        DATETIME_NOW_TOOL, REMINDER_CREATE_TOOL, REMINDER_DELETE_TOOL, *domain,
        # Phase 2: daily life, finance and memory (model-visible) and the
        # app-only L3 tools behind the vault and privacy screens.
        *AGENT_TOOLS, *APP_ONLY_TOOLS,
        # Personal voice V2: deleting a voice with recordings (ADR 0042).
        VOICE_PROFILE_DELETE_TOOL,
        # The outside world, read-only (Dubai demo plan): weather and web research.
        WEATHER_FORECAST_TOOL, WEB_RESEARCH_TOOL,
        # Travel agent (docs/programme/AGENTS_PLAN.md): the family's documents against a trip.
        TRIP_CHECK_TOOL,
        # News agent: recent news with dates and sources, through the same grounded search.
        NEWS_BRIEF_TOOL,
        # Notification agent: the person's own feed, read-only (ADR 0064).
        NOTIFICATIONS_LIST_TOOL,
        EMAIL_DRAFT_TOOL,
        # Draws a picture; offered only when SPIDY_IMAGE_MODEL is set (ADR 0070).
        PICTURE_CREATE_TOOL,
    ):
        registry.register(tool)
    return registry


__all__ = ["ToolContext", "ToolRegistry", "ToolResult", "build_default_registry"]
