"""Household roles, memberships and role permissions (§10.7, §12.3, §14.3;
ADR 0022, ADR 0023). Synthetic data only."""

import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.db.models.compliance import Document, FamilyMember
from app.db.models.membership import GRANTS, OWNER, PERMISSIONS, ROLES, Membership, Permission, Role, RolePermission, role_id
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


async def _user_id(db_session, owner) -> uuid.UUID:
    m = await db_session.scalar(select(Membership).where(Membership.tenant_id == uuid.UUID(owner.hid)))
    return m.user_id


async def test_role_permissions_are_seeded_as_granted(db_session) -> None:
    codes = {p.id: p.code for p in (await db_session.scalars(select(Permission))).all()}
    assert set(codes.values()) == set(PERMISSIONS)
    held: dict[uuid.UUID, set[str]] = {}
    for rp in (await db_session.scalars(select(RolePermission))).all():
        held.setdefault(rp.role_id, set()).add(codes[rp.permission_id])
    assert {code: held.get(role_id(code), set()) for code in ROLES} == {k: set(v) for k, v in GRANTS.items()}


async def _join(db_session, owner, joiner, role: str, member_name: str | None = None, status: str = "active"):
    member_id = None
    if member_name:
        member_id = await db_session.scalar(select(FamilyMember.id).where(
            FamilyMember.tenant_id == uuid.UUID(owner.hid), FamilyMember.full_name == member_name))
    db_session.add(Membership(tenant_id=uuid.UUID(owner.hid), user_id=await _user_id(db_session, joiner),
                              role_id=role_id(role), member_id=member_id, status=status))
    await db_session.commit()
    joiner.hid = owner.hid  # the joiner now uses the owner's household paths
    return member_id


async def test_an_adult_sees_shared_and_own_records_only(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "perm-owner@example.com")
    adult = await _owner(client, "perm-adult@example.com")
    private = (await me.send("POST", me.h("/tasks"), {"title": "Owner's private note"})).json()
    shared = (await me.send("POST", me.h("/tasks"), {"title": "Shared errand", "visibility": "household"})).json()
    lina = await _join(db_session, me, adult, "adult", "Lina Haddad")

    titles = {t["title"] for t in (await adult.get(adult.h("/tasks"), status="all")).json()}
    assert "Shared errand" in titles and "Owner's private note" not in titles
    assert "Owner's private note" in {t["title"] for t in (await me.get(me.h("/tasks"), status="all")).json()}

    # Documents: Lina's own only. Members, member and document changes are the owner's.
    docs = (await adult.get(adult.h("/documents"))).json()
    assert docs and {d["member"] for d in docs} == {"Lina Haddad"}
    assert (await adult.get(adult.h(f"/documents/{docs[0]['id']}"))).status_code == 200
    omar_doc = await db_session.scalar(select(Document.id).where(
        Document.tenant_id == uuid.UUID(me.hid), Document.member_id != lina))
    assert (await adult.get(adult.h(f"/documents/{omar_doc}"))).status_code == 404
    assert (await adult.get(adult.h("/members"))).status_code == 403
    assert (await adult.send("POST", adult.h("/members"), {"full_name": "X", "relationship": "other"})).status_code == 403
    assert (await adult.send("PATCH", adult.h(f"/documents/{docs[0]['id']}"), {"number": "SYN-1"})).status_code == 403
    assert (await adult.send("POST", adult.h("/memories/forget-all"), {})).status_code == 403
    renewals = [i for i in (await adult.get(adult.h("/calendar"), **{"to": "2027-11-30"})).json()["items"]
                if i["type"] == "renewal"]
    assert renewals and all(i["members"] == ["Lina Haddad"] for i in renewals)

    # Writes: their own tasks freely; someone else's shared task is read-only; a private one is invisible.
    own = await adult.send("POST", adult.h("/tasks"), {"title": "Adult's own task"})
    assert own.status_code == 201
    assert (await adult.send("PATCH", adult.h(f"/tasks/{shared['id']}"), {"status": "done"})).status_code == 403
    assert (await adult.send("DELETE", adult.h(f"/tasks/{private['id']}"))).status_code == 404
    assert (await adult.send("DELETE", adult.h(f"/tasks/{own.json()['id']}"))).status_code == 200
    undo = await adult.send("POST", adult.h("/undo"), {"collection": "tasks", "id": own.json()["id"], "action": "deleted"})
    assert undo.status_code == 200
    gone = await adult.send("POST", adult.h("/undo"), {"collection": "tasks", "id": shared["id"], "action": "created"})
    assert gone.status_code == 404  # not theirs to undo

    # The shared shopping list, spending and their own memories and notifications.
    lists = (await adult.get(adult.h("/shopping-lists"))).json()
    assert [sl["name"] for sl in lists] == ["Family groceries"]
    assert (await adult.send("POST", adult.h(f"/shopping-lists/{lists[0]['id']}/items"),
                             {"items": [{"title": "Milk"}]})).status_code == 201
    spending = (await adult.get(adult.h("/expenses"))).json()
    if spending:
        assert (await adult.send("DELETE", adult.h(f"/expenses/{spending[0]['id']}"))).status_code == 403
    for path in ("/memories", "/notifications", "/finance/summary"):
        assert (await adult.get(adult.h(path))).status_code == 200, path


