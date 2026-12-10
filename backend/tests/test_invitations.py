"""Household invitations (§5.13.1 PM-13, §14.10; ADR 0024). Synthetic data only."""

import uuid
from datetime import timedelta

from httpx import AsyncClient
from sqlalchemy import select

from app.core.time import utcnow
from app.db.models.compliance import FamilyMember
from app.db.models.membership import Invitation, Membership, role_id
from app.household import invites
from tests.test_agent import _signup_login_and_register_device
from tests.test_api_contract import assert_problem
from tests.test_household import Owner, _owner
from tests.test_memberships import _join, _user_id
from tests.test_passkeys import SoftAuthenticator, _authorize, _register, _step_up


async def _account(client: AsyncClient, email: str) -> Owner:
    """An account with no household of its own."""
    token, key, device_id = await _signup_login_and_register_device(client, email)
    return Owner(client, token, key, device_id, None)


async def _member_id(me: Owner, name: str) -> str:
    return next(m["id"] for m in (await me.get(me.h("/members"))).json() if m["full_name"] == name)


async def _invite(me: Owner, authn: SoftAuthenticator, role: str = "adult", member_id: str | None = None) -> str:
    """Proposes, approves with the passkey step-up and returns the link token."""
    action = (await me.send("POST", me.h("/invitations"), {"role": role, "member_id": member_id})).json()
    done = await _authorize(me, action, await _step_up(me, action, authn))
    assert done.status_code == 200 and done.json()["action"]["status"] == "executed", done.text
    open_ = [i for i in (await me.get(me.h("/invitations"))).json() if i["id"] == done.json()["action"]["result"]["invitation_id"]]
    return open_[0]["token"]


async def _accept(who: Owner, token: str):
    return await who.send("POST", f"/api/v1/invitations/{token}/accept")


def test_the_link_token_is_sealed() -> None:
    inv = Invitation(id=uuid.uuid4(), tenant_id=uuid.uuid4())
    token = invites.token_for(inv)
    assert invites.read_token(token) == (inv.id, inv.tenant_id)
    flipped = token[:-2] + ("A" if token[-2] != "A" else "B") + token[-1]
    assert invites.read_token(flipped) is None
    # Another household's id with this invitation's seal does not pass.
    other = invites.token_for(Invitation(id=inv.id, tenant_id=uuid.uuid4()))
    assert invites.read_token(token[:22] + other[22:43] + token[43:]) is None
    assert invites.read_token("") is None and invites.read_token("not a token!") is None


async def test_an_owner_invites_an_adult_who_joins(client: AsyncClient) -> None:
    owner = await _owner(client, "inv-owner@example.com")
    lina = await _member_id(owner, "Lina Haddad")
    action = (await owner.send("POST", owner.h("/invitations"), {"role": "adult", "member_id": lina})).json()
    assert action["tool_id"] == "household_invite" and action["level"] == 4
    assert "Lina Haddad" in action["spoken_summary"] and "as an adult" in action["spoken_summary"]
    assert (await owner.get(owner.h("/invitations"))).json() == []  # nothing exists before the approval
    assert_problem(await _authorize(owner, action), 403, "step_up_required")  # a signed device alone is not enough

    authn = SoftAuthenticator()
    assert (await _register(owner, authn)).status_code == 201
    done = await _authorize(owner, action, await _step_up(owner, action, authn))
    assert done.status_code == 200 and done.json()["action"]["status"] == "executed", done.text
    [listed] = (await owner.get(owner.h("/invitations"))).json()
    assert listed["status"] == "pending" and listed["role"] == "adult" and listed["member"] == "Lina Haddad"
    token = listed["token"]

    guest = await _account(client, "inv-guest@example.com")
    preview = (await guest.get(f"/api/v1/invitations/{token}")).json()
    assert preview["household_id"] == owner.hid and preview["role"] == "adult"
    assert preview["member"] == "Lina Haddad" and preview["synthetic"] is True
    joined = await _accept(guest, token)
    assert joined.status_code == 200 and joined.json()["joined"] is True, joined.text

    guest.hid = owner.hid  # the adult's limits from ADR 0023 apply
    assert {d["member"] for d in (await guest.get(guest.h("/documents"))).json()} == {"Lina Haddad"}
    assert (await guest.get(guest.h("/members"))).status_code == 403
    assert (await guest.get(guest.h("/invitations"))).status_code == 403  # only the owner invites
    assert (await guest.send("POST", guest.h("/invitations"), {"role": "viewer"})).status_code == 403

    # One use: the link is closed, and the owner sees it accepted, without the token.
    assert_problem(await _accept(guest, token), 410, "invitation_closed")
    [listed] = (await owner.get(owner.h("/invitations"))).json()
    assert listed["status"] == "accepted" and listed["token"] is None and listed["accepted_at"]
    # Lina now has an account here: she cannot be invited again.
    assert_problem(await owner.send("POST", owner.h("/invitations"), {"role": "adult", "member_id": lina}),
                   409, "member_has_account")


