"""The Model Gateway's meter and the monthly AI allowance (W26, ADR 0030;
§7.5, §21.3). Synthetic data only; the model is a scripted fake."""

import base64
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.models.usage import AiSpend, UsageRecord
from app.main import app
from app.providers import gateway
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse, ToolCall
from tests.test_agent import _override_llm, _post_signed, _signup_login_and_register_device
from tests.test_api_contract import assert_problem
from tests.test_household import _owner
from tests.test_memberships import _join

LITE = "gemini-3.5-flash-lite"
IMAGE = base64.b64encode(b"\xff\xd8synthetic-jpeg-bytes").decode()


def _used(model: str = LITE, tokens_in: int = 1200, tokens_out: int = 300) -> dict:
    return {"model": model, "prompt_tokens": tokens_in, "output_tokens": tokens_out, "total_tokens": tokens_in + tokens_out}


def _allow(monkeypatch, **values) -> None:
    monkeypatch.setattr(gateway, "get_settings", lambda: Settings(_env_file=None, **values))


class _Vision:
    def __init__(self, usage: dict | None = None):
        self.usage = usage

    async def extract_json_with_usage(self, **kwargs):
        return {"doc_type": "passport", "full_name": "Adam Haddad", "readable": True, "quality_issues": [],
                "confidence": 0.95, "expiry_date": "2028-03-01"}, self.usage


def test_list_prices_and_cost() -> None:
    assert gateway.cost_usd(LITE, 1000, 500, date(2026, 12, 10)) == (Decimal("0.001550"), True)
    # A price that changes on a date (gemini-3.8-flash, 1 Jan 2027).
    assert gateway.price_for("gemini-3.8-flash", date(2026, 12, 31))[:2] == (Decimal("0.75"), Decimal("3.75"))
    assert gateway.price_for("gemini-3.8-flash", date(2027, 1, 1))[:2] == (Decimal("1.50"), Decimal("7.50"))
    # An unlisted model is charged at the highest listed prices, and marked.
    assert gateway.cost_usd("some-new-model", 1_000_000, 0, date(2026, 12, 10)) == (Decimal("2.000000"), False)


def test_the_month_is_the_uae_calendar_month() -> None:
    late_utc = datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc)  # 01:00 on 1 Jan in Dubai
    start, first, renews = gateway.month_of(late_utc)
    assert (first, renews) == (date(2027, 1, 1), date(2027, 2, 1))
    assert start == datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc)


async def test_an_agent_turn_is_one_action_however_many_model_calls(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "gw1@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="datetime_now", args={})],
                               usage=_used()),
                   LLMResponse(text="It is morning.", tool_calls=[], usage=_used(tokens_in=1500, tokens_out=100))])
    turn = await me.send("POST", me.h("/agent/messages"), {"text": "what time is it"})
    assert turn.status_code == 200, turn.text
    rows = (await db_session.scalars(select(UsageRecord).order_by(UsageRecord.tokens_in))).all()
    assert len(rows) == 2 and {r.execution_id for r in rows} == {uuid.UUID(turn.json()["run_id"])}
    assert {(r.kind, r.model_id, str(r.tenant_id), r.price_known) for r in rows} == {("agent_turn", LITE, me.hid, True)}
    assert rows[0].cost_usd == Decimal("0.001110")  # (1200 x 0.30 + 300 x 2.50) / 1M

    used = (await me.get(me.h("/usage"))).json()
    assert used["ai_actions"] == 1 and used["agent_turns"] == 1 and used["document_reads"] == 0
    assert (used["tokens_in"], used["tokens_out"]) == (2700, 400)
    assert used["cost_usd"] == "0.001810"
    assert used["limits"] == {"ai_actions": 600, "cost_usd": "5.00"} and used["exhausted"] is None
    assert used["period"]["time_zone"] == "Asia/Dubai"


