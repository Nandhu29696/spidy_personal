"""The person's own email address and Google Calendar for approved items (ADR 0054).

GET is read-only; every change is device-signed. A refused code still saves
the try it used, so codes cannot be guessed by repeating the request. The
Google callback is the one route without a sign-in: the browser comes back
from Google, and only the single-use `state` decides whose calendar it is.
"""

import html

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.compliance.service import Trace
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.device import Device
from app.db.models.user import User
from app.db.session import get_db
from app.delivery import alerts, calendar, service
from app.security.signing import verify_device_signature

router = APIRouter(tags=["delivery"])


class AddressIn(BaseModel):
    address: str = Field(max_length=254)


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=12)


def _same_owner(device: Device, user: User) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.get("/me/delivery/email")
async def get_email(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    return service.state(await service.email_row(db, user.id))


@router.put("/me/delivery/email")
async def set_email(payload: AddressIn, user: User = Depends(get_current_user),
                    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    """Set the address and email it a code."""
    _same_owner(device, user)
    try:
        row, code = await service.start(db, user.id, payload.address, utcnow())
    except ProblemException:
        await db.commit()  # keeps the hourly count
        raise
    Trace(db, user.id).add("guardian", "delivery", f"Sent a code to {service.mask(row.address)}",
                           {"channel": "email"})
    await db.commit()
    out = service.state(row)
    # Mock email sends nothing, so the code could never arrive: show it in the app instead, labelled as a
    # mock. Never on a family server, and never when a real mailbox sends the code.
    if out["mock"] and not get_settings().is_family_server:
        out["mock_code"] = code
    return out


@router.post("/me/delivery/email/verify")
async def verify_email(payload: CodeIn, user: User = Depends(get_current_user),
                       device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    _same_owner(device, user)
    try:
        row = await service.verify(db, user.id, payload.code, utcnow())
    except ProblemException:
        await db.commit()  # keeps the try it used
        raise
    Trace(db, user.id).add("guardian", "delivery", f"Verified {service.mask(row.address)} for approved items",
                           {"channel": "email"})
    await db.commit()
    return service.state(row)


class AlertsIn(BaseModel):
    on: bool


@router.put("/me/delivery/email/alerts")
async def set_alerts(payload: AlertsIn, user: User = Depends(get_current_user),
                     device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    """Email alerts on or off (ADR 0067). Switching on emails a sample at once."""
    _same_owner(device, user)
    row, outcome = await alerts.switch(db, user.id, payload.on, utcnow())
    what = (f"Turned on email alerts to {service.mask(row.address)}" if payload.on
            else "Turned off email alerts")
    Trace(db, user.id).add("guardian", "delivery", what, {"channel": "email", **outcome})
    await db.commit()
    return {**service.state(row), **outcome}


@router.delete("/me/delivery/email")
async def remove_email(user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
                       db: AsyncSession = Depends(get_db)) -> dict:
    _same_owner(device, user)
    await service.remove(db, user.id)
    Trace(db, user.id).add("guardian", "delivery", "Removed the email address: nothing more will be emailed",
                           {"channel": "email"})
    await db.commit()
    return service.state(None)


# --------------------------------------------------------------------------- Google Calendar


@router.get("/me/calendar")
async def get_calendar(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    return calendar.state_of(await calendar.connection(db, user.id))


@router.post("/me/calendar/google/start")
async def start_calendar(user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
                         db: AsyncSession = Depends(get_db)) -> dict:
    """Google's consent page, to open in the browser."""
    _same_owner(device, user)
    url = await calendar.start_connect(db, user.id, utcnow())
    await db.commit()
    return {"url": url}


_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>SPIDY</title>
<style>body{{font-family:system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1.5rem;color:#1d2433}}
h1{{font-size:1.4rem}}p{{line-height:1.5}}</style></head>
<body><h1>{title}</h1><p>{body}</p><p>You can close this tab and go back to SPIDY.</p></body></html>"""

_FAILED = {
    "bad_state": "This link is not valid. Start again from SPIDY.",
    "state_expired": "This link has expired. Start again from SPIDY.",
    "scope_missing": "Google Calendar access was not allowed, so nothing was connected. "
                     "Start again and tick the calendar box.",
    "no_refresh_token": "Google did not give lasting access. Start again from SPIDY.",
    "google_refused": "Google did not accept the sign-in. Start again from SPIDY.",
}


def _page(title: str, body: str, code: int = 200) -> HTMLResponse:
    return HTMLResponse(_PAGE.format(title=html.escape(title), body=html.escape(body)), status_code=code,
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/calendar/google/callback", include_in_schema=False)
async def calendar_callback(state: str = Query(default="", max_length=200), code: str = Query(default="", max_length=2000),
                            error: str = Query(default="", max_length=100),
                            db: AsyncSession = Depends(get_db)) -> HTMLResponse:
    if error or not code:
        return _page("Not connected", "Google Calendar was not connected. Nothing changed.", 400)
    try:
        row = await calendar.finish_connect(db, state=state, code=code, now=utcnow())
    except ProblemException as exc:
        await db.commit()  # the state is used up even when the rest fails
        return _page("Not connected", _FAILED.get(exc.code, "Something went wrong. Start again from SPIDY."),
                     exc.status_code)
    Trace(db, row.user_id).add("guardian", "delivery", "Connected Google Calendar for approved items",
                               {"channel": "calendar"})
    await db.commit()
    return _page("Google Calendar connected",
                 "SPIDY will add the dates of the renewal packs you approve to your calendar. Nothing else.")


@router.delete("/me/calendar")
async def remove_calendar(user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
                          db: AsyncSession = Depends(get_db)) -> dict:
    _same_owner(device, user)
    await calendar.disconnect(db, user.id)
    Trace(db, user.id).add("guardian", "delivery", "Disconnected Google Calendar", {"channel": "calendar"})
    await db.commit()
    return calendar.state_of(None)
