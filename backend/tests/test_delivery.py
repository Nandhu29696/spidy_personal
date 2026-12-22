"""Email after approval, to the person's own verified address only (ADR 0054).
Synthetic data; email goes only to a mock sender, never to a real mailbox."""

import re
import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, check_deployment
from app.core.time import utcnow
from app.db.models.delivery import Delivery, DeliveryAddress
from app.db.models.jobs import DomainEvent, Notification
from app.providers import email as email_module
from app.providers.email import Email, MockSender, SendFailed, SmtpSender, set_email_sender
from app.providers.llm import LLMResponse, ToolCall
from app.worker.runner import Worker
from tests.test_agent import _override_llm
from tests.test_api_contract import assert_problem
from tests.test_household import _owner

ME = "/api/v1/me/delivery/email"


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture
def mailbox() -> MockSender:
    sender = MockSender()
    set_email_sender(sender)
    return sender


def _code(sender: MockSender) -> str:
    return re.search(r"code is (\d{6})", sender.outbox[-1].text).group(1)


async def _verified(me, mailbox: MockSender, address: str = "omar.haddad@example.com") -> None:
    r = await me.send("PUT", ME, {"address": address})
    assert r.status_code == 200, r.text
    ok = await me.send("POST", ME + "/verify", {"code": _code(mailbox)})
    assert ok.status_code == 200 and ok.json()["verified"] is True, ok.text


async def _pack(me) -> dict:
    _override_llm([LLMResponse(text=None, tool_calls=[ToolCall(call_id="p", name="prepare_renewal_pack",
                                                                args={"member": "me"})])])
    r = await me.send("POST", me.h("/agent/messages"), {"text": "Sort out my renewals"})
    assert r.status_code == 200, r.text
    return r.json()["pending_action"]


async def _count(maker, model, *where) -> int:
    async with maker() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where))


async def test_with_email_off_nothing_can_be_added_or_offered(client: AsyncClient) -> None:
    me = await _owner(client, "mail0@example.com")
    assert (await me.get(ME)).json() == {"available": False, "mock": False, "address": None, "masked": None,
                                         "verified": False, "code_pending": False, "alerts": False,
                                         "alerts_per_day": 10}
    assert_problem(await me.send("PUT", ME, {"address": "omar@example.com"}), 409, "email_off")
    action = await _pack(me)
    assert "email_to" not in action["args"] and "Nothing is sent or paid." in action["spoken_summary"]


async def test_the_whole_way_verify_approve_and_the_worker_emails_once(client: AsyncClient, maker,
                                                                       mailbox: MockSender) -> None:
    me = await _owner(client, "mail1@example.com")
    r = await me.send("PUT", ME, {"address": "Omar.Haddad@Example.COM"})
    assert r.json()["masked"] == "O•••@example.com" and r.json()["code_pending"] and not r.json()["verified"]
    assert mailbox.outbox[0].to == "Omar.Haddad@example.com" and "code" in mailbox.outbox[0].subject.lower()
    async with maker() as db:  # only a hash of the code is kept
        row = await db.scalar(select(DeliveryAddress))
        assert _code(mailbox) not in (row.code_sha256 or "") and len(row.code_sha256) == 64

    wrong = await me.send("POST", ME + "/verify", {"code": "000000" if _code(mailbox) != "000000" else "111111"})
    assert_problem(wrong, 400, "wrong_code")
    assert wrong.json()["tries_left"] == 4
    assert (await me.send("POST", ME + "/verify", {"code": _code(mailbox)})).json()["verified"] is True

    action = await _pack(me)
    assert action["args"]["email_to"]["masked"] == "O•••@example.com"
    assert "emailed to you at O•••@example.com" in action["spoken_summary"]
    assert "nothing goes to anyone else" in action["spoken_summary"]
    assert len(mailbox.outbox) == 1  # nothing is sent before approval

    ok = await me.approve(action)
    assert ok.status_code == 200 and "on its way to O•••@example.com" in ok.text, ok.text
    assert len(mailbox.outbox) == 1  # the request does not send: the worker does

    stats = await Worker(maker).run_once()
    assert stats["done"] >= 1, stats
    pack_mail = mailbox.outbox[1]
    assert pack_mail.to == "Omar.Haddad@example.com" and pack_mail.subject == "SPIDY renewal checklist: Omar Haddad"
    assert "start by" in pack_mail.text and "never pays fees" in pack_mail.text
    assert pack_mail.attachments[0].mime_type == "text/calendar"
    assert pack_mail.attachments[0].content.startswith(b"BEGIN:VCALENDAR")

    async with maker() as db:
        delivery = await db.scalar(select(Delivery))
        assert (delivery.status, delivery.masked_to, delivery.dedupe_key) == ("mock", "O•••@example.com",
                                                                              f"email:{action['id']}")
        note = await db.scalar(select(Notification).where(Notification.kind == "pack_emailed"))
        assert note.title == "Mock: checklist not really sent"

    # A second event or job for the same pack sends nothing more.
    async with maker() as db:
        db.add(DomainEvent(tenant_id=uuid.UUID(me.hid), user_id=row.user_id, aggregate="pending_action",
                           aggregate_id=uuid.UUID(action["id"]), type="renewal_pack.executed", payload={}))
        await db.commit()
    await Worker(maker).run_once()
    assert len(mailbox.outbox) == 2 and await _count(maker, Delivery) == 1


