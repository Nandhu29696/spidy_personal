"""Does row-level security apply to the roles this server uses? (ADR 0053)

Policies, even forced ones, do not apply to a superuser or to a role with
BYPASSRLS. Checked once when a production server starts:

- a family server refuses to start with such a role, or when it cannot check;
- the judge demo, with synthetic data only, logs a warning and starts.
"""

import logging

from sqlalchemy import text

from app.core.config import Settings
from app.core.safe_errors import describe
from app.db import session as db_session

logger = logging.getLogger("spidy.startup")
_QUERY = text("SELECT rolname, rolsuper OR rolbypassrls AS bypasses FROM pg_roles WHERE rolname = current_user")


async def bypassing_roles(factories) -> list[str]:
    """The names of the roles that row-level security does not bind."""
    found = []
    for factory in factories:
        async with factory() as db:
            if db.get_bind().dialect.name != "postgresql":
                continue
            row = (await db.execute(_QUERY)).one()
            if row.bypasses:
                found.append(row.rolname)
    return found


async def check_database_roles(settings: Settings, factories=None) -> None:
    if settings.environment != "production":
        return
    if factories is None:
        factories = [f for f in (db_session.SessionLocal, db_session.AuthSessionLocal, db_session.WorkerSessionLocal)
                     if f is not None]
    try:
        roles = await bypassing_roles(factories)
        problem = f"row-level security does not apply to the database role {', '.join(roles)}" if roles else None
    except Exception as exc:  # noqa: BLE001 - a family server must know; a demo may start before its database
        problem = f"the database roles could not be checked: {describe(exc)}"
    if problem is None:
        return
    if settings.is_family_server:
        raise RuntimeError(f"this server cannot start as SPIDY_DEPLOYMENT=family: {problem}")
    logger.warning("%s", problem)
