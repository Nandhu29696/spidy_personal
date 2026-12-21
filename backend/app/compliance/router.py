"""Household documents HTTP API. Reads need a bearer token; anything that
changes data also needs the device-signed request headers (§10.6)."""

import base64
import binascii
import time
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.compliance import service
from app.compliance.reader import read_document
from app.compliance.rules import PERSONAL_DOC_TYPES, RULES
from app.core.outbox import emit
from app.core.rate_limit import ai_rate_limit
from app.db.models.compliance import AgentEvent, FamilyMember, Document
from app.db.models.device import Device
from app.db.models.pending_action import PendingAction
from app.db.models.user import User
from app.db.session import get_db
from app.household.ai_consent import require_ai_consent
from app.household.sensitive import set_document_number
from app.household.service import seed_personal_extras
from app.providers.gateway import Metered, check_allowance
from app.providers.gemini import GeminiProvider, get_llm_provider
from app.schemas.agent import PendingActionOut, TraceStepOut
from app.security.signing import verify_device_signature
from app.tools import weather

router = APIRouter(prefix="/compliance", tags=["compliance"])

_MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _same_owner(device: Device, user: User) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.post("/demo/seed")
async def seed_demo(
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    company, created = await service.seed_demo(db, user.id, service.uae_today())
    # Phase 2: synthetic tasks, lists, money and events, added once (ADR 0007).
    await seed_personal_extras(db, company, user.id, service.uae_today())
    return {"household_id": str(company.id), "name": company.name, "synthetic": company.synthetic, "created": created}


@router.get("/overview")
async def overview(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    today = service.uae_today()
    company, plans = await service.company_plans(db, user.id, today)
    return overview_body(company, plans, today)


def member_out(employee: FamilyMember, plan) -> dict:
    return {"id": str(employee.id), "role": employee.role, "relationship": employee.relationship,
            "sponsor_id": str(employee.sponsor_id) if employee.sponsor_id else None, **plan.as_dict()}


def overview_body(company, plans, today: date) -> dict:
    if company is None:
        return {"household": None, "today": today.isoformat(), "members": []}
    return {
        "household": {"id": str(company.id), "name": company.name, "emirate": company.emirate, "synthetic": company.synthetic},
        "product": "personal",
        "today": today.isoformat(),
        "members": [member_out(e, plan) for e, plan in plans],
        "rules": {
            t: {"lead_days": r.lead_days, "urgent_days": r.urgent_days, "note": r.note,
                "verify_at": list(r.verify_at), "verified": r.verified}
            for t, r in RULES.items()
        },
    }


@router.get("/briefing")
async def briefing(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    """The proactive check the app runs on open: what needs attention now,
    as one sentence SPIDY can say. Logged as a watcher run in the trace."""
    today = service.uae_today()
    company, plans = await service.company_plans(db, user.id, today)
    return await briefing_body(db, user, company, plans, today)


async def briefing_body(db: AsyncSession, user: User, company, plans, today: date) -> dict:
    alerts = []
    for employee, plan in plans:
        for doc in plan.documents:
            if doc.status in ("expired", "urgent"):
                alerts.append({"member": plan.name, "member_id": str(employee.id), "document": doc.label, "doc_type": doc.doc_type,
                               "days_left": doc.days_left, "status": doc.status})
    alerts.sort(key=lambda a: a["days_left"])
    upcoming = sum(1 for _, plan in plans for doc in plan.documents if doc.status == "due")
    if company is None:
        sentence = "No household is set up yet, so there is nothing to check."
    elif not alerts:
        sentence = (
            f"Nothing is urgent today. {upcoming} renewal{'s are' if upcoming != 1 else ' is'} coming up; SPIDY is watching."
            if upcoming else "Everything is on track. Nothing needs your attention today."
        )
    else:
        first = alerts[0]
        when = (f"expired {-first['days_left']} days ago" if first["days_left"] < 0
                else f"expires in {first['days_left']} days")
        sentence = (f"{len(alerts)} item{'s' if len(alerts) != 1 else ''} need{'s' if len(alerts) == 1 else ''} "
                    f"attention. Most urgent: {first['member']}'s {first['document']} {when}.")
        if upcoming:
            sentence += f" {upcoming} more {'are' if upcoming != 1 else 'is'} coming up."
    if company is not None:
        trace = service.Trace(db, user.id)
        trace.add("watcher", "checked", sentence, {"alerts": len(alerts)})
        await db.commit()
    return {"today": today.isoformat(), "alerts": alerts, "sentence": sentence}


@router.get("/briefing/weather")
async def briefing_weather(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    """Today's weather for the brief, in the household's emirate (Dubai by
    default). Its own request, so a slow weather service never holds up the
    brief; {"available": false} when the weather can't be had. Only the city
    name leaves the server (weather_forecast's rules)."""
    company = await service.get_company(db, user.id)
    today = await weather.today_in(weather.home_city(company.emirate if company else None))
    return {"available": True, **today} if today else {"available": False}


@router.get("/activity", response_model=list[TraceStepOut])
async def activity(
    limit: int = Query(default=80, ge=1, le=500),
    run_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TraceStepOut]:
    query = select(AgentEvent).where(AgentEvent.user_id == user.id)
    if run_id is not None:
        query = query.where(AgentEvent.run_id == run_id)
    rows = (await db.scalars(query.order_by(AgentEvent.created_at.desc(), AgentEvent.seq.desc()).limit(limit))).all()
    return [TraceStepOut.model_validate(r) for r in reversed(rows)]


@router.get("/actions", response_model=list[PendingActionOut])
async def list_actions(
    status_filter: str | None = Query(default=None, alias="status"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PendingActionOut]:
    query = select(PendingAction).where(PendingAction.user_id == user.id)
    if status_filter:
        query = query.where(PendingAction.status == status_filter)
    rows = (await db.scalars(query.order_by(PendingAction.created_at.desc()).limit(50))).all()
    return [PendingActionOut.model_validate(r) for r in rows]


@router.get("/actions/{action_id}/calendar.ics")
async def calendar_file(
    action_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> Response:
    action = await db.get(PendingAction, action_id)
    if action is None or action.user_id != user.id or not (action.result or {}).get("calendar_ics"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No calendar file for this action")
    return Response(
        content=action.result["calendar_ics"],
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="spidy-renewals-{action_id}.ics"'},
    )


class ExtractRequest(BaseModel):
    image_base64: str = Field(min_length=16, max_length=8_000_000)
    mime_type: str = Field(default="image/jpeg", pattern="^image/(jpeg|png|webp)$")


@router.post("/documents/extract", dependencies=[Depends(ai_rate_limit)])
async def extract_document(
    payload: ExtractRequest,
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
    llm: GeminiProvider = Depends(get_llm_provider),
) -> dict:
    """Reader: photo -> checked fields. Nothing is saved here; the owner
    confirms the fields first (POST /documents). The image is not stored."""
    _same_owner(device, user)
    try:
        image = base64.b64decode(payload.image_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "image_base64 is not valid base64")
    if len(image) > _MAX_IMAGE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image is larger than 5 MB")

    await require_ai_consent(db, user.id)  # before the photo leaves for a model: 403 ai_consent_off (audit F4)
    await check_allowance(db, user.id)  # the monthly AI allowance (ADR 0030): 429 quota_exceeded
    trace = service.Trace(db, user.id)
    trace.add("reader", "reading", "Reading the document photo")
    started = time.perf_counter()
    metered = Metered(llm, db, user_id=user.id, kind="document_read", execution_id=trace.run_id)
    try:
        result = await read_document(metered, image, payload.mime_type, service.uae_today())
    except HTTPException:
        trace.add("reader", "model_error", "The vision model was unavailable")
        await db.commit()
        raise
    ms = int((time.perf_counter() - started) * 1000)
    if result.status == "ok":
        trace.add("reader", "extracted", f"Read a {result.doc_type} expiring {result.expiry_date}",
                  {"doc_type": result.doc_type, "confidence": result.confidence}, duration_ms=ms)
    else:
        trace.add("reader", "retake", f"Asked for a retake: {', '.join(result.issues)}",
                  {"issues": result.issues}, duration_ms=ms)
    await db.commit()
    return {"run_id": str(trace.run_id), **result.as_dict()}


class DocumentIn(BaseModel):
    member_id: uuid.UUID | None = None
    member_name: str | None = Field(default=None, max_length=200)
    doc_type: str
    number: str | None = Field(default=None, max_length=64)
    issue_date: date | None = None
    expiry_date: date
    source: str = Field(default="manual", pattern="^(manual|scan)$")


@router.post("/documents")
async def save_document(
    payload: DocumentIn,
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Saves owner-confirmed fields. Creates the family member if only a name is given."""
    _same_owner(device, user)
    if payload.doc_type not in PERSONAL_DOC_TYPES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"doc_type must be one of {', '.join(PERSONAL_DOC_TYPES)}")
    company = await service.get_company(db, user.id)
    if company is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Set up your household first")

    employee = None
    if payload.member_id is not None:
        employee = await db.get(FamilyMember, payload.member_id)
        if employee is None or employee.tenant_id != company.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Family member not found")
    elif payload.member_name and payload.member_name.strip():
        employee, _ = await service.find_employee(db, user.id, payload.member_name.strip())
        if employee is None:
            employee = FamilyMember(tenant_id=company.id, full_name=" ".join(payload.member_name.split()))
            db.add(employee)
            await db.flush()
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "member_id or member_name is required")

    doc = Document(
        tenant_id=company.id,
        member_id=employee.id,
        doc_type=payload.doc_type,
        issue_date=payload.issue_date,
        expiry_date=payload.expiry_date,
        source=payload.source,
    )
    await set_document_number(db, doc, company.id, payload.number)  # DC2: stored encrypted (ADR 0010)
    db.add(doc)
    await db.flush()
    emit(db, tenant_id=company.id, user_id=user.id, aggregate="document", aggregate_id=doc.id,
         type="document.saved", payload={"doc_type": payload.doc_type, "source": payload.source})  # outbox (ADR 0012)
    service.Trace(db, user.id).add(
        "reader", "saved", f"Saved {employee.full_name}'s {payload.doc_type.replace('_', ' ')} (confirmed by owner)",
        {"member_id": str(employee.id), "doc_type": payload.doc_type, "source": payload.source},
    )
    await db.commit()
    return {"member_id": str(employee.id), "member": employee.full_name, "document_id": str(doc.id)}


@router.post("/mcp-token")
async def mcp_token(
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Issues a token for an MCP client (another AI agent). It can only call
    the MCP endpoint, is bound to this device, and expires in 24 hours."""
    from app.mcp.server import issue_mcp_token

    _same_owner(device, user)
    token, expires_in = issue_mcp_token(user.id, device.id)
    service.Trace(db, user.id).add("guardian", "mcp_token", "Issued a 24-hour MCP token for an external agent",
                                   {"device_id": str(device.id)})
    await db.commit()
    return {"token": token, "expires_in": expires_in, "endpoint": "/mcp"}
