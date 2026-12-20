"""Agent turn reliability (ADR 0058): a failing tool no longer ends the turn, read-only tools get a time
limit and at most one retry, writes are never retried, identical reads are reused, turn limits hold, and
Stop ends a running turn before its next step. Scripted model; nothing reaches a real service."""

import asyncio
import uuid

import httpx
from httpx import AsyncClient

from app.agent import arabic
from app.agent.router import _registry
from app.core.config import get_settings
from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext, ToolResult, build_default_registry, weather
from tests.test_agent import _override_llm, _post_signed, _signup_login_and_register_device

_NOW = ToolCall(call_id="n", name="datetime_now", args={})


async def _auth(client, email):
    token, key, device_id = await _signup_login_and_register_device(client, email)
    return token, key, device_id


async def _ask(client, auth, text="What's the time?", run_id=None):
    token, key, device_id = auth
    body = {"text": text, **({"run_id": str(run_id)} if run_id else {})}
    response = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, body)
    assert response.status_code == 200, response.text
    return response.json()


def _kinds(body) -> list[str]:
    return [s["kind"] for s in body["trace"]]


def _told(fake, name: str) -> list[dict]:
    return [t.tool_response for t in fake.calls[-1] if t.role == "tool" and t.tool_name == name]


async def test_a_tool_that_crashes_does_not_end_the_turn(client: AsyncClient, monkeypatch) -> None:
    async def boom(args, context, db):
        raise RuntimeError("bug in the tool")

    monkeypatch.setattr(_registry.get("datetime_now"), "handler", boom)
    fake = _override_llm([LLMResponse(text=None, tool_calls=[_NOW]),
                          LLMResponse(text="Sorry, I couldn't check the time.", tool_calls=[])])
    body = await _ask(client, await _auth(client, "rel1@example.com"))
    assert body["reply"] == "Sorry, I couldn't check the time."
    assert _kinds(body).count("tool_failed") == 1 and "retrying" not in _kinds(body)  # a bug is not retried
    assert _told(fake, "datetime_now")[0]["error"] == "tool_failed"


async def test_a_slow_read_is_stopped_and_tried_once_more(client: AsyncClient, monkeypatch) -> None:
    calls = 0

    async def slow(args, context, db):
        nonlocal calls
        calls += 1
        await asyncio.sleep(5)
        return ToolResult(ok=True, data={}, spoken_hint="")

    monkeypatch.setattr(get_settings(), "agent_tool_timeout_seconds", 0.05)
    monkeypatch.setattr(_registry.get("datetime_now"), "handler", slow)
    fake = _override_llm([LLMResponse(text=None, tool_calls=[_NOW]),
                          LLMResponse(text="The clock isn't answering.", tool_calls=[])])
    body = await _ask(client, await _auth(client, "rel2@example.com"))
    assert calls == 2
    assert _kinds(body).count("tool_failed") == 2 and _kinds(body).count("retrying") == 1
    assert _told(fake, "datetime_now")[0]["error"] == "timeout"


async def test_a_retryable_failure_succeeds_on_the_second_try(client: AsyncClient, monkeypatch) -> None:
    calls = 0

    async def flaky(args, context, db):
        nonlocal calls
        calls += 1
        if calls == 1:
            return ToolResult(ok=False, data={"error": "weather_unavailable", "retryable": True}, spoken_hint="")
        return ToolResult(ok=True, data={"city": "Dubai", "current": {"temperature_c": 24}}, spoken_hint="")

    monkeypatch.setattr(_registry.get("weather_forecast"), "handler", flaky)
    fake = _override_llm([LLMResponse(text=None, tool_calls=[ToolCall(call_id="w", name="weather_forecast", args={})]),
                          LLMResponse(text="It's 24°C in Dubai.", tool_calls=[])])
    body = await _ask(client, await _auth(client, "rel3@example.com"), "Weather?")
    assert calls == 2 and "retrying" in _kinds(body)
    assert _told(fake, "weather_forecast")[0]["city"] == "Dubai"


async def test_a_network_failure_marks_weather_retryable(db_session) -> None:
    def refuse(request):
        raise httpx.ConnectError("no route", request=request)

    weather.set_transport(httpx.MockTransport(refuse))
    try:
        result = await build_default_registry().invoke(
            "weather_forecast", {"city": "Dubai"}, ToolContext(user_id=uuid.uuid4(), device_id=uuid.uuid4()),
            db_session)
    finally:
        weather.set_transport(None)
    assert result.ok is False and result.data == {"error": "weather_unavailable", "retryable": True}


