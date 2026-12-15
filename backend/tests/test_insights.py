"""SPIDY learns (ADR 0049): patterns in the person's own records, offered
only with their consent, accepted or dismissed by them. Synthetic data only."""

import uuid
from datetime import date, datetime, time, timedelta

from httpx import AsyncClient
from sqlalchemy import select

from app.compliance.service import UAE_TZ, uae_today
from app.db.models.household import Insight, Task
from app.household import insights as learn
from tests.test_api_contract import assert_problem
from tests.test_household import Owner, _owner


async def _learning(me: Owner, on: bool = True) -> None:
    r = await me.send("PUT", "/api/v1/me/consents/learning", {"granted": on})
    assert r.status_code == 200, r.text


async def _insights(me: Owner) -> dict:
    r = await me.get(me.h("/insights"))
    assert r.status_code == 200, r.text
    return r.json()


def _by_kind(body: dict) -> dict:
    return {i["kind"]: i for i in body["items"]}


async def test_nothing_is_learned_without_consent(client: AsyncClient) -> None:
    me = await _owner(client, "learn-off@example.com")
    consents = {c["purpose"]: c["granted"] for c in (await me.get("/api/v1/me/consents")).json()}
    assert consents["learning"] is False  # off until the person turns it on
    assert await _insights(me) == {"enabled": False, "items": []}


async def test_the_three_patterns_in_the_synthetic_family(client: AsyncClient) -> None:
    me = await _owner(client, "learn-three@example.com")
    await _learning(me)
    found = _by_kind(await _insights(me))
    assert set(found) == {"repeating_bill", "late_payment", "renewal_lead"}
    today = uae_today()

    salik = found["repeating_bill"]
    assert salik["params"]["title"] == "Top up Salik (road tolls)"
    assert len(salik["params"]["dates"]) == 3 and salik["params"]["every_days"] in range(25, 36)
    assert salik["proposal"]["recurrence"] == "monthly" and salik["proposal"]["visibility"] == "private"

    dewa = found["late_payment"]
    assert (dewa["params"]["late"], dewa["params"]["of"], dewa["params"]["avg_days_late"]) == (2, 3, 4)
    assert dewa["proposal"]["title"].startswith("Pay early: Electricity and water bill")
    assert today <= date.fromisoformat(dewa["proposal"]["due"]) < date.fromisoformat(dewa["params"]["due"])

    visa = found["renewal_lead"]
    assert visa["params"]["lead_days"] == 19 and visa["params"]["doc_type"] == "residence_visa"
    assert visa["params"]["members"] == ["Omar Haddad", "Adam Haddad"]  # Lina's visa has months left
    assert visa["proposal"]["visibility"] == "household"
    assert visa["proposal"]["due"] == today.isoformat()  # the earliest visa expires in 26 days: start now
    assert visa["params"]["late_by"] == 7  # 19 + 14 days before an expiry 26 days away: the card says so
    for item in found.values():
        assert item["params"]["strict"] is False and item["status"] == "open"


async def test_accepting_saves_the_task_once(client: AsyncClient) -> None:
    me = await _owner(client, "learn-accept@example.com")
    await _learning(me)
    salik = _by_kind(await _insights(me))["repeating_bill"]
    r = await me.send("POST", me.h(f"/insights/{salik['id']}/accept"))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["level"] == 1 and body["insight"]["status"] == "accepted"
    assert body["task"]["recurrence"] == "monthly" and body["task"]["source"] == "agent"
    titles = [t["title"] for t in (await me.get(me.h("/tasks"))).json()]
    assert titles.count("Top up Salik (road tolls)") == 1
    # Answered once: a second tap does nothing.
    assert_problem(await me.send("POST", me.h(f"/insights/{salik['id']}/accept")), 409, "insight_decided")
    assert "repeating_bill" not in _by_kind(await _insights(me))
    # L1: the person can undo it for 24 hours.
    undo = await me.send("POST", me.h("/undo"), {"collection": "tasks", "id": body["task"]["id"], "action": "created"})
    assert undo.status_code == 200, undo.text
    assert "repeating_bill" not in _by_kind(await _insights(me))  # an answered suggestion is not offered again


async def test_a_household_task_is_level_two(client: AsyncClient) -> None:
    me = await _owner(client, "learn-l2@example.com")
    await _learning(me)
    visa = _by_kind(await _insights(me))["renewal_lead"]
    r = await me.send("POST", me.h(f"/insights/{visa['id']}/accept"))
    assert r.status_code == 201, r.text
    assert r.json()["level"] == 2 and r.json()["task"]["visibility"] == "household"
    assert r.json()["task"]["title"] == "Start the residence visa renewals: Omar, Adam"


