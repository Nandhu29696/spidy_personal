"""Google Calendar for approved renewal packs (ADR 0054, step 2).

Plain REST over httpx: the OAuth 2.0 authorization-code flow (a confidential
client: the secret stays on the server), then `events.insert` on the person's
primary calendar. Scope: `calendar.events` only, so SPIDY can add and change
events but not read the person's other calendars' settings.

Events get a deterministic id (hex of action id and step), so inserting the
same event twice is refused by Google with 409, which counts as done: a job
that runs again never makes duplicates.

Tests never reach Google: `set_transport` swaps the HTTP transport, and
tests/conftest.py installs one that refuses every request.
"""

import hashlib
import urllib.parse
from datetime import date, timedelta

import httpx

from app.core.config import get_settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SCOPE_EVENTS = "https://www.googleapis.com/auth/calendar.events"
SCOPES = f"openid email {SCOPE_EVENTS}"
_TIMEOUT = 15.0

_transport: httpx.AsyncBaseTransport | None = None


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    """For tests: route every Google request through `transport`."""
    global _transport
    _transport = transport


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=_TIMEOUT, transport=_transport)


class CalendarError(Exception):
    """Google refused or could not be reached. `reconnect` when the person must connect again."""

    def __init__(self, message: str, *, reconnect: bool = False) -> None:
        super().__init__(message)
        self.reconnect = reconnect


def configured() -> bool:
    s = get_settings()
    return bool(s.google_oauth_client_id and s.google_oauth_client_secret and s.google_calendar_redirect_uri)


def authorization_url(state: str) -> str:
    s = get_settings()
    query = {
        "client_id": s.google_oauth_client_id,
        "redirect_uri": s.google_calendar_redirect_uri,
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",  # a refresh token, so SPIDY can add events after a later approval
        "prompt": "consent",  # Google sends the refresh token again on a reconnect
        "include_granted_scopes": "false",
        "state": state,
    }
    return f"{AUTH_URL}?{urllib.parse.urlencode(query)}"


async def exchange_code(code: str) -> dict:
    """{"refresh_token", "access_token", "scope", "email"} for a callback's code."""
    s = get_settings()
    async with _client() as client:
        r = await client.post(TOKEN_URL, data={
            "code": code, "client_id": s.google_oauth_client_id, "client_secret": s.google_oauth_client_secret,
            "redirect_uri": s.google_calendar_redirect_uri, "grant_type": "authorization_code"})
        if r.status_code != 200:
            raise CalendarError(f"Google did not accept the sign-in ({r.status_code})")
        tokens = r.json()
        info = await client.get(USERINFO_URL, headers={"Authorization": f"Bearer {tokens.get('access_token')}"})
    email = info.json().get("email", "") if info.status_code == 200 else ""
    return {"refresh_token": tokens.get("refresh_token"), "access_token": tokens.get("access_token"),
            "scope": tokens.get("scope", ""), "email": email}


async def access_token(refresh_token: str) -> str:
    s = get_settings()
    async with _client() as client:
        r = await client.post(TOKEN_URL, data={
            "client_id": s.google_oauth_client_id, "client_secret": s.google_oauth_client_secret,
            "refresh_token": refresh_token, "grant_type": "refresh_token"})
    if r.status_code == 400 and (r.json() or {}).get("error") == "invalid_grant":
        raise CalendarError("Google access was removed or has expired", reconnect=True)
    if r.status_code != 200:
        raise CalendarError(f"Google could not be reached ({r.status_code})")
    return r.json()["access_token"]


def event_id(action_id: str, index: int) -> str:
    """Google event ids use base32hex characters; hex digits are a subset."""
    return hashlib.sha256(f"spidy:{action_id}:{index}".encode()).hexdigest()[:40]


async def add_all_day_events(token: str, action_id: str, events: list[dict]) -> int:
    """Insert each event once; an event already there (409) counts as added."""
    added = 0
    async with _client() as client:
        for i, event in enumerate(events):
            day = date.fromisoformat(event["date"])
            body = {
                "id": event_id(action_id, i),
                "summary": str(event.get("summary", ""))[:250],
                "description": (str(event.get("description", "")) + "\n\nAdded by SPIDY after you approved it.")[:4000],
                "start": {"date": day.isoformat()},
                "end": {"date": (day + timedelta(days=1)).isoformat()},
                "transparency": "transparent",
            }
            r = await client.post(EVENTS_URL, json=body, headers={"Authorization": f"Bearer {token}"})
            if r.status_code in (200, 201, 409):
                added += 1
            elif r.status_code in (401, 403):
                raise CalendarError("Google refused to add the event: connect Google Calendar again",
                                    reconnect=True)
            else:
                raise CalendarError(f"Google could not add the event ({r.status_code})")
    return added


async def revoke(token: str) -> None:
    """Best effort: the connection is removed in SPIDY whatever Google answers."""
    try:
        async with _client() as client:
            await client.post(REVOKE_URL, data={"token": token})
    except httpx.HTTPError:
        pass
