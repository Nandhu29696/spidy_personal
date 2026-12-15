"""Removing a member and deleting an account, both at L4 (§5.13.1 PM-15, PM-19;
§10.9; §12.9 DC1; ADR 0032). Synthetic data only."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import utcnow
from app.db.models.compliance import Document, FamilyGroup, FamilyMember
from app.db.models.device import Device
from app.db.models.membership import Membership
from app.db.models.user import User
from app.household.removal import erase_on
from app.worker.runner import Worker, enqueue
from tests.test_api_contract import assert_problem
from tests.test_household import Owner, _owner
from tests.test_invitations import _accept, _account, _invite, _member_id
from tests.test_passkeys import SoftAuthenticator, _authorize, _register, _step_up

PASSWORD = "correct horse battery"


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


async def _with_passkey(me: Owner) -> SoftAuthenticator:
    authn = SoftAuthenticator()
    assert (await _register(me, authn)).status_code == 201
    return authn


async def _approve(me: Owner, action: dict, authn: SoftAuthenticator) -> dict:
    done = await _authorize(me, action, await _step_up(me, action, authn))
    assert done.status_code == 200 and done.json()["action"]["status"] == "executed", done.text
    return done.json()


async def _count(maker, model, *where) -> int:
    async with maker() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where))


def test_the_erase_date_is_the_first_purge_after_30_days() -> None:
    dubai = timezone(timedelta(hours=4))
    # Deleted at 02:00 Dubai: 30 days later the 03:45 run that day erases it.
    assert erase_on(datetime(2026, 12, 11, 2, 0, tzinfo=dubai)).isoformat() == "2027-01-10"
    # Deleted at 10:00 Dubai: that day's run is too early, so the next day's.
    assert erase_on(datetime(2026, 12, 11, 10, 0, tzinfo=dubai)).isoformat() == "2027-01-11"


async def test_removing_a_member_is_l4_and_takes_their_documents(client: AsyncClient, maker) -> None:
    owner = await _owner(client, "rm-owner@example.com")
    authn = await _with_passkey(owner)
    lina = await _member_id(owner, "Lina Haddad")
    guest = await _account(client, "rm-lina@example.com")  # Lina's own account, in the household
    assert (await _accept(guest, await _invite(owner, authn, "adult", lina))).status_code == 200
    guest.hid = owner.hid
    docs = await _count(maker, Document, Document.member_id == uuid.UUID(lina))
    assert docs > 0

    action = await owner.send("DELETE", owner.h(f"/members/{lina}"))
    assert action.status_code == 202, action.text
    action = action.json()
    assert action["tool_id"] == "member_remove" and action["level"] == 4
    summary = action["spoken_summary"]
    assert "Lina Haddad" in summary and f"{docs} document record" in summary and "1 account" in summary
    assert "cannot be undone" in summary and "Export" in summary
    # Nothing happens before the approval, and a signed device alone is not enough.
    assert await _count(maker, FamilyMember, FamilyMember.id == uuid.UUID(lina)) == 1
    assert_problem(await _authorize(owner, action), 403, "step_up_required")

    done = await _approve(owner, action, authn)
    assert done["action"]["result"]["documents_removed"] == docs and done["action"]["result"]["accounts_removed"] == 1
    assert lina not in {m["id"] for m in (await owner.get(owner.h("/members"))).json()}
    assert "Lina Haddad" not in {d["member"] for d in (await owner.get(owner.h("/documents"))).json()}
    # Gone from the database, not hidden: the records and the member row.
    assert await _count(maker, Document, Document.member_id == uuid.UUID(lina)) == 0
    assert await _count(maker, FamilyMember, FamilyMember.id == uuid.UUID(lina)) == 0
    # Lina's account no longer opens the household.
    assert (await guest.get(guest.h("/documents"))).status_code == 404
    # The rest of the family is untouched.
    assert {m["full_name"] for m in (await owner.get(owner.h("/members"))).json()} >= {"Omar Haddad"}


async def test_what_member_removal_refuses(client: AsyncClient) -> None:
    owner = await _owner(client, "rm-refuse@example.com")
    authn = await _with_passkey(owner)
    me = next(m["id"] for m in (await owner.get(owner.h("/members"))).json() if m["relationship"] == "self")
    assert_problem(await owner.send("DELETE", owner.h(f"/members/{me}")), 409, "cannot_remove_yourself")
    assert (await owner.send("DELETE", owner.h(f"/members/{uuid.uuid4()}"))).status_code == 404
    # An invited adult cannot remove anyone (members.manage is the owner's).
    adult = await _account(client, "rm-adult@example.com")
    assert (await _accept(adult, await _invite(owner, authn, "adult"))).status_code == 200
    adult.hid = owner.hid
    omar = await _member_id(owner, "Omar Haddad")
    assert (await adult.send("DELETE", adult.h(f"/members/{omar}"))).status_code == 403
    # Another account's household is not found.
    stranger = await _owner(client, "rm-stranger@example.com")
    assert (await stranger.send("DELETE", f"/api/v1/households/{owner.hid}/members/{omar}")).status_code == 404


async def test_deleting_an_account_closes_it_at_once(client: AsyncClient, maker) -> None:
    owner = await _owner(client, "del-owner@example.com")
    authn = await _with_passkey(owner)
    adult = await _account(client, "del-adult@example.com")
    assert (await _accept(adult, await _invite(owner, authn, "adult"))).status_code == 200
    adult.hid = owner.hid

    action = await owner.send("POST", "/api/v1/me/delete")
    assert action.status_code == 202, action.text
    action = action.json()
    assert action["tool_id"] == "account_delete" and action["level"] == 4
    summary = action["spoken_summary"]
    when = erase_on(utcnow())
    assert f"erased for good on {when.day} {when:%B %Y}" in summary
    assert "household you own is deleted with it" in summary and "1 other account loses access" in summary
    assert "Export your data first" in summary
    assert_problem(await _authorize(owner, action), 403, "step_up_required")
    assert (await owner.get("/api/v1/me/consents")).status_code == 200  # still open until approved

    done = await _approve(owner, action, authn)
    assert done["action"]["result"]["erase_on"] == when.isoformat()
    # Closed at once: the access token, the refresh token, the password and the passkey all stop working.
    assert (await owner.get("/api/v1/me/consents")).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={"email": "del-owner@example.com", "password": PASSWORD})).status_code == 401
    # The adult invited into the owner's household is shut out now.
    assert (await adult.get(adult.h("/documents"))).status_code == 404
    assert (await adult.get("/api/v1/me/consents")).status_code == 200  # their own account is fine
    # Soft: the data waits for the purge; every device is revoked.
    async with maker() as db:
        user = await db.scalar(select(User).where(User.email == "del-owner@example.com"))
        assert user.status == "deleted" and user.deleted_at is not None
        assert await db.scalar(select(func.count()).select_from(Device).where(
            Device.user_id == user.id, Device.revoked_at.is_(None))) == 0
    assert await _count(maker, Document, Document.tenant_id == uuid.UUID(owner.hid)) > 0


async def test_an_invited_adult_deleting_their_account_leaves_the_household(client: AsyncClient, maker) -> None:
    owner = await _owner(client, "leave-owner@example.com")
    authn = await _with_passkey(owner)
    adult = await _account(client, "leave-adult@example.com")
    assert (await _accept(adult, await _invite(owner, authn, "adult"))).status_code == 200
    adult_authn = await _with_passkey(adult)

    action = (await adult.send("POST", "/api/v1/me/delete")).json()
    assert "You leave 1 household you were invited into." in action["spoken_summary"]
    assert "you own" not in action["spoken_summary"]
    await _approve(adult, action, adult_authn)
    async with maker() as db:
        adult_id = await db.scalar(select(User.id).where(User.email == "leave-adult@example.com"))
        assert (await db.scalar(select(Membership.status).where(Membership.user_id == adult_id))) == "removed"
    # The owner's household is untouched.
    assert len((await owner.get(owner.h("/members"))).json()) >= 3


async def test_the_purge_erases_the_account_after_30_days(client: AsyncClient, maker) -> None:
    owner = await _owner(client, "purge-owner@example.com")
    authn = await _with_passkey(owner)
    keep = await _owner(client, "purge-keep@example.com")  # another household, untouched
    await _approve(owner, (await owner.send("POST", "/api/v1/me/delete")).json(), authn)
    hid = uuid.UUID(owner.hid)

    async def purge_at(when: datetime) -> dict:
        async with maker() as db:
            await enqueue(db, kind="account_purge", tenant_id=None, payload={}, now=when)
            await db.commit()
        return await Worker(maker, clock=lambda: when).run_once()

    assert (await purge_at(utcnow() + timedelta(days=29)))["done"] >= 1
    assert await _count(maker, User, User.email == "purge-owner@example.com") == 1  # not yet
    assert await _count(maker, Document, Document.tenant_id == hid) > 0

    await purge_at(utcnow() + timedelta(days=30, minutes=1))
    assert await _count(maker, User, User.email == "purge-owner@example.com") == 0
    # ON DELETE CASCADE took everything the account owned.
    assert await _count(maker, FamilyGroup, FamilyGroup.id == hid) == 0
    assert await _count(maker, FamilyMember, FamilyMember.tenant_id == hid) == 0
    assert await _count(maker, Document, Document.tenant_id == hid) == 0
    assert await _count(maker, Membership, Membership.tenant_id == hid) == 0
    # Another account and its household are untouched.
    assert await _count(maker, User, User.email == "purge-keep@example.com") == 1
    assert len((await keep.get(keep.h("/documents"))).json()) > 0