async def test_a_document_read_is_metered(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "gw2@example.com")
    app.dependency_overrides[get_llm_provider] = lambda: _Vision(_used(tokens_in=2000, tokens_out=200))
    read = await me.send("POST", me.h("/documents/extract"), {"image_base64": IMAGE})
    assert read.status_code == 200, read.text
    [row] = (await db_session.scalars(select(UsageRecord))).all()
    assert (row.kind, row.tokens_in, row.tokens_out) == ("document_read", 2000, 200)
    assert (await me.get(me.h("/usage"))).json()["document_reads"] == 1

    class _NoUsage:  # a provider that reports nothing is still one action
        async def extract_json(self, **kwargs):
            return {"doc_type": "passport", "readable": True, "quality_issues": [], "confidence": 0.9,
                    "expiry_date": "2028-03-01"}

    app.dependency_overrides[get_llm_provider] = lambda: _NoUsage()
    assert (await me.send("POST", me.h("/documents/extract"), {"image_base64": IMAGE})).status_code == 200
    assert (await me.get(me.h("/usage"))).json()["document_reads"] == 2


async def test_past_the_allowance_ai_actions_are_refused_until_it_renews(client: AsyncClient, monkeypatch) -> None:
    _allow(monkeypatch, ai_monthly_actions=2)
    me = await _owner(client, "gw3@example.com")
    _override_llm([LLMResponse(text="One.", tool_calls=[], usage=_used()),
                   LLMResponse(text="Two.", tool_calls=[], usage=_used())])
    for text in ("first", "second"):
        assert (await me.send("POST", me.h("/agent/messages"), {"text": text})).status_code == 200
    refused = await me.send("POST", me.h("/agent/messages"), {"text": "third"})
    body = assert_problem(refused, 429, "quota_exceeded")
    assert "600" not in body["detail"] and "2 AI actions" in body["detail"]
    renews = date.fromisoformat(body["renews_on"])
    assert renews.day == 1 and body["limit"] == "actions" and int(refused.headers["Retry-After"]) > 0
    app.dependency_overrides[get_llm_provider] = lambda: _Vision(_used())
    assert_problem(await me.send("POST", me.h("/documents/extract"), {"image_base64": IMAGE}), 429, "quota_exceeded")

    # Viewing is never limited (§21.3), and the usage says why.
    assert (await me.get(me.h("/overview"))).status_code == 200
    used = (await me.get(me.h("/usage"))).json()
    assert used["ai_actions"] == 2 and used["exhausted"] == "actions" and used["period"]["renews_on"] == str(renews)


async def test_the_budget_caps_model_cost(client: AsyncClient, monkeypatch) -> None:
    _allow(monkeypatch, ai_monthly_budget_usd=0.01)
    me = await _owner(client, "gw4@example.com")
    _override_llm([LLMResponse(text="Costly.", tool_calls=[], usage=_used(tokens_in=10_000, tokens_out=5_000))])
    assert (await me.send("POST", me.h("/agent/messages"), {"text": "plan my week"})).status_code == 200
    body = assert_problem(await me.send("POST", me.h("/agent/messages"), {"text": "again"}), 429, "quota_exceeded")
    assert body["limit"] == "budget" and "AI budget" in body["detail"]


async def test_last_months_use_does_not_count(client: AsyncClient, db_session, monkeypatch) -> None:
    _allow(monkeypatch, ai_monthly_actions=1)
    me = await _owner(client, "gw5@example.com")
    from tests.test_memberships import _user_id
    user_id = await _user_id(db_session, me)
    start, _, _ = gateway.month_of(datetime.now(timezone.utc))
    db_session.add(UsageRecord(tenant_id=uuid.UUID(me.hid), user_id=user_id, execution_id=uuid.uuid4(),
                               kind="agent_turn", model_id=LITE, tokens_in=1, tokens_out=1, cost_usd=Decimal("0"),
                               price_known=True, latency_ms=1, occurred_at=start - timedelta(seconds=1)))
    await db_session.commit()
    assert (await me.get(me.h("/usage"))).json()["ai_actions"] == 0
    _override_llm([LLMResponse(text="Fine.", tool_calls=[], usage=_used())])
    assert (await me.send("POST", me.h("/agent/messages"), {"text": "hello"})).status_code == 200


