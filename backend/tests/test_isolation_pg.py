"""Isolation suite on a real PostgreSQL with RLS forced (blueprint §12.7, §25.3;
ADR 0009). SQLite has no RLS, so the rest of the suite cannot show this.

Skipped unless both URLs are set, e.g. for the local cluster on D: (see
docs/decisions/0009-phase-1-tenant-isolation-first.md):

    SPIDY_TEST_PG_ADMIN_URL=postgresql+asyncpg://spidy@127.0.0.1:55432/spidy_test
    SPIDY_TEST_PG_APP_URL=postgresql+asyncpg://spidy_app:local-test-only@127.0.0.1:55432/spidy_test

The admin URL owns the schema and runs the migrations. The app URL must be a
NOBYPASSRLS role that is not a superuser; the whole API runs as that role here.
Synthetic data only.
"""

import asyncio
import json
import os
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.session import get_db, get_session_factory
from app.main import app
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse, ToolCall
from app.security.integrity import DevIntegrityVerifier, get_integrity_verifier
from app.security.nonce_cache import InMemoryNonceCache, get_nonce_cache
from tests.test_api_contract import send
from tests.test_agent import ScriptedLLM, _post_signed, _signup_login_and_register_device
from tests.test_household import Owner

ADMIN_URL = os.environ.get("SPIDY_TEST_PG_ADMIN_URL")
APP_URL = os.environ.get("SPIDY_TEST_PG_APP_URL")
if os.environ.get("SPIDY_REQUIRE_PG_TESTS") and not (ADMIN_URL and APP_URL):
    # CI sets this, so a missing database fails the run instead of skipping silently.
    raise RuntimeError("SPIDY_REQUIRE_PG_TESTS is set but the PostgreSQL URLs are missing")
if {make_url(url).host for url in (ADMIN_URL, APP_URL) if url} - {"127.0.0.1", "localhost", "::1"}:
    # This suite drops every schema first: only ever a throwaway database on this machine.
    raise RuntimeError("SPIDY_TEST_PG_*_URL must name a database on this machine")
pytestmark = pytest.mark.skipif(not (ADMIN_URL and APP_URL), reason="needs SPIDY_TEST_PG_ADMIN_URL and SPIDY_TEST_PG_APP_URL")

BACKEND = Path(__file__).resolve().parents[1]
# Tables RLS must protect, and the identity tables a later slice covers (auth role, §12.7).
PROTECTED = {"family_groups", "family_members", "documents", "tasks", "calendar_events", "shopping_lists",
             "shopping_list_items", "expenses", "budgets", "memory_records", "reminders", "pending_actions",
             "agent_events", "conversation_messages", "consents", "idempotency_keys",
             "jobs", "schedules", "domain_events", "notifications",
             "users", "devices", "refresh_tokens", "oauth_accounts", "passkeys",  # identity tables: ADR 0014
             "webauthn_challenges",  # ADR 0016
             "memberships",  # ADR 0022
             "invitations",  # ADR 0024
             "notification_preferences",  # ADR 0027
             "usage_records",  # ADR 0030
             "conversations",  # ADR 0034
             "memory_embeddings",  # ADR 0036
             "voice_consent_records", "voice_profiles", "voice_settings", "voice_keys",  # ADR 0041
             "voice_recordings", "voice_quality_reports",  # ADR 0042
             "item_embeddings",  # ADR 0046
             "consumed_events",  # ADR 0047
             "insights",  # ADR 0049
             "voice_speakers", "voice_speaker_takes",  # ADR 0052
             "delivery_addresses", "deliveries", "calendar_connections",  # ADR 0054
             "alert_emails"}  # ADR 0067
LATER = ("('conversations', 'memory_embeddings', "  # tables created after 0018
         "'voice_consent_records', 'voice_profiles', 'voice_settings', 'voice_keys', "
         "'voice_recordings', 'voice_quality_reports', 'item_embeddings', 'consumed_events', 'insights', "
         "'voice_speakers', 'voice_speaker_takes', 'delivery_addresses', 'deliveries', 'calendar_connections', "
         "'alert_emails')")
# Policies added after 0018 to a table made before it (0035, ADR 0060); a downgrade to 0017 drops them.
LATER_POLICIES = "('p_memory_records__shared', 'p_memory_records__purge_read', 'p_memory_records__purge')"
IDENTITY = {"alembic_version", "roles", "permissions", "role_permissions",  # outside RLS: global, fixed rows (ADR 0022, 0023)
            "ai_spend"}  # the server's cost per day; names no person or household (ADR 0069)
# Every household table keys the household as tenant_id since ADR 0019 (documents included).
HOUSEHOLD_COLUMN = {t: "tenant_id" for t in ("family_members", "documents", "tasks", "calendar_events", "shopping_lists",
                                             "shopping_list_items", "expenses", "budgets", "memory_records",
                                             "schedules", "memberships", "invitations", "item_embeddings")}
USER_COLUMN = {"reminders": "user_id", "pending_actions": "user_id", "agent_events": "user_id",
               "conversation_messages": "user_id", "consents": "user_id", "family_groups": "owner_user_id",
               "idempotency_keys": "user_id", "notifications": "user_id",
               "users": "id", "devices": "user_id", "refresh_tokens": "user_id", "passkeys": "user_id",
               "webauthn_challenges": "user_id", "notification_preferences": "user_id", "usage_records": "user_id",
               "conversations": "user_id", "memory_embeddings": "owner_user_id", "insights": "user_id",
               **{t: "user_id" for t in ("voice_consent_records", "voice_profiles", "voice_settings", "voice_keys",
                                         "voice_recordings", "voice_quality_reports",
                                         "voice_speakers", "voice_speaker_takes",
                                         "delivery_addresses", "deliveries", "calendar_connections",
                                         "alert_emails")}}


async def _grant_app_role() -> None:
    """DML on every table to the app role (the deploy's grant step; a table a
    migration re-creates needs it again)."""
    app_role = APP_URL.split("//", 1)[1].split(":", 1)[0].split("@", 1)[0]
    engine = create_async_engine(ADMIN_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        for schema in ("public", "core", "ai", "personal"):
            await conn.execute(text(f"GRANT USAGE ON SCHEMA {schema} TO {app_role}"))
            await conn.execute(text(
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {app_role}"))
    await engine.dispose()


@pytest.fixture(scope="module", autouse=True)
def fresh_schema():
    """Empty schema, migrations to head as the admin role, DML grants to the app role."""

    async def reset():
        engine = create_async_engine(ADMIN_URL, poolclass=NullPool)
        async with engine.begin() as conn:
            for schema in ("core", "ai", "personal"):
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await engine.dispose()

    asyncio.run(reset())
    done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, capture_output=True,
                          text=True, env={**os.environ, "SPIDY_DATABASE_URL": ADMIN_URL})
    assert done.returncode == 0, done.stderr[-2000:]
    asyncio.run(_grant_app_role())
    yield


@pytest.fixture
async def pg():
    """The API, running as the app role against PostgreSQL. Yields (client, app engine, admin engine)."""
    app_engine = create_async_engine(APP_URL, poolclass=NullPool)
    admin_engine = create_async_engine(ADMIN_URL, poolclass=NullPool)
    maker = async_sessionmaker(bind=app_engine, expire_on_commit=False, class_=AsyncSession)

    async def _db():
        async with maker() as session:
            yield session

    nonce = InMemoryNonceCache()
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_session_factory] = lambda: maker
    app.dependency_overrides[get_nonce_cache] = lambda: nonce
    app.dependency_overrides[get_integrity_verifier] = lambda: DevIntegrityVerifier()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://pg") as client:
        yield client, app_engine, admin_engine
    app.dependency_overrides.clear()
    await app_engine.dispose()
    await admin_engine.dispose()


async def _owner(client: AsyncClient, tag: str) -> Owner:
    token, key, device_id = await _signup_login_and_register_device(client, f"iso-{tag}-{uuid.uuid4().hex[:8]}@example.com")
    seeded = await _post_signed(client, "/api/v1/compliance/demo/seed", key, device_id, token, {})
    assert seeded.status_code in (200, 201), seeded.text
    return Owner(client, token, key, device_id, seeded.json()["household_id"])


@asynccontextmanager
async def _scoped(engine, user_id: str | None, tenant_id: str | None):
    """A raw connection as the app role with the given RLS scope (or none)."""
    async with engine.connect() as conn:
        async with conn.begin():
            await conn.execute(text("SELECT set_config('app.user_id', :u, true), set_config('app.tenant_id', :t, true)"),
                               {"u": user_id or "", "t": tenant_id or ""})
            yield conn


async def _user_id(owner: Owner) -> str:
    import jwt

    return jwt.decode(owner.token, options={"verify_signature": False})["sub"]


async def test_rls_is_enabled_and_forced_on_every_scoped_table(pg) -> None:
    _client, _app, admin = pg
    async with admin.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE relkind = 'r' AND relnamespace::regnamespace::text IN ('public', 'core', 'ai', 'personal') "
            "AND relname <> 'alembic_version'"))).all()
    flags = {name: (on, forced) for name, on, forced in rows}
    assert PROTECTED <= set(flags)
    assert all(flags[t] == (True, True) for t in PROTECTED), {t: flags[t] for t in PROTECTED if flags[t] != (True, True)}
    # Any new table must be either protected or a known identity table.
    assert set(flags) - PROTECTED - IDENTITY == set()


async def test_every_table_is_in_its_schema_and_found_by_search_path(pg) -> None:
    """ADR 0031: core, ai and personal; nothing of the app's left in public."""
    from app.db.schemas import SCHEMA_OF

    _client, app_engine, admin = pg
    async with admin.connect() as conn:
        placed = dict((await conn.execute(text(
            "SELECT c.relname, n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relkind = 'r' AND n.nspname IN ('public', 'core', 'ai', 'personal')"))).all())
    assert placed.pop("alembic_version") == "public"
    assert placed == SCHEMA_OF
    # Every role finds the tables by their plain names: the database's search_path.
    async with app_engine.connect() as conn:
        assert (await conn.execute(text("SHOW search_path"))).scalar() == "public, core, ai, personal"
        for table, schema in (("documents", "personal"), ("users", "core"), ("agent_events", "ai")):
            found = (await conn.execute(text(
                "SELECT relnamespace::regnamespace::text FROM pg_class WHERE oid = to_regclass(:t)"), {"t": table})).scalar()
            assert found == schema, (table, found)


