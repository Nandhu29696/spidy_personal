"""The Notification agent (ADR 0064): today's summary in the feed from the daily
check, and notifications_list, which reads the person's own feed. Synthetic
family only; Open-Meteo is faked or refused, never reached."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models.device import Device
from app.mcp.server import _EXPOSED
from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext, build_default_registry, weather
from app.worker.runner import Worker
from tests.test_agent import _override_llm
from tests.test_household import _owner
from tests.test_weather_agent import _DUBAI
from tests.test_weather_research import _open_meteo
from tests.test_worker import _make_due


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


async def _summaries(me) -> list[dict]:
    feed = (await me.get(me.h("/notifications"))).json()["items"]
    return [n for n in feed if n["kind"] == "daily_summary"]


async def test_the_daily_check_adds_one_summary_with_the_brief_and_the_weather(client: AsyncClient, maker) -> None:
    me = await _owner(client, "na1@example.com")
    weather.set_transport(_open_meteo([], place=_DUBAI))
    await _make_due(maker, me.hid)
    await Worker(maker).run_once()
    [summary] = await _summaries(me)
    brief = (await me.get("/api/v1/compliance/briefing")).json()["sentence"]
    assert summary["title"] == "Today's summary" and summary["severity"] == "high"  # the demo family has alerts
    assert summary["body"] == f"{brief} Dubai today: light rain, 8° / 3°."
    assert summary["link"] == "/"

    # Again the same day (schedule and a document change): still one.
    await _make_due(maker, me.hid)
    await Worker(maker).run_once()
    assert len(await _summaries(me)) == 1


async def test_the_summary_leaves_the_weather_out_when_open_meteo_fails(client: AsyncClient, maker) -> None:
    me = await _owner(client, "na2@example.com")
    # The autouse fixture refuses every request, as a failing service would.
    await _make_due(maker, me.hid)
    await Worker(maker).run_once()
    [summary] = await _summaries(me)
    assert summary["body"] == (await me.get("/api/v1/compliance/briefing")).json()["sentence"]
    assert "today:" not in summary["body"]


async def _ctx(client: AsyncClient, db_session, me) -> ToolContext:
    device = await db_session.get(Device, uuid.UUID(me.device_id))
    return ToolContext(user_id=device.user_id, device_id=device.id)


async def test_notifications_list_reads_the_own_feed_newest_first(client: AsyncClient, maker, db_session) -> None:
    me = await _owner(client, "na3@example.com")
    other = await _owner(client, "na4@example.com")
    await _make_due(maker, me.hid)
    await _make_due(maker, other.hid)
    await Worker(maker).run_once()
    feed = (await me.get(me.h("/notifications"))).json()

    registry = build_default_registry()
    ctx = await _ctx(client, db_session, me)
    result = await registry.invoke("notifications_list", {}, ctx, db_session)
    assert result.ok and result.data["unread"] == feed["unread"] > 0
    assert result.data["shown"] == min(10, feed["unread"])
    assert [i["title"] for i in result.data["items"]] == [n["title"] for n in feed["items"]][:10]
    assert all(i["read"] is False for i in result.data["items"])
    assert result.spoken_hint == f"You have {feed['unread']} unread notifications."

    # Reading marks nothing read.
    assert (await me.get(me.h("/notifications"))).json()["unread"] == feed["unread"]

    # Only this person's own feed: the other owner has as many again, and none are counted here.
    assert (await other.get(other.h("/notifications"))).json()["unread"] == feed["unread"]


async def test_read_notifications_show_only_when_asked(client: AsyncClient, maker, db_session) -> None:
    from tests.test_api_contract import send

    me = await _owner(client, "na5@example.com")
    await _make_due(maker, me.hid)
    await Worker(maker).run_once()
    assert (await send(me, "POST", me.h("/notifications/read-all"))).status_code == 200
    registry = build_default_registry()
    ctx = await _ctx(client, db_session, me)
    unread = await registry.invoke("notifications_list", {}, ctx, db_session)
    assert unread.ok and unread.data["items"] == [] and unread.spoken_hint == "You have no unread notifications."
    everything = await registry.invoke("notifications_list", {"unread_only": False}, ctx, db_session)
    assert everything.data["shown"] > 0 and all(i["read"] for i in everything.data["items"])


async def test_without_a_household_there_is_no_feed(db_session) -> None:
    result = await build_default_registry().invoke(
        "notifications_list", {}, ToolContext(user_id=uuid.uuid4(), device_id=uuid.uuid4()), db_session)
    assert not result.ok and result.data["error"] == "no_household"


def test_notifications_list_is_read_only_and_kept_from_mcp() -> None:
    spec = build_default_registry().get("notifications_list")
    assert spec.risk_level == 0 and spec.agent == "notifier" and spec.exposed_to_model
    assert "notifications_list" not in _EXPOSED


async def test_an_agent_turn_runs_the_notification_agent(client: AsyncClient, maker) -> None:
    me = await _owner(client, "na6@example.com")
    await _make_due(maker, me.hid)
    await Worker(maker).run_once()
    _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="n1", name="notifications_list", args={})]),
        LLMResponse(text="You have a few unread alerts; the newest is today's summary.", tool_calls=[]),
    ])
    turn = await me.send("POST", me.h("/agent/messages"), {"text": "What are my notifications?"})
    assert turn.status_code == 200, turn.text
    steps = [s for s in turn.json()["trace"] if s["kind"] == "tool_result"]
    assert steps[0]["agent"] == "notifier" and steps[0]["title"] == "notifications_list: ok"
