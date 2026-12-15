"""Notification preferences and quiet hours (ADR 0027; §14.10, §18.5). Synthetic accounts."""

from datetime import datetime, time, timedelta, timezone

from httpx import AsyncClient
from sqlalchemy import select

from app.db.models.jobs import NotificationPreference
from app.notifications.preferences import Preferences, in_quiet_hours, push_send_at, quiet_ends
from tests.test_household import _owner

PATH = "/api/v1/me/notification-preferences"
GST = timezone(timedelta(hours=4))


def at(hour: int, minute: int = 0, day: int = 10) -> datetime:
    """A moment in Dubai time on Dec `day`, 2026, as UTC."""
    return datetime(2026, 12, day, hour, minute, tzinfo=GST).astimezone(timezone.utc)


def test_quiet_hours_cross_midnight() -> None:
    p = Preferences()  # 22:00 to 07:00
    assert not in_quiet_hours(p, at(21, 59)) and in_quiet_hours(p, at(22, 0)) and in_quiet_hours(p, at(3))
    assert in_quiet_hours(p, at(6, 59)) and not in_quiet_hours(p, at(7, 0))
    assert quiet_ends(p, at(23)) == at(7, day=11)  # tonight's window ends tomorrow
    assert quiet_ends(p, at(2)) == at(7)
    assert quiet_ends(p, at(12)) is None
    day = Preferences(quiet=(time(13), time(15)))  # a window within one day
    assert in_quiet_hours(day, at(14)) and not in_quiet_hours(day, at(15)) and not in_quiet_hours(day, at(23))
    assert not in_quiet_hours(Preferences(quiet=None), at(23))


def test_when_a_phone_alert_goes_out() -> None:
    p = Preferences()
    assert push_send_at(p, at(12)) == at(12)
    assert push_send_at(p, at(23)) == at(7, day=11)  # held until quiet hours end
    # An approval that would expire before then goes now (§18.5); one that would not, waits.
    assert push_send_at(p, at(23), approval=True, expires_at=at(23, 30)) == at(23)
    assert push_send_at(p, at(23), approval=True, expires_at=at(9, day=11)) == at(7, day=11)
    assert push_send_at(Preferences(push=False), at(12)) is None
    assert push_send_at(Preferences(quiet=None), at(23)) == at(23)
    # With the daily summary on, only approvals are sent singly.
    digest = Preferences(digest=True)
    assert push_send_at(digest, at(12)) is None and push_send_at(digest, at(12), approval=True) == at(12)


async def test_defaults_then_changes(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "prefs1@example.com")
    got = (await me.get(PATH)).json()
    assert got["timezone"] == "Asia/Dubai"
    assert got["in_app"] == {"enabled": True, "can_turn_off": False}
    assert got["push"]["enabled"] is True and got["push"]["available"] is False
    assert got["push"]["quiet_hours"] == {"from": "22:00", "to": "07:00"}
    assert got["digest"] == {"enabled": False, "available": False}
    assert not (await db_session.scalars(select(NotificationPreference))).all()  # defaults are not stored

    changed = await me.send("PATCH", PATH, {"push": {"quiet_hours": {"from": "23:30", "to": "06:15"}}})
    assert changed.status_code == 200, changed.text
    assert changed.json()["push"]["quiet_hours"] == {"from": "23:30", "to": "06:15"}
    assert changed.json()["push"]["enabled"] is True  # left as it was

    changed = await me.send("PATCH", PATH, {"push": {"enabled": False}, "digest": {"enabled": True}})
    body = changed.json()
    assert body["push"]["enabled"] is False and body["push"]["quiet_hours"] == {"from": "23:30", "to": "06:15"}
    assert body["digest"]["enabled"] is True
    again = (await me.get(PATH)).json()
    assert again["push"]["enabled"] is False and again["push"]["quiet_hours"] == {"from": "23:30", "to": "06:15"}
    assert again["digest"]["enabled"] is True

    off = (await me.send("PATCH", PATH, {"push": {"quiet_hours": None}})).json()
    assert off["push"]["quiet_hours"] is None and off["push"]["quiet_now"] is False and off["push"]["quiet_until"] is None
    rows = {r.channel: r for r in (await db_session.scalars(
        select(NotificationPreference).execution_options(populate_existing=True))).all()}
    assert set(rows) == {"push", "digest"} and rows["push"].quiet_from is None and rows["digest"].enabled is True

    # Another account sees only its own defaults.
    other = await _owner(client, "prefs2@example.com")
    theirs = (await other.get(PATH)).json()
    assert theirs["push"]["enabled"] is True and theirs["digest"]["enabled"] is False
    assert theirs["push"]["quiet_hours"] == {"from": "22:00", "to": "07:00"}


async def test_what_cannot_be_set(client: AsyncClient) -> None:
    me = await _owner(client, "prefs3@example.com")
    refused = await me.send("PATCH", PATH, {"in_app": {"enabled": False}})
    assert refused.status_code == 422 and refused.json()["code"] == "channel_required"
    same = await me.send("PATCH", PATH, {"push": {"quiet_hours": {"from": "22:00", "to": "22:00"}}})
    assert same.status_code == 422 and same.json()["code"] == "quiet_hours_empty"
    for bad in ({"push": {"quiet_hours": {"from": "24:00", "to": "07:00"}}},
                {"push": {"quiet_hours": {"from": "7:00", "to": "08:00"}}},
                {"push": {"quiet_hours": {"from": "22:00"}}},
                {"digest": {"quiet_hours": {"from": "22:00", "to": "07:00"}}},
                {"email": {"enabled": True}}):
        assert (await me.send("PATCH", PATH, bad)).status_code == 422, bad
    assert (await me.send("PATCH", PATH, {"in_app": {"enabled": True}})).status_code == 200
    # A write is device-signed (L1); a bearer token alone is not enough.
    unsigned = await client.patch(PATH, json={"digest": {"enabled": True}}, headers=me.auth)
    assert unsigned.status_code in (401, 403)
    assert (await me.get(PATH)).json()["digest"]["enabled"] is False
    assert (await client.get(PATH)).status_code == 401
