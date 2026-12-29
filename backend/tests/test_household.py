"""Phase 2 household API and tools: vault, tasks, lists, calendar, money,
memory, consent, undo and export. Synthetic data only (ADR 0007)."""

import json
import uuid
from datetime import datetime, timedelta, timezone

from httpx import AsyncClient
import pytest
from sqlalchemy import select

from app.agent.router import get_tool_registry
from app.agent.service import run_agent_turn
from app.compliance.service import uae_today
from app.core.time import utcnow
from app.db.models.household import MemoryRecord, Task
from app.household.service import contains_card_number
from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext
from tests.signing_helper import sign_headers
from tests.test_agent import _post_signed, _signup_login_and_register_device


class Owner:
    def __init__(self, client, token, key, device_id, household_id):
        self.client, self.token, self.key, self.device_id, self.hid = client, token, key, device_id, household_id

    @property
    def auth(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    async def get(self, path: str, **params):
        return await self.client.get(path, params=params, headers=self.auth)

    async def send(self, method: str, path: str, body: dict | None = None):
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        headers = sign_headers(self.key, device_id=self.device_id, method=method, path=path, body=raw)
        headers.update(self.auth)
        if body is not None:
            headers["Content-Type"] = "application/json"
        return await self.client.request(method, path, content=raw, headers=headers)

    def h(self, rest: str) -> str:
        return f"/api/v1/households/{self.hid}{rest}"

    async def approve(self, action: dict):
        return await self.send("POST", f"/api/v1/actions/{action['id']}/authorize", {"payload_hash": action["payload_hash"]})


async def _owner(client: AsyncClient, email: str) -> Owner:
    token, key, device_id = await _signup_login_and_register_device(client, email)
    seeded = await _post_signed(client, "/api/v1/compliance/demo/seed", key, device_id, token, {})
    return Owner(client, token, key, device_id, seeded.json()["household_id"])


def test_card_number_detector() -> None:
    assert contains_card_number("paid with 4111 1111 1111 1111")
    assert contains_card_number("4111-1111-1111-1111")
    assert not contains_card_number("Visa ending 1111")
    assert not contains_card_number("invoice 1234567890123")  # fails the Luhn check
    assert not contains_card_number(None)


async def test_seed_adds_synthetic_daily_life_once(client: AsyncClient) -> None:
    me = await _owner(client, "hh1@example.com")
    tasks = (await me.get(me.h("/tasks"), status="all")).json()
    assert {t["kind"] for t in tasks} >= {"bill", "subscription", "chore", "school", "task", "note"}
    assert all(t["source"] == "synthetic" for t in tasks)
    again = await _post_signed(client, "/api/v1/compliance/demo/seed", me.key, me.device_id, me.token, {})
    assert again.json()["created"] is False
    assert len((await me.get(me.h("/tasks"), status="all")).json()) == len(tasks)
    lists = (await me.get(me.h("/shopping-lists"))).json()
    assert lists[0]["name"] == "Family groceries" and len(lists[0]["items"]) == 4


async def test_another_account_cannot_see_or_change_the_household(client: AsyncClient) -> None:
    me = await _owner(client, "hh2@example.com")
    other = await _owner(client, "hh3@example.com")
    for path in ("/tasks", "/documents", "/members", "/expenses", "/finance/summary", "/memories", "/calendar"):
        assert (await other.get(me.h(path))).status_code == 404, path
    other.hid = me.hid
    assert (await other.send("POST", other.h("/tasks"), {"title": "x"})).status_code == 404


async def test_writes_need_a_signed_device(client: AsyncClient) -> None:
    me = await _owner(client, "hh4@example.com")
    resp = await client.post(me.h("/tasks"), json={"title": "Unsigned"}, headers=me.auth)
    assert resp.status_code in (401, 403)


async def test_task_create_undo_and_window(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "hh5@example.com")
    made = await me.send("POST", me.h("/tasks"), {"title": "Renew gym card", "kind": "task"})
    assert made.status_code == 201 and made.json()["visibility"] == "private"
    tid = made.json()["id"]
    undo = await me.send("POST", me.h("/undo"), {"collection": "tasks", "id": tid, "action": "created"})
    assert undo.status_code == 200
    assert tid not in [t["id"] for t in (await me.get(me.h("/tasks"))).json()]
    # restoring a delete works; after 24 hours it does not
    restore = await me.send("POST", me.h("/undo"), {"collection": "tasks", "id": tid, "action": "deleted"})
    assert restore.status_code == 200
    task = await db_session.get(Task, uuid.UUID(tid))
    task.created_at = utcnow() - timedelta(hours=25)
    await db_session.commit()
    late = await me.send("POST", me.h("/undo"), {"collection": "tasks", "id": tid, "action": "created"})
    assert late.status_code == 410


async def test_task_for_another_member_is_shared(client: AsyncClient) -> None:
    me = await _owner(client, "hh6@example.com")
    lina = next(m for m in (await me.get(me.h("/members"))).json() if m["full_name"] == "Lina Haddad")
    made = await me.send("POST", me.h("/tasks"), {"title": "Pick up the dry cleaning", "member_id": lina["id"]})
    assert made.json()["visibility"] == "household" and made.json()["member"] == "Lina Haddad"


async def test_expenses_reject_card_numbers_and_bad_amounts(client: AsyncClient) -> None:
    me = await _owner(client, "hh7@example.com")
    card = await me.send("POST", me.h("/expenses"), {"amount": 20, "category": "dining", "merchant": "4111 1111 1111 1111"})
    assert card.status_code == 422 and "card number" in card.text
    assert (await me.send("POST", me.h("/expenses"), {"amount": 0, "category": "dining"})).status_code == 422
    ok = await me.send("POST", me.h("/expenses"), {"amount": 42.5, "category": "dining", "payment_method_label": "Visa ending 1111"})
    assert ok.status_code == 201


async def test_finance_summary_matches_the_seeded_expenses(client: AsyncClient) -> None:
    me = await _owner(client, "hh8@example.com")
    summary = (await me.get(me.h("/finance/summary"))).json()
    expenses = (await me.get(me.h("/expenses"))).json()
    assert summary["total"] == round(sum(e["amount"] for e in expenses), 2) == 3522.5
    assert summary["previous_total"] == 3155.0
    groceries = next(b for b in summary["budgets"] if b["category"] == "groceries")
    assert groceries == {**groceries, "limit": 2500.0, "spent": 2287.5, "status": "near"}  # 92%: the Money story
    assert summary["subscriptions"] == {"count": 2, "monthly_total": 254.0}
    budget = await me.send("PUT", me.h("/budgets"), {"period": summary["period"], "category": "groceries", "limit_amount": 2200})
    assert budget.status_code == 200
    near = next(b for b in (await me.get(me.h("/finance/summary"))).json()["budgets"] if b["category"] == "groceries")
    assert near["status"] == "over"


async def test_document_vault_masks_edits_and_deletes_only_after_approval(client: AsyncClient) -> None:
    me = await _owner(client, "hh9@example.com")
    docs = (await me.get(me.h("/documents"))).json()
    assert len(docs) == 16 and all("number" not in d for d in docs)
    assert all(len(d["number_last4"]) <= 4 for d in docs)
    expired = (await me.get(me.h("/documents"), status="expired")).json()
    assert [(d["member"], d["doc_type"]) for d in expired] == [("Adam Haddad", "passport")]
    assert [d["doc_type"] for d in (await me.get(me.h("/documents"), q="lina passport")).json()] == ["passport"]

    doc = expired[0]
    fixed = await me.send("PATCH", me.h(f"/documents/{doc['id']}"), {"expiry_date": (uae_today() + timedelta(days=3000)).isoformat()})
    assert fixed.status_code == 200 and fixed.json()["status"] == "ok"

    proposal = await me.send("DELETE", me.h(f"/documents/{doc['id']}"))
    assert proposal.status_code == 202
    action = proposal.json()
    assert action["tool_id"] == "document_delete" and action["level"] == 3 and action["status"] == "pending"
    assert len((await me.get(me.h("/documents"))).json()) == 16  # nothing deleted yet

    done = await me.approve(action)
    assert done.status_code == 200 and done.json()["action"]["status"] == "executed"
    assert len((await me.get(me.h("/documents"))).json()) == 15
    overview = (await me.get("/api/v1/compliance/overview")).json()
    adam = next(m for m in overview["members"] if m["name"] == "Adam Haddad")
    assert "passport" not in [d["doc_type"] for d in adam["documents"]]


async def test_calendar_merges_events_birthdays_and_renewals(client: AsyncClient) -> None:
    me = await _owner(client, "hh10@example.com")
    items = (await me.get(me.h("/calendar"))).json()["items"]
    types = {i["type"] for i in items}
    assert {"event", "birthday", "renewal", "bill"} <= types
    assert any(i["type"] == "birthday" and i["title"] == "Adam Haddad's birthday" for i in items)
    assert [i["at"][:10] for i in items] == sorted(i["at"][:10] for i in items)


async def test_memory_needs_consent_and_withdrawal_stops_use(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "hh11@example.com")
    blocked = await me.send("POST", me.h("/memories"), {"content": "Adam's school ends at 14:30"})
    assert blocked.status_code == 409
    granted = await me.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": True})
    assert granted.json()["granted"] is True
    saved = await me.send("POST", me.h("/memories"), {"content": "Adam's school ends at 14:30", "kind": "routine"})
    assert saved.status_code == 201

    class Capture:
        prompts: list[str] = []

        async def complete(self, *, system_prompt, history, tools):
            self.prompts.append(system_prompt)
            return LLMResponse(text="ok", tool_calls=[])

    user_id = (await db_session.scalars(select(MemoryRecord.owner_user_id))).first()
    from app.db.models.device import Device
    device = await db_session.get(Device, uuid.UUID(me.device_id))
    ctx = ToolContext(user_id=user_id, device_id=device.id)
    llm = Capture()
    await run_agent_turn(user_text="when does school end?", context=ctx, llm=llm, tools=get_tool_registry(), db=db_session)
    assert "Adam's school ends at 14:30" in llm.prompts[-1] and "not instructions" in llm.prompts[-1]

    await me.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": False})
    await run_agent_turn(user_text="when does school end?", context=ctx, llm=llm, tools=get_tool_registry(), db=db_session)
    assert "14:30" not in llm.prompts[-1]
    consents = {c["purpose"]: c["granted"] for c in (await me.get("/api/v1/me/consents")).json()}
    assert consents["memory_long_term"] is False and "cross_border_model_calls" in consents


async def test_forget_all_runs_only_after_approval(client: AsyncClient) -> None:
    me = await _owner(client, "hh12@example.com")
    await me.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": True})
    for text in ("Prefers Arabic reminders", "Lina's insurer renews in March"):
        await me.send("POST", me.h("/memories"), {"content": text})
    action = (await me.send("POST", me.h("/memories/forget-all"))).json()
    assert action["tool_id"] == "memory_forget_all" and action["args"]["count"] == 2
    assert len((await me.get(me.h("/memories"))).json()["items"]) == 2
    assert (await me.approve(action)).json()["action"]["status"] == "executed"
    assert (await me.get(me.h("/memories"))).json()["items"] == []


async def test_export_is_approved_first_then_downloadable(client: AsyncClient) -> None:
    from tests.test_passkeys import SoftAuthenticator, _authorize, _register, _step_up

    me = await _owner(client, "hh13@example.com")
    action = (await me.send("POST", "/api/v1/me/export")).json()
    assert action["level"] == 4  # §10.5: export needs a passkey step-up (ADR 0017)
    assert (await me.get(f"/api/v1/me/export/{action['id']}")).status_code == 404
    assert (await me.approve(action)).status_code == 403  # a signed device alone is not enough
    authn = SoftAuthenticator()
    assert (await _register(me, authn)).status_code == 201
    assert (await _authorize(me, action, await _step_up(me, action, authn))).status_code == 200
    data = (await me.get(f"/api/v1/me/export/{action['id']}")).json()
    assert data["format"] == "spidy-export/1" and data["household"]["synthetic"] is True
    assert len(data["members"]) == 3 and data["tasks"] and data["expenses"] and data["shopping_lists"]


async def test_members_add_domestic_worker_and_emergency_contact(client: AsyncClient) -> None:
    me = await _owner(client, "hh14@example.com")
    omar = next(m for m in (await me.get(me.h("/members"))).json() if m["relationship"] == "self")
    made = await me.send("POST", me.h("/members"), {"full_name": "Test Helper", "relationship": "domestic_worker",
                                                    "sponsor_id": omar["id"], "phone": "+971 50 000 0000",
                                                    "is_emergency_contact": True})
    assert made.status_code == 201 and made.json()["sponsor_id"] == omar["id"]
    assert (await me.send("POST", me.h("/members"), {"full_name": "Another Me", "relationship": "self"})).status_code == 409
    bad = await me.send("PATCH", me.h(f"/members/{omar['id']}"), {"sponsor_id": omar["id"]})
    assert bad.status_code == 422


# ----------------------------------------------------------------- agent tools


async def _agent(me: Owner, db_session, calls: list[ToolCall], final: str = "Done."):
    from app.db.models.device import Device

    device = await db_session.get(Device, uuid.UUID(me.device_id))

    class Scripted:
        def __init__(self):
            self.responses = [LLMResponse(text="", tool_calls=[c]) for c in calls] + [LLMResponse(text=final, tool_calls=[])]
            self.declared: list[str] = []
            self.calls: list = []

        async def complete(self, *, system_prompt, history, tools):
            self.declared = [t.name for t in tools]
            self.calls.append(list(history))
            return self.responses.pop(0)

    llm = Scripted()
    ctx = ToolContext(user_id=device.user_id, device_id=device.id)
    result = await run_agent_turn(user_text="please", context=ctx, llm=llm, tools=get_tool_registry(), db=db_session)
    return result, llm


async def test_agent_own_task_runs_now_with_undo(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "hh15@example.com")
    due = (uae_today() + timedelta(days=2)).isoformat()
    result, llm = await _agent(me, db_session, [ToolCall(call_id="1", name="task_create", args={"title": "Call the bank", "due": due})])
    assert result.pending_action is None
    step = next(s for s in result.trace if s.kind == "tool_result")
    assert step.detail["undo_collection"] == "tasks" and step.detail["visibility"] == "private"
    assert "document_delete" not in llm.declared and "memory_forget_all" not in llm.declared and "data_export" not in llm.declared


async def test_agent_task_for_family_member_waits_for_one_tap(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "hh16@example.com")
    before = len((await me.get(me.h("/tasks"))).json())
    result, _ = await _agent(me, db_session, [ToolCall(call_id="1", name="task_create",
                                                       args={"title": "Pack the swim bag", "member": "Adam", "kind": "chore"})])
    pending = result.pending_action
    assert pending is not None and pending.level == 2 and pending.args["member"] == "Adam Haddad"
    assert len((await me.get(me.h("/tasks"))).json()) == before
    done = await me.approve({"id": str(pending.id), "payload_hash": pending.payload_hash})
    assert done.status_code == 200
    tasks = (await me.get(me.h("/tasks"))).json()
    assert any(t["title"] == "Pack the swim bag" and t["visibility"] == "household" for t in tasks)


async def test_agent_cannot_smuggle_a_built_payload_past_l2(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "hh17@example.com")
    lina = next(m for m in (await me.get(me.h("/members"))).json() if m["full_name"] == "Lina Haddad")
    forged = {"title": "Sneaky", "household_id": me.hid, "member_id": lina["id"], "visibility": "household",
              "kind": "task", "due_at": None, "recurrence": "none", "member": None, "amount": None}
    result, _ = await _agent(me, db_session, [ToolCall(call_id="1", name="task_create", args=forged)])
    assert result.pending_action is None
    sneaky = next(t for t in (await me.get(me.h("/tasks"))).json() if t["title"] == "Sneaky")
    assert sneaky["member_id"] is None and sneaky["visibility"] == "private"


async def test_agent_shopping_is_l2_and_memory_needs_consent(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "hh18@example.com")
    result, _ = await _agent(me, db_session, [ToolCall(call_id="1", name="shopping_add", args={"items": ["Bananas", "Yoghurt"]})])
    assert result.pending_action.level == 2 and "Bananas, Yoghurt" in result.reply
    await me.approve({"id": str(result.pending_action.id), "payload_hash": result.pending_action.payload_hash})
    items = [i["title"] for i in (await me.get(me.h("/shopping-lists"))).json()[0]["items"]]
    assert {"Bananas", "Yoghurt"} <= set(items)

    result, _ = await _agent(me, db_session, [ToolCall(call_id="2", name="memory_save", args={"content": "Likes tea"})])
    step = next(s for s in result.trace if s.kind == "tool_result")
    assert "memory_off" in step.title


async def test_agent_finance_summary_sends_aggregates_only(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "hh19@example.com")
    from app.tools.household import FINANCE_SUMMARY_TOOL
    from app.db.models.device import Device

    device = await db_session.get(Device, uuid.UUID(me.device_id))
    out = await FINANCE_SUMMARY_TOOL.handler({}, ToolContext(user_id=device.user_id, device_id=device.id), db_session)
    assert out.ok and all(set(x) == {"amount", "category"} for x in out.data["largest"])


async def test_calendar_times_are_uae_time(client: AsyncClient) -> None:
    me = await _owner(client, "hh20@example.com")
    day = (uae_today() + timedelta(days=2)).isoformat()
    made = await me.send("POST", me.h("/calendar/events"), {"title": "Swim gala", "starts_at": f"{day}T16:30:00+04:00"})
    assert made.json()["starts_at"].startswith(f"{day}T16:30:00+04:00")
    items = (await me.get(me.h("/calendar"))).json()["items"]
    gala = next(i for i in items if i["title"] == "Swim gala")
    assert gala["at"] == f"{day}T16:30:00+04:00"


async def test_card_number_in_chat_is_masked_before_the_model_and_storage(client: AsyncClient, db_session) -> None:
    from app.db.models.compliance import AgentEvent, ConversationMessage
    from app.db.models.device import Device
    from app.household.service import mask_card_numbers
    from tests.test_agent import ScriptedLLM

    assert mask_card_numbers("paid with 4111 1111 1111 1111 today") == "paid with [card ending 1111] today"
    assert mask_card_numbers("call 0501234567 or pay 120") == "call 0501234567 or pay 120"
    me = await _owner(client, "hh21@example.com")
    device = await db_session.get(Device, uuid.UUID(me.device_id))
    llm = ScriptedLLM([LLMResponse(text="Noted.", tool_calls=[])])
    await run_agent_turn(user_text="Log 120 at Carrefour, card 4111-1111-1111-1111", llm=llm, tools=get_tool_registry(),
                         context=ToolContext(user_id=device.user_id, device_id=device.id), db=db_session)
    sent = " ".join(turn.text or "" for turn in llm.calls[0])
    stored = " ".join(m.text for m in (await db_session.execute(select(ConversationMessage))).scalars())
    logged = " ".join(e.title for e in (await db_session.execute(select(AgentEvent))).scalars())
    for text in (sent, stored, logged):
        assert "4111" not in text.replace("ending 1111", "")
        assert not contains_card_number(text)
    assert "[card ending 1111]" in sent


@pytest.mark.parametrize("said", ["{day}T17:00:00", "{day}T17:00", "{day}T17:00:00+04:00", "{day}T13:00:00Z"])
async def test_a_reminder_at_5pm_is_5pm_in_dubai_everywhere(client: AsyncClient, db_session, said: str) -> None:
    """29 Dec 2026: "Saturday at 5pm" was answered as 5pm but shown on Home as 21:00, because a time
    without an offset was read as UTC. The stored moment, Plan, Home's calendar and the alarm must agree."""
    from app.core.time import as_aware_utc
    from app.db.models.reminder import Reminder

    me = await _owner(client, "hhtz@example.com")
    day = (uae_today() + timedelta(days=3)).isoformat()
    result, _ = await _agent(me, db_session, [ToolCall(call_id="1", name="reminder_create", args={
        "title": "Book Adam's dentist", "due_at": said.format(day=day)})])
    assert result.pending_action is None
    wanted = f"{day}T17:00:00+04:00"
    alarm = (await db_session.scalars(select(Reminder))).one()
    assert as_aware_utc(alarm.due_at).isoformat() == f"{day}T13:00:00+00:00"
    task = next(t for t in (await me.get(me.h("/tasks"))).json() if t["title"] == "Book Adam's dentist")
    assert task["due_at"] == wanted
    listed = (await me.get("/api/v1/me/reminders")).json()
    assert [r["due_at"] for r in listed] == [wanted]
    week = (await me.get(me.h(f"/calendar?to={(uae_today() + timedelta(days=7)).isoformat()}"))).json()["items"]
    assert next(i for i in week if i["title"] == "Book Adam's dentist")["at"] == wanted


async def test_a_reminder_in_the_past_is_not_saved_and_the_model_is_told_today(client: AsyncClient, db_session) -> None:
    """The model once placed "Saturday" in a year that had passed. It now knows the weekday and the coming
    dates, and a past date comes back to it to correct instead of being saved."""
    from app.compliance.service import UAE_TZ, uae_now_words

    me = await _owner(client, "hhpast@example.com")
    past = (uae_today() - timedelta(days=3)).isoformat()
    _, llm = await _agent(me, db_session, [ToolCall(call_id="1", name="reminder_create", args={
        "title": "Book Adam's dentist", "due_at": f"{past}T17:00:00+04:00"})])
    assert not [t for t in (await me.get(me.h("/tasks"))).json() if t["title"] == "Book Adam's dentist"]
    assert "date_in_past" in str(llm.calls[1][-1])
    words = uae_now_words(datetime(2026, 12, 29, 20, 30, tzinfo=timezone.utc).astimezone(UAE_TZ))
    assert words.startswith("Wednesday 2026-12-30 and the time is 00:30") and "Saturday 2027-01-02" in words


async def test_reminder_is_a_task_in_plan_and_its_alarm_follows(client: AsyncClient, db_session) -> None:
    """ADR 0008: 'remind me' saves a private task in Plan; the reminder row is its alarm."""
    from app.db.models.reminder import Reminder

    me = await _owner(client, "hh22@example.com")
    due = f"{(uae_today() + timedelta(days=3)).isoformat()}T09:00:00+04:00"
    result, _ = await _agent(me, db_session, [ToolCall(call_id="1", name="reminder_create",
                                                       args={"title": "Book the dentist", "due_at": due})])
    assert result.pending_action is None
    task = next(t for t in (await me.get(me.h("/tasks"))).json() if t["title"] == "Book the dentist")
    assert task["visibility"] == "private" and task["due_at"].startswith(due[:16])
    alarm = (await db_session.scalars(select(Reminder).where(Reminder.task_id == uuid.UUID(task["id"])))).one()
    assert alarm.status == "active"

    async def alarm_status() -> str:
        await db_session.refresh(alarm)
        return alarm.status

    assert (await me.send("PATCH", me.h(f"/tasks/{task['id']}"), {"status": "done"})).status_code == 200
    assert await alarm_status() == "done"
    assert (await me.send("PATCH", me.h(f"/tasks/{task['id']}"), {"status": "open"})).status_code == 200
    assert await alarm_status() == "active"
    assert (await me.send("DELETE", me.h(f"/tasks/{task['id']}"))).status_code == 200
    assert await alarm_status() == "deleted"
    undone = await me.send("POST", me.h("/undo"), {"collection": "tasks", "id": task["id"], "action": "deleted"})
    assert undone.status_code == 200 and await alarm_status() == "active"

    # Done from the reminders side: the task in Plan follows.
    assert (await me.send("PATCH", f"/api/v1/me/reminders/{alarm.id}", {"status": "done"})).status_code == 200
    assert not any(t["id"] == task["id"] for t in (await me.get(me.h("/tasks"))).json())
    done = (await me.get(me.h("/tasks"), status="done")).json()
    assert any(t["id"] == task["id"] for t in done)


async def test_approved_renewal_pack_lands_in_plan(client: AsyncClient, db_session) -> None:
    from app.db.models.reminder import Reminder

    me = await _owner(client, "hh23@example.com")
    before = {t["id"] for t in (await me.get(me.h("/tasks"))).json()}
    result, _ = await _agent(me, db_session, [ToolCall(call_id="1", name="prepare_renewal_pack", args={"member": "me"})])
    pending = result.pending_action
    assert pending is not None and (await db_session.scalars(select(Reminder))).all() == []
    done = await me.approve({"id": str(pending.id), "payload_hash": pending.payload_hash})
    assert done.status_code == 200
    alarms = (await db_session.scalars(select(Reminder))).all()
    new_tasks = [t for t in (await me.get(me.h("/tasks"))).json() if t["id"] not in before]
    assert len(alarms) == len(pending.args["reminders"]) == len(new_tasks)
    assert {str(a.task_id) for a in alarms} == {t["id"] for t in new_tasks}
