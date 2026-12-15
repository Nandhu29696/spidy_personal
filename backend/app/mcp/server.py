"""SPIDY as an MCP server (Model Context Protocol, Streamable HTTP transport,
JSON responses only — no server-initiated streams are needed).

Lets any MCP client (another AI agent, an IDE assistant, a desktop chat app)
use SPIDY's compliance skills, and read the family's outlook (`family_outlook`:
renewals, dated tasks and what SPIDY noticed; read-only, tracker W84). The trust model doesn't change for outside
agents: they can read status and *propose* a renewal pack, but a proposal
only runs after the owner approves it on one of their own signed devices.
No MCP tool can execute an action.

Auth: `Authorization: Bearer <mcp token>`. MCP tokens are issued by
POST /api/v1/compliance/mcp-token from a signed device, carry type "mcp"
(so they can't call the normal API), are bound to that device, and expire.
"""

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tenancy import set_context, set_user_context
from app.agent.service import create_proposal
from app.compliance.rules import DOC_LABELS
from app.compliance.service import Trace, uae_today
from app.core.config import get_settings
from app.core.time import as_aware_utc
from app.db.membership import access_for, first_household_id
from app.db.models.compliance import Document, FamilyGroup, FamilyMember
from app.db.models.device import Device
from app.db.models.household import Task
from app.db.models.pending_action import PendingAction
from app.db.models.user import User
from app.db.session import get_db
from app.household import insights as learn
from app.household import service as hs
from app.household.visibility import document_members, visible_tasks
from app.tools import ToolContext, ToolRegistry, build_default_registry

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
MCP_TOKEN_TTL = timedelta(hours=24)

OUTLOOK_DAYS = (1, 120, 60)  # least, most, default
OUTLOOK_LIMIT = 20

# Exposed over MCP. Everything else in the registry stays internal.
_EXPOSED = ("compliance_overview", "renewal_plan", "prepare_renewal_pack")

router = APIRouter(tags=["mcp"])
_registry: ToolRegistry = build_default_registry()


def issue_mcp_token(user_id: uuid.UUID, device_id: uuid.UUID) -> tuple[str, int]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "device": str(device_id), "type": "mcp", "iat": now, "exp": now + MCP_TOKEN_TTL}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm), int(MCP_TOKEN_TTL.total_seconds())


async def _mcp_context(request: Request, db: AsyncSession) -> ToolContext:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    settings = get_settings()
    try:
        payload = jwt.decode(header[7:].strip(), settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired MCP token", headers={"WWW-Authenticate": "Bearer"})
    if payload.get("type") != "mcp":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not an MCP token")
    await set_context(db, uuid.UUID(payload["sub"]))  # RLS: the identity tables show the caller's own rows only
    user = await db.get(User, uuid.UUID(payload["sub"]))
    device = await db.get(Device, uuid.UUID(payload["device"]))
    if user is None or user.status != "active" or device is None or device.is_revoked or device.user_id != user.id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "MCP token no longer valid")
    await set_user_context(db, user.id)  # RLS scope (§12.7): MCP calls see only this user's household
    return ToolContext(user_id=user.id, device_id=device.id)


def _tool_list() -> list[dict]:
    tools = []
    for tool_id in _EXPOSED:
        spec = _registry.get(tool_id)
        description = spec.description
        if spec.risk_level >= 3:
            description += " Over MCP this only creates a proposal; the owner approves it on their SPIDY device."
        tools.append({
            "name": spec.tool_id,
            "description": description,
            "inputSchema": spec.input_schema,
            "annotations": {"readOnlyHint": spec.risk_level < 3, "destructiveHint": False, "openWorldHint": False},
        })
    tools.append({
        "name": "action_status",
        "description": "Check whether a proposed SPIDY action is still pending, approved and executed, declined or expired.",
        "inputSchema": {"type": "object", "properties": {"action_id": {"type": "string"}}, "required": ["action_id"]},
        "annotations": {"readOnlyHint": True},
    })
    tools.append({
        "name": "family_outlook",
        "description": "Read-only. What is coming up for the family in the next `days` (1-120, default 60): documents "
                       "to renew (never their numbers), dated tasks and bills, and what SPIDY noticed in the family's "
                       "own records, if the person turned on 'SPIDY learns'. Changes nothing.",
        "inputSchema": {"type": "object", "properties": {"days": {"type": "integer", "minimum": OUTLOOK_DAYS[0],
                                                                   "maximum": OUTLOOK_DAYS[1]}}},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    })
    return tools


