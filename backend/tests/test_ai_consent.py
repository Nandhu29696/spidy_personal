"""Turning off "AI processing outside the UAE" stops chat and photo reading
before anything is sent (audit F4, ADR 0053 D4). Synthetic data only."""

import base64
import re
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.main import app
from app.providers.embeddings import set_embedding_provider
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse
from tests.test_api_contract import assert_problem
from tests.test_household import _owner

SWITCH = "/api/v1/me/consents/cross_border_model_calls"
IMAGE = base64.b64encode(b"\xff\xd8fake-jpeg-bytes-for-test").decode()


class CountingModel:
    """Stands in for the chat, vision and embeddings models; counts what would have left."""

    model = "counting"

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, **_kwargs):
        self.calls += 1
        return LLMResponse(text="Hello there.", tool_calls=[])

    async def extract_json(self, **_kwargs):
        self.calls += 1
        return {"doc_type": "passport", "readable": True, "quality_issues": ["glare"], "confidence": 0.7,
                "expiry_date": "2027-01-01"}

    async def embed(self, texts):
        self.calls += 1
        return [[1.0, 0.0] for _ in texts], None


@pytest.fixture
def model():
    fake = CountingModel()
    app.dependency_overrides[get_llm_provider] = lambda: fake
    set_embedding_provider(fake)
    return fake


async def _every_ai_route(me):
    return [
        await me.send("POST", "/api/v1/agent/message", {"text": "hello"}),
        await me.send("POST", me.h("/agent/messages"), {"text": "hello"}),
        await me.send("POST", "/api/v1/compliance/documents/extract", {"image_base64": IMAGE}),
        await me.send("POST", me.h("/documents/extract"), {"image_base64": IMAGE}),
    ]


async def _switch_shows(me) -> bool:
    rows = (await me.get("/api/v1/me/consents")).json()
    return next(r["granted"] for r in rows if r["purpose"] == "cross_border_model_calls")


async def test_switched_off_nothing_is_sent_and_the_rest_still_works(client: AsyncClient, model) -> None:
    me = await _owner(client, "aioff1@example.com")
    assert await _switch_shows(me) is True  # synthetic data, never asked: it works, and the switch says so
    assert (await me.send("PUT", SWITCH, {"granted": False})).status_code == 200
    assert await _switch_shows(me) is False
    for resp in await _every_ai_route(me):
        assert_problem(resp, 403, "ai_consent_off")
    assert model.calls == 0
    for path in ("/tasks", "/documents", "/calendar", "/finance/summary"):
        assert (await me.get(me.h(path))).status_code == 200, path
    assert (await me.send("POST", me.h("/tasks"), {"title": "Buy milk"})).status_code in (200, 201)

    assert (await me.send("PUT", SWITCH, {"granted": True})).status_code == 200
    assert all(r.status_code == 200 for r in await _every_ai_route(me))
    assert model.calls >= 4


async def test_one_persons_switch_does_not_change_anothers(client: AsyncClient, model) -> None:
    me, other = await _owner(client, "aioff2@example.com"), await _owner(client, "aioff3@example.com")
    await me.send("PUT", SWITCH, {"granted": False})
    assert (await other.send("POST", "/api/v1/agent/message", {"text": "hello"})).status_code == 200


async def test_on_a_family_server_a_person_must_turn_it_on_first(client: AsyncClient, model, monkeypatch) -> None:
    me = await _owner(client, "aioff4@example.com")
    monkeypatch.setattr(get_settings(), "environment", "production")  # deployment is "family" by default
    assert await _switch_shows(me) is False
    for resp in await _every_ai_route(me):
        assert_problem(resp, 403, "ai_consent_off")
    assert model.calls == 0
    await me.send("PUT", SWITCH, {"granted": True})
    assert (await me.send("POST", "/api/v1/agent/message", {"text": "hello"})).status_code == 200
    monkeypatch.setattr(get_settings(), "deployment", "judge_demo")
    other = await _switch_shows(me)
    assert other is True


def test_every_route_that_uses_a_model_checks_the_switch() -> None:
    """A new `Metered(` call without the check in the same file fails here."""
    users = [p for p in Path("app").rglob("*.py")
             if re.search(r"(?<!class )\bMetered\(", p.read_text(encoding="utf-8")) and p.name != "gateway.py"]
    assert len(users) >= 2
    for path in users:
        assert "await require_ai_consent(" in path.read_text(encoding="utf-8"), path