async def test_five_wrong_codes_end_the_code(client: AsyncClient, mailbox: MockSender) -> None:
    me = await _owner(client, "mail2@example.com")
    await me.send("PUT", ME, {"address": "omar@example.com"})
    right = _code(mailbox)
    wrong = "123456" if right != "123456" else "654321"
    for _ in range(5):
        assert_problem(await me.send("POST", ME + "/verify", {"code": wrong}), 400, "wrong_code")
    # Even the right code no longer works: the tries were saved although each was refused.
    assert_problem(await me.send("POST", ME + "/verify", {"code": right}), 410, "code_expired")


async def test_codes_expire_and_are_limited_per_hour(client: AsyncClient, maker, mailbox: MockSender) -> None:
    me = await _owner(client, "mail3@example.com")
    await me.send("PUT", ME, {"address": "omar@example.com"})
    async with maker() as db:
        await db.execute(update(DeliveryAddress).values(code_expires_at=utcnow() - timedelta(minutes=1)))
        await db.commit()
    assert_problem(await me.send("POST", ME + "/verify", {"code": _code(mailbox)}), 410, "code_expired")
    for _ in range(2):
        assert (await me.send("PUT", ME, {"address": "omar@example.com"})).status_code == 200
    assert_problem(await me.send("PUT", ME, {"address": "omar@example.com"}), 429, "too_many_codes")
    assert len(mailbox.outbox) == 3


async def test_bad_addresses_and_a_failing_mailbox(client: AsyncClient) -> None:
    me = await _owner(client, "mail4@example.com")

    class Refusing(MockSender):
        async def send(self, email: Email) -> None:
            raise SendFailed("the mailbox refused the sign-in")

    set_email_sender(Refusing())
    assert_problem(await me.send("PUT", ME, {"address": "not an email"}), 422, "invalid_email")
    failed = await me.send("PUT", ME, {"address": "omar@example.com"})
    assert_problem(failed, 502, "email_failed")
    assert "refused the sign-in" in failed.json()["detail"]


async def test_a_changed_address_must_be_verified_again(client: AsyncClient, mailbox: MockSender) -> None:
    me = await _owner(client, "mail5@example.com")
    await _verified(me, mailbox)
    changed = (await me.send("PUT", ME, {"address": "other@example.com"})).json()
    assert changed["verified"] is False and changed["masked"] == "o•••@example.com"
    action = await _pack(me)
    assert "email_to" not in action["args"]


async def test_removing_the_address_after_approval_stops_the_email(client: AsyncClient, maker,
                                                                   mailbox: MockSender) -> None:
    me = await _owner(client, "mail6@example.com")
    await _verified(me, mailbox)
    action = await _pack(me)
    assert (await me.approve(action)).status_code == 200
    removed = await me.send("DELETE", ME)
    assert removed.json()["verified"] is False and removed.json()["address"] is None
    await Worker(maker).run_once()
    assert len(mailbox.outbox) == 1  # only the code
    async with maker() as db:
        delivery = await db.scalar(select(Delivery))
        assert delivery.status == "skipped" and "changed or removed" in delivery.detail
        note = await db.scalar(select(Notification).where(Notification.kind == "pack_emailed"))
        assert note.title == "Checklist not emailed" and note.severity == "high"


