"""Route permissions for `/households/{household_id}/...`
(blueprint §10.7, §14.3; ADR 0023).

`need("tasks.read", ...)` admits a caller with an active membership whose role
holds any of the named permissions, puts the household in RLS scope and
returns it. No membership: 404, as for a household that does not exist (no
existence leak). A membership without the permission: 403.

Which rows a role sees is in app/household/visibility.py.
"""

import uuid

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.db.membership import Access, access_for
from app.db.models.compliance import FamilyGroup
from app.db.models.user import User
from app.db.session import get_db
from app.db.tenancy import set_context

_KEY = "spidy.access"


def need(*any_of: str):
    """A dependency that admits the caller to the household in the path."""

    async def household_with_permission(
        household_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
    ) -> FamilyGroup:
        access = await access_for(db, user.id, household_id)
        if access is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Household not found")
        if not any(access.can(p) for p in any_of):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role in this household does not allow this")
        await set_context(db, user.id, household_id)  # RLS scope is the household in the path (§12.7)
        household = await db.get(FamilyGroup, household_id)
        if household is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Household not found")
        db.info[_KEY] = access
        return household

    return household_with_permission


def access_of(db: AsyncSession) -> Access:
    """The caller's access, set by `need` for this request's session."""
    return db.info[_KEY]
