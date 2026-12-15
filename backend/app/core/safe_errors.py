"""Errors without the data in them (audit F3).

The text of a database error can quote what was being saved: SQLAlchemy adds
the statement's parameters, and PostgreSQL's own DETAIL line shows the failing
row or key. So stored errors and production logs say what failed and where,
never the message:

- every engine is made with `hide_parameters=True` (`app/db/session.py`);
- `describe()` is what the worker stores in `jobs.last_error` and logs;
- `install_safe_logging()` makes every logged traceback, including the web
  server's own, keep the code locations and drop the messages. It is used in
  production; locally the full text stays, for debugging with synthetic data.
"""

import logging
import re
import traceback
from pathlib import Path

_APP = Path(__file__).resolve().parents[1]
_installed = False


def _name(exc: BaseException) -> str:
    """The error's type, with the database's error code when it has one."""
    original = getattr(exc, "orig", None)
    code = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
    safe_code = f" (sqlstate {code})" if isinstance(code, str) and re.fullmatch(r"[0-9A-Z]{5}", code) else ""
    return type(exc).__name__ + safe_code


def describe(exc: BaseException) -> str:
    """One line that is safe to store or log: `IntegrityError (sqlstate 23505) at worker/handlers.py:88`."""
    where = ""
    for frame in traceback.extract_tb(exc.__traceback__):
        path = Path(frame.filename)
        if path.is_relative_to(_APP):
            where = f" at {path.relative_to(_APP).as_posix()}:{frame.lineno}"
    return _name(exc) + where


def safe_traceback(exc: BaseException) -> str:
    """The usual traceback, with each exception's type in place of its message."""
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        parts.append("".join(["Traceback (most recent call last):\n", *traceback.format_tb(current.__traceback__),
                              f"{_name(current)}: [message not logged]"]))
        current = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
    return "\n\nwhich followed from:\n\n".join(parts)


def install_safe_logging() -> None:
    """From now on every log record with an exception carries `safe_traceback()` instead."""
    global _installed
    if _installed:
        return
    make = logging.getLogRecordFactory()

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = make(*args, **kwargs)
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = safe_traceback(record.exc_info[1])  # what a formatter prints
            record.exc_info = None
        return record

    logging.setLogRecordFactory(factory)
    _installed = True
