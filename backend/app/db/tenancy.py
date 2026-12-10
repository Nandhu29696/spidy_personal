"""Row-Level Security context (blueprint §12.7, ADR 0009).

PostgreSQL policies (migration 0004) read two transaction-local settings,
`app.user_id` and `app.tenant_id`. When one is missing, `current_setting(...,
true)` is NULL, no comparison is true and no row is visible: RLS fails closed.

`set_context()` stores the ids on the session (`session.info`) and applies
them to the open transaction. An `after_begin` listener applies them again at
the start of every later transaction, because `set_config(..., true)` ends
with each commit and request handlers commit more than once.

Today a household's tenant id is the household's own id (`family_groups.id`), and
membership is ownership (`family_groups.owner_user_id`). On SQLite (tests and the
local demo) this module does nothing: SQLite has no RLS, and the repository
filters remain the first isolation layer.
"""

import uuid
from contextlib import asynccontextmanager

from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.db import session as db_session
from app.db.models.compliance import FamilyGroup

_SET = text(
    "SELECT set_config('app.user_id', :user_id, true), set_config('app.tenant_id', :tenant_id, true), "
    "set_config('app.worker', :worker, true), set_config('app.auth', :auth, true)"
)
_KEYS = ("app.user_id", "app.tenant_id", "app.worker", "app.auth")


def _values(info: dict) -> dict:
    return {"user_id": info.get("app.user_id", ""), "tenant_id": info.get("app.tenant_id", ""),
            "worker": info.get("app.worker", ""), "auth": info.get("app.auth", "")}


@event.listens_for(Session, "after_begin")
def _apply_on_begin(session: Session, _transaction, connection) -> None:
    if connection.dialect.name != "postgresql":
        return
    if any(key in session.info for key in _KEYS):
        connection.execute(_SET, _values(session.info))


async def set_context(
    db: AsyncSession, user_id: uuid.UUID | None, tenant_id: uuid.UUID | None = None, *, worker: bool = False,
    auth: bool = False,
) -> None:
    """Scope this session to one user and, if given, one household.

    `worker=True` is only ever set by `app/worker` (ADR 0012). It opens the
    worker-only tables (jobs, and schedules and the outbox across households)
    and the idempotency-key sweep; household data still needs the household
    scope. The API never sets it. Once the separate worker role can log in
    (ADR 0021), the flag counts only for that role.

    `auth=True` opens the identity tables (users, devices, refresh tokens,
    OAuth accounts, passkeys) beyond the user's own rows, for the steps that
    run before a user is known (ADR 0014): sign-up, login, Google sign-in,
    token refresh (`get_auth_db`) and the device-signature lookup
    (`auth_scope`). Nothing else sets it."""
    db.info["app.user_id"] = str(user_id) if user_id else ""
    db.info["app.tenant_id"] = str(tenant_id) if tenant_id else ""
    db.info["app.worker"] = "on" if worker else ""
    db.info["app.auth"] = "on" if auth else ""
    await _apply(db)


async def _apply(db: AsyncSession) -> None:
    if db.get_bind().dialect.name == "postgresql" and db.in_transaction():
        await db.execute(_SET, _values(db.info))


@asynccontextmanager
async def identity_lookup(db: AsyncSession):
    """A session for one identity-table lookup that must work before (or
    across) users: the device-signature check, and the passkey duplicate check.

    With the separate sign-in role configured (ADR 0020) it is a short session
    as that role, under the auth flag; that role can read only the identity
    columns sign-in needs, and no household table at all. Otherwise it is the
    request's own session under `auth_scope`, as before (ADR 0014)."""
    factory = db_session.get_auth_session_factory()
    if factory is None:
        async with auth_scope(db):
            yield db
        return
    async with factory() as session:
        await set_context(session, None, auth=True)  # applied when its transaction begins
        yield session


@asynccontextmanager
async def auth_scope(db: AsyncSession):
    """Adds the auth flag for one lookup, then puts the previous scope back
    (the request's user and household scope are kept throughout)."""
    saved = {key: db.info.get(key) for key in _KEYS}
    db.info["app.auth"] = "on"
    await _apply(db)
    try:
        yield db
    finally:
        for key, value in saved.items():
            if value is None:
                db.info.pop(key, None)
            else:
                db.info[key] = value
        await _apply(db)


async def set_user_context(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    """Set the user, then the user's first household as the tenant. Returns the tenant id."""
    await set_context(db, user_id)
    tenant_id = await db.scalar(
        select(FamilyGroup.id).where(FamilyGroup.owner_user_id == user_id).order_by(FamilyGroup.created_at).limit(1)
    )
    await set_context(db, user_id, tenant_id)
    return tenant_id


def copy_context(source: AsyncSession, target: AsyncSession) -> None:
    """Give a second session (e.g. an SSE poll) the same scope. Applied on its first begin."""
    for key in _KEYS:
        if key in source.info:
            target.info[key] = source.info[key]
