"""Readiness audit fixes (ADR 0068, 22 Dec 2026): browser security headers, read-back for shared calendar
events and email drafts, the 404 code for unknown addresses, and direct tests for the household tools
that had none (task_list, task_complete, shopping_list, calendar_add, calendar_list, expense_add)."""

import uuid
from datetime import timedelta

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from starlette.responses import PlainTextResponse

from app.actions.verify import verify
from app.compliance.service import uae_today
from app.core import problems
from app.core.security_headers import SecurityHeaders
from app.db.models.device import Device
from app.db.models.household import CalendarEvent, Expense, Task
from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext, build_default_registry
from tests.test_agent import _override_llm
from tests.test_email_agent import DRAFT
from tests.test_household import _owner

# ---------- security headers ----------


async def test_every_response_carries_the_browser_security_headers(client: AsyncClient) -> None:
    for path in ("/health", "/api/v1/no-such-thing"):
        r = await client.get(path)
        csp = r.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in csp and "script-src 'self' blob:" in csp and "object-src 'none'" in csp
        assert "default-src 'self'" in csp and "unsafe-eval" not in csp
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "microphone=(self)" in r.headers["permissions-policy"] and "geolocation=()" in r.headers["permissions-policy"]


async def test_a_header_the_handler_set_is_kept() -> None:
    inner = FastAPI()

    @inner.get("/private")
    async def private() -> PlainTextResponse:
        return PlainTextResponse("x", headers={"Referrer-Policy": "no-referrer"})

    async with AsyncClient(transport=ASGITransport(app=SecurityHeaders(inner)), base_url="http://t") as c:
        r = await c.get("/private")
    assert r.headers.get_list("referrer-policy") == ["no-referrer"]
    assert r.headers["x-frame-options"] == "DENY"


# ---------- 404 code behind the web app mount ----------