async def test_schema_move_down_and_up_keeps_rows_policies_and_grants(pg) -> None:
    """Migration 0018 down and up again on a database with data in it."""
    client, app_engine, admin = pg
    owner = await _owner(client, "schema-move")
    uid = await _user_id(owner)

    async def state() -> tuple:
        async with admin.connect() as conn:
            docs = (await conn.execute(text("SELECT count(*) FROM documents WHERE tenant_id = :h"),
                                       {"h": owner.hid})).scalar()
            # Tables made after 0018 (conversations: 0021, memory_embeddings: 0022) go with a
            # downgrade to 0017; not counted.
            policies = (await conn.execute(text(
                f"SELECT count(*) FROM pg_policies WHERE tablename NOT IN {LATER} AND policyname NOT IN {LATER_POLICIES}"))).scalar()
            forced = (await conn.execute(text(
                f"SELECT count(*) FROM pg_class WHERE relforcerowsecurity AND relname NOT IN {LATER}"))).scalar()
        return docs, policies, forced

    def alembic(*argv: str) -> None:
        done = subprocess.run([sys.executable, "-m", "alembic", *argv], cwd=BACKEND, capture_output=True, text=True,
                              env={**os.environ, "SPIDY_DATABASE_URL": ADMIN_URL})
        assert done.returncode == 0, done.stderr[-2000:]

    before = await state()
    assert before[0] > 0
    alembic("downgrade", "0017")
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT to_regclass('public.documents') IS NOT NULL"))).scalar()
        assert (await conn.execute(text(
            "SELECT count(*) FROM pg_namespace WHERE nspname IN ('core', 'ai', 'personal')"))).scalar() == 0
    assert await state() == before
    alembic("upgrade", "head")
    assert await state() == before
    async with admin.connect() as conn:  # and 0035's memory policies are back
        assert (await conn.execute(text(
            f"SELECT count(*) FROM pg_policies WHERE policyname IN {LATER_POLICIES}"))).scalar() == 3
    alembic("check")
    await _grant_app_role()  # 0021 and 0022 made their tables again
    # The app role still reads its own household, and only that, under RLS.
    async with _scoped(app_engine, uid, owner.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM documents"))).scalar() == before[0]
    async with _scoped(app_engine, uid, None) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM documents"))).scalar() == 0
    listed = await owner.get(owner.h("/documents"))
    assert listed.status_code == 200 and len(listed.json()) == before[0]


async def test_app_role_cannot_bypass_rls(pg) -> None:
    _client, app_engine, _admin = pg
    async with app_engine.connect() as conn:
        role = (await conn.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"))).one()
    assert role == (False, False)


async def test_two_households_cannot_see_or_touch_each_other(pg) -> None:
    client, app_engine, admin = pg
    a, b = await _owner(client, "a"), await _owner(client, "b")
    a_user, b_user = await _user_id(a), await _user_id(b)

    # A writes one of everything through the API, as the app role. The task is
    # sent twice with one Idempotency-Key: stored and replayed under RLS (ADR 0011).
    key = str(uuid.uuid4())
    first = await send(a, "POST", a.h("/tasks"), {"title": "A secret task"}, key=key)
    assert first.status_code == 201, first.text
    replay = await send(a, "POST", a.h("/tasks"), {"title": "A secret task"}, key=key)
    assert replay.headers.get("idempotent-replayed") == "true" and replay.json() == first.json()
    assert (await a.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": True})).status_code == 200
    assert (await a.send("POST", a.h("/memories"), {"content": "A's private note"})).status_code == 201
    assert (await a.send("POST", a.h("/expenses"), {"amount": 42, "merchant": "A shop", "category": "groceries"})).status_code == 201

    # B's own views hold none of it, and A's household paths are 404 for B.
    assert "A secret task" not in json.dumps((await b.get(b.h("/tasks"))).json())
    for rest in ("/tasks", "/members", "/documents", "/calendar", "/expenses", "/memories", "/finance/summary"):
        response = await b.get(f"/api/v1/households/{a.hid}{rest}")
        assert response.status_code == 404, (rest, response.status_code)
    assert (await b.send("POST", f"/api/v1/households/{a.hid}/tasks", {"title": "B was here"})).status_code == 404

    # The data exists (the admin role sees it)...
    async with admin.connect() as conn:
        for table, column in HOUSEHOLD_COLUMN.items():
            if table in ("calendar_events", "budgets", "invitations", "item_embeddings"):
                continue  # not every table gets rows from the seed (invitations: test_invitations_under_rls;
                # item_embeddings: test_item_embeddings_under_rls)
            count = (await conn.execute(text(f"SELECT count(*) FROM {table} WHERE {column} = :h"), {"h": a.hid})).scalar()
            assert count > 0, table

        # DC2 at rest (ADR 0010): not even the admin role sees a plaintext number.
        dump = (await conn.execute(text("SELECT string_agg(d::text, ' ') FROM documents d"))).scalar()
        assert "DEMO-" not in dump and "\\x" in dump  # ciphertext only

    # ...but with no scope the app role sees nothing at all: RLS fails closed.
    async with _scoped(app_engine, None, None) as conn:
        for table in PROTECTED:
            assert (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar() == 0, table

    # Scoped to B, nothing of A's is visible, in any table.
    async with _scoped(app_engine, b_user, b.hid) as conn:
        for table, column in HOUSEHOLD_COLUMN.items():
            assert (await conn.execute(text(f"SELECT count(*) FROM {table} WHERE {column} = :h"), {"h": a.hid})).scalar() == 0, table
        for table, column in USER_COLUMN.items():
            assert (await conn.execute(text(f"SELECT count(*) FROM {table} WHERE {column} = :u"), {"u": a_user})).scalar() == 0, table
        docs = (await conn.execute(text(
            "SELECT count(*) FROM documents d JOIN family_members m ON m.id = d.member_id"))).scalar()
        own = (await conn.execute(text("SELECT count(*) FROM family_members"))).scalar()
        assert docs > 0 and own > 0  # B still sees B's own rows

    # Scoped to B, a write into A's household is refused by WITH CHECK.
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, b_user, b.hid) as conn:
            await conn.execute(text(
                "INSERT INTO tasks (id, tenant_id, created_by, kind, title, recurrence, status, priority, visibility, source) "
                "VALUES (:id, :h, :u, 'task', 'cross-tenant', 'none', 'open', 0, 'private', 'app')"),
                {"id": str(uuid.uuid4()), "h": a.hid, "u": b_user})
    assert "row-level security" in str(refused.value).lower()

    # A user scope without a tenant sees its own user rows but no household rows.
    async with _scoped(app_engine, a_user, None) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM tasks"))).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM consents"))).scalar() > 0


async def test_agent_turn_approval_and_stream_work_under_rls(pg) -> None:
    client, _app, _admin = pg
    a = await _owner(client, "agent")
    run_id = str(uuid.uuid4())
    fake = ScriptedLLM([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="task_create",
                                                    args={"title": "Pack Adam's swim bag", "member": "Adam"})]),
        LLMResponse(text="Waiting for your confirm.", tool_calls=[]),
    ])
    app.dependency_overrides[get_llm_provider] = lambda: fake
    turn = await a.send("POST", "/api/v1/agent/message", {"text": "Add a task for Adam", "run_id": run_id})
    assert turn.status_code == 200, turn.text
    pending = turn.json()["pending_action"]
    assert pending["level"] == 2

    stream = await client.get(f"/api/v1/agent/runs/{run_id}/events", headers=a.auth)
    assert stream.status_code == 200 and "event: end" in stream.text and "event: step" in stream.text

    approved = await a.approve(pending)
    assert approved.status_code == 200 and approved.json()["action"]["status"] == "executed"
    assert any(t["title"] == "Pack Adam's swim bag" for t in (await a.get(a.h("/tasks"))).json())

    # Another account's stream for this run is empty (no step events).
    b = await _owner(client, "agent-b")
    other = await client.get(f"/api/v1/agent/runs/{run_id}/events", headers=b.auth)
    assert "event: step" not in other.text

    # The turn went to a stored conversation (ADR 0034): A's own, and only A's.
    thread = turn.json()["conversation_id"]
    [listed] = (await a.get("/api/v1/me/conversations")).json()
    assert listed["id"] == thread and listed["household_id"] == a.hid and listed["messages"] == 2
    assert (await a.get(a.h("/conversations"))).json() == [listed]
    assert (await b.get("/api/v1/me/conversations")).json() == []
    assert (await b.get(f"/api/v1/me/conversations/{thread}/messages")).status_code == 404
    app.dependency_overrides[get_llm_provider] = lambda: ScriptedLLM([LLMResponse(text="Sure.", tool_calls=[])])
    sneaky = await b.send("POST", "/api/v1/agent/message", {"text": "and?", "conversation_id": thread})
    assert sneaky.status_code == 404
    fresh = await a.send("POST", "/api/v1/agent/message", {"text": "New topic", "new_conversation": True})
    assert fresh.status_code == 200 and fresh.json()["conversation_id"] != thread
    assert (await a.send("DELETE", f"/api/v1/me/conversations/{thread}")).status_code == 204
    assert [c["title"] for c in (await a.get("/api/v1/me/conversations")).json()] == ["New topic"]


async def test_two_approvals_at_the_same_moment_run_the_action_once(pg, monkeypatch) -> None:
    client, _app, _admin = pg
    a = await _owner(client, "race")
    app.dependency_overrides[get_llm_provider] = lambda: ScriptedLLM([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="task_create",
                                                    args={"title": "Renew Adam's library card", "member": "Adam"})]),
        LLMResponse(text="Waiting for your confirm.", tool_calls=[]),
    ])
    turn = await a.send("POST", "/api/v1/agent/message", {"text": "Add a task for Adam"})
    pending = turn.json()["pending_action"]
    assert pending["level"] == 2

    # Two signed approvals (each its own nonce) race; only one may claim the action.
    # Hold each approval right after it has read the action as "pending", until both have, so they truly race
    # to claim it (without this the first can finish before the second starts, and the test proves nothing).
    from app.actions import service as actions_service

    real_get_pending, both_read = actions_service.get_pending, asyncio.Barrier(2)

    async def read_then_wait(db, **kw):
        action = await real_get_pending(db, **kw)
        await asyncio.wait_for(both_read.wait(), timeout=10)
        return action

    monkeypatch.setattr(actions_service, "get_pending", read_then_wait)
    first, second = await asyncio.gather(a.approve(pending), a.approve(pending))
    codes = sorted([first.status_code, second.status_code])
    assert codes == [200, 409], (first.text, second.text)
    lost = first if first.status_code == 409 else second
    assert lost.json()["code"] == "already_executed"
    titles = [t["title"] for t in (await a.get(a.h("/tasks"))).json()]
    assert titles.count("Renew Adam's library card") == 1
    approvals = [s for s in (await a.get("/api/v1/compliance/activity")).json()
                 if s["kind"] == "approved" and pending["id"] in json.dumps(s.get("detail"))]
    assert len(approvals) == 1  # the losing approval left no "approved" step


