"""Household document tools the agent can call. The planner tools are read-only
(Level 0). `prepare_renewal_pack` is Level 3: the model can only *propose*
it; the orchestrator turns the proposal into an approval request bound to
the exact payload, and only an approval signed by the owner's device runs it.
There is deliberately no tool that pays, submits to a government portal or
sends a message on its own."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance import service
from app.compliance.rules import DOC_LABELS
from app.delivery import calendar as delivery_calendar
from app.delivery import service as delivery
from app.tools.base import Proposal, SimpleToolSpec, ToolContext, ToolResult


def _when(days_left: int) -> str:
    """The state in words, so a document that is only due is never called expired."""
    n = abs(days_left)
    days = f"{n} day{'s' if n != 1 else ''}"
    if days_left < 0:
        return f"expired {days} ago"
    return "still valid, expires today" if days_left == 0 else f"still valid, expires in {days}"


async def _overview_handler(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    today = service.uae_today()
    company, plans = await service.company_plans(db, context.user_id, today)
    if company is None:
        return ToolResult(
            ok=False,
            data={"error": "no_household", "hint": "No household is set up yet. The user can load the demo family in the app."},
            spoken_hint="You haven't set up your household yet.",
        )
    members = [
        {
            "name": plan.name,
            "severity": plan.severity,
            "documents": [
                {"type": d.label, "days_left": d.days_left, "status": d.status, "when": _when(d.days_left)} for d in plan.documents
            ],
            "steps_needed": len(plan.steps),
        }
        for _, plan in plans
    ]
    attention = [e for e in members if e["severity"] != "ok"]
    order = [
        {
            "step": n,
            "can_start": "now" if n == 1 else f"after step {n - 1}",
            "renewals": [
                {"name": plan.name, "type": DOC_LABELS[s.doc_type], "waits_for": s.after,
                 "when": next(_when(d.days_left) for d in plan.documents if d.doc_type == s.doc_type)}
                for plan, s in group
            ],
        }
        for n, group in enumerate(service.renewal_order(plans), start=1)
    ]
    return ToolResult(
        ok=True,
        data={
            "household": company.name,
            "synthetic_data": company.synthetic,
            "today": today.isoformat(),
            "members_total": len(members),
            "needing_attention": len(attention),
            "members": members,
            "renewal_order": order,
        },
        spoken_hint=f"{len(attention)} of {len(members)} family members need attention.",
    )


async def _resolve(args: dict, context: ToolContext, db: AsyncSession):
    name = str(args.get("member") or "").strip()
    employee, candidates = await service.find_employee(db, context.user_id, name)
    if employee is None:
        error = {
            "error": "member_not_found" if not candidates else "ambiguous_member",
            "candidates": [c.full_name for c in candidates],
        }
        return None, None, error
    # Same planning as the overview (household plans include the sponsor link).
    _, plans = await service.company_plans(db, context.user_id, service.uae_today())
    plan = next(p for e, p in plans if e.id == employee.id)
    return employee, plan, None


async def _plan_handler(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    employee, plan, error = await _resolve(args, context, db)
    if error:
        return ToolResult(ok=False, data=error, spoken_hint="I couldn't tell which family member you mean.")
    return ToolResult(ok=True, data=plan.as_dict(), spoken_hint=f"Plan ready for {employee.full_name}.")


async def pack_records(db: AsyncSession, user_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """The family members with renewals due, by full name: those whose pack is not approved yet, and those whose is."""
    company = await service.get_company(db, user_id)
    if company is None:
        return [], []
    left: list[str] = []
    approved: list[str] = []
    _, plans = await service.company_plans(db, user_id, service.uae_today())
    for member, plan in plans:
        if (pack := service.build_renewal_pack(member, plan, company.name)) is not None:
            (approved if await service.already_prepared(db, user_id, pack) else left).append(member.full_name)
    return left, approved


async def pack_days(db: AsyncSession, user_id: uuid.UUID, packs: list[dict]) -> list[dict]:
    """The renewals of prepared packs with their days left, by person, in each pack's order."""
    _, plans = await service.company_plans(db, user_id, service.uae_today())
    left = {str(m.id): {service.DOC_LABELS[d.doc_type]: d.days_left for d in plan.documents} for m, plan in plans}
    return [{"name": p["member"], "documents": [{"type": r, "days_left": left[p["member_id"]][r]} for r in p["renewals"]]}
            for p in packs]


