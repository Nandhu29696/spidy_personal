"""Voice consent: versioned statements, append-only records (ADR 0025, ADR 0041;
voice architecture §11.1, API spec §1).

- The statement shown is fixed per version, and its SHA-256 is stored with
  each record, so what the owner agreed to can be proven later.
- `voice_clone` needs the owner's typed name, matched against the name of
  their own person record in their household, and a spoken clip of the
  statement's key sentence (kept encrypted, never in a row).
- `voice_clone_cross_border` (a provider outside the UAE) needs `voice_clone`
  first. The fake provider sends nothing anywhere, so it is not needed yet.
- A withdrawal is a new row with `granted = false`; withdrawing either purpose
  deactivates every profile at once.

The statement text is a draft for counsel review (W41), as the plan says.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.membership import first_household_id
from app.db.models.compliance import FamilyMember
from app.db.models.membership import Membership
from app.db.models.voice import CONSENT_PURPOSES, VoiceConsentRecord
from app.db.tenancy import set_context


@dataclass(frozen=True)
class Statement:
    version: str
    text: str
    spoken_line: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(f"{self.version}\n{self.text}\n{self.spoken_line}".encode()).hexdigest()

    def as_dict(self) -> dict:
        return {"version": self.version, "sha256": self.sha256, "text": self.text, "spoken_line": self.spoken_line}


STATEMENT = Statement(
    version="voice-clone/1",
    text=("I, the account holder, agree that SPIDY records my voice, keeps the recordings encrypted, and analyses "
          "them to build a synthetic copy of my own voice, used only to read SPIDY's replies to me. I will record "
          "only my own voice. I can switch the voice off at any time, and withdrawing this consent switches it off "
          "at once. Draft text, for legal review before any real voice is used."),
    spoken_line="I agree that SPIDY may create an AI copy of my own voice for my own use.",
)
CROSS_BORDER = {"provider": None, "region": None}  # the fake provider sends nothing abroad


def normalise_name(name: str) -> str:
    """Case, spaces, punctuation and accents do not count."""
    folded = unicodedata.normalize("NFKD", name).casefold()
    return re.sub(r"[\W_]+", "", "".join(c for c in folded if not unicodedata.combining(c)))


async def account_name(db: AsyncSession, user_id: uuid.UUID) -> str | None:
    """The name on the account holder's own person record, in their first household."""
    tenant_id = await first_household_id(db, user_id)
    if tenant_id is None:
        return None
    await set_context(db, user_id, tenant_id)
    member_id = await db.scalar(select(Membership.member_id).where(
        Membership.tenant_id == tenant_id, Membership.user_id == user_id, Membership.status == "active"))
    if member_id is None:
        return None
    return await db.scalar(select(FamilyMember.full_name).where(FamilyMember.id == member_id))


async def current(db: AsyncSession, user_id: uuid.UUID, purpose: str) -> VoiceConsentRecord | None:
    """The newest record for the purpose: the consent in force when it is `granted`."""
    return await db.scalar(
        select(VoiceConsentRecord)
        .where(VoiceConsentRecord.user_id == user_id, VoiceConsentRecord.purpose == purpose)
        .order_by(VoiceConsentRecord.created_at.desc(), VoiceConsentRecord.id.desc()).limit(1))


async def granted(db: AsyncSession, user_id: uuid.UUID, purpose: str = "voice_clone") -> VoiceConsentRecord | None:
    record = await current(db, user_id, purpose)
    return record if record is not None and record.granted else None


async def summary(db: AsyncSession, user_id: uuid.UUID) -> dict:
    out = {}
    for purpose in CONSENT_PURPOSES:
        record = await current(db, user_id, purpose)
        on = record is not None and record.granted
        out[purpose] = {"granted": on, "at": record.created_at.isoformat() if record is not None else None,
                        "version": record.statement_version if on else None}
    out["voice_clone_cross_border"].update(CROSS_BORDER)
    return out
