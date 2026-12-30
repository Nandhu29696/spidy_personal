"""LLMProvider abstraction (§6.1) — scoped down from the full interface.

§6.1 specifies `stream_complete(messages, tools, style) -> AsyncIterator[LLMEvent]`
as part of `VoiceProvider`'s realtime, audio-in/audio-out shape. There is no
audio pipeline yet (dev order steps 4-8 aren't built — see the build plan's
§0.10 and this repo's README for why this was built out of order), so this
is a **non-streaming, text-only** cut: `complete(...) -> LLMResponse`.
Upgrading to streaming later is additive (a new method), not a rewrite —
this class and `GeminiProvider` are exactly the pieces `ComposedVoiceProvider`
would wrap once STT/TTS exist.
"""

import dataclasses
from typing import Literal, Protocol


@dataclasses.dataclass
class ToolDeclaration:
    name: str
    description: str
    parameters: dict  # JSON Schema


@dataclasses.dataclass
class ToolCall:
    call_id: str
    name: str
    args: dict
    # Gemini 2.5+/3 return an opaque thoughtSignature with function calls that
    # must be sent back unchanged with the call in the next request.
    thought_signature: str | None = None


# For a call made by SPIDY's code and not by a model: Google's documented placeholder, since Gemini 3 refuses an
# unsigned one.
MADE_BY_CODE = "skip_thought_signature_validator"


@dataclasses.dataclass
class ConversationTurn:
    role: Literal["user", "model", "tool"]
    text: str | None = None
    # role == "user": files sent with this question (app.agent.files.ChatFile), never stored.
    files: list = dataclasses.field(default_factory=list)
    tool_call: ToolCall | None = None  # role == "model": the model is calling a tool
    tool_name: str | None = None  # role == "tool": which tool this result answers
    tool_response: dict | None = None  # role == "tool": the tool's result data


@dataclasses.dataclass
class LLMResponse:
    text: str | None
    tool_calls: list[ToolCall]
    # Token counts reported by the provider, when it reports them.
    usage: dict | None = None


class LLMProvider(Protocol):
    async def complete(
        self, *, system_prompt: str, history: list[ConversationTurn], tools: list[ToolDeclaration]
    ) -> LLMResponse: ...