async def test_worker_runs_under_rls_and_notifies_once(pg, monkeypatch) -> None:
    """ADR 0012: two workers at once, as the app role; one notification per due
    item; jobs are invisible to the API's scope; nothing crosses households."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from app.worker.runner import Worker

    client, app_engine, admin = pg
    a, b = await _owner(client, "wa"), await _owner(client, "wb")
    a_user = await _user_id(a)
    doc = (await a.get(a.h("/documents"))).json()[0]
    assert (await a.send("PATCH", a.h(f"/documents/{doc['id']}"), {"number": "SYN-PG-1"})).status_code == 200

    async with admin.begin() as conn:  # make every schedule due now
        await conn.execute(text("UPDATE schedules SET next_run_at = now() - interval '1 minute'"))

    maker = async_sessionmaker(bind=app_engine, expire_on_commit=False, class_=AsyncSession)
    results = await asyncio.gather(Worker(maker, worker_id="w1").run_once(), Worker(maker, worker_id="w2").run_once())
    assert sum(r["failed"] for r in results) == 0 and sum(r["done"] for r in results) >= 2

    async def due(owner) -> int:
        overview = (await owner.get("/api/v1/compliance/overview")).json()
        return sum(1 for m in overview["members"] for d in m["documents"] if d["status"] in ("due", "urgent", "expired"))

    for owner in (a, b):
        feed = (await owner.get(owner.h("/notifications"))).json()
        # One notice per due item, plus exactly one "Today's summary" (ADR 0064),
        # written by the same scan under the same RLS scope.
        kinds = [n["kind"] for n in feed["items"]]
        assert kinds.count("daily_summary") == 1
        assert len(kinds) - 1 == await due(owner) > 0

    # ADR 0015: one scan writes its rows in one transaction, so they share
    # now(); paging must break the tie on id and still see every row once.
    whole = [n["id"] for n in (await a.get(a.h("/notifications"))).json()["items"]]
    paged, cursor = [], None
    while True:
        page = (await a.get(a.h("/notifications"), limit="2", **({"cursor": cursor} if cursor else {}))).json()
        paged += [n["id"] for n in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert paged == whole
    # ADR 0018: the live feed polls in its own sessions, which must carry the
    # request's RLS scope. Resuming from A's oldest row replays the rest under
    # it; B resuming from A's row gets a reset and none of A's rows.
    from app.notifications import router as notif_router

    monkeypatch.setattr(notif_router, "STREAM_MAX_SECONDS", 0.2)
    monkeypatch.setattr(notif_router, "STREAM_POLL_SECONDS", 0.05)
    live = await client.get("/api/v1/notifications/stream", headers={**a.auth, "Last-Event-ID": whole[-1]})
    assert live.status_code == 200
    assert live.text.count("event: notification") == len(whole) - 1
    assert f'"unread": {len(whole)}' in live.text
    theirs = await client.get("/api/v1/notifications/stream", headers={**b.auth, "Last-Event-ID": whole[-1]})
    assert "event: reset" in theirs.text and "event: notification" not in theirs.text
    assert not any(n in theirs.text for n in whole)
    # Mark all as read, under RLS, touches A's rows only.
    assert (await a.send("POST", a.h("/notifications/read-all"))).json()["marked"] == len(whole)
    assert (await a.get(a.h("/notifications"))).json()["unread"] == 0
    b_feed = (await b.get(b.h("/notifications"))).json()
    assert b_feed["unread"] == len(b_feed["items"]) > 0
    async with admin.connect() as conn:
        dupes = (await conn.execute(text(
            "SELECT count(*) FROM (SELECT tenant_id, dedupe_key FROM notifications GROUP BY 1, 2 HAVING count(*) > 1) d"
        ))).scalar()
        assert dupes == 0
        assert (await conn.execute(text("SELECT count(*) FROM domain_events WHERE dispatched_at IS NULL"))).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM jobs WHERE status <> 'done'"))).scalar() == 0

    # In A's own API scope: A's notifications, A's schedule, but no jobs (worker-only table).
    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM jobs"))).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM schedules"))).scalar() == 1
        assert (await conn.execute(text("SELECT count(*) FROM notifications WHERE tenant_id <> :h"), {"h": a.hid})).scalar() == 0
    # The API cannot queue a job, even for its own household.
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, a_user, a.hid) as conn:
            await conn.execute(text(
                "INSERT INTO jobs (id, tenant_id, kind, payload, status, run_after, attempts, max_attempts) "
                "VALUES (:id, :h, 'expiry_scan', '{}', 'queued', now(), 0, 5)"), {"id": str(uuid.uuid4()), "h": a.hid})
    assert "row-level security" in str(refused.value).lower()


async def test_identity_tables_show_only_your_own_rows(pg) -> None:
    """ADR 0014: users, devices and tokens under RLS. Sign-in still works (auth
    flag); a user scope sees only its own identity rows; nothing without a scope."""
    client, app_engine, _admin = pg
    a, b = await _owner(client, "ia"), await _owner(client, "ib")
    a_user, b_user = await _user_id(a), await _user_id(b)

    # Sign-in paths run before a user is known: login with a device, then refresh.
    email = f"iso-ic-{uuid.uuid4().hex[:8]}@example.com"
    token, _key, device_id = await _signup_login_and_register_device(client, email)
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct horse battery",
                                                         "device_id": device_id})
    assert login.status_code == 200 and login.json()["refresh_token"], login.text
    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": login.json()["refresh_token"]})
    assert refreshed.status_code == 200, refreshed.text
    assert (await client.post("/api/v1/auth/login", json={"email": email, "password": "wrong password"})).status_code == 401
    assert (await client.post("/api/v1/auth/signup", json={"email": email, "password": "correct horse battery"})).status_code == 400

    # Bearer and device signature still work, and only your own devices are listed.
    signed = await a.send("GET", "/api/v1/devices")
    assert signed.status_code == 200 and {d["id"] for d in signed.json()} == {a.device_id}

    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM users"))).scalar() == 1
        assert (await conn.execute(text("SELECT count(*) FROM devices WHERE user_id <> :u"), {"u": a_user})).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM refresh_tokens WHERE user_id <> :u"), {"u": a_user})).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM users WHERE id = :u"), {"u": b_user})).scalar() == 0

    # A user scope cannot write another user's identity rows.
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, a_user, a.hid) as conn:
            await conn.execute(text(
                "INSERT INTO devices (id, user_id, name, platform, identity_pubkey, trust_level) "
                "VALUES (:id, :u, 'x', 'android', 'k', 'basic')"), {"id": str(uuid.uuid4()), "u": b_user})
    assert "row-level security" in str(refused.value).lower()

    # The auth flag (sign-in paths only) is what opens the table across users.
    async with app_engine.connect() as conn:
        async with conn.begin():
            await conn.execute(text("SELECT set_config('app.auth', 'on', true)"))
            assert (await conn.execute(text("SELECT count(*) FROM users"))).scalar() >= 3
            assert (await conn.execute(text("SELECT count(*) FROM family_groups"))).scalar() == 0  # household data stays closed


async def test_passkeys_work_under_rls(pg) -> None:
    """ADR 0016: register, sign in and step up with a passkey as the app role.
    Login challenges (no user yet) live under the auth flag; a user scope sees
    only its own passkeys and challenges."""
    from tests.test_passkeys import SoftAuthenticator, _login, _register, b64

    client, app_engine, admin = pg
    a, b = await _owner(client, "pa"), await _owner(client, "pb")
    a_user = await _user_id(a)
    ka, kb = SoftAuthenticator(), SoftAuthenticator()
    assert (await _register(a, ka)).status_code == 201
    assert (await _register(b, kb)).status_code == 201
    resp, _ = await _login(client, ka, device_id=a.device_id)
    assert resp.status_code == 200 and resp.json()["refresh_token"], resp.text
    dup = SoftAuthenticator()
    dup.key, dup.cred_id = ka.key, ka.cred_id
    assert (await _register(b, dup)).status_code == 409  # A's credential id, seen through the auth flag only

    # Step-up on an L4 action, as the app role.
    action = (await a.send("POST", "/api/v1/me/export")).json()
    async with admin.begin() as conn:
        await conn.execute(text("UPDATE pending_actions SET level = 4 WHERE id = :i"), {"i": action["id"]})
    opts = (await client.post(f"/api/v1/actions/{action['id']}/step-up/options", headers=a.auth)).json()
    header = b64(json.dumps({"challenge_id": opts["challenge_id"], "credential": ka.get(opts["options"])}).encode())
    path = f"/api/v1/actions/{action['id']}/authorize"
    raw = json.dumps({"payload_hash": action["payload_hash"]}).encode()
    from tests.signing_helper import sign_headers

    headers = {**sign_headers(a.key, device_id=a.device_id, method="POST", path=path, body=raw), **a.auth,
               "Content-Type": "application/json", "X-Spidy-StepUp": header}
    done = await client.post(path, content=raw, headers=headers)
    assert done.status_code == 200 and done.json()["action"]["status"] == "executed", done.text

    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM passkeys"))).scalar() == 1
        assert (await conn.execute(text("SELECT count(*) FROM webauthn_challenges WHERE user_id IS DISTINCT FROM :u"),
                                   {"u": a_user})).scalar() == 0  # not B's, and not the login challenges
    async with _scoped(app_engine, None, None) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM webauthn_challenges"))).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM passkeys"))).scalar() == 0


@asynccontextmanager
async def _flagged(engine, *, user_id: str | None = None):
    """A raw connection with the auth flag set (and optionally a user scope)."""
    async with engine.connect() as conn:
        async with conn.begin():
            await conn.execute(text("SELECT set_config('app.auth', 'on', true), set_config('app.user_id', :u, true)"),
                               {"u": user_id or ""})
            yield conn


async def test_separate_sign_in_role(pg, monkeypatch) -> None:
    """ADR 0020. While spidy_personal_auth cannot log in, the flag path works
    (every test above). Once it can, sign-in runs as that role, which reads
    only the identity columns it needs and no household table, and the main
    app role's flag no longer opens anything."""
    from app.db import session as db_session

    client, app_engine, admin = pg
    email, password = f"authrole-{uuid.uuid4().hex[:8]}@example.com", "correct horse battery"
    before_token, _, _ = await _signup_login_and_register_device(client, email)  # flag path, role not in use
    assert before_token
    async with _flagged(app_engine) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM users"))).scalar() > 0  # the flag opens users today

    auth_url = "postgresql+asyncpg://spidy_personal_auth:local-test-only@" + APP_URL.split("@", 1)[1]
    async with admin.begin() as conn:
        await conn.execute(text("ALTER ROLE spidy_personal_auth LOGIN PASSWORD 'local-test-only'"))
    auth_engine = create_async_engine(auth_url, poolclass=NullPool)
    try:
        # The main app role, even with the flag set, now sees only its own user's rows.
        async with _flagged(app_engine) as conn:
            assert (await conn.execute(text("SELECT count(*) FROM users"))).scalar() == 0
            assert (await conn.execute(text("SELECT count(*) FROM devices"))).scalar() == 0
        # Without the sign-in pool configured, sign-in fails closed.
        refused = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert refused.status_code == 401

        auth_maker = async_sessionmaker(bind=auth_engine, expire_on_commit=False, class_=AsyncSession)
        monkeypatch.setattr(db_session, "get_auth_session_factory", lambda: auth_maker)

        # Sign-up, login, a device, a signed request, refresh and passkey login options, all as the sign-in role.
        email2 = f"authrole2-{uuid.uuid4().hex[:8]}@example.com"
        token, key, device_id = await _signup_login_and_register_device(client, email2)
        seeded = await _post_signed(client, "/api/v1/compliance/demo/seed", key, device_id, token, {})
        assert seeded.status_code in (200, 201), seeded.text  # the device signature was checked as the sign-in role
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200 and login.json()["access_token"]
        again = await client.post("/api/v1/auth/login",
                                  json={"email": email, "password": password, "device_id": device_id})
        assert again.status_code == 401  # another account's device
        b = await client.post("/api/v1/auth/login", json={"email": email, "password": "wrong password"})
        assert b.status_code == 401
        options = await client.post("/api/v1/auth/passkey/login/options", json={})
        assert options.status_code == 200, options.text

        own = await client.post("/api/v1/auth/login", json={"email": email2, "password": password, "device_id": device_id})
        assert own.status_code == 200 and own.json()["refresh_token"]
        rotated = await client.post("/api/v1/auth/refresh", json={"refresh_token": own.json()["refresh_token"]})
        assert rotated.status_code == 200 and rotated.json()["refresh_token"]

        # What the sign-in role itself can and cannot do.
        async with _flagged(auth_engine) as conn:
            keys = (await conn.execute(text("SELECT count(*) FROM (SELECT id, user_id, identity_pubkey, revoked_at FROM devices) d"))).scalar()
            assert keys >= 2  # across users, for the signature check
        for denied in ("SELECT name FROM devices", "SELECT count(*) FROM family_groups", "SELECT count(*) FROM documents",
                       "SELECT count(*) FROM agent_events", "UPDATE users SET status = 'active'",
                       "DELETE FROM refresh_tokens"):
            with pytest.raises(Exception) as err:
                async with _flagged(auth_engine) as conn:
                    await conn.execute(text(denied))
            assert "permission denied" in str(err.value).lower(), denied
        async with auth_engine.connect() as conn:  # no flag: nothing visible
            assert (await conn.execute(text("SELECT count(*) FROM users"))).scalar() == 0
    finally:
        async with admin.begin() as conn:
            await conn.execute(text("ALTER ROLE spidy_personal_auth NOLOGIN PASSWORD NULL"))
        await auth_engine.dispose()
    async with _flagged(app_engine) as conn:  # switched off again: the flag path is back
        assert (await conn.execute(text("SELECT count(*) FROM users"))).scalar() > 0


