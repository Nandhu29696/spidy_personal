"""Household roles and memberships (§10.7, §12.3, §14.3; ADR 0022).
Synthetic data only."""

import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.db.models.compliance import FamilyMember
from app.db.models.membership import OWNER, ROLES, Membership, Role, role_id
from tests.test_household import _owner


async def test_the_four_roles_exist_with_fixed_ids(db_session) -> None:
    roles = {r.code: r.id for r in (await db_session.scalars(select(Role))).all()}
    assert roles == {code: role_id(code) for code in ROLES}
    assert set(roles) == {"owner", "adult", "viewer", "platform_admin"}


async def test_a_new_household_starts_with_one_owner_membership(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "mem1@example.com")
    rows = (await db_session.scalars(select(Membership).where(Membership.tenant_id == uuid.UUID(me.hid)))).all()
    assert len(rows) == 1
    m = rows[0]
    assert (m.role_id, m.status) == (OWNER, "active")
    self_member = await db_session.get(FamilyMember, m.member_id)
    assert self_member is not None and self_member.relationship == "self"
    # Loading the demo again finds the same household through the membership.
    again = await me.send("POST", "/api/v1/compliance/demo/seed", {})
    assert again.json()["household_id"] == me.hid


async def test_a_removed_membership_closes_the_household(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "mem2@example.com")
    assert (await me.get(me.h("/tasks"))).status_code == 200
    membership = await db_session.scalar(select(Membership).where(Membership.tenant_id == uuid.UUID(me.hid)))
    membership.status = "removed"
    await db_session.commit()
    for path in ("/tasks", "/documents", "/members", "/notifications"):
        assert (await me.get(me.h(path))).status_code == 404, path
    assert (await me.send("POST", me.h("/tasks"), {"title": "x"})).status_code == 404
    # Being the household's owner_user_id alone no longer opens it.
    membership.status = "active"
    await db_session.commit()
    assert (await me.get(me.h("/tasks"))).status_code == 200


async def test_only_the_owner_role_is_admitted_for_now(client: AsyncClient, db_session) -> None:
    """Until route permissions exist, an adult or viewer membership opens
    nothing, so no route is looser than before (ADR 0022)."""
    me = await _owner(client, "mem3@example.com")
    other = await _owner(client, "mem4@example.com")
    for code in ("adult", "viewer", "platform_admin"):
        db_session.add(Membership(tenant_id=uuid.UUID(me.hid), user_id=await _user_id(db_session, other),
                                  role_id=role_id(code), status="active"))
        await db_session.commit()
        assert (await other.get(me.h("/tasks"))).status_code == 404, code
        assert (await other.get(me.h("/documents"))).status_code == 404, code
        stream = await other.get("/api/v1/notifications/stream", household_id=me.hid)
        assert stream.status_code == 404, code
        await db_session.delete(await db_session.scalar(select(Membership).where(
            Membership.tenant_id == uuid.UUID(me.hid), Membership.role_id == role_id(code))))
        await db_session.commit()
    # Their own household still works.
    assert (await other.get(other.h("/tasks"))).status_code == 200


async def _user_id(db_session, owner) -> uuid.UUID:
    m = await db_session.scalar(select(Membership).where(Membership.tenant_id == uuid.UUID(owner.hid)))
    return m.user_id
