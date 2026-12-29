# ruff: noqa: E402  (the environment guard below must run before the app is imported)
"""Test fixtures. Runs against an in-memory SQLite database (via aiosqlite),
never against the real Postgres/Redis config — that lets the auth + device
registration flow be verified even without Docker installed (§25.0), while
staying isolated from the dev .env entirely."""

import os

# Before the app is imported: whatever the local .env names (ADR 0045, a hosted
# database), no test reaches it. The main URL points at a closed local port,
# so an accidental use fails at once; the owner, sign-in and worker URLs are
# unset, so Alembic in the PostgreSQL tests follows their own admin URL.
os.environ["SPIDY_DATABASE_URL"] = "postgresql+asyncpg://tests-never-connect@127.0.0.1:9/none"
for _name in ("SPIDY_OPS_DATABASE_URL", "SPIDY_AUTH_DATABASE_URL", "SPIDY_WORKER_DATABASE_URL"):
    os.environ[_name] = ""
# The judge demo stays off unless a test turns it on, whatever backend/.env says locally (ADR 0048).
os.environ["SPIDY_DEMO_MODE"] = "false"
# No test searches the web with a local key (ADR 0072), or meters live calls as free (ADR 0071); voice is off.
os.environ.update({"TAVILY_API_KEY": "", "SPIDY_LIVE_FREE_TIER": "false",
                   "SPIDY_LIVE_VOICE": "off", "SPIDY_LIVE_MAX_SECONDS": "420", "SPIDY_SPEECH_PROVIDER": "off"})
# And the ordinary limits, not the lower judge-demo ones a local .env may carry.
os.environ.update({"SPIDY_AI_REQUESTS_PER_HOUR": "60", "SPIDY_AI_MONTHLY_ACTIONS": "600",
                   "SPIDY_AI_MONTHLY_BUDGET_USD": "5.0", "SPIDY_DEMO_STARTS_PER_HOUR": "5"})

from collections.abc import AsyncGenerator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import (  # noqa: F401 — registers tables
    Device,
    OAuthAccount,
    Passkey,
    PendingAction,
    RefreshToken,
    Reminder,
    User,
)
from contextlib import asynccontextmanager

import pytest

from app.core import shared_state
from app.core.bus import reset_bus, set_bus
from app.core.config import get_settings
from app.core.rate_limit import reset_rate_limits
from app.db.session import enforce_sqlite_foreign_keys, get_db, get_session_factory
from app.main import app
from app.providers.embeddings import reset_embedding_provider, set_embedding_provider
from app.security.integrity import DevIntegrityVerifier, get_integrity_verifier
from app.security.nonce_cache import InMemoryNonceCache, get_nonce_cache


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = enforce_sqlite_foreign_keys(create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ))
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)
    async with session_maker() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def _get_db_override() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    # One shared instance across the whole test's requests — a fresh
    # InMemoryNonceCache() per call would make replay detection impossible
    # to observe (every request would look like the first).
    shared_nonce_cache = InMemoryNonceCache()

    app.dependency_overrides[get_db] = _get_db_override

    @asynccontextmanager
    async def _shared_session():
        yield db_session  # the test's one in-memory session; not closed here

    app.dependency_overrides[get_session_factory] = lambda: _shared_session
    app.dependency_overrides[get_nonce_cache] = lambda: shared_nonce_cache
    app.dependency_overrides[get_integrity_verifier] = lambda: DevIntegrityVerifier()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """The limits are process-wide counters (ADR 0028): start every test at zero,
    with shared state in memory whatever the local settings say (ADR 0029)."""
    shared_state.use("memory")
    reset_rate_limits()
    yield
    reset_rate_limits()
    shared_state.use(None)


@pytest.fixture(autouse=True)
def _objects_stay_local(monkeypatch):
    """No test reaches a real object store, whatever the local .env names
    (ADR 0044): tests that want Supabase set it up against the fake."""
    settings = get_settings()
    for name, value in (("object_store", "local"), ("supabase_url", None), ("supabase_service_key", None)):
        monkeypatch.setattr(settings, name, value)


@pytest.fixture(autouse=True)
def _embeddings_off():
    """Embeddings are off in every test unless it picks a provider (ADR 0036),
    whatever SPIDY_EMBEDDINGS_PROVIDER says locally."""
    set_embedding_provider(None)
    yield
    reset_embedding_provider()


@pytest.fixture(autouse=True)
def _weather_offline():
    """No test reaches Open-Meteo: every weather request fails unless a test
    hands the tool its own transport. Web research starts unpaused."""
    from httpx import MockTransport, Response

    from app.providers import tavily
    from app.tools import research, weather

    weather.set_transport(MockTransport(lambda request: Response(599, text="tests stay offline")))
    research.reset()
    tavily.reset()
    yield
    tavily.reset()
    weather.set_transport(None)
    research.reset()


@pytest.fixture(autouse=True)
def _email_off():
    """No test reaches a real mailbox (ADR 0054): email is off unless a test
    hands SPIDY a mock sender."""
    from httpx import MockTransport, Response

    from app.delivery import google_calendar
    from app.providers.email import reset_email_sender, set_email_sender

    set_email_sender(None)
    # Nor Google: every Calendar request fails unless a test supplies its own transport.
    google_calendar.set_transport(MockTransport(lambda request: Response(599, text="tests stay offline")))
    yield
    reset_email_sender()
    google_calendar.set_transport(None)


@pytest.fixture(autouse=True)
def _bus_off():
    """No test reaches Kafka, whatever SPIDY_EVENT_BUS says locally (ADR 0047):
    tests that want a bus hand the worker one."""
    set_bus(None)
    yield
    reset_bus()
