"""The judge demo: one tap from the link to the synthetic family (ADR 0048).

Judges open a link and land on the app; they do not sign up or sign in. With
`SPIDY_DEMO_MODE` on, `POST /demo/start` makes an account that has no email
anyone owns and no password, ends after `demo_hours`, and returns a short
access token. The app then registers its own device key exactly as after a
sign-in (`POST /devices`), so approvals stay device-signed, and seeds the
synthetic family (`POST /compliance/demo/seed`). Only a deployment that holds
no real data turns the mode on; it is off everywhere else and the route
answers 404.

Limits: new demos per client address an hour (`demo_starts_per_hour`) and
demos running at once (`demo_max_running`). Each demo household has the
deployment's own AI allowance (`SPIDY_AI_MONTHLY_ACTIONS`), set low on the
demo service. An ended account is refused at once (`demo_over`) and erased
by the daily purge with everything it holds.
"""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_auth_db
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.rate_limit import demo_start_limit
from app.core.security import create_access_token
from app.core.time import utcnow
from app.db.models.user import User

router = APIRouter(prefix="/demo", tags=["demo"])

# Reserved by RFC 2606: no mail is ever delivered to it.
DEMO_DOMAIN = "demo.spidy.invalid"


class DemoStarted(BaseModel):
    access_token: str
    expires_in: int
    ends_at: str


@router.post("/start", response_model=DemoStarted, status_code=status.HTTP_201_CREATED)
async def start_demo(request: Request, db: AsyncSession = Depends(get_auth_db)) -> DemoStarted:
    settings = get_settings()
    if not settings.demo_mode:
        raise ProblemException(404, "Not Found", code="not_found")
    await demo_start_limit(request)
    now = utcnow()
    running = await db.scalar(select(func.count()).select_from(User).where(
        User.demo_expires_at.is_not(None), User.demo_expires_at > now, User.status == "active"))
    if settings.demo_max_running > 0 and (running or 0) >= settings.demo_max_running:
        raise ProblemException(503, "The demo is busy right now. Please try again in a few minutes.",
                               code="demo_busy", headers={"Retry-After": "300"})
    ends = now + timedelta(hours=max(1, settings.demo_hours))
    user = User(email=f"demo-{uuid.uuid4().hex}@{DEMO_DOMAIN}", password_hash=None, demo_expires_at=ends)
    db.add(user)
    await db.commit()
    access_token, expires_in = create_access_token(user_id=user.id)
    return DemoStarted(access_token=access_token, expires_in=expires_in, ends_at=ends.isoformat())
