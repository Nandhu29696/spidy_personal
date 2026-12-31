"""Gemini text + function-calling provider (§6.1, §19.5: integrate the model,
own the interface). This is a plain `generateContent` REST call — **not**
the realtime Gemini *Live* audio API §6.3 names for the dev-stage voice
provider; that needs an actual audio session (dev order steps 4-8) that
doesn't exist yet. See backend/README.md for why a text provider was built
first.

CONFIDENCE NOTE: the request/response shape for `system_instruction`,
`contents[].role/parts[].text`, and `tools[].functionDeclarations` matches
Google's documented `generateContent` contract closely enough that this
should work as written. The one part built from memory without being able
to test it — the exact shape of a `functionResponse` part sent back after a
tool call (`{"role": "user", "parts": [{"functionResponse": {...}}]}` below)
— is the piece most likely to need a small correction against Google's
current docs during the first real smoke test with a live API key. Nothing
in this file has been run against the live Gemini API.
"""

import asyncio
import base64
import logging
import re
import uuid

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.providers.llm import ConversationTurn, LLMResponse, ToolCall, ToolDeclaration

_DEFAULT_MODEL = "gemini-3.5-flash"  # override with GEMINI_MODEL; 2.0/2.5-flash returned 404 for our key on 2026-12-09


def _file_parts(files: list) -> list[dict]:
    parts: list[dict] = []
    for f in files:
        parts.append({"text": f"Attached file: {f.name}"})
        parts.append({"inline_data": {"mime_type": f.mime_type, "data": base64.b64encode(f.data).decode("ascii")}})
    return parts


def _turn_to_gemini_content(turn: ConversationTurn) -> dict:
    if turn.role == "user" and turn.text is not None:
        return {"role": "user", "parts": [*_file_parts(turn.files), {"text": turn.text}]}
    if turn.role == "model" and turn.text is not None:
        return {"role": "model", "parts": [{"text": turn.text}]}
    if turn.role == "model" and turn.tool_call is not None:
        part = {"functionCall": {"name": turn.tool_call.name, "args": turn.tool_call.args}}
        if turn.tool_call.thought_signature:
            part["thoughtSignature"] = turn.tool_call.thought_signature
        return {"role": "model", "parts": [part]}
    if turn.role == "tool":
        # See the CONFIDENCE NOTE above — least-certain part of this file.
        return {
            "role": "user",
            "parts": [{"functionResponse": {"name": turn.tool_name, "response": {"content": turn.tool_response}}}],
        }
    raise ValueError(f"Malformed conversation turn: {turn}")


def join_parts(parts: list[str]) -> str:
    """The pieces of one answer, exactly as sent: Gemini cuts an answer anywhere, also inside a word, and keeps the
    spaces itself. A space added here once broke an Arabic word in two ("ينته يان")."""
    return "".join(parts)


_MAX_RETRY_WAIT_SECONDS = 8.0
logger = logging.getLogger("spidy.gemini")


class ProviderUnavailable(HTTPException):
    """Google answered with an error: a 503 to the caller, with Google's own status kept,
    so a caller can tell a refusal (429 quota, 503 overload) from other failures.
    `reason` is Google's own code for it (such as RESOURCE_EXHAUSTED), never its message."""

    def __init__(self, upstream_status: int, reason: str = "", wait: float | None = None) -> None:
        super().__init__(status.HTTP_503_SERVICE_UNAVAILABLE,
                         f"The AI provider is unavailable right now ({upstream_status}). Nothing was changed.")
        self.upstream_status = upstream_status
        self.reason = reason
        self.wait = wait  # seconds Google asks to wait, uncapped; None when it did not say


def _error_reason(response: httpx.Response) -> str:
    """Google's error code from the body, safe to log: a fixed upper-case word, or nothing."""
    try:
        reason = response.json()["error"]["status"]
    except (ValueError, KeyError, TypeError):
        return ""
    return reason if isinstance(reason, str) and re.fullmatch(r"[A-Z_]{3,40}", reason) else ""


