"""picture_create: SPIDY draws a picture from a description (ADR 0070).

Off unless SPIDY_IMAGE_MODEL names a model: Google has no free use of its image
models, so the Gemini key needs billing. Only the description leaves the server.
The picture goes back with the reply and is never stored. One picture per message.
"""

import base64

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.tools.base import SimpleToolSpec, ToolContext, ToolResult

_RULES = (
    "Draw one picture from the description below. Do not draw real, identifiable people, sexual content, gore or "
    "hate symbols. Do not draw anything that could pass as an official document, ID, passport, visa, certificate, "
    "receipt, banknote or stamp, or a real organisation's logo. If the description asks for any of these, draw "
    "nothing and say so.\n\nDescription: "
)


def pictures_on() -> bool:
    s = get_settings()
    return bool(s.image_model and s.gemini_api_key)


def _no(error: str, say: str) -> ToolResult:
    return ToolResult(ok=False, data={"error": error, "say": say}, spoken_hint=say)


async def _handle(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    draw = getattr(context.llm, "picture", None)
    if not pictures_on() or draw is None or context.pictures is None:
        return _no("pictures_off", "I can't make pictures here.")
    if context.pictures:
        return _no("one_picture_per_message", "One picture is ready. Ask again for another.")
    wanted = " ".join(str(args.get("description") or "").split())[:1000]
    if not wanted:
        return _no("description_missing", "Tell me what to draw.")
    data, mime = await draw(prompt=_RULES + wanted, model=get_settings().image_model)
    if data is None:
        return _no("not_drawn", "I couldn't draw that. Try describing it another way.")
    context.pictures.append({"mime_type": mime, "base64": base64.b64encode(data).decode("ascii")})
    return ToolResult(ok=True, data={"status": "drawn", "say": "The picture is shown under your reply. It is not kept: "
                                     "the user can save it."}, spoken_hint="Here is your picture.")


PICTURE_CREATE_TOOL = SimpleToolSpec(
    tool_id="picture_create",
    description=(
        "Draws a new picture, such as a birthday card, an invitation or an illustration, and shows it under your reply. "
        "Use it only when the user asks for a picture, drawing, card or image. Describe the scene without any family "
        "member's name, document or other personal detail. It cannot edit an attached photo. Never use it for "
        "real people, IDs, certificates or other official papers: refuse those."
    ),
    input_schema={
        "type": "object",
        "properties": {"description": {"type": "string", "description": "What to draw, in English, in one to three sentences."}},
        "required": ["description"],
    },
    risk_level=0,
    handler=_handle,
    agent="artist",
    chat_only=True,
)
