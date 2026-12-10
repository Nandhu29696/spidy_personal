"""Per-user cap on model-backed requests (in-memory, single process).

A hosted demo URL is public; without a cap, anyone with an account could
exhaust the model quota and break the demo for everyone else."""

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, status

from app.auth.deps import get_current_user
from app.core.config import get_settings
from app.db.models.user import User

_WINDOW_SECONDS = 3600
_hits: dict[str, deque[float]] = defaultdict(deque)


def ai_rate_limit(user: User = Depends(get_current_user)) -> None:
    limit = get_settings().ai_requests_per_hour
    if limit <= 0:
        return
    now = time.monotonic()
    hits = _hits[str(user.id)]
    while hits and now - hits[0] > _WINDOW_SECONDS:
        hits.popleft()
    if len(hits) >= limit:
        retry_after = max(1, int(_WINDOW_SECONDS - (now - hits[0])) + 1)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Limit of {limit} AI requests per hour reached. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    hits.append(now)


def reset_rate_limits() -> None:
    _hits.clear()
