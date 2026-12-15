"""The "AI processing outside the UAE" switch, enforced (audit F4, ADR 0053 D4).

Chat and document reading send text and photos to a model outside the UAE.
`require_ai_consent()` runs before anything is sent, in every route that uses a
model (tests/test_ai_consent.py checks that none is missed):

- turned off: refused with 403 `ai_consent_off`. The rest of the app works.
- turned on: allowed.
- never asked: allowed in local work and the judge demo, which hold synthetic
  data only; refused on a family server, where a person must turn it on first.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.problems import ProblemException
from app.household import service as hs

PURPOSE = "cross_border_model_calls"


async def ai_allowed(db: AsyncSession, user_id: uuid.UUID) -> bool:
    row = await hs.consent_state(db, user_id, PURPOSE)
    return row.granted if row is not None else not get_settings().is_family_server


async def require_ai_consent(db: AsyncSession, user_id: uuid.UUID) -> None:
    if not await ai_allowed(db, user_id):
        raise ProblemException(
            403, "AI processing outside the UAE is off, so chat and photo reading are paused. "
                 "You can turn it on in Privacy. Everything else still works.", code="ai_consent_off")
