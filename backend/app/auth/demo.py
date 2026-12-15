"""When a judge-demo account has ended (ADR 0048). Real accounts never end here."""

from app.core.time import is_past
from app.db.models.user import User

DEMO_OVER = "This demo has ended. Open the link again to start a new one."


def demo_over(user: User) -> bool:
    return user.demo_expires_at is not None and is_past(user.demo_expires_at)