async def _prepare_pack(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    employee, plan, error = await _resolve(args, context, db)
    if error:
        return Proposal(args=None, error=error)
    company = await service.get_company(db, context.user_id)
    parent = None
    if service.is_minor(employee, service.uae_today()):
        parent = service.parent_to_write_to([m for m, _ in await service.list_employees_with_docs(db, company.id)])
    pack = service.build_renewal_pack(employee, plan, company.name, parent)
    if pack is None:
        return Proposal(args=None, error={"error": "nothing_due", "member": employee.full_name})
    address = await delivery.verified_email(db, context.user_id)
    if address is not None:  # ADR 0054: named in the approved payload, so bound to the approval
        pack["email_to"] = {"address_id": str(address.id), "masked": delivery.mask(address.address)}
    connected = await delivery_calendar.connected_calendar(db, context.user_id)
    if connected is not None:  # ADR 0054 step 2: the dates go to the person's own Google Calendar
        pack["calendar_to"] = {"connection_id": str(connected.id),
                               "account": delivery.mask(connected.account_email) if connected.account_email
                               else "your Google Calendar"}
    if (await service.already_prepared(db, context.user_id, pack)
            and not await service.sending_changed(db, context.user_id, pack)):
        left, approved = await pack_records(db, context.user_id)
        offer = (f"Offer to prepare the renewals that are left, and nothing else: {', '.join(left)}'s. Prepare them only if the user asked for it too."
                 if left else "Nothing is left to prepare for the family.")
        return Proposal(args=None, error={
            "error": "already_prepared", "member": employee.full_name, "left_to_prepare": left,
            "approved": approved,
            "say": f"{employee.full_name}'s renewal pack is already approved and its reminders are in Plan; nothing "
                   f"has changed since. Say that; don't prepare it again. {offer}"})
    return Proposal(args=pack, summary=service.pack_summary(pack))


async def _execute_pack(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    if not args.get("reminders"):
        return ToolResult(ok=False, data={"error": "empty_pack"}, spoken_hint="There was nothing to do.")
    result = await service.execute_pack(db, context.user_id, args)
    n = len(result["reminder_ids"])
    hint = (
        f"Done. {n} reminder{'s' if n != 1 else ''} set, the calendar file is ready, and the "
        f"draft message to {args['draft_message']['to']} is waiting for you to send."
        if args.get("draft_message")
        else f"Done. {n} reminder{'s' if n != 1 else ''} set and the calendar file is ready."
    )
    if args.get("email_to"):
        hint += f" The checklist is on its way to {args['email_to']['masked']}."
    if args.get("calendar_to"):
        hint += " The dates are being added to your Google Calendar."
    return ToolResult(ok=True, data=result, spoken_hint=hint)


COMPLIANCE_OVERVIEW_TOOL = SimpleToolSpec(
    tool_id="compliance_overview",
    description=(
        "List the household's family members with each document's days left and status (ok, due, "
        "urgent, expired): passports, residence visas, Emirates IDs, health insurance, driving licence, "
        "car insurance and registration, tenancy contract. Also gives renewal_order, the order for the whole "
        "family. Use for 'what needs attention' and 'which renewal comes first' questions."
    ),
    input_schema={"type": "object", "properties": {}},
    risk_level=0,
    handler=_overview_handler,
    agent="planner",
)

RENEWAL_PLAN_TOOL = SimpleToolSpec(
    tool_id="renewal_plan",
    description=(
        "Build the ordered renewal plan for one family member: which documents to renew and in what order "
        "(health insurance and passport before the visa, Emirates ID after the visa, car insurance before "
        "registration, and a dependant's visa after the sponsor's visa), with start-by dates and reasons."
    ),
    input_schema={
        "type": "object",
        "properties": {"member": {"type": "string", "description": "Family member's name as the user said it (or 'me')"}},
        "required": ["member"],
    },
    risk_level=0,
    handler=_plan_handler,
    agent="planner",
)

PREPARE_RENEWAL_PACK_TOOL = SimpleToolSpec(
    tool_id="prepare_renewal_pack",
    description=(
        "Propose a renewal pack for one family member: reminders, a calendar file and, for others in the "
        "family, a draft message. Requires the user's approval on their phone before anything happens. It "
        "never sends messages, pays fees or submits applications."
    ),
    input_schema={
        "type": "object",
        "properties": {"member": {"type": "string", "description": "Family member's name as the user said it (or 'me')"}},
        "required": ["member"],
    },
    risk_level=3,
    handler=_execute_pack,
    agent="doer",
    prepare=_prepare_pack,
    approval_ttl_seconds=600,
    emits="renewal_pack.executed",
)