def _text(data: dict | str, is_error: bool = False) -> dict:
    import json

    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, default=str)
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


async def _call_tool(name: str, args: dict, context: ToolContext, db: AsyncSession) -> dict:
    trace = Trace(db, context.user_id)
    trace.add("listener", "heard", f"MCP client called {name}", {"via": "mcp", "args": args})

    if name == "action_status":
        try:
            action = await db.get(PendingAction, uuid.UUID(str(args.get("action_id"))))
        except ValueError:
            action = None
        if action is None or action.user_id != context.user_id:
            await db.commit()
            return _text({"error": "not_found"}, is_error=True)
        expired = action.status == "pending" and as_aware_utc(action.expires_at) <= datetime.now(timezone.utc)
        await db.commit()
        return _text({"action_id": str(action.id), "status": "expired" if expired else action.status,
                      "summary": action.spoken_summary})

    if name == "family_outlook":
        data, failed = await _family_outlook(args, context, db)
        trace.add("reader", "tool_result", f"family_outlook: {'failed' if failed else 'ok'}", {"via": "mcp"})
        await db.commit()
        return _text(data, is_error=failed)

    spec = _registry.get(name)
    if spec is None or name not in _EXPOSED or not spec.exposed_to_model:
        trace.add("guardian", "rejected", f"Unknown MCP tool {name}")
        await db.commit()
        return _text({"error": "unknown_tool"}, is_error=True)

    level = spec.effective_level(args)
    if level >= 2:
        pending, summary, error = await create_proposal(spec, name, args, context, db, trace, level)
        await db.commit()
        if error is not None:
            return _text(error, is_error=True)
        return _text({
            "status": "awaiting_owner_approval",
            "action_id": str(pending.id),
            "summary": summary,
            "payload_hash": pending.payload_hash,
            "expires_at": as_aware_utc(pending.expires_at).isoformat(),
            "note": "Nothing has happened yet. The owner must approve this on their SPIDY device. "
                    "Poll action_status to see the outcome.",
        })

    result = await _registry.invoke(name, args, context, db)
    trace.add(spec.agent, "tool_result", f"{name}: {'ok' if result.ok else result.data.get('error', 'failed')}",
              {"via": "mcp"})
    await db.commit()
    return _text(result.data, is_error=not result.ok)


