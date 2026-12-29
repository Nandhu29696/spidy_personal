"""ToolSpec contract and registry (§19.3, §19.4).

The LLM never executes anything directly — it only ever sees the
permission-filtered tool list and emits structured tool_call requests; this
registry is what actually runs a tool, and it is the place `risk_level` is
enforced, not the prompt. Level 3+ tools are not invoked here at all — the
agent orchestrator (app/agent/service.py) intercepts them before this point
and creates a PendingAction instead (§8.1, §19.3).
"""

import dataclasses
import uuid
from typing import Any, Awaitable, Callable, Protocol

from sqlalchemy.ext.asyncio import AsyncSession


@dataclasses.dataclass
class ToolContext:
    """Mirrors §19.3's `auth_context`, minus fields this scaffold doesn't have
    yet (owner_trust needs the voice pipeline, §7; permissions need §12)."""

    user_id: uuid.UUID
    device_id: uuid.UUID
    # True only when the registry runs an owner-approved PendingAction
    # (POST /actions/{id}/authorize): the args are then the approved payload.
    approved: bool = False
    # The turn's metered model (app.providers.gateway.Metered), for a tool
    # that needs a model call of its own (web_research). None outside an
    # agent turn, e.g. for MCP clients: such a tool then says it is unavailable.
    llm: Any = None
    # Where picture_create puts what it drew, for the reply. None where no picture can be shown.
    pictures: list[dict] | None = None


@dataclasses.dataclass
class ToolResult:
    ok: bool
    data: dict
    spoken_hint: str


ToolHandler = Callable[[dict, ToolContext, AsyncSession], Awaitable[ToolResult]]


class ToolSpec(Protocol):
    tool_id: str
    description: str
    input_schema: dict  # JSON Schema — also what's sent to the LLM as the function declaration
    risk_level: int  # §8.1, 0-4
    handler: ToolHandler


@dataclasses.dataclass
class Proposal:
    """What a Level 3+ tool's `prepare` step returns: the exact payload the
    owner will approve (it replaces the model's raw args) and the sentence
    SPIDY speaks. `error` instead means there is nothing to approve, and the
    model gets the error back as an ordinary tool result."""

    args: dict | None
    summary: str = ""
    error: dict | None = None


ProposalBuilder = Callable[[dict, ToolContext, AsyncSession], Awaitable[Proposal]]


@dataclasses.dataclass
class SimpleToolSpec:
    tool_id: str
    description: str
    input_schema: dict
    risk_level: int
    handler: ToolHandler
    # Which specialist the activity trace attributes this tool to.
    agent: str = "spidy"
    # Level 3+ only: expands the model's args into the full approvable payload.
    prepare: ProposalBuilder | None = None
    approval_ttl_seconds: int = 60
    # False for app-only tools (e.g. deleting a document, forgetting all
    # memories): the registry runs them after an approved PendingAction, but
    # the model and MCP clients never see or call them (§10, N7).
    exposed_to_model: bool = True
    # Optional per-call level: e.g. a task for yourself is L1, the same task
    # assigned to another family member is L2 (§10). Defaults to risk_level.
    level_for: Callable[[dict], int] | None = None
    # Event emitted through the outbox when an approved action of this tool has
    # run (e.g. "renewal_pack.executed": the worker emails it, ADR 0054).
    emits: str | None = None
    # True for a tool whose result only the typed chat can show (a picture): live voice never gets it.
    chat_only: bool = False

    def effective_level(self, args: dict) -> int:
        return self.level_for(args) if self.level_for is not None else self.risk_level


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, SimpleToolSpec] = {}

    def register(self, spec: SimpleToolSpec) -> None:
        if spec.tool_id in self._tools:
            raise ValueError(f"Tool already registered: {spec.tool_id}")
        self._tools[spec.tool_id] = spec

    def get(self, tool_id: str) -> SimpleToolSpec | None:
        return self._tools.get(tool_id)

    def list_tools(self) -> list[SimpleToolSpec]:
        return list(self._tools.values())

    def model_tools(self, *, chat: bool = False) -> list[SimpleToolSpec]:
        """What the model may see and call: app-only tools are left out, and chat-only ones unless `chat`."""
        return [spec for spec in self._tools.values() if spec.exposed_to_model and (chat or not spec.chat_only)]

    async def invoke(self, tool_id: str, args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
        spec = self.get(tool_id)
        if spec is None:
            # Unknown tools rejected (§19.3) — the LLM cannot conjure a tool
            # that isn't in the registry it was given.
            return ToolResult(ok=False, data={"error": "unknown_tool"}, spoken_hint="I don't have that tool.")
        return await spec.handler(args, context, db)
