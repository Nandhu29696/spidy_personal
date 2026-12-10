"""DC2 fields of documents and members, read and written only through here
(ADR 0010). Plaintext exists only in memory, for the request that needs it."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.compliance import Employee, EmployeeDocument
from app.security import fieldcrypt


async def set_document_number(db: AsyncSession, doc: EmployeeDocument, household_id: uuid.UUID,
                              number: str | None) -> None:
    number = (number or "").strip() or None
    doc.number_enc = await fieldcrypt.seal(db, household_id, "documents.number", number)
    doc.number_hmac = fieldcrypt.lookup_hash(household_id, number) if number else None
    doc.number_last4 = fieldcrypt.last4(number) if number else None


async def document_number(db: AsyncSession, doc: EmployeeDocument, household_id: uuid.UUID) -> str | None:
    return await fieldcrypt.unseal(db, household_id, "documents.number", doc.number_enc)


async def set_member_phone(db: AsyncSession, member: Employee, phone: str | None) -> None:
    phone = (phone or "").strip() or None
    member.phone_enc = await fieldcrypt.seal(db, member.company_id, "members.phone", phone)


async def member_phone(db: AsyncSession, member: Employee) -> str | None:
    return await fieldcrypt.unseal(db, member.company_id, "members.phone", member.phone_enc)