async def test_an_unknown_address_is_not_found_but_a_hidden_record_still_looks_missing(tmp_path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>SPIDY</title>", encoding="utf-8")
    site = FastAPI()
    problems.install(site)

    @site.get("/api/v1/things/{thing_id}")
    async def thing(thing_id: str) -> dict:
        raise HTTPException(404, "Thing not found")

    site.mount("/", StaticFiles(directory=tmp_path, html=True), name="web")
    async with AsyncClient(transport=ASGITransport(app=site), base_url="http://t") as c:
        unknown = await c.get("/api/v1/nope")
        hidden = await c.get("/api/v1/things/someone-elses")
    assert unknown.status_code == 404 and unknown.json()["code"] == "not_found"
    assert hidden.status_code == 404 and hidden.json()["code"] == "tenant_forbidden"


# ---------- read-back ----------




async def _ask(me, call: ToolCall, text: str) -> dict:
    _override_llm([LLMResponse(text=None, tool_calls=[call]), LLMResponse(text="Waiting for your OK.", tool_calls=[])])
    r = await me.send("POST", me.h("/agent/messages"), {"text": text})
    assert r.status_code == 200, r.text
    return r.json()["pending_action"]


async def test_an_approved_shared_event_is_read_back(client: AsyncClient) -> None:
    me = await _owner(client, "audit1@example.com")
    start = (uae_today() + timedelta(days=5)).isoformat() + "T18:00"
    action = await _ask(me, ToolCall(call_id="e", name="calendar_add",
                                     args={"title": "School concert", "start": start, "shared": True}),
                        "Add the school concert for the family")
    assert action["tool_id"] == "calendar_add" and action["level"] == 2
    out = (await me.approve(action)).json()
    check = out["action"]["result"]["verification"]
    assert check["status"] == "verified" and "calendar" in check["summary"]


async def test_an_approved_email_draft_is_checked(client: AsyncClient) -> None:
    me = await _owner(client, "audit2@example.com")
    action = await _ask(me, ToolCall(call_id="d", name="email_draft", args=DRAFT), "Write to the school")
    out = (await me.approve(action)).json()
    assert out["action"]["result"]["verification"]["status"] == "verified"


async def test_a_changed_draft_or_a_missing_event_is_reported_unverified(db_session) -> None:
    changed = await verify(db_session, user_id=uuid.uuid4(), tool_id="email_draft", approved=DRAFT,
                           result={"draft": {**DRAFT, "body": "Something else"}})
    assert changed.status == "unverified" and changed.problems == ["body differs"]
    missing = await verify(db_session, user_id=uuid.uuid4(), tool_id="calendar_add",
                           approved={"title": "X", "starts_at": "2027-01-01T10:00:00+04:00", "member_ids": []},
                           result={"event_id": str(uuid.uuid4())})
    assert missing.status == "unverified" and missing.problems == ["event not found"]
    none = await verify(db_session, user_id=uuid.uuid4(), tool_id="shopping_add", approved={}, result={})
    assert none.status == "not_checked"


# ---------- household tools that had no direct test ----------


async def _ctx(me, db_session) -> ToolContext:
    device = await db_session.get(Device, uuid.UUID(me.device_id))
    return ToolContext(user_id=device.user_id, device_id=device.id)


async def test_task_list_and_task_complete(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "audit3@example.com")
    tools, ctx = build_default_registry(), await _ctx(me, db_session)
    listed = await tools.invoke("task_list", {}, ctx, db_session)
    assert listed.ok and listed.data["items"], listed.data
    title = listed.data["items"][0]["title"]
    bills = await tools.invoke("task_list", {"kind": "bill"}, ctx, db_session)
    assert bills.ok and all(i["kind"] == "bill" for i in bills.data["items"])
    nobody = await tools.invoke("task_list", {"member": "Zed Nobody"}, ctx, db_session)
    assert not nobody.ok

    done = await tools.invoke("task_complete", {"title": title}, ctx, db_session)
    assert done.ok and done.data["status"] == "done", done.data
    row = await db_session.get(Task, uuid.UUID(done.data["task_id"]))
    assert row.status == "done" and row.done_at is not None
    assert not (await tools.invoke("task_complete", {"title": "no such item anywhere"}, ctx, db_session)).ok
    assert not (await tools.invoke("task_complete", {"title": ""}, ctx, db_session)).ok


async def test_shopping_list_reads_the_shared_list(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "audit4@example.com")
    out = await build_default_registry().invoke("shopping_list", {}, await _ctx(me, db_session), db_session)
    assert out.ok and out.data["lists"][0]["list"] == "Family groceries" and len(out.data["lists"][0]["items"]) == 4


async def test_calendar_add_for_yourself_runs_now_and_calendar_list_shows_it(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "audit5@example.com")
    tools, ctx = build_default_registry(), await _ctx(me, db_session)
    assert tools.get("calendar_add").effective_level({"title": "x", "start": "2027-01-01T10:00"}) == 1
    start = (uae_today() + timedelta(days=2)).isoformat() + "T09:30"
    added = await tools.invoke("calendar_add", {"title": "Dentist", "start": start}, ctx, db_session)
    assert added.ok and added.data["visibility"] == "private", added.data
    event = await db_session.get(CalendarEvent, uuid.UUID(added.data["event_id"]))
    assert event.title == "Dentist" and event.source == "agent"
    assert not (await tools.invoke("calendar_add", {"title": "", "start": start}, ctx, db_session)).ok

    listed = await tools.invoke("calendar_list", {"days": 7}, ctx, db_session)
    assert listed.ok and any(i["title"] == "Dentist" for i in listed.data["items"]), listed.data
    clamped = await tools.invoke("calendar_list", {"days": "lots"}, ctx, db_session)
    assert clamped.ok and clamped.data["days"] == 7


async def test_expense_add_records_and_refuses_bad_input(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "audit6@example.com")
    tools, ctx = build_default_registry(), await _ctx(me, db_session)
    ok = await tools.invoke("expense_add", {"amount": 42.5, "category": "groceries", "merchant": "Spinneys"}, ctx, db_session)
    assert ok.ok and ok.data["currency"] == "AED" and ok.data["category"] == "groceries", ok.data
    row = (await db_session.scalars(select(Expense).where(Expense.id == uuid.UUID(ok.data["expense_id"])))).one()
    assert float(row.amount) == 42.5 and row.source == "agent"
    other = await tools.invoke("expense_add", {"amount": 10, "category": "yachts"}, ctx, db_session)
    assert other.ok and other.data["category"] == "other"
    for bad, code in (({"amount": 0, "category": "dining"}, "invalid_amount"),
                      ({"amount": 5, "category": "dining", "merchant": "card 4111 1111 1111 1111"}, "card_number_refused"),
                      ({"amount": 5, "category": "dining", "date": (uae_today() + timedelta(days=3)).isoformat()}, "date_in_future"),
                      ({"amount": 5, "category": "dining", "date": "not a date"}, "invalid_date")):
        out = await tools.invoke("expense_add", bad, ctx, db_session)
        assert not out.ok and out.data["error"] == code, (bad, out.data)