async def test_before_a_household_the_account_has_its_own_allowance(client: AsyncClient, db_session) -> None:
    token, key, device_id = await _signup_login_and_register_device(client, "gw6@example.com")
    _override_llm([LLMResponse(text="Hello.", tool_calls=[], usage=_used())])
    said = await _post_signed(client, "/api/v1/agent/message", key, device_id, token, {"text": "hi"})
    assert said.status_code == 200
    [row] = (await db_session.scalars(select(UsageRecord))).all()
    assert row.tenant_id is None
    mine = await gateway.allowance(db_session, row.user_id, None)
    assert mine.ai_actions == 1
    assert (await gateway.allowance(db_session, uuid.uuid4(), None)).ai_actions == 0  # nobody else's


async def test_only_the_owner_sees_the_households_usage(client: AsyncClient, db_session) -> None:
    owner = await _owner(client, "gw7@example.com")
    other = await _owner(client, "gw8@example.com")
    assert (await other.get(owner.h("/usage"))).status_code == 404
    await _join(db_session, owner, other, "adult", "Lina Haddad")
    assert (await other.get(owner.h("/usage"))).status_code == 403


@pytest.mark.parametrize("model", [LITE, "unknown"])
async def test_the_meter_marks_unpriced_models(client: AsyncClient, db_session, model) -> None:
    me = await _owner(client, f"gw9-{model}@example.com")
    _override_llm([LLMResponse(text="Hi.", tool_calls=[], usage=_used(model=model))])
    assert (await me.send("POST", me.h("/agent/messages"), {"text": "hi"})).status_code == 200
    [row] = (await db_session.scalars(select(UsageRecord))).all()
    assert row.price_known is (model == LITE)


async def test_reading_a_reply_aloud_costs_money_but_is_not_another_action(client: AsyncClient, db_session) -> None:
    from tests.test_memberships import _user_id

    me = await _owner(client, "gw10@example.com")
    user_id, now = await _user_id(db_session, me), datetime.now(timezone.utc)
    for kind in ("agent_turn", "speech"):
        db_session.add(UsageRecord(tenant_id=uuid.UUID(me.hid), user_id=user_id, execution_id=uuid.uuid4(), kind=kind,
                                   model_id=LITE, tokens_in=1, tokens_out=1, cost_usd=Decimal("0.004"),
                                   price_known=True, latency_ms=1, occurred_at=now))
    await db_session.commit()
    used = (await me.get(me.h("/usage"))).json()
    assert used["ai_actions"] == 1 and used["cost_usd"] == "0.008000"


async def test_the_daily_budget_caps_everyone_together(client: AsyncClient, db_session, monkeypatch) -> None:
    _allow(monkeypatch, ai_daily_budget_usd=0.01)
    first, second = await _owner(client, "gw11@example.com"), await _owner(client, "gw12@example.com")
    _override_llm([LLMResponse(text="Costly.", tool_calls=[], usage=_used(tokens_in=10_000, tokens_out=5_000)),
                   LLMResponse(text="A new day.", tool_calls=[], usage=_used())])
    assert (await first.send("POST", first.h("/agent/messages"), {"text": "plan my week"})).status_code == 200
    refused = await second.send("POST", second.h("/agent/messages"), {"text": "hello"})
    body = assert_problem(refused, 429, "daily_budget_reached")
    assert "midnight" in body["detail"] and 0 < int(refused.headers["Retry-After"]) <= 86_400
    assert (await second.get(second.h("/overview"))).status_code == 200  # the rest of the app still works

    # Yesterday's cost does not count today.
    [spent] = (await db_session.scalars(select(AiSpend))).all()
    assert spent.cost_usd == Decimal("0.015500")
    spent.day -= timedelta(days=1)
    await db_session.commit()
    assert (await second.send("POST", second.h("/agent/messages"), {"text": "hello"})).status_code == 200


async def test_without_a_daily_budget_nothing_extra_is_kept(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "gw13@example.com")
    _override_llm([LLMResponse(text="Hi.", tool_calls=[], usage=_used())])
    assert (await me.send("POST", me.h("/agent/messages"), {"text": "hi"})).status_code == 200
    assert (await db_session.scalars(select(AiSpend))).all() == []
