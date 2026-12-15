"""W28 (ADR 0028): the household list the app starts from, the document-save
alias, and rate limits with RateLimit-* headers (§14.7). Synthetic data only."""

import pytest
from httpx import AsyncClient

from app.core import rate_limit
from app.core.config import Settings
from app.core.rate_limit import SlidingWindow
from app.providers.llm import LLMResponse
from tests.test_agent import _override_llm
from tests.test_api_contract import assert_problem, send
from tests.test_household import _owner
from tests.test_invitations import _account
from tests.test_memberships import _join


@pytest.fixture(autouse=True)
def _clean_rate_limits():
    rate_limit.reset_rate_limits()
    yield
    rate_limit.reset_rate_limits()


def _limits(monkeypatch, **values) -> None:
    monkeypatch.setattr(rate_limit, "get_settings", lambda: Settings(_env_file=None, **values))


def _headers(resp) -> tuple[int, int, int]:
    return (int(resp.headers["ratelimit-limit"]), int(resp.headers["ratelimit-remaining"]),
            int(resp.headers["ratelimit-reset"]))


def test_a_sliding_window() -> None:
    w = SlidingWindow(60)
    assert w.hit("d", 2, now=100.0) == (True, rate_limit.Window(2, 1, 61))
    assert w.hit("d", 2, now=130.0) == (True, rate_limit.Window(2, 0, 31))
    allowed, window = w.hit("d", 2, now=150.0)
    assert not allowed and window.remaining == 0 and window.reset == 11  # the first request leaves at 160
    assert w.hit("d", 2, now=160.0)[0]  # ...and then there is room again
    assert w.hit("other", 2, now=160.0)[1].remaining == 1  # each key has its own window


async def test_households_list_the_accounts_memberships(client: AsyncClient, db_session) -> None:
    owner = await _owner(client, "hh1@example.com")
    [mine] = (await owner.get("/api/v1/households")).json()
    assert mine["id"] == owner.hid and mine["role"] == "owner" and mine["primary"] is True
    assert mine["synthetic"] is True and mine["name"]

    nobody = await _account(client, "hh2@example.com")
    assert (await nobody.get("/api/v1/households")).json() == []

    adult = await _owner(client, "hh3@example.com")
    own = adult.hid
    await _join(db_session, owner, adult, "adult", "Lina Haddad")
    listed = (await adult.get("/api/v1/households")).json()
    assert [(h["id"], h["role"], h["primary"]) for h in listed] == [(own, "owner", True), (owner.hid, "adult", False)]
    assert listed[1]["member_id"] and listed[1]["name"] == mine["name"]


async def test_saving_a_document_on_the_household_path(client: AsyncClient) -> None:
    me = await _owner(client, "hh4@example.com")
    lina = next(m for m in (await me.get(me.h("/members"))).json() if m["full_name"] == "Lina Haddad")
    body = {"member_id": lina["id"], "doc_type": "passport", "number": "SYN-HH-0001", "expiry_date": "2031-03-01"}
    saved = await me.send("POST", me.h("/documents"), body)
    assert saved.status_code == 200, saved.text
    doc = (await me.get(me.h(f"/documents/{saved.json()['document_id']}"))).json()
    assert doc["number"] == "SYN-HH-0001" and doc["member_id"] == lina["id"]
    other = await _owner(client, "hh5@example.com")
    assert (await other.send("POST", f"/api/v1/households/{me.hid}/documents", body)).status_code == 404
    unsigned = await client.post(me.h("/documents"), json=body, headers=me.auth)
    assert unsigned.status_code == 401


async def test_the_ai_cap_reports_its_headers(client: AsyncClient, monkeypatch) -> None:
    me = await _owner(client, "hh6@example.com")
    _limits(monkeypatch, ai_requests_per_hour=2)
    _override_llm([LLMResponse(text="Hi.", tool_calls=[])] * 3)
    first = await send(me, "POST", me.h("/agent/messages"), {"text": "hello"})
    assert first.status_code == 200, first.text
    limit, remaining, reset = _headers(first)
    assert (limit, remaining) == (2, 1) and 1 <= reset <= 3601  # the AI cap is the tighter of the two limits
    assert _headers(await send(me, "POST", me.h("/agent/messages"), {"text": "again"}))[1] == 0
    refused = await send(me, "POST", me.h("/agent/messages"), {"text": "and again"})
    assert_problem(refused, 429, "rate_limited")
    assert _headers(refused)[:2] == (2, 0) and 1 <= int(refused.headers["retry-after"]) <= 3601


async def test_signed_writes_are_limited_per_device(client: AsyncClient, monkeypatch) -> None:
    me = await _owner(client, "hh7@example.com")
    rate_limit.reset_rate_limits()  # loading the demo family was a signed write too
    _limits(monkeypatch, signed_writes_per_minute=3)
    path = "/api/v1/me/notification-preferences"
    # A request whose signature fails is not counted.
    bad = await client.patch(path, json={"digest": {"enabled": True}},
                             headers={**me.auth, "X-Spidy-Device": me.device_id, "X-Spidy-Timestamp": "1",
                                      "X-Spidy-Nonce": "n" * 20, "X-Spidy-Signature": "AAAA"})
    assert bad.status_code == 401 and "ratelimit-limit" not in bad.headers
    for left in (2, 1, 0):
        ok = await me.send("PATCH", path, {"digest": {"enabled": True}})
        assert ok.status_code == 200 and _headers(ok)[:2] == (3, left), ok.text
    refused = await me.send("PATCH", path, {"digest": {"enabled": False}})
    body = assert_problem(refused, 429, "rate_limited")
    assert "3 a minute" in body["detail"] and int(refused.headers["retry-after"]) >= 1
    assert (await me.get(path)).json()["digest"]["enabled"] is True  # the refused change did not happen
    assert "ratelimit-limit" not in (await me.get(path)).headers  # reads are not counted

    other = await _owner(client, "hh8@example.com")  # another device has its own allowance
    assert (await other.send("PATCH", path, {"digest": {"enabled": True}})).status_code == 200