@asynccontextmanager
async def _as_worker(engine, *, user_id: str | None = None, tenant_id: str | None = None):
    """A raw connection with the worker flag set (and optionally a household scope)."""
    async with engine.connect() as conn:
        async with conn.begin():
            await conn.execute(text("SELECT set_config('app.worker', 'on', true), set_config('app.user_id', :u, true), "
                                    "set_config('app.tenant_id', :t, true)"), {"u": user_id or "", "t": tenant_id or ""})
            yield conn


async def test_separate_worker_role(pg) -> None:
    """ADR 0021. While spidy_personal_worker cannot log in, the worker flag works
    on the main role (test_worker_runs_under_rls_and_notifies_once). Once it can,
    the worker runs as that role, which reaches the job tables and only the
    household tables the expiry scan reads, and the main role's flag opens nothing."""
    from app.core.time import utcnow
    from app.worker.runner import Worker

    client, app_engine, admin = pg
    a, b = await _owner(client, "wra"), await _owner(client, "wrb")
    doc = (await a.get(a.h("/documents"))).json()[0]
    # A saved document is an outbox event; the worker turns it into a scan job.
    assert (await a.send("PATCH", a.h(f"/documents/{doc['id']}"), {"number": "SYN-PG-W1"})).status_code == 200
    async with admin.begin() as conn:
        await conn.execute(text("UPDATE schedules SET next_run_at = now() - interval '1 minute'"))
    async with _as_worker(app_engine) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM schedules"))).scalar() >= 2  # the flag works today

    worker_url = "postgresql+asyncpg://spidy_personal_worker:local-test-only@" + APP_URL.split("@", 1)[1]
    async with admin.begin() as conn:
        await conn.execute(text("ALTER ROLE spidy_personal_worker LOGIN PASSWORD 'local-test-only'"))
    worker_engine = create_async_engine(worker_url, poolclass=NullPool)
    try:
        # The main app role, even with the worker flag, now sees no job, schedule or outbox row.
        async with _as_worker(app_engine) as conn:
            for table in ("jobs", "schedules", "domain_events"):
                assert (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar() == 0, table
        app_maker = async_sessionmaker(bind=app_engine, expire_on_commit=False, class_=AsyncSession)
        idle = await Worker(app_maker, worker_id="main-role").run_once()
        assert idle == {"scheduled": 0, "dispatched": 0, "done": 0, "retried": 0, "failed": 0}

        # The worker role: two workers at once, schedules, the outbox, scans and the key sweep.
        maker = async_sessionmaker(bind=worker_engine, expire_on_commit=False, class_=AsyncSession)
        started = utcnow()
        results = await asyncio.gather(Worker(maker, worker_id="wr1").run_once(),
                                       Worker(maker, worker_id="wr2").run_once())
        assert sum(r["failed"] + r["retried"] for r in results) == 0, results
        assert sum(r["scheduled"] for r in results) >= 3 and sum(r["dispatched"] for r in results) >= 1, results
        async with admin.connect() as conn:
            kinds = set((await conn.execute(text(
                "SELECT kind FROM jobs WHERE status = 'done' AND finished_at >= :t AND payload::jsonb ? 'result'"),
                {"t": started})).scalars())
            assert {"expiry_scan", "idempotency_sweep", "account_purge"} <= kinds
            assert (await conn.execute(text("SELECT count(*) FROM domain_events WHERE dispatched_at IS NULL"))).scalar() == 0
        for owner in (a, b):
            assert len((await owner.get(owner.h("/notifications"))).json()["items"]) > 0

        # What the worker role itself cannot do, even with the flag and a household scope.
        a_user = await _user_id(a)
        for denied in ("SELECT email FROM users", "SELECT count(*) FROM devices", "SELECT count(*) FROM refresh_tokens",
                       "SELECT count(*) FROM tasks", "SELECT count(*) FROM expenses",
                       # memories: the purge may read id and deleted_at only (0035, ADR 0060), as with users
                       "SELECT content FROM memory_records", "SELECT owner_user_id FROM memory_records",
                       "UPDATE memory_records SET content = content",
                       "SELECT count(*) FROM conversation_messages", "SELECT count(*) FROM conversations",
                       "SELECT count(*) FROM memory_embeddings", "SELECT count(*) FROM insights",
                       "SELECT response_body FROM idempotency_keys",
                       "UPDATE documents SET expiry_date = expiry_date", "UPDATE family_groups SET name = name",
                       "DELETE FROM jobs", "DELETE FROM notifications",
                       # email alerts (0036, ADR 0067): never the code hash or an action's arguments
                       "SELECT code_sha256 FROM delivery_addresses", "SELECT args FROM pending_actions",
                       "UPDATE notifications SET title = title", "UPDATE delivery_addresses SET address = address"):
            with pytest.raises(Exception) as err:
                async with _as_worker(worker_engine, user_id=a_user, tenant_id=a.hid) as conn:
                    await conn.execute(text(denied))
            assert "permission denied" in str(err.value).lower(), denied
        async with worker_engine.connect() as conn:  # no flag, no scope: nothing visible
            for table in ("jobs", "schedules", "family_groups", "documents"):
                assert (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar() == 0, table
        async with _as_worker(worker_engine, user_id=a_user, tenant_id=a.hid) as conn:
            # What the alert_email job reads and writes (ADR 0067).
            await conn.execute(text("SELECT id, address, verified_at, alerts_since FROM delivery_addresses "
                                    "WHERE channel = 'email'"))
            await conn.execute(text("SELECT tool_id, status, expires_at FROM pending_actions"))
            await conn.execute(text("SELECT count(*) FROM alert_emails"))
            await conn.execute(text("SELECT id FROM notifications WHERE emailed_at IS NULL FOR UPDATE SKIP LOCKED"))
            await conn.execute(text("UPDATE notifications SET emailed_at = emailed_at"))
        async with _as_worker(worker_engine, user_id=a_user, tenant_id=a.hid) as conn:
            # In a job's household scope it sees that household only.
            assert (await conn.execute(text("SELECT count(DISTINCT tenant_id) FROM documents"))).scalar() == 1
    finally:
        async with admin.begin() as conn:
            await conn.execute(text("ALTER ROLE spidy_personal_worker NOLOGIN PASSWORD NULL"))
        await worker_engine.dispose()
    async with _as_worker(app_engine) as conn:  # switched off again: the flag path is back
        assert (await conn.execute(text("SELECT count(*) FROM jobs"))).scalar() > 0


async def test_memberships_under_rls(pg) -> None:
    """ADR 0022: a user reads their own memberships before any household is in
    scope; nobody reads or writes another household's memberships."""
    client, app_engine, _admin = pg
    a, b = await _owner(client, "ma"), await _owner(client, "mb")
    a_user, b_user = await _user_id(a), await _user_id(b)
    async with _scoped(app_engine, a_user, None) as conn:  # user scope only, as at sign-in
        rows = (await conn.execute(text("SELECT tenant_id::text, status FROM memberships"))).all()
        assert rows == [(a.hid, "active")]
        assert (await conn.execute(text(
            "SELECT count(*) FROM memberships m JOIN roles r ON r.id = m.role_id WHERE r.code = 'owner'"))).scalar() == 1
    async with _scoped(app_engine, b_user, b.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM memberships WHERE tenant_id = :h"), {"h": a.hid})).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM memberships"))).scalar() == 1  # B's own
    # B cannot add itself to A's household, even naming A's id.
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, b_user, b.hid) as conn:
            await conn.execute(text(
                "INSERT INTO memberships (id, tenant_id, user_id, role_id, status) "
                "SELECT :id, :h, :u, id, 'active' FROM roles WHERE code = 'owner'"),
                {"id": str(uuid.uuid4()), "h": a.hid, "u": b_user})
    assert "row-level security" in str(refused.value).lower()
    # Nor change A's membership from its own scope (the row is invisible, so nothing updates).
    async with _scoped(app_engine, b_user, b.hid) as conn:
        changed = await conn.execute(text("UPDATE memberships SET status = 'removed' WHERE tenant_id = :h"), {"h": a.hid})
        assert changed.rowcount == 0
    assert (await a.get(a.h("/tasks"))).status_code == 200