async def test_a_send_that_fails_in_the_worker_is_recorded_not_repeated(client: AsyncClient, maker,
                                                                        mailbox: MockSender) -> None:
    me = await _owner(client, "mail7@example.com")
    await _verified(me, mailbox)
    action = await _pack(me)
    assert (await me.approve(action)).status_code == 200

    class Broken(MockSender):
        async def send(self, email: Email) -> None:
            raise SendFailed("could not send (TimeoutError)")

    set_email_sender(Broken())
    await Worker(maker).run_once()
    await Worker(maker).run_once()
    async with maker() as db:
        rows = (await db.scalars(select(Delivery))).all()
        assert [(d.status, d.detail) for d in rows] == [("failed", "could not send (TimeoutError)")]


def _settings(**changes) -> Settings:
    values = {"environment": "production", "demo_mode": False, "state_backend": "redis", "voice_enabled": False,
              "embeddings_provider": "off", **changes}
    return Settings(_env_file=None, **values)


def test_the_startup_rules_for_email() -> None:
    with pytest.raises(RuntimeError, match="SPIDY_EMAIL_PROVIDER=mock is for tests and the judge demo"):
        check_deployment(_settings(email_provider="mock"))
    demo = {"deployment": "judge_demo", "demo_mode": True}
    check_deployment(_settings(**demo, email_provider="mock"))  # allowed
    with pytest.raises(RuntimeError, match="SPIDY_EMAIL_IN_DEMO"):
        check_deployment(_settings(**demo, email_provider="smtp", smtp_host="smtp.example.com",
                                   email_from="spidy@example.com"))
    check_deployment(_settings(**demo, email_provider="smtp", smtp_host="smtp.example.com",
                               email_from="spidy@example.com", email_in_demo=True))
    with pytest.raises(RuntimeError, match="SPIDY_SMTP_HOST and SPIDY_EMAIL_FROM"):
        check_deployment(_settings(**demo, email_provider="smtp", email_in_demo=True))


def test_a_judge_demo_without_permission_never_gets_real_email(monkeypatch) -> None:
    email_module.reset_email_sender()
    smtp = {"email_provider": "smtp", "smtp_host": "smtp.example.com", "email_from": "spidy@example.com"}
    monkeypatch.setattr(email_module, "get_settings", lambda: Settings(_env_file=None, deployment="judge_demo",
                                                                       **smtp))
    assert isinstance(email_module.get_email_sender(), MockSender)
    monkeypatch.setattr(email_module, "get_settings", lambda: Settings(_env_file=None, **smtp))
    assert isinstance(email_module.get_email_sender(), SmtpSender)
    monkeypatch.setattr(email_module, "get_settings", lambda: Settings(_env_file=None))
    assert email_module.get_email_sender() is None


def test_the_smtp_message_carries_the_calendar_file() -> None:
    sender = SmtpSender(host="smtp.example.com", port=587, username="u", password="p",
                        sender="spidy@example.com", use_ssl=False)
    from app.providers.email import Attachment

    msg = sender._message(Email(to="omar@example.com", subject="SPIDY renewal checklist: Omar Haddad",
                                text="Checklist", attachments=[Attachment("spidy.ics", "text/calendar",
                                                                          b"BEGIN:VCALENDAR")]))
    assert msg["To"] == "omar@example.com" and "spidy@example.com" in msg["From"]
    parts = list(msg.iter_attachments())
    assert parts[0].get_filename() == "spidy.ics" and parts[0].get_content_type() == "text/calendar"


async def test_mock_email_shows_its_code_in_the_app(client: AsyncClient, mailbox: MockSender, monkeypatch) -> None:
    """Mock email sends nothing, so the code is shown instead, labelled mock; never on a family server."""
    me = await _owner(client, "mockcode@example.com")
    r = await me.send("PUT", ME, {"address": "omar.haddad@example.com"})
    assert r.status_code == 200 and r.json()["mock"] is True
    assert r.json()["mock_code"] == _code(mailbox)
    ok = await me.send("POST", ME + "/verify", {"code": r.json()["mock_code"]})
    assert ok.status_code == 200 and ok.json()["verified"] is True
    assert "mock_code" not in ok.json() and "mock_code" not in (await me.get(ME)).json()

    from app.core.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "deployment", "family")
    again = await me.send("PUT", ME, {"address": "sara.haddad@example.com"})
    assert again.status_code == 200 and "mock_code" not in again.json()


async def test_a_real_mailbox_never_shows_the_code(client: AsyncClient) -> None:
    class RealLooking(MockSender):
        status = "sent"

    set_email_sender(RealLooking())
    me = await _owner(client, "realcode@example.com")
    r = await me.send("PUT", ME, {"address": "omar.haddad@example.com"})
    assert r.status_code == 200 and r.json()["mock"] is False and "mock_code" not in r.json()
