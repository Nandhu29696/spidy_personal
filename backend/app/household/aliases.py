"""Household-scoped aliases of the built routes (blueprint §14.10; ADRs 0006, 0011).

The household id in the path is checked first (`owned_household`: another
household's id answers 404 `tenant_forbidden`, and the RLS scope becomes that
household). Each alias then runs the built handler, so the behaviour, the
device-signature check and the AI rate limit are the same as on the old path.
The old `/compliance/...` and `/agent/message` paths stay.

Today an account has one household (the agent, its tools and the approval
list work on the owner's household), so the routes that act through the agent
or list approvals also check that the path names that household. When
accounts can hold several households (SPIDY Family plan), those handlers will
take the household from the path instead.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import router as agent_routes
from app.auth.deps import get_current_user
from app.compliance import router as compliance_routes
from app.compliance import service
from app.core.rate_limit import ai_rate_limit
from app.db.models.compliance import FamilyGroup
from app.db.models.device import Device
from app.db.models.user import User
from app.db.session import get_db
from app.household.router import owned_household
from app.providers.gemini import GeminiProvider, get_llm_provider
from app.schemas.agent import AgentMessageRequest, AgentMessageResponse, PendingActionOut
from app.security.signing import verify_device_signature

router = APIRouter(prefix="/households/{household_id}", tags=["household"])


async def _the_users_household(db: AsyncSession, user: User, household: FamilyGroup) -> None:
    primary = await service.get_company(db, user.id)
    if primary is None or primary.id != household.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Household not found")


@router.get("/overview")
async def overview(
    household: FamilyGroup = Depends(owned_household), db: AsyncSession = Depends(get_db)
) -> dict:
    today = service.uae_today()
    return compliance_routes.overview_body(household, await service.plans_for(db, household, today), today)


@router.get("/members/{member_id}/plan")
async def member_plan(
    member_id: uuid.UUID, household: FamilyGroup = Depends(owned_household), db: AsyncSession = Depends(get_db)
) -> dict:
    today = service.uae_today()
    for employee, plan in await service.plans_for(db, household, today):
        if employee.id == member_id:
            return {"today": today.isoformat(), **compliance_routes.member_out(employee, plan)}
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Family member not found")


@router.post("/briefings")
async def briefing(
    household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    today = service.uae_today()
    return await compliance_routes.briefing_body(db, user, household, await service.plans_for(db, household, today), today)


@router.post("/documents/extract", dependencies=[Depends(ai_rate_limit)])
async def extract_document(
    payload: compliance_routes.ExtractRequest,
    household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
    llm: GeminiProvider = Depends(get_llm_provider),
) -> dict:
    return await compliance_routes.extract_document(payload, user, device, db, llm)


@router.post("/documents")
async def save_document(
    payload: compliance_routes.DocumentIn,
    household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Saves owner-confirmed document fields (alias of `POST /compliance/documents`; ADR 0028)."""
    await _the_users_household(db, user, household)
    return await compliance_routes.save_document(payload, user, device, db)


@router.post("/agent/messages", response_model=AgentMessageResponse, dependencies=[Depends(ai_rate_limit)])
async def agent_message(
    payload: AgentMessageRequest,
    household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user),
    signed_device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
    llm: GeminiProvider = Depends(get_llm_provider),
) -> AgentMessageResponse:
    await _the_users_household(db, user, household)
    return await agent_routes.send_message(payload, user, signed_device, db, llm)


@router.get("/actions", response_model=list[PendingActionOut])
async def list_actions(
    status_filter: str | None = Query(default=None, alias="status"),
    household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PendingActionOut]:
    await _the_users_household(db, user, household)
    return await compliance_routes.list_actions(status_filter, user, db)
