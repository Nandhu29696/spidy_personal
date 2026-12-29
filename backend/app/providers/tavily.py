"""Web search with Tavily (ADR 0072), for the News and Scout agents.

Used when `TAVILY_API_KEY` is set. Tavily only finds pages: Gemini writes the answer from the extracts
(`app.tools.research.ask`). The caller has already removed e-mails and long numbers from the query.

The free plan is 1,000 searches a month for the whole key, so two things keep it from running out:
the same search within 15 minutes is answered from memory, and a server makes at most
`SPIDY_SEARCH_DAILY_LIMIT` searches in a Dubai day. Both are kept per server process.
Errors carry Tavily's status code only: never its message, the query or the key."""

import time
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException, status

from app.compliance.service import uae_today
from app.core.config import get_settings

URL = "https://api.tavily.com/search"
_TIMEOUT_SECONDS = 12.0
_MAX_RESULTS = 6
_MAX_EXTRACT = 900
_KEEP_SECONDS = 900
_KEEP_MAX = 200

# Tests put an httpx.MockTransport here: no test reaches Tavily.
_transport: httpx.AsyncBaseTransport | None = None
_kept: dict[tuple, tuple[float, list["Page"]]] = {}
_used: tuple[date | None, int] = (None, 0)


@dataclass(frozen=True)
class Page:
    title: str
    url: str
    extract: str
    published: str  # as Tavily gives it, or ""


class SearchRefused(HTTPException):
    def __init__(self, upstream_status: int, reason: str = "") -> None:
        super().__init__(status.HTTP_503_SERVICE_UNAVAILABLE, "Web search is not available right now.")
        self.upstream_status = upstream_status
        self.reason = reason


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = transport


def reset() -> None:
    """For tests: forget kept searches, the day's count and the fake transport."""
    global _used
    _kept.clear()
    _used = (None, 0)
    set_transport(None)


def configured() -> bool:
    return bool(get_settings().tavily_api_key)


def _is_web_page(url: object) -> bool:
    """http(s) only, and no "name@" before the host: such a link can pass for another site."""
    try:
        parts = urlsplit(str(url or ""))
    except ValueError:
        return False
    return parts.scheme in ("https", "http") and bool(parts.hostname) and "@" not in parts.netloc


def _count_one() -> None:
    global _used
    today, limit = uae_today(), get_settings().search_daily_limit
    used = _used[1] if _used[0] == today else 0
    if limit and used >= limit:
        raise SearchRefused(429, "SPIDY_DAILY_LIMIT")
    _used = (today, used + 1)


async def search(query: str, *, since: date | None = None, until: date | None = None,
                 sites: tuple[str, ...] = ()) -> list[Page]:
    """Up to six pages for the query, only from `sites` when given. With `since`, news published from then
    until `until`."""
    key = (query.casefold(), since, until, sites)
    now = time.monotonic()
    if key in _kept and now - _kept[key][0] < _KEEP_SECONDS:
        return _kept[key][1]
    _count_one()
    body: dict = {"query": query, "search_depth": "basic", "max_results": _MAX_RESULTS, "topic": "general"}
    if since is not None:
        body |= {"topic": "news", "start_date": since.isoformat()}
        if until is not None:
            body["end_date"] = until.isoformat()
    if sites:
        body["include_domains"] = list(sites)
    async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, transport=_transport) as client:
        response = await client.post(URL, json=body,
                                     headers={"Authorization": f"Bearer {get_settings().tavily_api_key}"})
    if response.status_code != 200:
        raise SearchRefused(response.status_code)
    try:
        found = response.json().get("results") or []
    except (ValueError, AttributeError):
        raise SearchRefused(502, "UNREADABLE") from None
    pages = [
        Page(title=str(r.get("title") or "")[:120], url=r["url"],
             extract=" ".join(str(r.get("content") or "").split())[:_MAX_EXTRACT],
             published=str(r.get("published_date") or "")[:40])
        for r in found
        if isinstance(r, dict) and _is_web_page(r.get("url"))]
    if len(_kept) >= _KEEP_MAX:
        _kept.clear()
    _kept[key] = (now, pages)
    return pages