def _asked_wait(response: httpx.Response) -> float | None:
    """Google's RetryInfo ("retryDelay": "17s") or Retry-After, as it is."""
    delay = None
    header = response.headers.get("retry-after")
    if header and header.replace(".", "", 1).isdigit():
        delay = float(header)
    else:
        match = re.search(r'"retryDelay"\s*:\s*"([\d.]+)s"', response.text)
        if match:
            delay = float(match.group(1))
    return delay


def _retry_delay_seconds(response: httpx.Response) -> float:
    """What Google asks to wait, capped so a voice turn never stalls for long. Defaults to 2 s."""
    return _capped(_asked_wait(response))


def _capped(delay: float | None) -> float:
    return max(0.5, min(2.0 if delay is None else delay, _MAX_RETRY_WAIT_SECONDS))


# Google's documented placeholder for function calls whose signature came from
# another model (or none): Gemini 3 rejects a missing signature with HTTP 400
# (verified live 2026-12-09) but accepts this value.
_SKIP_SIGNATURE = "skip_thought_signature_validator"


def _without_signatures(history: list[ConversationTurn]) -> list[ConversationTurn]:
    import dataclasses

    return [
        dataclasses.replace(t, tool_call=dataclasses.replace(t.tool_call, thought_signature=_SKIP_SIGNATURE)) if t.tool_call else t
        for t in history
    ]


def _contents(history: list[ConversationTurn]) -> list[dict]:
    """Consecutive turns with the same role are merged into one content, so
    parallel function calls and their responses travel together as Gemini
    expects (one model content with N calls, one user content with N responses)."""
    contents: list[dict] = []
    for turn in history:
        content = _turn_to_gemini_content(turn)
        if contents and contents[-1]["role"] == content["role"]:
            contents[-1]["parts"].extend(content["parts"])
        else:
            contents.append(content)
    return contents


class GeminiProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        fallback_model: str | None = None,
        thinking_level: str | None = None,
        timeout_seconds: float = 45.0,
        first_try_seconds: float | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._fallback_model = fallback_model if fallback_model and fallback_model != model else None
        self._thinking_level = thinking_level
        self._timeout = timeout_seconds
        self._first_try = min(first_try_seconds or timeout_seconds, timeout_seconds)

    async def complete(
        self, *, system_prompt: str, history: list[ConversationTurn], tools: list[ToolDeclaration]
    ) -> LLMResponse:
        """Primary model first; when it is slow or fails, one retry: the fallback
        model at once, or the same model when there is none. After `first_try_seconds` without an
        answer the retry starts beside the first try, and the first of the two answers is used: on
        31 December 2026 the same short question took this model 0.7 s or 4.4 s, with no error, while the
        fallback answered in 1.3 s. A turn with files waits the long limit first. When the fallback is refused outright
        (its quota is used up, or it is overloaded), no answer was tried yet: the first model is asked again after the
        wait Google gives. The model that answered is reported in `usage["model"]`.
        Thought signatures are model-specific, so a fallback call that
        continues a primary model's tool round replaces them with Google's
        documented placeholder."""
        try:
            if self._fallback_model is not None and not any(t.files for t in history):
                return await self._first_answer(system_prompt, history, tools)
            return await self._complete_with(self._model, system_prompt, history, tools, self._timeout,
                                             retry=self._fallback_model is None)
        except (httpx.TimeoutException, httpx.TransportError, HTTPException) as exc:
            if self._fallback_model is None:
                if isinstance(exc, HTTPException):
                    raise  # _post has already tried a refusal twice
                return await self._complete_with(self._model, system_prompt, history, tools, self._timeout, retry=False)
            # Why a reply was slow: the error's kind and Google's status only, never its message.
            logger.warning("%s failed (%s %s); asking %s", self._model, type(exc).__name__,
                           getattr(exc, "upstream_status", ""), self._fallback_model)
            try:
                return await self._complete_with(self._fallback_model, system_prompt, history, tools, self._timeout,
                                                 retry=False)
            except ProviderUnavailable as refused:
                wait = getattr(exc, "wait", None)
                if refused.upstream_status not in (429, 503) or (wait or 0) > 60:  # a day's quota: waiting is no use
                    raise
                if isinstance(exc, ProviderUnavailable):
                    await asyncio.sleep(_capped(wait))
                logger.warning("%s refused (%s); asking %s again", self._fallback_model, refused.upstream_status,
                               self._model)
                return await self._complete_with(self._model, system_prompt, history, tools, self._timeout, retry=False)

    async def _first_answer(
        self, system_prompt: str, history: list[ConversationTurn], tools: list[ToolDeclaration]
    ) -> LLMResponse:
        """The primary model's answer, or the fallback's when it comes first after a slow start. A fallback that
        fails changes nothing: the primary may still answer. Raises the primary's error."""
        slow = asyncio.create_task(
            self._complete_with(self._model, system_prompt, history, tools, self._timeout, retry=False))
        tried = running = {slow}
        try:
            done, _ = await asyncio.wait(running, timeout=self._first_try)
            if not done:
                logger.warning("%s has not answered in %g s; asking %s too", self._model, self._first_try,
                               self._fallback_model)
                tried = running = {slow, asyncio.create_task(self._complete_with(
                    self._fallback_model, system_prompt, history, tools, self._timeout, retry=False))}
            while running:
                done, running = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
                for task in sorted(done, key=lambda t: t is not slow):
                    if task.exception() is None:
                        return task.result()
            return slow.result()
        finally:
            for task in tried:
                if not task.done():
                    task.cancel()
                elif not task.cancelled():
                    task.exception()  # looked at, so a refused second try is not logged as a crash

    async def _complete_with(
        self, model: str, system_prompt: str, history: list[ConversationTurn], tools: list[ToolDeclaration],
        seconds: float, *, retry: bool,
    ) -> LLMResponse:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

        body = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": _contents(history) if model == self._model else _contents(_without_signatures(history)),
        }
        if level := self._thinking_for(model, deciding=bool(tools) and history[-1].role == "user"):
            body["generationConfig"] = {"thinkingConfig": {"thinkingLevel": level}}
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {"name": t.name, "description": t.description, "parameters": t.parameters} for t in tools
                    ]
                }
            ]

        try:
            async with asyncio.timeout(seconds):  # the whole try; httpx's own limit is per read
                response = await self._post(url, body, retry=retry)
        except TimeoutError as exc:
            raise httpx.ReadTimeout(f"no answer within {seconds:g} s") from exc

        payload = response.json()
        meta = payload.get("usageMetadata") or {}
        usage = {
            "model": model,
            "prompt_tokens": meta.get("promptTokenCount", 0),
            "output_tokens": meta.get("candidatesTokenCount", 0) + meta.get("thoughtsTokenCount", 0),
            "total_tokens": meta.get("totalTokenCount", 0),
        }
        candidates = payload.get("candidates") or []
        if not candidates:
            return LLMResponse(text=None, tool_calls=[], usage=usage)

        parts = candidates[0].get("content", {}).get("parts", [])
        text_parts = [p["text"] for p in parts if "text" in p and not p.get("thought")]
        tool_calls = [
            ToolCall(
                call_id=str(uuid.uuid4()),
                name=p["functionCall"]["name"],
                args=p["functionCall"].get("args", {}),
                thought_signature=p.get("thoughtSignature"),
            )
            for p in parts
            if "functionCall" in p
        ]

        return LLMResponse(text=join_parts(text_parts) if text_parts else None, tool_calls=tool_calls, usage=usage)

    def _thinking_for(self, model: str, *, deciding: bool) -> str | None:
        """How much a model thinks first. Choosing the tool needs little: on 30 December 2026 "minimal" chose the same
        tools as the default for every demo question, and faster. The fallback thinks a lot by default, and
        answers when the first model was already slow, so it always gets "minimal". Only Gemini 3 has levels."""
        if model == self._model and self._thinking_level:
            return self._thinking_level
        if not model.startswith("gemini-3"):
            return None
        return "minimal" if deciding or model != self._model else None

    async def _post(self, url: str, body: dict, *, retry: bool = True) -> httpx.Response:
        # API key in a header, not the query string, so it never lands in URL logs.
        # retry=False: answer a refusal at once, for callers with a faster fallback of their own.
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post(url, headers={"x-goog-api-key": self._api_key}, json=body)
            if retry and response.status_code in (429, 503):
                # Quota / overload: wait what Google suggests (capped), retry once.
                wait = _retry_delay_seconds(response)
                logger.warning("Gemini answered %s %s; trying again in %.1f s", response.status_code,
                               _error_reason(response), wait)
                await asyncio.sleep(wait)
                response = await client.post(url, headers={"x-goog-api-key": self._api_key}, json=body)
        if response.status_code != 200:
            raise ProviderUnavailable(response.status_code, _error_reason(response), _asked_wait(response))
        return response

    async def count_file_tokens(self, files: list) -> int | None:
        """How long attached files are, before they are sent (free of charge). None when Google gives no count."""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self._model}:countTokens"
        try:
            payload = (await self._post(url, {"contents": [{"role": "user", "parts": _file_parts(files)}]},
                                        retry=False)).json()
            return int(payload["totalTokens"])
        except (httpx.HTTPError, HTTPException, KeyError, ValueError):
            return None

    async def picture(self, *, prompt: str, model: str) -> tuple[bytes | None, str, dict]:
        """One picture from a description (ADR 0070): (image or None if the model drew nothing, mime type, usage)."""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
        payload = (await self._post(url, body, retry=False)).json()
        meta = payload.get("usageMetadata") or {}
        usage = {"model": model, "prompt_tokens": meta.get("promptTokenCount", 0),
                 "output_tokens": meta.get("candidatesTokenCount", 0) + meta.get("thoughtsTokenCount", 0),
                 "total_tokens": meta.get("totalTokenCount", 0)}
        for candidate in payload.get("candidates") or []:
            for part in (candidate.get("content") or {}).get("parts") or []:
                inline = part.get("inlineData") or {}
                mime = str(inline.get("mimeType", ""))
                if inline.get("data") and mime in ("image/png", "image/jpeg", "image/webp"):
                    return base64.b64decode(inline["data"]), mime, usage
        return None, "", usage

    async def research(self, *, question: str, instruction: str) -> tuple[str | None, list[dict], dict]:
        """One `generateContent` call with Google Search grounding: the answer,
        its web sources ({"title", "url"}) and the usage for the meter.
        Primary model first, then the fallback model once, like `complete`.
        Google bills the search grounding itself separately from tokens."""
        try:
            return await self._research_with(self._model, question, instruction)
        except (httpx.TimeoutException, httpx.TransportError, HTTPException):
            if self._fallback_model is None:
                raise
            return await self._research_with(self._fallback_model, question, instruction)

    async def _research_with(self, model: str, question: str, instruction: str) -> tuple[str | None, list[dict], dict]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": instruction}]},
            "contents": [{"role": "user", "parts": [{"text": question}]}],
            "tools": [{"google_search": {}}],
        }
        # No wait-and-retry here: the fallback model is the second try, so a refusal costs about a second, not five.
        payload = (await self._post(url, body, retry=False)).json()
        meta = payload.get("usageMetadata") or {}
        usage = {
            "model": model,
            "prompt_tokens": meta.get("promptTokenCount", 0) + meta.get("toolUsePromptTokenCount", 0),
            "output_tokens": meta.get("candidatesTokenCount", 0) + meta.get("thoughtsTokenCount", 0),
            "total_tokens": meta.get("totalTokenCount", 0),
        }
        candidates = payload.get("candidates") or []
        if not candidates:
            return None, [], usage
        candidate = candidates[0]
        parts = candidate.get("content", {}).get("parts", [])
        text = join_parts([p["text"] for p in parts if p.get("text") and not p.get("thought")]).strip() or None
        sources: list[dict] = []
        seen: set[str] = set()
        for chunk in (candidate.get("groundingMetadata") or {}).get("groundingChunks") or []:
            web = chunk.get("web") or {}
            link = web.get("uri")
            if not link or link in seen:
                continue
            seen.add(link)
            sources.append({"title": str(web.get("title") or "")[:120], "url": link})
        return text, sources, usage

    async def speech(self, *, text: str, voice: str, model: str) -> tuple[bytes, str, dict]:
        """Text to speech with a Gemini TTS model (ADR 0055): (audio, mime type, usage).
        Google answers WAV for the current TTS models; raw 16-bit PCM is wrapped as WAV."""
        import base64

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
        }
        # No wait-and-retry here: the natural voice route tries its second model instead (ADR 0055).
        payload = (await self._post(url, body, retry=False)).json()
        meta = payload.get("usageMetadata") or {}
        usage = {"model": model, "prompt_tokens": meta.get("promptTokenCount", 0),
                 "output_tokens": meta.get("candidatesTokenCount", 0), "total_tokens": meta.get("totalTokenCount", 0)}
        try:
            inline = payload["candidates"][0]["content"]["parts"][0]["inlineData"]
            audio, mime = base64.b64decode(inline["data"]), str(inline.get("mimeType", ""))
        except (KeyError, IndexError, ValueError) as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "The AI voice gave no audio. Nothing was changed.") from exc
        if not audio:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI voice gave no audio. Nothing was changed.")
        if mime.startswith("audio/wav") or audio[:4] == b"RIFF":
            return audio, "audio/wav", usage
        return pcm_to_wav(audio, _rate_of(mime)), "audio/wav", usage

    async def extract_json(self, *, prompt: str, image: bytes, mime_type: str, schema: dict) -> dict:
        """Multimodal, schema-constrained extraction (used by the Reader)."""
        return (await self.extract_json_with_usage(prompt=prompt, image=image, mime_type=mime_type, schema=schema))[0]

    async def extract_json_with_usage(self, *, prompt: str, image: bytes, mime_type: str,
                                      schema: dict) -> tuple[dict, dict]:
        """`extract_json` plus the provider-reported usage, for the Model Gateway's meter (ADR 0030)."""
        import base64
        import json

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self._model}:generateContent"
        body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": mime_type, "data": base64.b64encode(image).decode("ascii")}},
                    ],
                }
            ],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0},
        }
        payload = (await self._post(url, body)).json()
        meta = payload.get("usageMetadata") or {}
        usage = {
            "model": self._model,
            "prompt_tokens": meta.get("promptTokenCount", 0),
            "output_tokens": meta.get("candidatesTokenCount", 0) + meta.get("thoughtsTokenCount", 0),
            "total_tokens": meta.get("totalTokenCount", 0),
        }
        try:
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            data = json.loads(text)
        except (KeyError, IndexError, ValueError):
            return {}, usage
        return (data if isinstance(data, dict) else {}), usage


def _rate_of(mime: str) -> int:
    """'audio/L16;codec=pcm;rate=24000' -> 24000 (Gemini's TTS default)."""
    match = re.search(r"rate=(\d+)", mime)
    return int(match.group(1)) if match else 24000


def pcm_to_wav(pcm: bytes, rate: int = 24000, channels: int = 1, sample_bytes: int = 2) -> bytes:
    """A WAV header around raw little-endian PCM, so a browser can play it."""
    import io
    import wave

    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(sample_bytes)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


def get_llm_provider() -> GeminiProvider:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "GEMINI_API_KEY is not configured on this server")
    return GeminiProvider(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model or _DEFAULT_MODEL,
        fallback_model=settings.gemini_fallback_model,
        thinking_level=settings.gemini_thinking_level,
        timeout_seconds=settings.gemini_timeout_seconds,
        first_try_seconds=settings.gemini_first_try_seconds,
    )