async def _family_outlook(args: dict, context: ToolContext, db: AsyncSession) -> tuple[dict, bool]:
    """Read-only: nothing is written but the trace of the call."""
    days = args.get("days", OUTLOOK_DAYS[2])
    if isinstance(days, bool) or not isinstance(days, int) or not OUTLOOK_DAYS[0] <= days <= OUTLOOK_DAYS[1]:
        return {"error": "invalid_days", "message": f"days must be a whole number from {OUTLOOK_DAYS[0]} to {OUTLOOK_DAYS[1]}"}, True
    hid = await first_household_id(db, context.user_id)
    access = await access_for(db, context.user_id, hid) if hid else None
    household = await db.get(FamilyGroup, hid) if hid else None
    if access is None or household is None:
        return {"error": "no_household"}, True
    today = uae_today()
    end = today + timedelta(days=days)

    renewals = []
    whose = document_members(access)
    if whose is not False:
        query = (select(Document, FamilyMember).join(FamilyMember, FamilyMember.id == Document.member_id)
                 .where(Document.tenant_id == hid, Document.deleted_at.is_(None), Document.expiry_date.is_not(None),
                        Document.expiry_date <= end).order_by(Document.expiry_date))
        if whose is not True:
            query = query.where(Document.member_id == whose)
        for doc, member in (await db.execute(query.limit(OUTLOOK_LIMIT))).all():
            renewals.append({"member": member.full_name, "document": DOC_LABELS.get(doc.doc_type, doc.doc_type),
                             "expires": doc.expiry_date.isoformat(), "days_left": (doc.expiry_date - today).days})

    coming = []
    tasks = (await db.scalars(select(Task).where(
        Task.tenant_id == hid, Task.deleted_at.is_(None), Task.status == "open", Task.due_at.is_not(None),
        visible_tasks(access)).order_by(Task.due_at))).all()
    for t in tasks:
        due = learn._day(t.due_at)
        if today <= due <= end and len(coming) < OUTLOOK_LIMIT:
            coming.append({"title": t.title, "kind": t.kind, "due": due.isoformat(), "repeats": t.recurrence,
                           "amount_aed": str(t.amount) if t.amount is not None else None})

    consent = await hs.consent_state(db, context.user_id, "learning")
    noticed = None
    if consent is not None and consent.granted:
        noticed = [{"pattern": c.kind, "suggestion": c.proposal["title"], "suggested_date": c.proposal["due"],
                    "facts": {k: v for k, v in c.params.items() if k not in ("strict", "dismissed_before", "needed")}}
                   for c in await learn.preview(db, hid, access, today)]
    return {
        "household": household.name, "synthetic_demo_data": bool(household.synthetic), "today": today.isoformat(),
        "days": days, "renewals": renewals, "coming_up": coming,
        "spidy_noticed": noticed if noticed is not None else "off: the person has not turned on 'SPIDY learns'",
        "note": "Read-only; nothing was changed. Suggestions are accepted in the SPIDY app. To act on renewals, "
                "prepare_renewal_pack only proposes, and the owner approves on their own device.",
    }, False


def _rpc_result(msg_id, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _rpc_error(msg_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


async def _handle(message: dict, context: ToolContext, db: AsyncSession) -> dict | None:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or "method" not in message:
        return _rpc_error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request")
    method, msg_id, params = message["method"], message.get("id"), message.get("params") or {}
    if msg_id is None:  # notification (e.g. notifications/initialized): no response
        return None
    if method == "initialize":
        requested = params.get("protocolVersion")
        return _rpc_result(msg_id, {
            "protocolVersion": requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "spidy-personal", "version": "0.1.0"},
            "instructions": "SPIDY tracks a UAE family's documents (passports, residence visas, Emirates IDs and more). "
                            "Read-only tools answer immediately; prepare_renewal_pack only proposes, and the "
                            "owner approves on their own device. Demo data may be synthetic.",
        })
    if method == "ping":
        return _rpc_result(msg_id, {})
    if method == "tools/list":
        return _rpc_result(msg_id, {"tools": _tool_list()})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(args, dict):
            return _rpc_error(msg_id, -32602, "Invalid params")
        return _rpc_result(msg_id, await _call_tool(name, args, context, db))
    return _rpc_error(msg_id, -32601, f"Method not found: {method}")


@router.post("/mcp")
async def mcp_endpoint(request: Request, db: AsyncSession = Depends(get_db)) -> Response:
    context = await _mcp_context(request, db)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse(_rpc_error(None, -32700, "Parse error"), status_code=400)
    if isinstance(body, list):
        responses = [r for r in [await _handle(m, context, db) for m in body] if r is not None]
        return JSONResponse(responses) if responses else Response(status_code=202)
    response = await _handle(body, context, db)
    return JSONResponse(response) if response is not None else Response(status_code=202)


@router.get("/mcp")
async def mcp_get() -> Response:
    # No server-initiated SSE stream is offered (allowed by the spec).
    return Response(status_code=405, headers={"Allow": "POST"})
