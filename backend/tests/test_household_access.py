"""Who can open a household: the role's permissions for the app, changing an
invited account's role or ending its access at L4, and telling the owner when
an invitation is accepted (§5.13.1 PM-13, §10.7; tracker W70, W71; ADR 0033).
Synthetic data only."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models.compliance import FamilyMember
from app.db.models.jobs import Notification
from app.db.models.membership import GRANTS
from app.worker.runner import Worker
from tests.test_account_deletion import _approve, _with_passkey
from tests.test_api_contract import assert_problem
from tests.test_household import _owner
from tests.test_invitations import _accept, _account, _invite, _member_id
from tests.test_passkeys import _authorize


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


async def _joined(client: AsyncClient, owner, authn, email: str, role: str = "adult", member: str | None = None):
    who = await _account(client, email)
    assert (await _accept(who, await _invite(owner, authn, role, member))).status_code == 200
    who.hid = owner.hid
    return who


async def _membership_of(owner, member_name: str | None = None, role: str | None = None) -> dict:
    rows = (await owner.get(owner.h("/memberships"))).json()
    return next(r for r in rows if not r["you"] and (member_name is None or r["member"] == member_name)
                and (role is None or r["role"] == role))


async def test_households_carry_the_role_permissions(client: AsyncClient) -> None:
    owner = await _owner(client, "perm-owner@example.com")
    authn = await _with_passkey(owner)
    adult = await _joined(client, owner, authn, "perm-adult@example.com")
    viewer = await _joined(client, owner, authn, "perm-viewer@example.com", "viewer")

    [mine] = (await owner.get("/api/v1/households")).json()
    assert set(mine["permissions"]) == set(GRANTS["owner"]) and "roles.manage" in mine["permissions"]
    [joined] = (await adult.get("/api/v1/households")).json()
    assert joined["id"] == owner.hid and joined["role"] == "adult" and joined["primary"] is False
    assert set(joined["permissions"]) == set(GRANTS["adult"])
    assert "finance.read" in joined["permissions"] and "household.all_records" not in joined["permissions"]
    [seen] = (await viewer.get("/api/v1/households")).json()
    assert seen["permissions"] == sorted(GRANTS["viewer"])
    # What the list says is what the routes allow.
    assert (await adult.get(adult.h("/expenses"))).status_code == 200
    assert (await viewer.get(viewer.h("/expenses"))).status_code == 403
    assert (await adult.get(adult.h("/overview"))).status_code == 403


async def test_the_owner_sees_who_can_open_the_household(client: AsyncClient) -> None:
    owner = await _owner(client, "list-owner@example.com")
    authn = await _with_passkey(owner)
    lina = await _member_id(owner, "Lina Haddad")
    adult = await _joined(client, owner, authn, "list-lina@example.com", "adult", lina)

    rows = (await owner.get(owner.h("/memberships"))).json()
    assert [(r["role"], r["you"], r["changeable"]) for r in rows] == [("owner", True, False), ("adult", False, True)]
    assert rows[1]["member"] == "Lina Haddad" and rows[1]["member_id"] == lina and rows[1]["joined_at"]
    # roles.manage is the owner's alone.
    assert (await adult.get(adult.h("/memberships"))).status_code == 403


async def test_changing_a_role_is_l4_and_takes_effect_on_approval(client: AsyncClient) -> None:
    owner = await _owner(client, "role-owner@example.com")
    authn = await _with_passkey(owner)
    lina = await _member_id(owner, "Lina Haddad")
    adult = await _joined(client, owner, authn, "role-lina@example.com", "adult", lina)
    row = await _membership_of(owner, "Lina Haddad")

    action = await owner.send("PATCH", owner.h(f"/memberships/{row['id']}"), {"role": "viewer"})
    assert action.status_code == 202, action.text
    action = action.json()
    assert action["tool_id"] == "household_access" and action["level"] == 4
    assert "Change Lina Haddad's access" in action["spoken_summary"] and "from adult to viewer" in action["spoken_summary"]
    assert "only the chores and lists assigned to them" in action["spoken_summary"]
    # Nothing changes before the approval, and a signed device alone is not enough.
    assert (await adult.get(adult.h("/expenses"))).status_code == 200
    assert_problem(await _authorize(owner, action), 403, "step_up_required")

    done = await _approve(owner, action, authn)
    assert done["action"]["result"]["to"] == "viewer"
    [joined] = (await adult.get("/api/v1/households")).json()
    assert joined["role"] == "viewer" and joined["permissions"] == sorted(GRANTS["viewer"])
    assert (await adult.get(adult.h("/expenses"))).status_code == 403
    assert (await adult.get(adult.h("/shopping-lists"))).status_code == 200
    assert (await _membership_of(owner, "Lina Haddad"))["role"] == "viewer"


async def test_ending_access_keeps_the_person(client: AsyncClient, maker) -> None:
    owner = await _owner(client, "end-owner@example.com")
    authn = await _with_passkey(owner)
    adult = await _joined(client, owner, authn, "end-adult@example.com")
    row = await _membership_of(owner, role="adult")

    action = (await owner.send("DELETE", owner.h(f"/memberships/{row['id']}"))).json()
    assert action["level"] == 4 and "End the access of the adult account that joined on" in action["spoken_summary"]
    assert "Their person record and documents stay" in action["spoken_summary"]
    await _approve(owner, action, authn)

    assert (await adult.get("/api/v1/households")).json() == []
    assert (await adult.get(adult.h("/tasks"))).status_code == 404
    assert [r["you"] for r in (await owner.get(owner.h("/memberships"))).json()] == [True]
    async with maker() as db:  # the person records stay
        assert await db.scalar(select(func.count()).select_from(FamilyMember)
                               .where(FamilyMember.tenant_id == uuid.UUID(owner.hid))) >= 3
    # The owner can invite the account again.
    assert (await _accept(adult, await _invite(owner, authn, "viewer"))).status_code == 200
    assert [h["role"] for h in (await adult.get("/api/v1/households")).json()] == ["viewer"]


async def test_what_a_role_change_refuses(client: AsyncClient) -> None:
    owner = await _owner(client, "rc-owner@example.com")
    authn = await _with_passkey(owner)
    adult = await _joined(client, owner, authn, "rc-adult@example.com")
    mine = next(r for r in (await owner.get(owner.h("/memberships"))).json() if r["you"])
    theirs = await _membership_of(owner, role="adult")

    assert_problem(await owner.send("PATCH", owner.h(f"/memberships/{mine['id']}"), {"role": "viewer"}), 409, "cannot_change_owner")
    assert_problem(await owner.send("DELETE", owner.h(f"/memberships/{mine['id']}")), 409, "cannot_change_owner")
    assert_problem(await owner.send("PATCH", owner.h(f"/memberships/{theirs['id']}"), {"role": "adult"}), 409, "role_unchanged")
    assert_problem(await owner.send("PATCH", owner.h(f"/memberships/{uuid.uuid4()}"), {"role": "viewer"}), 404, "membership_not_found")
    assert (await owner.send("PATCH", owner.h(f"/memberships/{theirs['id']}"), {"role": "owner"})).status_code == 422
    # Only the owner changes roles; another household's account is not found.
    assert (await adult.send("PATCH", adult.h(f"/memberships/{theirs['id']}"), {"role": "viewer"})).status_code == 403
    stranger = await _owner(client, "rc-stranger@example.com")
    assert (await stranger.send("DELETE", f"/api/v1/households/{owner.hid}/memberships/{theirs['id']}")).status_code == 404


async def test_the_owner_is_told_when_an_invitation_is_accepted(client: AsyncClient, maker) -> None:
    owner = await _owner(client, "notice-owner@example.com")
    authn = await _with_passkey(owner)
    lina = await _member_id(owner, "Lina Haddad")
    first = await _invite(owner, authn, "adult", lina)
    second = await _invite(owner, authn, "viewer")
    adult, viewer = await _account(client, "notice-lina@example.com"), await _account(client, "notice-viewer@example.com")
    assert (await _accept(adult, first)).status_code == 200
    assert (await _accept(viewer, second)).status_code == 200

    stats = await Worker(maker).run_once()
    assert stats["failed"] == 0 and stats["dispatched"] >= 2
    feed = (await owner.get(owner.h("/notifications"))).json()["items"]
    notices = {n["subject"]["role"]: n for n in feed if n["kind"] == "invitation_accepted"}
    assert set(notices) == {"adult", "viewer"}  # one each, though both events made one coalesced job
    assert notices["adult"]["subject"]["member_id"] == lina and notices["viewer"]["subject"]["member_id"] is None
    assert notices["adult"]["body"] == "Lina Haddad joined “The Haddad family (synthetic demo)” as an adult."
    assert notices["viewer"]["body"].startswith("The account you invited joined") and notices["adult"]["link"] == "/more"

    # Once only, however often the worker runs; the invited accounts are told nothing.
    await Worker(maker).run_once()
    async with maker() as db:
        assert await db.scalar(select(func.count()).select_from(Notification)
                               .where(Notification.kind == "invitation_accepted")) == 2
    adult.hid = owner.hid
    assert [n for n in (await adult.get(adult.h("/notifications"))).json()["items"] if n["kind"] == "invitation_accepted"] == []
