"""Next run time for a schedule (ADR 0012).

Only daily schedules are needed today, so only the cron form
"<minute> <hour> * * *" is accepted; anything else is refused rather than
guessed. Time zones: "Asia/Dubai" (UTC+4, no daylight saving) and "UTC". The
image has no tz database on Windows test machines, so these two are fixed
offsets instead of `zoneinfo` lookups.
"""

from datetime import datetime, timedelta, timezone

from app.core.time import as_aware_utc

ZONES = {"Asia/Dubai": timezone(timedelta(hours=4), name="GST"), "UTC": timezone.utc}


def parse_daily(cron: str) -> tuple[int, int]:
    parts = cron.split()
    if len(parts) != 5 or parts[2:] != ["*", "*", "*"]:
        raise ValueError(f"only daily schedules ('M H * * *') are supported, got {cron!r}")
    minute, hour = int(parts[0]), int(parts[1])
    if not (0 <= minute < 60 and 0 <= hour < 24):
        raise ValueError(f"bad time in {cron!r}")
    return hour, minute


def next_run(cron: str, tz_name: str, after: datetime) -> datetime:
    """The first time strictly after `after` that matches `cron` in `tz_name`, in UTC."""
    if tz_name not in ZONES:
        raise ValueError(f"unsupported time zone {tz_name!r}")
    hour, minute = parse_daily(cron)
    local = as_aware_utc(after).astimezone(ZONES[tz_name])
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)