async def test_an_adult_member_under_rls(pg) -> None:
    """ADR 0023: an adult member reaches the owner's household through the API
    with their role's limits; the household row is readable in its scope but
    only the owner may change it."""
    client, app_engine, admin = pg
    a, c = await _owner(client, "adult-a"), await _owner(client, "adult-c")
    a_user, c_user = await _user_id(a), await _user_id(c)
    own_hid = c.hid
    assert (await a.send("POST", a.h("/tasks"), {"title": "A private task"})).status_code == 201
    async with admin.begin() as conn:
        await conn.execute(text(
            "INSERT INTO memberships (id, tenant_id, user_id, role_id, member_id, status) "
            "SELECT :id, :h, :u, r.id, m.id, 'active' FROM roles r, family_members m "
            "WHERE r.code = 'adult' AND m.tenant_id = :h AND m.full_name = 'Lina Haddad'"),
            {"id": str(uuid.uuid4()), "h": a.hid, "u": c_user})
    c.hid = a.hid
    tasks = (await c.get(c.h("/tasks"), status="all")).json()
    assert tasks and "A private task" not in {t["title"] for t in tasks}
    docs = (await c.get(c.h("/documents"))).json()
    assert docs and {d["member"] for d in docs} == {"Lina Haddad"}
    assert (await c.get(c.h("/members"))).status_code == 403
    assert (await c.send("POST", c.h("/tasks"), {"title": "C was here"})).status_code == 201

    # The household row: C's own scope sees only C's household; A's scope shows A's row read-only.
    async with _scoped(app_engine, c_user, None) as conn:
        assert {r for (r,) in (await conn.execute(text("SELECT id::text FROM family_groups"))).all()} == {own_hid}
    async with _scoped(app_engine, c_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM family_groups WHERE id = :h"), {"h": a.hid})).scalar() == 1
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, c_user, a.hid) as conn:
            await conn.execute(text("UPDATE family_groups SET name = 'taken' WHERE id = :h"), {"h": a.hid})
    assert "row-level security" in str(refused.value).lower()
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT name FROM family_groups WHERE id = :h"), {"h": a.hid})).scalar() != "taken"
    assert a_user != c_user


async def test_invitations_under_rls(pg) -> None:
    """ADR 0024: an owner invites (L4, passkey step-up) and another owner joins
    through the link, all as the app role. Invitation rows exist only in their
    household's scope; a tampered link opens nothing."""
    from app.db.models.membership import Invitation
    from app.household import invites
    from tests.test_invitations import _invite
    from tests.test_passkeys import SoftAuthenticator, _register

    client, app_engine, admin = pg
    a, b = await _owner(client, "inv-a"), await _owner(client, "inv-b")
    a_user, b_user = await _user_id(a), await _user_id(b)
    own_hid = b.hid
    authn = SoftAuthenticator()
    assert (await _register(a, authn)).status_code == 201
    lina = next(m["id"] for m in (await a.get(a.h("/members"))).json() if m["full_name"] == "Lina Haddad")
    token = await _invite(a, authn, "adult", lina)

    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM invitations"))).scalar() == 1
    for scope in (own_hid, None):
        async with _scoped(app_engine, b_user, scope) as conn:
            assert (await conn.execute(text("SELECT count(*) FROM invitations"))).scalar() == 0
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, b_user, own_hid) as conn:
            await conn.execute(text(
                "INSERT INTO invitations (id, tenant_id, role_id, status, expires_at) "
                "SELECT :id, :h, id, 'pending', now() + interval '1 day' FROM roles WHERE code = 'owner'"),
                {"id": str(uuid.uuid4()), "h": a.hid})
    assert "row-level security" in str(refused.value).lower()

    # The seal covers the household id: B's household with A's seal is refused.
    inv_id, _ = invites.read_token(token)
    other = invites.token_for(Invitation(id=inv_id, tenant_id=uuid.UUID(own_hid)))
    assert (await b.get(f"/api/v1/invitations/{token[:22] + other[22:43] + token[43:]}")).status_code == 404

    preview = (await b.get(f"/api/v1/invitations/{token}")).json()
    assert preview["household_id"] == a.hid and preview["member"] == "Lina Haddad"
    joined = await b.send("POST", f"/api/v1/invitations/{token}/accept")
    assert joined.status_code == 200, joined.text
    assert (await b.get("/api/v1/compliance/overview")).json()["household"]["id"] == own_hid  # its own, still
    b.hid = a.hid
    assert {d["member"] for d in (await b.get(b.h("/documents"))).json()} == {"Lina Haddad"}
    assert (await b.get(b.h("/members"))).status_code == 403
    async with admin.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT r.code, m.status FROM memberships m JOIN roles r ON r.id = m.role_id "
            "WHERE m.tenant_id = :h AND m.user_id = :u"), {"h": a.hid, "u": b_user})).all()
        assert rows == [("adult", "active")]
        assert (await conn.execute(text("SELECT status FROM invitations WHERE id = :i"), {"i": str(inv_id)})).scalar() == "accepted"

    # ADR 0028: GET /households reads each household in its own scope; the
    # joined one appears with its role, and the owner still sees only theirs.
    listed = (await b.get("/api/v1/households")).json()
    assert [(h["id"], h["role"], h["primary"]) for h in listed] == [(own_hid, "owner", True), (a.hid, "adult", False)]
    assert listed[1]["name"] and listed[1]["member_id"] == lina
    assert [h["id"] for h in (await a.get("/api/v1/households")).json()] == [a.hid]
    assert "roles.manage" not in listed[1]["permissions"] and "documents.read_own" in listed[1]["permissions"]

    # W71 (ADR 0033): the worker, as its own role, tells the owner once; the joiner is told nothing.
    from app.worker.runner import Worker
    from tests.test_account_deletion import _approve
    worker_url = "postgresql+asyncpg://spidy_personal_worker:local-test-only@" + APP_URL.split("@", 1)[1]
    async with admin.begin() as conn:
        await conn.execute(text("ALTER ROLE spidy_personal_worker LOGIN PASSWORD 'local-test-only'"))
    worker_engine = create_async_engine(worker_url, poolclass=NullPool)
    try:
        maker = async_sessionmaker(bind=worker_engine, expire_on_commit=False, class_=AsyncSession)
        for _ in range(2):
            stats = await Worker(maker, worker_id="notice").run_once()
            assert stats["failed"] + stats["retried"] == 0, stats
    finally:
        async with admin.begin() as conn:
            await conn.execute(text("ALTER ROLE spidy_personal_worker NOLOGIN PASSWORD NULL"))
        await worker_engine.dispose()
    notices = [n for n in (await a.get(a.h("/notifications"))).json()["items"] if n["kind"] == "invitation_accepted"]
    assert len(notices) == 1 and notices[0]["subject"] == {"invitation_id": str(inv_id), "role": "adult", "member_id": lina}
    assert not [n for n in (await b.get(b.h("/notifications"))).json()["items"] if n["kind"] == "invitation_accepted"]

    # roles.manage (ADR 0033): the owner turns the adult into a viewer at L4, as the app role.
    theirs = next(m for m in (await a.get(a.h("/memberships"))).json() if not m["you"])
    assert theirs["member"] == "Lina Haddad" and (await b.get(b.h("/memberships"))).status_code == 403
    action = (await a.send("PATCH", a.h(f"/memberships/{theirs['id']}"), {"role": "viewer"})).json()
    await _approve(a, action, authn)
    assert [(h["id"], h["role"]) for h in (await b.get("/api/v1/households")).json()][1] == (a.hid, "viewer")
    assert (await b.get(b.h("/documents"))).status_code == 403
    async with admin.connect() as conn:
        assert (await conn.execute(text(
            "SELECT r.code FROM memberships m JOIN roles r ON r.id = m.role_id WHERE m.tenant_id = :h AND m.user_id = :u"),
            {"h": a.hid, "u": b_user})).scalar() == "viewer"


async def test_notification_preferences_under_rls(pg) -> None:
    """ADR 0027: a user's own rows only. Set and read through the API as the app
    role; another user sees and writes none of them."""
    client, app_engine, admin = pg
    a, b = await _owner(client, "npa"), await _owner(client, "npb")
    a_user, b_user = await _user_id(a), await _user_id(b)
    path = "/api/v1/me/notification-preferences"
    changed = await a.send("PATCH", path, {"push": {"quiet_hours": {"from": "23:00", "to": "06:00"}},
                                           "digest": {"enabled": True}})
    assert changed.status_code == 200, changed.text
    assert (await a.get(path)).json()["push"]["quiet_hours"] == {"from": "23:00", "to": "06:00"}
    assert (await b.get(path)).json()["push"]["quiet_hours"] == {"from": "22:00", "to": "07:00"}
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM notification_preferences WHERE user_id = :u"),
                                   {"u": a_user})).scalar() == 2
    async with _scoped(app_engine, b_user, b.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM notification_preferences"))).scalar() == 0
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, b_user, b.hid) as conn:
            await conn.execute(text("INSERT INTO notification_preferences (user_id, channel, enabled) "
                                    "VALUES (:u, 'in_app', true)"), {"u": a_user})
    assert "row-level security" in str(refused.value).lower()


