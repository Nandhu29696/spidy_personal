"""Errors, logs and the job table never repeat the data being saved (audit F3)."""

import io
import logging

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import safe_errors
from app.core.time import utcnow
from app.db.models.jobs import Job
from app.db.session import engine
from app.worker import runner
from app.worker.runner import Worker

PLANTED = "Omar's biopsy at Rashid Hospital"


class _PostgresError(Exception):
    sqlstate = "23514"


def _database_error() -> IntegrityError:
    """As PostgreSQL words it: the DETAIL line quotes the row, even with the parameters hidden."""
    return IntegrityError("INSERT INTO tasks …", {}, _PostgresError(f"DETAIL: Failing row contains ({PLANTED})"),
                          hide_parameters=True)


def test_the_apps_engine_hides_parameters() -> None:
    assert engine.sync_engine.hide_parameters is True


def test_a_description_names_the_error_and_the_place_only() -> None:
    try:
        safe_errors.describe(None)  # an error raised inside the app itself
    except AttributeError as exc:
        assert safe_errors.describe(exc).startswith("AttributeError at core/safe_errors.py:")
    assert safe_errors.describe(_database_error()) == "IntegrityError (sqlstate 23514)"


async def test_a_failed_job_stores_and_logs_no_data(db_session, monkeypatch, caplog) -> None:
    async def failing(_db, _job, _now):
        raise _database_error()

    monkeypatch.setitem(runner.HANDLERS, "failing", failing)
    maker = async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)
    now = utcnow()
    async with maker() as db:
        job = Job(kind="failing", payload={}, status="queued", run_after=now, max_attempts=1)
        db.add(job)
        await db.commit()
    with caplog.at_level(logging.DEBUG):
        assert (await Worker(maker, clock=lambda: now).run_once())["failed"] == 1
    async with maker() as db:
        stored = (await db.get(Job, job.id)).last_error
    assert stored.startswith("IntegrityError (sqlstate 23514)")
    assert PLANTED not in stored and PLANTED not in caplog.text


@pytest.fixture
def safe_logging():
    factory = logging.getLogRecordFactory()
    safe_errors.install_safe_logging()
    yield
    logging.setLogRecordFactory(factory)
    safe_errors._installed = False


def test_production_tracebacks_keep_the_place_and_drop_the_message(safe_logging) -> None:
    out = io.StringIO()
    logger = logging.Logger("uvicorn.error")  # the web server logs unhandled errors by itself
    logger.addHandler(logging.StreamHandler(out))
    try:
        try:
            raise _database_error()
        except IntegrityError as exc:
            raise RuntimeError(f"saving {PLANTED}") from exc
    except RuntimeError as exc:
        logger.error("Exception in ASGI application", exc_info=exc)
    printed = out.getvalue()
    assert "Exception in ASGI application" in printed and "test_safe_errors.py" in printed
    assert "IntegrityError (sqlstate 23514): [message not logged]" in printed and "RuntimeError" in printed
    assert "DETAIL" not in printed
    # The traceback shows source lines, and this test's own source names the variable, not its value.
    assert PLANTED not in printed


async def test_a_database_error_names_no_parameter() -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    quiet = create_async_engine("sqlite+aiosqlite:///:memory:", hide_parameters=True)
    async with quiet.connect() as conn:
        with pytest.raises(Exception) as failed:
            await conn.execute(text("INSERT INTO missing VALUES (:t)"), {"t": PLANTED})
    await quiet.dispose()
    assert PLANTED not in str(failed.value)
