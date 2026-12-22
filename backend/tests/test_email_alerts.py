"""Email alerts (ADR 0067): opt-in, to the person's own verified address. A sample
when switched on, one digest of new notifications, and a generic note when an
approval is waiting; limited per person a day and per server an hour. Mock mailbox
only: nothing here reaches a real one."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.db.models.delivery import AlertEmail
from app.db.models.jobs import Notification
from app.providers.email import MockSender, set_email_sender
from app.worker.runner import Worker
from tests.test_api_contract import assert_problem
from tests.test_delivery import ME, _count, _verified, maker, mailbox  # noqa: F401 - fixtures
from tests.test_email_agent import DRAFT, _draft
from tests.test_household import _owner
from tests.test_worker import _make_due

ALERTS = ME + "/alerts"


async def _switch(me, on: bool) -> dict:
    r = await me.send("PUT", ALERTS, {"on": on})
    assert r.status_code == 200, r.text
    return r.json()


async def _scan(maker, me) -> None:
    await _make_due(maker, me.hid)
    await Worker(maker).run_once()
    await Worker(maker).run_once()  # the alert job the scan queued


def _alerts(box: MockSender) -> list:
    return [m for m in box.outbox if "code" not in m.subject.lower()]


async def test_alerts_need_email_on_and_a_verified_address(client: AsyncClient, mailbox: MockSender) -> None:
    me = await _owner(client, "al0@example.com")
    assert_problem(await me.send("PUT", ALERTS, {"on": True}), 409, "email_not_verified")
    await me.send("PUT", ME, {"address": "omar@example.com"})  # a code is waiting, not verified
    assert_problem(await me.send("PUT", ALERTS, {"on": True}), 409, "email_not_verified")
    set_email_sender(None)
    assert_problem(await me.send("PUT", ALERTS, {"on": True}), 409, "email_off")


async def test_switching_on_emails_a_sample_once_then_only_what_is_new(client: AsyncClient, maker,
                                                                       mailbox: MockSender) -> None:
    me = await _owner(client, "al1@example.com")
    await _scan(maker, me)  # the feed already has the demo family's reminders
    feed = [n["title"] for n in (await me.get(me.h("/notifications"))).json()["items"]]
    assert feed
    await _verified(me, mailbox)
    assert _alerts(mailbox) == []  # nothing before the switch

    on = await _switch(me, True)
    assert on["alerts"] is True and on["sample"] == "mock" and on["alerts_per_day"] == 10
    [sample] = _alerts(mailbox)
    assert sample.to == "omar.haddad@example.com" and sample.subject == "SPIDY email alerts are on"
    assert any(title in sample.text for title in feed)
    assert "can't approve or send anything" in sample.text and "synthetic" not in sample.text
    assert (await me.get(ME)).json()["alerts"] is True

    assert "sample" not in await _switch(me, True)  # already on: no second sample
    await _scan(maker, me)  # the same day again: nothing new, so no digest
    assert len(_alerts(mailbox)) == 1

    off = await _switch(me, False)
    assert off["alerts"] is False and len(_alerts(mailbox)) == 1


async def test_new_notifications_arrive_as_one_digest(client: AsyncClient, maker, mailbox: MockSender) -> None:
    me = await _owner(client, "al2@example.com")
    await _verified(me, mailbox)
    await _switch(me, True)
    [sample] = _alerts(mailbox)
    assert "Nothing new in your notifications." in sample.text  # nothing in the feed yet
    brief = (await me.get("/api/v1/compliance/briefing")).json()["sentence"]
    assert f"Today's brief: {brief}" in sample.text  # but today's brief, as on Home

    await _scan(maker, me)
    [_, digest] = _alerts(mailbox)
    items = (await me.get(me.h("/notifications"))).json()["items"]
    assert digest.subject == f"SPIDY: {len(items)} new alerts"
    assert all(n["title"] in digest.text for n in items)
    assert digest.text.index("Document expired") < digest.text.index("Today's summary")  # most urgent first
    async with maker() as db:
        assert all(n.emailed_at is not None for n in (await db.scalars(select(Notification))).all())
        kinds = sorted((await db.scalars(select(AlertEmail.kind))).all())
    assert kinds == ["digest", "sample"]

    await _scan(maker, me)  # nothing new: no second digest
    assert len(_alerts(mailbox)) == 2


async def test_an_approval_waiting_is_emailed_once_and_names_nothing(client: AsyncClient, maker,
                                                                     mailbox: MockSender) -> None:
    me = await _owner(client, "al3@example.com")
    await _verified(me, mailbox)
    await _switch(me, True)
    action = (await _draft(me))["pending_action"]
    await Worker(maker).run_once()
    note = _alerts(mailbox)[-1]
    assert note.subject == "SPIDY: something is waiting for your approval"
    assert "SPIDY prepared an email draft" in note.text and "Nothing happens until you do" in note.text
    for detail in (DRAFT["subject"], DRAFT["to_address"], "school", "Adam"):
        assert detail not in note.text, detail
    await Worker(maker).run_once()
    assert await _count(maker, AlertEmail, AlertEmail.kind == "approval") == 1

    assert (await me.approve(action)).status_code == 200
    await Worker(maker).run_once()
    # The approved draft is emailed as before (ADR 0065); no second approval note.
    assert await _count(maker, AlertEmail, AlertEmail.kind == "approval") == 1
    assert _alerts(mailbox)[-1].subject.startswith("SPIDY draft:")


async def test_with_alerts_off_nothing_extra_is_emailed(client: AsyncClient, maker, mailbox: MockSender) -> None:
    me = await _owner(client, "al4@example.com")
    await _verified(me, mailbox)
    await _draft(me)
    await _scan(maker, me)
    assert _alerts(mailbox) == [] and await _count(maker, AlertEmail) == 0


async def test_a_new_address_turns_alerts_off(client: AsyncClient, mailbox: MockSender) -> None:
    me = await _owner(client, "al5@example.com")
    await _verified(me, mailbox)
    await _switch(me, True)
    await me.send("PUT", ME, {"address": "someone.else@example.com"})
    state = (await me.get(ME)).json()
    assert state["alerts"] is False and state["verified"] is False


async def test_the_daily_limit_per_person(client: AsyncClient, maker, mailbox: MockSender, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "email_alerts_per_day", 2)
    me = await _owner(client, "al6@example.com")
    await _verified(me, mailbox)
    await _switch(me, True)  # 1
    await _draft(me)
    await Worker(maker).run_once()  # 2: the approval note
    await _draft(me, {**DRAFT, "subject": "Another day off"})
    await _scan(maker, me)  # over the limit: no note, no digest
    assert len(_alerts(mailbox)) == 2
    async with maker() as db:  # the digest waits: its notifications are not marked
        assert any(n.emailed_at is None for n in (await db.scalars(select(Notification))).all())


async def test_the_hourly_limit_for_the_whole_server(client: AsyncClient, maker, mailbox: MockSender,
                                                     monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "email_alerts_per_hour_server", 1)
    a, b = await _owner(client, "al7@example.com"), await _owner(client, "al8@example.com")
    await _verified(a, mailbox, "a@example.com")
    await _verified(b, mailbox, "b@example.com")
    assert (await _switch(a, True))["sample"] == "mock"
    out = await _switch(b, True)
    assert out["alerts"] is True and out["sample"] == "limited"  # on, but the server is at its limit
    await _scan(maker, b)
    assert [m.to for m in _alerts(mailbox)] == ["a@example.com"]

    monkeypatch.setattr(get_settings(), "email_alerts_per_hour_server", 5)
    await _draft(b)  # the next alert job sends the approval note and the digest that waited
    await Worker(maker).run_once()
    assert "b@example.com" in [m.to for m in _alerts(mailbox)]


def test_the_common_email_setting_names_work(monkeypatch) -> None:
    for name in ("SPIDY_SMTP_HOST", "SPIDY_EMAIL_FROM", "SPIDY_SMTP_PORT", "SPIDY_SMTP_SSL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EMAIL_HOST", "smtp.example.com")
    monkeypatch.setenv("EMAIL_PORT", "465")
    monkeypatch.setenv("EMAIL_HOST_USER", "user@example.com")
    monkeypatch.setenv("EMAIL_HOST_PASSWORD", "not-a-real-password")
    monkeypatch.setenv("EMAIL_USE_SSL", "True")
    monkeypatch.setenv("DEFAULT_FROM_EMAIL", "spidy@example.com")
    s = Settings(_env_file=None)
    assert (s.smtp_host, s.smtp_port, s.smtp_username, s.smtp_ssl, s.email_from) == \
        ("smtp.example.com", 465, "user@example.com", True, "spidy@example.com")
    assert s.smtp_password == "not-a-real-password" and s.email_provider == "off"  # still chosen only by SPIDY_
    monkeypatch.setenv("SPIDY_SMTP_HOST", "mail.spidy.example")
    assert Settings(_env_file=None).smtp_host == "mail.spidy.example"  # ours wins
    monkeypatch.delenv("SPIDY_SMTP_HOST")
    monkeypatch.delenv("EMAIL_HOST")
    assert Settings(_env_file=None, smtp_host="x.example").smtp_host == "x.example"  # by name, as tests do