async def test_not_now_is_remembered_and_raises_the_bar(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "learn-dismiss@example.com")
    await _learning(me)
    dewa = _by_kind(await _insights(me))["late_payment"]
    r = await me.send("POST", me.h(f"/insights/{dewa['id']}/dismiss"))
    assert r.status_code == 200 and r.json()["insight"]["status"] == "dismissed"
    assert "late_payment" not in _by_kind(await _insights(me))

    # Two "not now" answers of one kind: SPIDY then wants 4 repeats, not 3, before offering a monthly reminder.
    salik = _by_kind(await _insights(me))["repeating_bill"]
    row = await db_session.get(Insight, uuid.UUID(salik["id"]))
    for n in range(2):
        db_session.add(Insight(tenant_id=row.tenant_id, user_id=row.user_id, kind="repeating_bill",
                               key=f"repeating_bill:old {n}", params={}, proposal={}, status="dismissed"))
    await db_session.commit()
    assert "repeating_bill" not in _by_kind(await _insights(me))


async def test_making_the_task_yourself_retires_the_suggestion(client: AsyncClient) -> None:
    me = await _owner(client, "learn-self@example.com")
    await _learning(me)
    assert "repeating_bill" in _by_kind(await _insights(me))
    made = await me.send("POST", me.h("/tasks"), {"title": "Top up Salik (road tolls)", "kind": "bill",
                                                  "recurrence": "monthly"})
    assert made.status_code == 201, made.text
    assert "repeating_bill" not in _by_kind(await _insights(me))


async def test_turning_learning_off_clears_what_waits(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "learn-withdraw@example.com")
    await _learning(me)
    assert len((await _insights(me))["items"]) == 3
    await _learning(me, on=False)
    assert await _insights(me) == {"enabled": False, "items": []}
    left = (await db_session.scalars(select(Insight).where(Insight.status == "open"))).all()
    assert [i for i in left if str(i.tenant_id) == me.hid] == []
    first = (await db_session.scalars(select(Insight).where(Insight.status != "open"))).all()
    assert first == []
    assert_problem(await me.send("POST", me.h(f"/insights/{uuid.uuid4()}/accept")), 409, "learning_off")


async def test_suggestions_are_the_persons_own(client: AsyncClient) -> None:
    a, b = await _owner(client, "learn-a@example.com"), await _owner(client, "learn-b@example.com")
    await _learning(a)
    await _learning(b)
    item = (await _insights(a))["items"][0]
    # B in its own household: not found. B in A's household: not a member.
    assert (await b.send("POST", b.h(f"/insights/{item['id']}/accept"))).status_code == 404
    assert (await b.send("POST", f"/api/v1/households/{a.hid}/insights/{item['id']}/dismiss")).status_code == 404
    unsigned = await client.post(a.h(f"/insights/{item['id']}/accept"), headers=a.auth)
    assert unsigned.status_code in (400, 401, 403)


def _t(kind: str, title: str, *, done: int | None = None, due: int | None = None, status: str = "done",
       recurrence: str = "none") -> Task:
    today = date(2026, 12, 12)

    def at(d: int) -> datetime:
        return datetime.combine(today + timedelta(days=d), time(9), UAE_TZ)

    return Task(id=uuid.uuid4(), tenant_id=uuid.uuid4(), created_by=uuid.uuid4(), kind=kind, title=title,
                status=status, recurrence=recurrence, visibility="private", priority=0,
                due_at=at(due) if due is not None else None, done_at=at(done) if done is not None else None,
                created_at=at(min(x for x in (done, due, 0) if x is not None) - 5))


def test_the_rules_need_a_real_pattern() -> None:
    today = date(2026, 12, 12)
    monthly = [_t("bill", "Gym", done=d) for d in (-90, -60, -30)]
    assert len(learn.repeating_bills(monthly, today, strict=False)) == 1
    assert learn.repeating_bills(monthly, today, strict=True) == []  # 4 needed after two "not now"s
    weekly = [_t("bill", "Gym", done=d) for d in (-21, -14, -7)]
    assert learn.repeating_bills(weekly, today, strict=False) == []  # not monthly
    covered = monthly + [_t("bill", "Gym", due=20, status="open", recurrence="monthly")]
    assert learn.repeating_bills(covered, today, strict=False) == []  # already a reminder

    on_time = [_t("bill", "Rent", due=d, done=d) for d in (-90, -60, -30)] + [_t("bill", "Rent", due=5, status="open")]
    assert learn.late_payments(on_time, today, strict=False) == []
    once_late = [_t("bill", "Rent", due=-90, done=-85), _t("bill", "Rent", due=-60, done=-60),
                 _t("bill", "Rent", due=-30, done=-30), _t("bill", "Rent", due=5, status="open")]
    assert learn.late_payments(once_late, today, strict=False) == []  # 1 of 3 is not a habit