async def test_voice_under_rls(pg, monkeypatch, tmp_path) -> None:
    """ADR 0041, ADR 0042: every voice table is the user's own. Consent, a profile, a take with its
    quality report and the voice key are written through the API as the app role; another user
    reads and writes none of them. Deleting the voice is an L3 approval that runs as the app role."""
    from app.core.config import get_settings
    from tests.test_voice import consent_body, take

    settings = get_settings()
    monkeypatch.setattr(settings, "voice_enabled", True)
    monkeypatch.setattr(settings, "voice_store_dir", str(tmp_path / "voice"))
    client, app_engine, admin = pg
    a, b = await _owner(client, "voice-a"), await _owner(client, "voice-b")
    a_user, b_user = await _user_id(a), await _user_id(b)
    assert (await a.send("POST", "/api/v1/me/voice/consent", consent_body())).status_code == 201
    made = await a.send("POST", "/api/v1/me/voice/profiles", {"name": "Synthetic"})
    assert made.status_code == 201, made.text
    profile = made.json()["id"]
    added = await a.send("POST", f"/api/v1/me/voice/profiles/{profile}/recordings", take("en-sta-01"))
    assert added.status_code == 201 and added.json()["recording"]["status"] == "accepted", added.text
    # B has given no consent: refused before any lookup, so A's profile is not revealed either way.
    assert (await b.get(f"/api/v1/me/voice/profiles/{profile}")).status_code == 409
    tables = ("voice_consent_records", "voice_profiles", "voice_keys", "voice_recordings", "voice_quality_reports")
    async with admin.connect() as conn:
        for table in tables:
            assert (await conn.execute(text(f"SELECT count(*) FROM {table} WHERE user_id = :u"),
                                       {"u": a_user})).scalar() == 1, table
    async with _scoped(app_engine, b_user, b.hid) as conn:
        for table in (*tables, "voice_settings"):
            assert (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar() == 0, table
        assert (await conn.execute(text("UPDATE voice_profiles SET state = 'inactive' WHERE id = :p"),
                                   {"p": profile})).rowcount == 0
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, b_user, b.hid) as conn:
            await conn.execute(text("INSERT INTO voice_settings (user_id, personal_voice_mode, speed, latency_mode, "
                                    "replay_cache_hours, language_routes) VALUES (:u, true, 1.0, 'balanced', 0, '')"),
                               {"u": a_user})
    assert "row-level security" in str(refused.value).lower()
    # With consent, B still cannot reach A's takes; A's L3 deletion erases them as the app role.
    assert (await b.send("POST", "/api/v1/me/voice/consent", consent_body())).status_code == 201
    assert (await b.get(f"/api/v1/me/voice/profiles/{profile}/recordings")).status_code == 404
    action = await a.send("DELETE", f"/api/v1/me/voice/profiles/{profile}")
    assert action.status_code == 202, action.text
    assert (await a.approve(action.json())).json()["action"]["status"] == "executed"
    async with admin.connect() as conn:
        row = (await conn.execute(text("SELECT status, object_key FROM voice_recordings WHERE user_id = :u"),
                                  {"u": a_user})).one()
        assert row.status == "deleted" and row.object_key is None


async def test_usage_records_under_rls(pg) -> None:
    """ADR 0030: the meter writes as the app role, in the household's scope.
    The rows are append-only (no update or delete policy) and another
    account sees and adds none of them."""
    client, app_engine, admin = pg
    a, b = await _owner(client, "usage-a"), await _owner(client, "usage-b")
    a_user, b_user = await _user_id(a), await _user_id(b)
    app.dependency_overrides[get_llm_provider] = lambda: ScriptedLLM([LLMResponse(
        text="Hello.", tool_calls=[], usage={"model": "gemini-3.5-flash-lite", "prompt_tokens": 1000, "output_tokens": 100})])
    assert (await a.send("POST", a.h("/agent/messages"), {"text": "hi"})).status_code == 200
    used = (await a.get(a.h("/usage"))).json()
    assert used["ai_actions"] == 1 and used["cost_usd"] == "0.000550"

    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM usage_records"))).scalar() == 1
        assert (await conn.execute(text("UPDATE usage_records SET tokens_in = 0"))).rowcount == 0
        assert (await conn.execute(text("DELETE FROM usage_records"))).rowcount == 0
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT tokens_in FROM usage_records WHERE tenant_id = :h"),
                                   {"h": a.hid})).scalar() == 1000  # unchanged
    async with _scoped(app_engine, b_user, b.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM usage_records"))).scalar() == 0
    insert = ("INSERT INTO usage_records (id, tenant_id, user_id, execution_id, kind, model_id, tokens_in, tokens_out, "
              "cost_usd, price_known, latency_ms) VALUES (:id, :h, :u, :id, 'agent_turn', 'm', 0, 0, 0, true, 0)")
    for tenant, user in ((a.hid, b_user), (None, a_user)):  # into A's household, or as A without a household
        with pytest.raises(Exception) as refused:
            async with _scoped(app_engine, b_user, b.hid) as conn:
                await conn.execute(text(insert), {"id": str(uuid.uuid4()), "h": tenant, "u": user})
        assert "row-level security" in str(refused.value).lower()
    async with _scoped(app_engine, b_user, None) as conn:  # B's own row before a household: allowed
        await conn.execute(text(insert), {"id": str(uuid.uuid4()), "h": None, "u": b_user})
    async with _scoped(app_engine, a_user, None) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM usage_records WHERE tenant_id IS NULL"))).scalar() == 0


async def test_account_purge_under_rls(pg) -> None:
    """ADR 0032: with the worker flag only deleted accounts are visible, and the
    purge erases one 30 days on, its household going with it by the cascade."""
    from app.core.time import utcnow
    from app.db.tenancy import set_context
    from app.worker.runner import Worker, enqueue
    from tests.test_passkeys import SoftAuthenticator, _authorize, _register, _step_up

    client, app_engine, admin = pg
    gone, kept = await _owner(client, "purge-gone"), await _owner(client, "purge-kept")
    authn = SoftAuthenticator()
    assert (await _register(gone, authn)).status_code == 201
    action = (await gone.send("POST", "/api/v1/me/delete")).json()
    done = await _authorize(gone, action, await _step_up(gone, action, authn))
    assert done.status_code == 200 and done.json()["action"]["status"] == "executed", done.text
    gone_id, kept_id = await _user_id(gone), await _user_id(kept)

    async with _as_worker(app_engine) as conn:
        visible = {str(u) for u in (await conn.execute(text("SELECT id FROM users"))).scalars()}
        assert gone_id in visible and kept_id not in visible
        assert (await conn.execute(text("DELETE FROM users WHERE id = :k"), {"k": kept_id})).rowcount == 0
    async with _scoped(app_engine, None, None) as conn:  # no flag: nothing
        assert (await conn.execute(text("SELECT count(*) FROM users"))).scalar() == 0

    maker = async_sessionmaker(bind=app_engine, expire_on_commit=False, class_=AsyncSession)

    async def purge() -> dict:
        async with maker() as db:
            await set_context(db, None, worker=True)
            await enqueue(db, kind="account_purge", tenant_id=None, payload={}, now=utcnow())
            await db.commit()
        result = await Worker(maker, worker_id="purge").run_once()
        assert result["failed"] == 0 and result["retried"] == 0, result
        return result

    await purge()  # too early: nothing erased
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM users WHERE id = :u"), {"u": gone_id})).scalar() == 1
        await conn.execute(text("UPDATE users SET deleted_at = now() - interval '31 days' WHERE id = :u"), {"u": gone_id})
        await conn.commit()
    await purge()
    async with admin.connect() as conn:
        for sql, args in (("SELECT count(*) FROM users WHERE id = :u", {"u": gone_id}),
                          ("SELECT count(*) FROM family_groups WHERE id = :h", {"h": gone.hid}),
                          ("SELECT count(*) FROM family_members WHERE tenant_id = :h", {"h": gone.hid}),
                          ("SELECT count(*) FROM documents WHERE tenant_id = :h", {"h": gone.hid}),
                          ("SELECT count(*) FROM devices WHERE user_id = :u", {"u": gone_id})):
            assert (await conn.execute(text(sql), args)).scalar() == 0, sql
        assert (await conn.execute(text("SELECT count(*) FROM documents WHERE tenant_id = :h"), {"h": kept.hid})).scalar() > 0
    assert len((await kept.get(kept.h("/documents"))).json()) > 0


async def test_demo_accounts_under_rls(pg, monkeypatch) -> None:
    """ADR 0048: POST /demo/start works under the auth scope; with the worker flag a
    demo account is visible only once it has ended, and the purge erases it with
    its household. A running demo and a real account stay."""
    from app.core.config import get_settings
    from app.core.time import utcnow
    from app.db.tenancy import set_context
    from app.worker.runner import Worker, enqueue
    from tests.test_demo import _start

    client, app_engine, admin = pg
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    ended, running = await _start(client), await _start(client)
    real = await _owner(client, "demo-real")
    ended_id, running_id, real_id = await _user_id(ended), await _user_id(running), await _user_id(real)

    async with _as_worker(app_engine) as conn:  # nothing has ended yet
        visible = {str(u) for u in (await conn.execute(text("SELECT id FROM users"))).scalars()}
        assert not visible & {ended_id, running_id, real_id}
    async with admin.connect() as conn:
        await conn.execute(text("UPDATE users SET demo_expires_at = now() - interval '1 minute' WHERE id = :u"),
                           {"u": ended_id})
        await conn.commit()
    async with _as_worker(app_engine) as conn:
        visible = {str(u) for u in (await conn.execute(text("SELECT id FROM users"))).scalars()}
        assert ended_id in visible and not visible & {running_id, real_id}
        assert (await conn.execute(text("DELETE FROM users WHERE id = :r"), {"r": running_id})).rowcount == 0

    maker = async_sessionmaker(bind=app_engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as db:
        await set_context(db, None, worker=True)
        await enqueue(db, kind="account_purge", tenant_id=None, payload={}, now=utcnow())
        await db.commit()
    result = await Worker(maker, worker_id="demo-purge").run_once()
    assert result["failed"] == 0 and result["retried"] == 0, result
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM users WHERE id = :u"), {"u": ended_id})).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM family_groups WHERE id = :h"), {"h": ended.hid})).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM users WHERE id IN (:a, :b)"),
                                   {"a": running_id, "b": real_id})).scalar() == 2
    assert len((await running.get(running.h("/documents"))).json()) > 0


