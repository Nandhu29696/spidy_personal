"""SPIDY's natural speaking voice (ADR 0055). The TTS model is a fake; nothing reaches Google."""

import base64
import io
import uuid
import wave

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.db.models.usage import UsageRecord
from app.main import app
from app.providers.gemini import GeminiProvider, get_llm_provider, pcm_to_wav
from app.providers.llm import LLMResponse
from app.voice import natural
from tests.test_agent import ScriptedLLM
from tests.test_api_contract import assert_problem
from tests.test_household import _owner

USAGE = {"model": "gemini-3.8-flash-lite-tts", "prompt_tokens": 14, "output_tokens": 86, "total_tokens": 100}
NATURAL = "/api/v1/me/voice/natural"


class SpeakingLLM(ScriptedLLM):
    """The scripted chat model, plus a fake text-to-speech."""

    def __init__(self, responses) -> None:
        super().__init__(responses)
        self.spoken: list[tuple[str, str, str]] = []

    async def speech(self, *, text: str, voice: str, model: str):
        self.spoken.append((text, voice, model))
        return pcm_to_wav(b"\x00\x00" * 2400), "audio/wav", USAGE


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture(autouse=True)
def _fresh_cache():
    natural.reset_cache()
    yield
    natural.reset_cache()


@pytest.fixture
def speech_on(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "speech_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")


async def _reply(me, text: str = "Adam's passport has expired. Shall I prepare the renewal pack?") -> tuple[str, SpeakingLLM]:
    fake = SpeakingLLM([LLMResponse(text=text, tool_calls=[], usage=USAGE)])
    app.dependency_overrides[get_llm_provider] = lambda: fake
    r = await me.send("POST", me.h("/agent/messages"), {"text": "What needs attention?"})
    assert r.status_code == 200, r.text
    return r.json()["reply_message_id"], fake


async def test_off_by_default(client: AsyncClient) -> None:
    me = await _owner(client, "nv0@example.com")
    assert (await me.get(NATURAL)).json()["available"] is False
    message_id, _ = await _reply(me)
    assert_problem(await me.send("POST", NATURAL, {"message_id": message_id}), 404, "speech_off")


async def test_a_reply_is_read_in_the_natural_voice_and_metered_once(client: AsyncClient, maker, speech_on) -> None:
    me = await _owner(client, "nv1@example.com")
    assert (await me.get(NATURAL)).json() == {"available": True, "label": "AI voice", "provider": "gemini",
                                             "voice": "Kore"}
    message_id, fake = await _reply(me)
    first = await me.send("POST", NATURAL, {"message_id": message_id})
    assert first.status_code == 200, first.text
    out = first.json()
    assert out["mime_type"] == "audio/wav" and out["ai_generated"] is True and out["label"] == "AI voice"
    assert out["cached"] is False and out["model"] == "gemini-3.8-flash-lite-tts"
    with wave.open(io.BytesIO(base64.b64decode(out["base64"]))) as w:
        assert w.getframerate() == 24000 and w.getnframes() == 2400
    assert fake.spoken == [("Adam's passport has expired. Shall I prepare the renewal pack?", "Kore",
                            "gemini-3.8-flash-lite-tts")]

    again = (await me.send("POST", NATURAL, {"message_id": message_id})).json()
    assert again["cached"] is True and again["base64"] == out["base64"] and len(fake.spoken) == 1
    async with maker() as db:
        speech = (await db.scalars(select(UsageRecord).where(UsageRecord.kind == "speech"))).all()
    assert [(r.execution_id, r.tokens_out) for r in speech] == [(uuid.UUID(message_id), 86)]


async def test_only_spidys_own_replies_to_this_account(client: AsyncClient, speech_on) -> None:
    me = await _owner(client, "nv2@example.com")
    other = await _owner(client, "nv3@example.com")
    message_id, _ = await _reply(me)
    assert_problem(await other.send("POST", NATURAL, {"message_id": message_id}), 404, "message_not_found")
    assert_problem(await me.send("POST", NATURAL, {"message_id": str(uuid.uuid4())}), 404, "message_not_found")
    convo = (await me.get("/api/v1/me/conversations")).json()[0]["id"]
    said = (await me.get(f"/api/v1/me/conversations/{convo}/messages")).json()
    mine = next(m for m in (said if isinstance(said, list) else said["messages"]) if m["role"] == "you")
    assert_problem(await me.send("POST", NATURAL, {"message_id": mine["id"]}), 404, "message_not_found")
    bad = await me.send("POST", NATURAL, {"text": "say anything I like"})
    assert bad.status_code == 422  # free text is never accepted


async def test_the_ai_switch_and_the_allowance_apply(client: AsyncClient, speech_on, monkeypatch) -> None:
    me = await _owner(client, "nv4@example.com")
    message_id, fake = await _reply(me)
    assert (await me.send("PUT", "/api/v1/me/consents/cross_border_model_calls", {"granted": False})).status_code == 200
    assert (await me.get(NATURAL)).json()["available"] is False
    assert_problem(await me.send("POST", NATURAL, {"message_id": message_id}), 403, "ai_consent_off")
    assert fake.spoken == []
    assert (await me.send("PUT", "/api/v1/me/consents/cross_border_model_calls", {"granted": True})).status_code == 200
    assert (await me.send("POST", NATURAL, {"message_id": message_id})).status_code == 200
    assert (await me.send("PUT", "/api/v1/me/consents/cross_border_model_calls", {"granted": False})).status_code == 200
    assert_problem(await me.send("POST", NATURAL, {"message_id": message_id}), 403, "ai_consent_off")  # not replayed
    natural.reset_cache()
    assert (await me.send("PUT", "/api/v1/me/consents/cross_border_model_calls", {"granted": True})).status_code == 200

    from app.core.config import Settings
    from app.providers import gateway
    monkeypatch.setattr(gateway, "get_settings", lambda: Settings(_env_file=None, ai_monthly_actions=1))
    assert_problem(await me.send("POST", NATURAL, {"message_id": message_id}), 429, "quota_exceeded")


def test_raw_pcm_is_wrapped_as_wav() -> None:
    wav = pcm_to_wav(b"\x01\x00" * 100, 16000)
    with wave.open(io.BytesIO(wav)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 16000, 100)


async def test_gemini_speech_request_and_answer(monkeypatch) -> None:
    provider = GeminiProvider(api_key="test-key-not-real", model="m1")
    sent = []

    class _Reply:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"inlineData": {
                        "mimeType": "audio/L16;codec=pcm;rate=24000",
                        "data": base64.b64encode(b"\x00\x00" * 10).decode()}}]}}],
                    "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 9, "totalTokenCount": 14}}

    async def fake_post(url, body):
        sent.append((url, body))
        return _Reply()

    monkeypatch.setattr(provider, "_post", fake_post)
    audio, mime, usage = await provider.speech(text="Hello", voice="Kore", model="tts-1")
    assert mime == "audio/wav" and audio[:4] == b"RIFF"
    assert usage == {"model": "tts-1", "prompt_tokens": 5, "output_tokens": 9, "total_tokens": 14}
    url, body = sent[0]
    assert url.endswith("/models/tts-1:generateContent")
    assert body["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert body["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore"
