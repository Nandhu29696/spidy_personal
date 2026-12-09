"""Timezone-safe datetime helpers.

SQLite (used in tests, §25.0 Docker-less dev fallback) does not round-trip
tzinfo through SQLAlchemy's DateTime(timezone=True) the way Postgres does —
values read back are naive even though they were written as UTC-aware. All
comparisons against "now" go through here so that doesn't turn into a
"can't compare offset-naive and offset-aware datetimes" crash depending on
which database happens to be configured.
"""

from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_past(dt: datetime) -> bool:
    return as_aware_utc(dt) <= utcnow()
