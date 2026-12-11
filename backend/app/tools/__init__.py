from app.tools.base import ToolContext, ToolRegistry, ToolResult
from app.tools.compliance import (
    COMPLIANCE_OVERVIEW_TOOL,
    PREPARE_RENEWAL_PACK_TOOL,
    RENEWAL_PLAN_TOOL,
)
from app.tools.datetime_tool import DATETIME_NOW_TOOL
from app.tools.household import AGENT_TOOLS, APP_ONLY_TOOLS
from app.tools.reminders import REMINDER_CREATE_TOOL, REMINDER_DELETE_TOOL
from app.voice.tools import VOICE_PROFILE_DELETE_TOOL


def build_default_registry() -> ToolRegistry:
    """The P0 tool set (§19.2), minus route_distance/route_duration/web_search/
    alarm/app_launch — not implemented yet, see backend/README.md."""
    registry = ToolRegistry()
    domain = (COMPLIANCE_OVERVIEW_TOOL, RENEWAL_PLAN_TOOL, PREPARE_RENEWAL_PACK_TOOL)
    for tool in (
        DATETIME_NOW_TOOL, REMINDER_CREATE_TOOL, REMINDER_DELETE_TOOL, *domain,
        # Phase 2: daily life, finance and memory (model-visible) and the
        # app-only L3 tools behind the vault and privacy screens.
        *AGENT_TOOLS, *APP_ONLY_TOOLS,
        # Personal voice V2: deleting a voice with recordings (ADR 0042).
        VOICE_PROFILE_DELETE_TOOL,
    ):
        registry.register(tool)
    return registry


__all__ = ["ToolContext", "ToolRegistry", "ToolResult", "build_default_registry"]