async def test_a_viewer_sees_and_ticks_their_chores_and_the_list(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "perm-owner2@example.com")
    helper = await _owner(client, "perm-viewer@example.com")
    maya = (await me.send("POST", me.h("/members"), {"full_name": "Maya Helper", "relationship": "domestic_worker"})).json()
    theirs = (await me.send("POST", me.h("/tasks"), {"title": "Iron the shirts", "kind": "chore",
                                                       "member_id": maya["id"]})).json()
    await _join(db_session, me, helper, "viewer", "Maya Helper")

    tasks = (await helper.get(helper.h("/tasks"))).json()
    assert [t["title"] for t in tasks] == ["Iron the shirts"]  # not Adam's chores, not the owner's tasks
    assert (await helper.send("PATCH", helper.h(f"/tasks/{theirs['id']}"), {"status": "done"})).status_code == 200
    assert (await helper.send("PATCH", helper.h(f"/tasks/{theirs['id']}"), {"title": "Renamed"})).status_code == 403
    assert (await helper.send("DELETE", helper.h(f"/tasks/{theirs['id']}"))).status_code == 403
    assert (await helper.send("POST", helper.h("/tasks"), {"title": "x"})).status_code == 403

    lists = (await helper.get(helper.h("/shopping-lists"))).json()
    item = lists[0]["items"][0]
    assert (await helper.send("PATCH", helper.h(f"/shopping-items/{item['id']}"), {"done": True})).status_code == 200
    assert (await helper.send("PATCH", helper.h(f"/shopping-items/{item['id']}"), {"title": "x"})).status_code == 403
    assert (await helper.send("POST", helper.h(f"/shopping-lists/{lists[0]['id']}/items"),
                              {"items": [{"title": "x"}]})).status_code == 403
    for path in ("/documents", "/members", "/calendar", "/expenses", "/finance/summary", "/memories"):
        assert (await helper.get(helper.h(path))).status_code == 403, path
    assert (await helper.get(helper.h("/notifications"))).status_code == 200


async def test_other_memberships_open_nothing(client: AsyncClient, db_session, monkeypatch) -> None:
    """platform_admin holds no household permission; an invited or removed
    membership is not a membership yet (or any more). The routes that act on
    the whole household stay with the owner."""
    me = await _owner(client, "perm-owner3@example.com")
    other = await _owner(client, "perm-other@example.com")
    own_hid = other.hid
    await _join(db_session, me, other, "platform_admin")
    for path in ("/tasks", "/notifications", "/documents"):
        assert (await other.get(other.h(path))).status_code == 403, path
    m = await db_session.scalar(select(Membership).where(Membership.tenant_id == uuid.UUID(me.hid),
                                                         Membership.role_id == role_id("platform_admin")))
    for status in ("invited", "removed"):
        m.role_id, m.status = role_id("adult"), status
        await db_session.commit()
        assert (await other.get(other.h("/tasks"))).status_code == 404, status
    m.status = "active"
    await db_session.commit()
    assert (await other.get(other.h("/tasks"))).status_code == 200
    from app.notifications import router as notif_router

    monkeypatch.setattr(notif_router, "STREAM_MAX_SECONDS", 0.2)
    stream = await other.get("/api/v1/notifications/stream", household_id=me.hid)
    assert stream.status_code == 200
    # The household-wide routes (overview, plans) still use the account's own household.
    overview = (await other.get("/api/v1/compliance/overview")).json()
    assert overview.get("household_id", own_hid) == own_hid
    assert (await other.get(f"/api/v1/households/{me.hid}/overview")).status_code == 403