async def test_insights_under_rls(pg) -> None:
    """ADR 0049: SPIDY learns writes suggestions as the app role, in the person's
    own scope. Another adult in the same household sees none and cannot write
    one for them; the worker role cannot read them."""
    client, app_engine, admin = pg
    a, c = await _owner(client, "learn-a"), await _owner(client, "learn-c")
    a_user, c_user = await _user_id(a), await _user_id(c)
    assert (await a.send("PUT", "/api/v1/me/consents/learning", {"granted": True})).status_code == 200
    found = (await a.get(a.h("/insights"))).json()
    assert found["enabled"] and {i["kind"] for i in found["items"]} == {"repeating_bill", "late_payment", "renewal_lead"}
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM insights WHERE user_id = :u"), {"u": a_user})).scalar() == 3
        assert (await conn.execute(text(
            "SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relname = 'insights'"
        ))).scalar() == "ai"
    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM insights"))).scalar() == 3
    async with _scoped(app_engine, a_user, c.hid) as conn:  # A's own scope, the wrong household
        assert (await conn.execute(text("SELECT count(*) FROM insights"))).scalar() == 0

    async with admin.begin() as conn:  # C joins A's household as an adult
        await conn.execute(text(
            "INSERT INTO memberships (id, tenant_id, user_id, role_id, member_id, status) "
            "SELECT :id, :h, :u, r.id, m.id, 'active' FROM roles r, family_members m "
            "WHERE r.code = 'adult' AND m.tenant_id = :h AND m.full_name = 'Lina Haddad'"),
            {"id": str(uuid.uuid4()), "h": a.hid, "u": c_user})
    async with _scoped(app_engine, c_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM insights"))).scalar() == 0
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, c_user, a.hid) as conn:
            await conn.execute(text(
                "INSERT INTO insights (id, tenant_id, user_id, kind, key, params, proposal, status) "
                "VALUES (:id, :h, :owner, 'repeating_bill', 'x', '{}', '{}', 'open')"),
                {"id": str(uuid.uuid4()), "h": a.hid, "owner": a_user})
    assert "row-level security" in str(refused.value).lower()

    # Accepting saves the task as the app role and keeps the answer.
    item = next(i for i in found["items"] if i["kind"] == "repeating_bill")
    accepted = await a.send("POST", a.h(f"/insights/{item['id']}/accept"))
    assert accepted.status_code == 201, accepted.text
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT status FROM insights WHERE id = :i"), {"i": item["id"]})).scalar() == "accepted"


async def test_data_key_rotation_under_forced_rls(pg, monkeypatch) -> None:
    """ADR 0026. The rotation tool needs the table owner: the app role is refused and
    nothing changes. A non-superuser owner, which FORCE RLS would otherwise blind,
    re-wraps every household's data key, and FORCE is on again afterwards."""
    from app.ops.data_key import run
    from app.security import fieldcrypt
    from app.security.fieldcrypt import KeyRing, LocalKeyProvider

    client, app_engine, admin = pg
    a, b = await _owner(client, "rota"), await _owner(client, "rotb")
    before = {o.hid: {d["id"]: (await o.get(o.h(f"/documents/{d['id']}"))).json()["number"]
                      for d in (await o.get(o.h("/documents"))).json()} for o in (a, b)}
    old = fieldcrypt.key_provider()
    new = LocalKeyProvider("test-only-rotation-key-" + "r" * 32)
    ring = KeyRing(new, (old,))
    tables = ("family_groups", "family_members", "documents", "voice_keys")  # voice keys since ADR 0041

    async def forced() -> set[str]:
        async with admin.connect() as conn:
            return set((await conn.execute(text(
                "SELECT relname FROM pg_class WHERE relname = ANY(:t) AND relforcerowsecurity"),
                {"t": list(tables)})).scalars())

    async def tool(engine, *argv) -> tuple[int, str]:
        lines: list[str] = []
        maker = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)
        return await run(list(argv), factory=maker, ring=ring, out=lines.append), "\n".join(lines)

    # The app role is not the owner: refused, FORCE untouched, nothing written.
    code, out = await tool(app_engine, "rotate", "--apply")
    assert code == 1 and "run this as the role that owns the household tables" in out, out
    assert await forced() == set(tables)

    async with admin.begin() as conn:
        admin_role = (await conn.execute(text("SELECT current_user"))).scalar()
        await conn.execute(text(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'spidy_ops_test') THEN "
            "CREATE ROLE spidy_ops_test LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'local-test-only'; END IF; END $$"))
        await conn.execute(text("GRANT USAGE ON SCHEMA public TO spidy_ops_test"))
        for table in tables:
            await conn.execute(text(f"ALTER TABLE {table} OWNER TO spidy_ops_test"))
    ops_engine = create_async_engine(
        "postgresql+asyncpg://spidy_ops_test:local-test-only@" + APP_URL.split("@", 1)[1], poolclass=NullPool)
    try:
        code, out = await tool(ops_engine, "rotate")
        assert code == 0 and "Dry run" in out and "Data keys re-wrapped: 0" not in out, out
        code, out = await tool(ops_engine, "rotate", "--apply", "--batch", "1")
        assert code == 0 and "Data keys re-wrapped:" in out, out
        assert await forced() == set(tables)
        code, out = await tool(ops_engine, "verify")
        assert code == 0 and "with the previous key: 0" in out, out
    finally:
        async with admin.begin() as conn:
            for table in tables:
                await conn.execute(text(f"ALTER TABLE {table} OWNER TO {admin_role}"))
        await ops_engine.dispose()
    assert await forced() == set(tables)

    async with admin.connect() as conn:
        versions = set((await conn.execute(text(
            "SELECT dek_key_version FROM family_groups WHERE id IN (:a, :b)"), {"a": a.hid, "b": b.hid})).scalars())
    assert versions == {new.key_version}
    # The API, now on the new key alone, reads every number as before.
    monkeypatch.setattr(fieldcrypt, "key_ring", lambda: KeyRing(new))
    for o in (a, b):
        assert {i: (await o.get(o.h(f"/documents/{i}"))).json()["number"] for i in before[o.hid]} == before[o.hid]


async def test_memory_embeddings_under_rls(pg) -> None:
    """ADR 0036: a memory's vectors are its owner's alone, even inside the
    household; recall writes them as the app role; forget-all removes them."""
    from app.providers.embeddings import MockEmbeddings, set_embedding_provider

    client, app_engine, admin = pg
    a, c = await _owner(client, "vec-a"), await _owner(client, "vec-c")
    a_user, c_user = await _user_id(a), await _user_id(c)
    assert (await a.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": True})).status_code == 200
    for content in ("Adam's school ends at 14:30", "Lina prefers Arabic reminders"):
        assert (await a.send("POST", a.h("/memories"), {"content": content})).status_code == 201
    set_embedding_provider(MockEmbeddings())
    app.dependency_overrides[get_llm_provider] = lambda: ScriptedLLM([LLMResponse(text="14:30.", tool_calls=[])])
    turn = await a.send("POST", a.h("/agent/messages"), {"text": "When does school end?"})
    assert turn.status_code == 200, turn.text
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM memory_embeddings WHERE owner_user_id = :u"),
                                   {"u": a_user})).scalar() == 2
    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM memory_embeddings"))).scalar() == 2

    # Another adult in A's household: the vectors stay A's.
    async with admin.begin() as conn:
        await conn.execute(text(
            "INSERT INTO memberships (id, tenant_id, user_id, role_id, member_id, status) "
            "SELECT :id, :h, :u, r.id, m.id, 'active' FROM roles r, family_members m "
            "WHERE r.code = 'adult' AND m.tenant_id = :h AND m.full_name = 'Lina Haddad'"),
            {"id": str(uuid.uuid4()), "h": a.hid, "u": c_user})
    async with _scoped(app_engine, c_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM memory_embeddings"))).scalar() == 0
    async with admin.connect() as conn:  # since 0035 C can't even see A's memories, so take the id as admin
        a_memory = (await conn.execute(text("SELECT id FROM memory_records WHERE owner_user_id = :u LIMIT 1"),
                                       {"u": a_user})).scalar()
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, c_user, a.hid) as conn:
            await conn.execute(text(
                "INSERT INTO memory_embeddings (id, memory_id, tenant_id, owner_user_id, model, dims, content_hash, vector) "
                "VALUES (:id, :m, :h, :owner, 'x', 1, 'h', '[1]')"),
                {"id": str(uuid.uuid4()), "m": a_memory, "h": a.hid, "owner": a_user})
    assert "row-level security" in str(refused.value).lower()

    # Forget-all (L3) takes the vectors with the memories.
    action = (await a.send("POST", a.h("/memories/forget-all"))).json()
    assert (await a.approve(action)).json()["action"]["status"] == "executed"
    async with admin.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM memory_embeddings"))).scalar() == 0


async def test_item_embeddings_under_rls(pg) -> None:
    """ADR 0046: retrieval writes record vectors as the app role, scoped to the
    household; another household sees none and cannot write into it. A
    member's retrieval ranks only the records they may see."""
    from app.providers.embeddings import MockEmbeddings, set_embedding_provider

    client, app_engine, admin = pg
    a, b = await _owner(client, "item-a"), await _owner(client, "item-b")
    a_user, b_user = await _user_id(a), await _user_id(b)
    assert (await a.send("POST", a.h("/tasks"), {"title": "Pay the DEWA water bill"})).status_code == 201
    set_embedding_provider(MockEmbeddings())
    app.dependency_overrides[get_llm_provider] = lambda: ScriptedLLM([LLMResponse(text="Soon.", tool_calls=[])])
    turn = await a.send("POST", a.h("/agent/messages"), {"text": "When is the DEWA bill due?"})
    assert turn.status_code == 200, turn.text
    assert any(s["agent"] == "memory" and s["kind"] == "retrieved" and s["detail"]["ranking"] == "in code"
               for s in turn.json()["trace"])
    async with admin.connect() as conn:
        written = (await conn.execute(text("SELECT count(*) FROM item_embeddings WHERE tenant_id = :h"),
                                      {"h": a.hid})).scalar()
    assert written > 0
    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM item_embeddings"))).scalar() == written
    async with _scoped(app_engine, b_user, b.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM item_embeddings"))).scalar() == 0
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, b_user, b.hid) as conn:
            await conn.execute(text(
                "INSERT INTO item_embeddings (id, tenant_id, item_kind, item_id, model, dims, content_hash, vector) "
                "VALUES (:id, :h, 'task', :i, 'x', 1, 'h', '[1]')"),
                {"id": str(uuid.uuid4()), "h": a.hid, "i": str(uuid.uuid4())})
    assert "row-level security" in str(refused.value).lower()