async def test_a_failing_write_is_never_retried(client: AsyncClient, monkeypatch) -> None:
    calls = 0

    async def boom(args, context, db):
        nonlocal calls
        calls += 1
        raise ConnectionError("database went away")  # transient, but a write may already have happened

    monkeypatch.setattr(_registry.get("reminder_create"), "handler", boom)
    _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="r", name="reminder_create",
                                                    args={"title": "Call the bank", "due_at": "2026-12-30T09:00"})]),
        LLMResponse(text="I couldn't set that reminder.", tool_calls=[]),
    ])
    body = await _ask(client, await _auth(client, "rel4@example.com"), "Remind me to call the bank")
    assert calls == 1 and "retrying" not in _kinds(body) and "tool_failed" in _kinds(body)


async def test_the_same_read_twice_is_reused(client: AsyncClient, monkeypatch) -> None:
    calls = 0
    real = _registry.get("datetime_now").handler

    async def counted(args, context, db):
        nonlocal calls
        calls += 1
        return await real(args, context, db)

    monkeypatch.setattr(_registry.get("datetime_now"), "handler", counted)
    _override_llm([LLMResponse(text=None, tool_calls=[_NOW]), LLMResponse(text=None, tool_calls=[_NOW]),
                   LLMResponse(text="It's morning.", tool_calls=[])])
    body = await _ask(client, await _auth(client, "rel5@example.com"))
    assert calls == 1 and "reused" in _kinds(body)


async def test_tool_calls_per_turn_are_capped(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_max_tool_calls", 2)
    many = [ToolCall(call_id=f"n{i}", name="datetime_now", args={"i": i}) for i in range(4)]
    fake = _override_llm([LLMResponse(text=None, tool_calls=many), LLMResponse(text="Done.", tool_calls=[])])
    await _ask(client, await _auth(client, "rel6@example.com"))
    capped = [r for r in _told(fake, "datetime_now") if r.get("error") == "too_many_tool_calls"]
    assert len(capped) == 2


async def test_the_turn_budget_stops_a_long_turn(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_turn_budget_seconds", 0)
    _override_llm([LLMResponse(text="never asked", tool_calls=[])])
    body = await _ask(client, await _auth(client, "rel7@example.com"))
    assert body["reply"] == arabic.fixed("too_long", "en") and "stopped" in _kinds(body)


async def test_stop_ends_the_turn_before_the_next_tool(client: AsyncClient, monkeypatch) -> None:
    auth = await _auth(client, "rel8@example.com")
    token, key, device_id = auth
    run_id = uuid.uuid4()
    ran = 0

    async def counted(args, context, db):
        nonlocal ran
        ran += 1
        return ToolResult(ok=True, data={}, spoken_hint="")

    monkeypatch.setattr(_registry.get("datetime_now"), "handler", counted)

    class PressesStop:
        """The model's first call takes long enough for the user to press Stop."""

        async def complete(self, **_):
            stop = await _post_signed(client, f"/api/v1/agent/runs/{run_id}/cancel", key, device_id, token, {})
            assert stop.status_code == 202, stop.text
            return LLMResponse(text=None, tool_calls=[_NOW])

    from app.main import app
    from app.providers.gemini import get_llm_provider

    app.dependency_overrides[get_llm_provider] = lambda: PressesStop()
    body = await _ask(client, auth, run_id=run_id)
    assert body["reply"] == arabic.fixed("cancelled", "en")
    assert ran == 0 and "cancelled" in _kinds(body) and _kinds(body)[-1] == "replied"
    activity = await client.get("/api/v1/compliance/activity", headers={"Authorization": f"Bearer {token}"})
    assert "cancel_requested" in [s["kind"] for s in activity.json()]
    # Once finished, Stop has nothing left to stop.
    late = await _post_signed(client, f"/api/v1/agent/runs/{run_id}/cancel", key, device_id, token, {})
    assert late.status_code == 409


async def test_stop_for_an_unknown_run_is_404(client: AsyncClient) -> None:
    token, key, device_id = await _auth(client, "rel9@example.com")
    response = await _post_signed(client, f"/api/v1/agent/runs/{uuid.uuid4()}/cancel", key, device_id, token, {})
    assert response.status_code == 404


async def test_someone_elses_run_cannot_be_stopped(client: AsyncClient) -> None:
    owner = await _auth(client, "rel10@example.com")
    _override_llm([LLMResponse(text="Hi.", tool_calls=[])])
    run_id = uuid.uuid4()
    await _ask(client, owner, "Hi", run_id=run_id)
    token, key, device_id = await _auth(client, "rel11@example.com")
    response = await _post_signed(client, f"/api/v1/agent/runs/{run_id}/cancel", key, device_id, token, {})
    assert response.status_code == 404