async def test_what_an_invitation_cannot_do(client: AsyncClient, db_session) -> None:
    owner = await _owner(client, "inv-refuse@example.com")
    other = await _owner(client, "inv-other@example.com")
    omar = await _member_id(owner, "Omar Haddad")
    for bad_role in ("owner", "platform_admin"):
        assert (await owner.send("POST", owner.h("/invitations"), {"role": bad_role})).status_code == 422
    assert_problem(await owner.send("POST", owner.h("/invitations"), {"role": "adult", "member_id": omar}),
                   409, "member_has_account")  # the owner's own person record
    elsewhere = await _member_id(other, "Lina Haddad")
    assert_problem(await owner.send("POST", owner.h("/invitations"), {"role": "adult", "member_id": elsewhere}),
                   404, "member_not_found")
    assert (await other.get(owner.h("/invitations"))).status_code == 404  # no membership: no existence leak

    authn = SoftAuthenticator()
    assert (await _register(owner, authn)).status_code == 201
    token = await _invite(owner, authn, "viewer")
    assert_problem(await _accept(owner, token), 409, "already_member")  # the owner is in already
    assert_problem(await other.get(f"/api/v1/invitations/{token[:-3]}xyz"), 404, "invitation_not_found")
    assert_problem(await other.get("/api/v1/invitations/nonsense"), 404, "invitation_not_found")

    # Cancelled: closed at once, and cannot be cancelled twice.
    [listed] = (await owner.get(owner.h("/invitations"))).json()
    assert (await owner.send("DELETE", owner.h(f"/invitations/{listed['id']}"))).json()["status"] == "revoked"
    assert_problem(await _accept(other, token), 410, "invitation_closed")
    assert_problem(await owner.send("DELETE", owner.h(f"/invitations/{listed['id']}")), 409, "invitation_closed")
    assert (await other.send("DELETE", owner.h(f"/invitations/{listed['id']}"))).status_code == 404

    # Expired after 7 days.
    token = await _invite(owner, authn, "viewer")
    inv_id, _ = invites.read_token(token)
    invitation = await db_session.get(Invitation, inv_id)
    invitation.expires_at = utcnow() - timedelta(minutes=1)
    await db_session.commit()
    assert_problem(await other.get(f"/api/v1/invitations/{token}"), 410, "invitation_closed")
    assert {i["id"]: i["status"] for i in (await owner.get(owner.h("/invitations"))).json()}[str(inv_id)] == "expired"

    # One open invitation per person record, and 3 invited accounts at most.
    lina = await _member_id(owner, "Lina Haddad")
    await _invite(owner, authn, "adult", lina)
    assert_problem(await owner.send("POST", owner.h("/invitations"), {"role": "adult", "member_id": lina}),
                   409, "member_already_invited")
    await _invite(owner, authn, "viewer")
    await _join(db_session, owner, other, "adult")  # an adult who is already a member takes a seat
    assert_problem(await owner.send("POST", owner.h("/invitations"), {"role": "viewer"}), 409, "household_full")


async def test_a_removed_member_can_be_invited_back(client: AsyncClient, db_session) -> None:
    owner = await _owner(client, "inv-back@example.com")
    former = await _owner(client, "inv-former@example.com")
    own_hid = former.hid
    await _join(db_session, owner, former, "adult", status="removed")
    former.hid = own_hid
    authn = SoftAuthenticator()
    assert (await _register(owner, authn)).status_code == 201
    token = await _invite(owner, authn, "viewer")
    assert (await _accept(former, token)).status_code == 200
    rows = (await db_session.scalars(select(Membership).where(
        Membership.tenant_id == uuid.UUID(owner.hid), Membership.user_id == await _user_id(db_session, former)))).all()
    assert [(m.status, m.role_id) for m in rows] == [("active", role_id("viewer"))]
    # Their own household is unchanged, and still the one the household-wide routes use.
    assert (await former.get("/api/v1/compliance/overview")).json()["household"]["id"] == own_hid


async def test_a_member_link_cannot_be_taken_twice(client: AsyncClient, db_session) -> None:
    """Two invitations for one person record cannot both be accepted (the
    second was made before the first was accepted, then the first got in)."""
    owner = await _owner(client, "inv-twice@example.com")
    lina = uuid.UUID(await _member_id(owner, "Lina Haddad"))
    first = await invites.create(db_session, household_id=uuid.UUID(owner.hid), role="adult", member_id=lina,
                                 invited_by=await _user_id(db_session, owner))
    second = Invitation(tenant_id=first.tenant_id, role_id=first.role_id, member_id=lina, status="pending",
                        invited_by=first.invited_by, expires_at=first.expires_at)
    db_session.add(second)
    await db_session.commit()
    a, b = await _account(client, "inv-twice-a@example.com"), await _account(client, "inv-twice-b@example.com")
    assert (await _accept(a, invites.token_for(first))).status_code == 200
    assert_problem(await _accept(b, invites.token_for(second)), 409, "member_has_account")
    assert (await db_session.scalar(select(FamilyMember).where(FamilyMember.id == lina))) is not None