async def test_consumed_events_under_rls(pg) -> None:
    """ADR 0047: the notifications service records what it acted on as the
    worker; the API's scope sees none of it and cannot write it. With the
    separate worker role, that role reads and writes it and a replayed
    message is skipped."""
    from app.core.bus import MemoryBus
    from app.services.notifications import NotificationsService
    from app.worker.runner import Worker

    client, app_engine, admin = pg
    a = await _owner(client, "bus-a")
    a_user = await _user_id(a)
    doc = (await a.get(a.h("/documents"))).json()[0]
    assert (await a.send("PATCH", a.h(f"/documents/{doc['id']}"), {"number": "SYN-PG-BUS"})).status_code == 200

    bus = MemoryBus()
    app_maker = async_sessionmaker(bind=app_engine, expire_on_commit=False, class_=AsyncSession)
    assert (await Worker(app_maker, worker_id="relay", bus=bus).run_once())["dispatched"] >= 1
    stats = await NotificationsService(app_maker, bus).run_once()
    assert stats["handled"] == len(bus.log) >= 1 and stats["failed"] == 0, stats
    async with admin.connect() as conn:
        consumed = (await conn.execute(text("SELECT count(*) FROM consumed_events"))).scalar()
        assert consumed == len(bus.log)
        assert (await conn.execute(text(
            "SELECT count(*) FROM jobs WHERE kind = 'expiry_scan' AND tenant_id = :h AND status = 'queued'"),
            {"h": a.hid})).scalar() == 1
    async with _scoped(app_engine, a_user, a.hid) as conn:
        assert (await conn.execute(text("SELECT count(*) FROM consumed_events"))).scalar() == 0
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, a_user, a.hid) as conn:
            await conn.execute(text("INSERT INTO consumed_events (consumer, event_id) VALUES ('x', :e)"),
                               {"e": str(uuid.uuid4())})
    assert "row-level security" in str(refused.value).lower()

    worker_url = "postgresql+asyncpg://spidy_personal_worker:local-test-only@" + APP_URL.split("@", 1)[1]
    async with admin.begin() as conn:
        await conn.execute(text("ALTER ROLE spidy_personal_worker LOGIN PASSWORD 'local-test-only'"))
    worker_engine = create_async_engine(worker_url, poolclass=NullPool)
    try:
        bus.committed = 0  # as if the offsets were never committed: every message comes again
        bus.restart()
        maker = async_sessionmaker(bind=worker_engine, expire_on_commit=False, class_=AsyncSession)
        again = await NotificationsService(maker, bus).run_once()
        assert again["duplicates"] == len(bus.log) and again["handled"] == 0, again
        async with _as_worker(worker_engine) as conn:
            assert (await conn.execute(text("SELECT count(*) FROM consumed_events"))).scalar() == consumed
        with pytest.raises(Exception) as denied:
            async with _as_worker(worker_engine) as conn:
                await conn.execute(text("DELETE FROM consumed_events"))
        assert "permission denied" in str(denied.value).lower()
    finally:
        async with admin.begin() as conn:
            await conn.execute(text("ALTER ROLE spidy_personal_worker NOLOGIN PASSWORD NULL"))
        await worker_engine.dispose()


async def test_session_end_under_rls(pg, monkeypatch) -> None:
    """ADR 0038: the session check reads the caller's own `users` and `devices`
    rows as the app role, on each request and each look of an open stream.
    Signing out everywhere ends a device's stream and token; another account
    is untouched and cannot see the cut-off."""
    from app.notifications import router as notif_router
    from tests.test_household import _owner as _household_owner
    from tests.test_run_stream import _events
    from tests.test_session_end import _device

    monkeypatch.setattr(notif_router, "STREAM_MAX_SECONDS", 5.0)
    monkeypatch.setattr(notif_router, "STREAM_POLL_SECONDS", 0.05)
    client, app_engine, admin = pg
    email = f"se-{uuid.uuid4().hex[:8]}@example.com"
    me = await _household_owner(client, email)
    phone = await _device(client, email, me.token)
    other = await _owner(client, "se-other")

    async def later():
        await asyncio.sleep(0.4)
        return await client.post("/api/v1/auth/logout-all", headers=me.auth)

    resp, done = await asyncio.gather(phone.get("/api/v1/notifications/stream"), later())
    assert done.status_code == 204
    events = _events(resp.text)
    assert events[0][0] == "unread" and events[-1] == ("end", {"reason": "signed_out"})
    assert (await phone.get("/api/v1/households")).status_code == 401
    assert (await other.get("/api/v1/households")).status_code == 200

    me_user, other_user = await _user_id(me), await _user_id(other)
    async with _scoped(app_engine, other_user, other.hid) as conn:
        seen = (await conn.execute(text("SELECT id FROM users WHERE sessions_revoked_at IS NOT NULL"))).all()
        assert seen == []  # the other account sees no one's cut-off but its own (it has none)
        assert (await conn.execute(text("SELECT count(*) FROM devices WHERE user_id = :u"), {"u": me_user})).scalar() == 0


@pytest.mark.parametrize("first_ends", ["commit", "rollback"])
async def test_two_requests_making_the_first_data_key_at_once(pg, first_ends) -> None:
    """The second waits for the first's row lock, then uses its key, or makes one if the first was undone (audit F1)."""
    from app.db.tenancy import set_context
    from app.security import fieldcrypt
    from app.voice.store import voice_dek

    client, app_engine, admin = pg
    me = await _owner(client, "keyrace")
    hid, uid = uuid.UUID(me.hid), uuid.UUID(await _user_id(me))
    async with admin.begin() as conn:  # as a household from before data keys existed
        await conn.execute(text("UPDATE family_groups SET dek_wrapped = NULL WHERE id = :h"), {"h": hid})
    maker = async_sessionmaker(bind=app_engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as a, maker() as b:
        await set_context(a, uid, hid)
        await set_context(b, uid, hid)

        async def keys(db):
            return await fieldcrypt.household_dek(db, hid), await voice_dek(db, uid)

        first = await keys(a)
        second = asyncio.create_task(keys(b))
        await asyncio.sleep(0.5)
        assert not second.done()  # it waits; it does not make a second key
        await getattr(a, first_ends)()
        got = await asyncio.wait_for(second, 10)
        await b.commit()
        assert (got == first) is (first_ends == "commit")
        assert await keys(a) == got  # both requests go on with the stored one


async def test_the_startup_check_knows_which_role_bypasses_rls(pg) -> None:
    from app.db.role_check import bypassing_roles

    _client, app_engine, admin = pg
    assert await bypassing_roles([async_sessionmaker(bind=app_engine)]) == []
    assert await bypassing_roles([async_sessionmaker(bind=admin)]) == [make_url(ADMIN_URL).username]


async def test_memories_are_owner_only_and_purged_after_the_undo_window(pg) -> None:
    """ADR 0060. Another adult in the same household cannot read, change or delete the owner's private
    memories (S3), but can read one shared with the household. The worker sees only memories deleted more
    than 24 hours ago, and the daily purge erases those with their embeddings (S5)."""
    from app.core.time import utcnow
    from app.db.tenancy import set_context
    from app.worker.runner import Worker, enqueue

    client, app_engine, admin = pg
    a, c = await _owner(client, "mem-a"), await _owner(client, "mem-c")
    a_user, c_user = await _user_id(a), await _user_id(c)
    assert (await a.send("PUT", "/api/v1/me/consents/memory_long_term", {"granted": True})).status_code == 200
    ids = {}
    for name, body in (("private", {"content": "Adam likes football on Saturdays"}),
                       ("shared", {"content": "Family dinner is on Fridays", "visibility": "household"}),
                       ("old", {"content": "Lina prefers the Marina branch"}),
                       ("recent", {"content": "Omar walks the dog at 7"})):
        made = await a.send("POST", a.h("/memories"), body)
        assert made.status_code == 201, made.text
        ids[name] = made.json()["id"]
    for name in ("old", "recent"):
        assert (await a.send("DELETE", a.h(f"/memories/{ids[name]}"))).status_code == 200
    async with admin.begin() as conn:
        await conn.execute(text("UPDATE memory_records SET deleted_at = now() - interval '25 hours' WHERE id = :i"),
                           {"i": ids["old"]})
        await conn.execute(text(
            "INSERT INTO memory_embeddings (id, memory_id, tenant_id, owner_user_id, model, dims, content_hash, vector) "
            "VALUES (:id, :m, :h, :u, 'test', 3, 'x', '[0.1, 0.2, 0.3]')"),
            {"id": str(uuid.uuid4()), "m": ids["old"], "h": a.hid, "u": a_user})
        # C joins A's household as an adult.
        await conn.execute(text(
            "INSERT INTO memberships (id, tenant_id, user_id, role_id, member_id, status) "
            "SELECT :id, :h, :u, r.id, m.id, 'active' FROM roles r, family_members m "
            "WHERE r.code = 'adult' AND m.tenant_id = :h AND m.full_name = 'Lina Haddad'"),
            {"id": str(uuid.uuid4()), "h": a.hid, "u": c_user})

    async with _scoped(app_engine, a_user, a.hid) as conn:  # the owner sees all four rows
        assert (await conn.execute(text("SELECT count(*) FROM memory_records"))).scalar() == 4
    async with _scoped(app_engine, c_user, a.hid) as conn:  # another adult: only the shared one
        seen = {str(i) for i in (await conn.execute(text("SELECT id FROM memory_records"))).scalars()}
        assert seen == {ids["shared"]}
        assert (await conn.execute(text("UPDATE memory_records SET content = 'x' WHERE id = :i"),
                                   {"i": ids["shared"]})).rowcount == 0
        assert (await conn.execute(text("DELETE FROM memory_records WHERE id = :i"), {"i": ids["private"]})).rowcount == 0
    with pytest.raises(Exception) as refused:
        async with _scoped(app_engine, c_user, a.hid) as conn:
            await conn.execute(text(
                "INSERT INTO memory_records (id, tenant_id, owner_user_id, kind, content, source, visibility, consent_id) "
                "SELECT :id, :h, :owner, 'fact', 'planted', 'user_stated', 'private', consent_id "
                "FROM memory_records LIMIT 1"),
                {"id": str(uuid.uuid4()), "h": a.hid, "owner": a_user})
    assert "row-level security" in str(refused.value).lower() or "permission" in str(refused.value).lower()

    async with _as_worker(app_engine) as conn:  # the worker: only the memory past its undo window
        seen = {str(i) for i in (await conn.execute(text("SELECT id FROM memory_records"))).scalars()}
        assert seen == {ids["old"]}
        assert (await conn.execute(text("DELETE FROM memory_records WHERE id = :i"), {"i": ids["recent"]})).rowcount == 0

    maker = async_sessionmaker(bind=app_engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as db:
        await set_context(db, None, worker=True)
        await enqueue(db, kind="memory_purge", tenant_id=None, payload={}, now=utcnow())
        await db.commit()
    result = await Worker(maker, worker_id="memory-purge").run_once()
    assert result["failed"] == 0 and result["retried"] == 0, result
    async with admin.connect() as conn:
        left = {str(i) for i in (await conn.execute(text("SELECT id FROM memory_records WHERE tenant_id = :h"),
                                                    {"h": a.hid})).scalars()}
        assert left == {ids["private"], ids["shared"], ids["recent"]}  # the recent delete can still be undone
        assert (await conn.execute(text("SELECT count(*) FROM memory_embeddings WHERE memory_id = :i"),
                                   {"i": ids["old"]})).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM schedules WHERE kind = 'memory_purge'"))).scalar() == 1
