from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()
# hide_parameters: the text of a database error never repeats the values being saved (audit F3).


def enforce_sqlite_foreign_keys(engine: AsyncEngine) -> AsyncEngine:
    """SQLite ignores foreign keys unless each connection turns them on. On,
    `ON DELETE CASCADE` works as on PostgreSQL: purging an account removes its
    rows on both (ADR 0032). Not for Alembic's engine: SQLite table rebuilds in
    old migrations need them off."""
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine.sync_engine, "connect")
        def _on(dbapi_connection, _record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


engine = enforce_sqlite_foreign_keys(create_async_engine(_settings.database_url, pool_pre_ping=True,
                                                         hide_parameters=True))
SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)

# The sign-in role's own small pool (§12.7; ADR 0020), only when configured.
_auth_engine = (create_async_engine(_settings.auth_database_url, pool_pre_ping=True, pool_size=2, max_overflow=3,
                                    hide_parameters=True)
                if _settings.auth_database_url else None)
AuthSessionLocal = (async_sessionmaker(bind=_auth_engine, expire_on_commit=False, class_=AsyncSession)
                    if _auth_engine is not None else None)

# The worker role's own small pool (ADR 0021), only when configured.
_worker_engine = (create_async_engine(_settings.worker_database_url, pool_pre_ping=True, pool_size=2, max_overflow=2,
                                      hide_parameters=True)
                  if _settings.worker_database_url else None)
WorkerSessionLocal = (async_sessionmaker(bind=_worker_engine, expire_on_commit=False, class_=AsyncSession)
                      if _worker_engine is not None else None)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


def get_session_factory() -> Callable[[], AbstractAsyncContextManager[AsyncSession]]:
    """For responses that outlive the request's own session (SSE streams):
    each call opens a short-lived session. Tests override it."""
    return SessionLocal


def get_auth_session_factory() -> Callable[[], AbstractAsyncContextManager[AsyncSession]] | None:
    """Sessions as the separate sign-in role, or None when it is not configured
    (then sign-in uses the main session with the auth flag). Tests patch it."""
    return AuthSessionLocal


def get_worker_session_factory() -> Callable[[], AbstractAsyncContextManager[AsyncSession]]:
    """Sessions for the background worker: as the separate worker role when
    SPIDY_WORKER_DATABASE_URL is set (ADR 0021), else the main sessions."""
    return WorkerSessionLocal if WorkerSessionLocal is not None else SessionLocal
