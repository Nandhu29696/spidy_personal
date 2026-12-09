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
from typing import Awaitable, Callable, Protocol

from sqlalchemy.ext.asyncio import AsyncSession


@dataclasses.dataclass
class ToolContext:
    """Mirrors §19.3's `auth_context`, minus fields this scaffold doesn't have
    yet (owner_trust needs the voice pipeline, §7; permissions need §12)."""

    user_id: uuid.UUID
    device_id: uuid.UUID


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

    async def invoke(self, tool_id: str, args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
        spec = self.get(tool_id)
        if spec is None:
            # Unknown tools rejected (§19.3) — the LLM cannot conjure a tool
            # that isn't in the registry it was given.
            return ToolResult(ok=False, data={"error": "unknown_tool"}, spoken_hint="I don't have that tool.")
        return await spec.handler(args, context, db)
