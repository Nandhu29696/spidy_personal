"""Email agent (ADR 0065): `email_draft` is a Level 2 proposal. Approving keeps
the draft; with a verified address the worker emails it to the person
themselves, once. SPIDY never sends to the recipient. Tests use a mock
mailbox only."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models.delivery import Delivery
from app.db.models.jobs import DomainEvent, Notification
from app.providers.email import MockSender, set_email_sender
from app.providers.llm import LLMResponse, ToolCall
from app.tools import build_default_registry
from app.worker.runner import Worker
from tests.test_agent import _override_llm
from tests.test_delivery import _count, _verified
from tests.test_household import _owner

DRAFT = {"to": "the school", "to_address": "office@school.example",
         "subject": "Adam will be absent on Thursday",
         "body": "Dear Ms Rahman,\n\nAdam will be absent on Thursday for a medical appointment.\n\nKind regards,\nOmar"}


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture
def mailbox() -> MockSender:
    sender = MockSender()
    set_email_sender(sender)
    return sender


async def _draft(me, args: dict | None = None, text: str = "Write to the school that Adam is off on Thursday") -> dict:
    _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="d", name="email_draft", args=args or DRAFT)]),
        LLMResponse(text="The draft is ready for you to approve.", tool_calls=[]),
    ])
    r = await me.send("POST", me.h("/agent/messages"), {"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_tool_is_a_proposal_for_the_email_agent() -> None:
    spec = build_default_registry().get("email_draft")
    assert spec is not None and spec.agent == "email" and spec.prepare is not None
    assert spec.effective_level(DRAFT) == 2 and spec.emits == "email_draft.executed"
    assert spec.input_schema["required"] == ["to", "subject", "body"]


async def test_without_an_address_approving_keeps_the_draft_and_sends_nothing(client: AsyncClient, maker,
                                                                              mailbox: MockSender) -> None:
    me = await _owner(client, "draft1@example.com")
    body = await _draft(me)
    action = body["pending_action"]
    assert action["tool_id"] == "email_draft" and action["level"] == 2
    assert action["args"] == {k: DRAFT[k] for k in ("to", "subject", "body", "to_address")}
    assert "SPIDY doesn't send it" in action["spoken_summary"] and "email_to" not in action["args"]

    ok = await me.approve(action)
    assert ok.status_code == 200 and "ready to copy" in ok.text, ok.text
    await Worker(maker).run_once()
    assert mailbox.outbox == [] and await _count(maker, Delivery) == 0


async def test_with_a_verified_address_the_worker_emails_it_to_you_once(client: AsyncClient, maker,
                                                                         mailbox: MockSender) -> None:
    me = await _owner(client, "draft2@example.com")
    await _verified(me, mailbox)
    action = (await _draft(me))["pending_action"]
    assert action["args"]["email_to"]["masked"] == "o•••@example.com"
    assert "emails it to you at o•••@example.com" in action["spoken_summary"]
    assert "Nothing goes to the school" in action["spoken_summary"]
    assert len(mailbox.outbox) == 1  # only the code: nothing before approval

    ok = await me.approve(action)
    assert ok.status_code == 200 and "on its way to you at o•••@example.com" in ok.text, ok.text
    assert len(mailbox.outbox) == 1  # the request does not send: the worker does

    await Worker(maker).run_once()
    assert [m.to for m in mailbox.outbox] == ["omar.haddad@example.com"] * 2  # never the school's address
    mail = mailbox.outbox[1]
    assert mail.subject == "SPIDY draft: Adam will be absent on Thursday"
    assert "for you to send to the school (office@school.example)" in mail.text
    assert "SPIDY has not sent it to them." in mail.text and DRAFT["body"] in mail.text
    async with maker() as db:
        delivery = await db.scalar(select(Delivery))
        assert (delivery.status, delivery.dedupe_key) == ("mock", f"email:{action['id']}")
        note = await db.scalar(select(Notification).where(Notification.kind == "draft_emailed"))
        assert note.title == "Mock: draft not really sent" and "the school" in note.body

    # A second event for the same draft sends nothing more.
    async with maker() as db:
        db.add(DomainEvent(tenant_id=uuid.UUID(me.hid), user_id=delivery.user_id, aggregate="pending_action",
                           aggregate_id=uuid.UUID(action["id"]), type="email_draft.executed", payload={}))
        await db.commit()
    await Worker(maker).run_once()
    assert len(mailbox.outbox) == 2 and await _count(maker, Delivery) == 1


async def test_removing_the_address_after_approval_stops_the_draft_email(client: AsyncClient, maker,
                                                                         mailbox: MockSender) -> None:
    me = await _owner(client, "draft3@example.com")
    await _verified(me, mailbox)
    action = (await _draft(me))["pending_action"]
    assert (await me.approve(action)).status_code == 200
    assert (await me.send("DELETE", "/api/v1/me/delivery/email")).status_code == 200
    await Worker(maker).run_once()
    assert len(mailbox.outbox) == 1  # only the code
    async with maker() as db:
        note = await db.scalar(select(Notification).where(Notification.kind == "draft_emailed"))
        assert note.title == "Draft not emailed" and note.severity == "high"


async def test_declining_sends_nothing(client: AsyncClient, maker, mailbox: MockSender) -> None:
    me = await _owner(client, "draft4@example.com")
    await _verified(me, mailbox)
    action = (await _draft(me))["pending_action"]
    assert (await me.send("POST", f"/api/v1/actions/{action['id']}/cancel", {})).status_code == 200
    await Worker(maker).run_once()
    assert len(mailbox.outbox) == 1 and await _count(maker, Delivery) == 0


async def test_bad_drafts_are_refused_before_any_approval(client: AsyncClient) -> None:
    me = await _owner(client, "draft5@example.com")
    for args, error in [({"to": "the school", "subject": "", "body": "Hi"}, "missing_fields"),
                        ({**DRAFT, "to_address": "not an address"}, "invalid_to_address"),
                        ({**DRAFT, "body": "x" * 3001}, "too_long")]:
        body = await _draft(me, args)
        assert body.get("pending_action") is None, (args, body)
        steps = [s for s in body["trace"] if s["kind"] == "tool_result" and "email_draft" in s["title"]]
        assert steps and error in steps[-1]["title"], (error, body["trace"])


async def test_card_numbers_are_masked_in_the_draft(client: AsyncClient) -> None:
    me = await _owner(client, "draft6@example.com")
    action = (await _draft(me, {**DRAFT, "to_address": "", "body": "Please charge card 4111 1111 1111 1111 for the trip."}))["pending_action"]
    assert "4111 1111 1111 1111" not in action["args"]["body"] and "1111" in action["args"]["body"]
    assert "to_address" not in action["args"]


async def test_line_breaks_written_as_text_become_real_ones(client: AsyncClient) -> None:
    me = await _owner(client, "draft7@example.com")
    action = (await _draft(me, {**DRAFT, "body": DRAFT["body"].replace("\n", "\\n")}))["pending_action"]
    assert action["args"]["body"] == DRAFT["body"]
