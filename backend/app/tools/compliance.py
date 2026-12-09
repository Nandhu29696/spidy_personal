"""Compliance Desk tools the agent can call. The planner tools are read-only
(Level 0). `prepare_renewal_pack` is Level 3: the model can only *propose*
it; the orchestrator turns the proposal into an approval request bound to
the exact payload, and only an approval signed by the owner's device runs it.
There is deliberately no tool that pays, submits to a government portal or
sends a message on its own."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance import service
from app.tools.base import Proposal, SimpleToolSpec, ToolContext, ToolResult


async def _overview_handler(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    today = service.uae_today()
    company, plans = await service.company_plans(db, context.user_id, today)
    if company is None:
        return ToolResult(
            ok=False,
            data={"error": "no_company", "hint": "No household is set up yet. The user can load the demo family in the app."},
            spoken_hint="You haven't set up your household yet.",
        )
    employees = [
        {
            "employee": plan.employee,
            "severity": plan.severity,
            "documents": [
                {"type": d.label, "days_left": d.days_left, "status": d.status} for d in plan.documents
            ],
            "steps_needed": len(plan.steps),
        }
        for _, plan in plans
    ]
    attention = [e for e in employees if e["severity"] != "ok"]
    return ToolResult(
        ok=True,
        data={
            "company": company.name,
            "synthetic_data": company.synthetic,
            "today": today.isoformat(),
            "employees_total": len(employees),
            "needing_attention": len(attention),
            "employees": employees,
        },
        spoken_hint=f"{len(attention)} of {len(employees)} family members need attention.",
    )


async def _resolve(args: dict, context: ToolContext, db: AsyncSession):
    name = str(args.get("employee") or "").strip()
    employee, candidates = await service.find_employee(db, context.user_id, name)
    if employee is None:
        error = {
            "error": "employee_not_found" if not candidates else "ambiguous_employee",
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


async def _prepare_pack(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    employee, plan, error = await _resolve(args, context, db)
    if error:
        return Proposal(args=None, error=error)
    company = await service.get_company(db, context.user_id)
    pack = service.build_renewal_pack(employee, plan, company.name)
    if pack is None:
        return Proposal(args=None, error={"error": "nothing_due", "employee": employee.full_name})
    return Proposal(args=pack, summary=service.pack_summary(pack))


async def _execute_pack(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    if not args.get("reminders"):
        return ToolResult(ok=False, data={"error": "empty_pack"}, spoken_hint="There was nothing to do.")
    result = await service.execute_pack(db, context.user_id, args)
    n = len(result["reminder_ids"])
    return ToolResult(
        ok=True,
        data=result,
        spoken_hint=(
            f"Done. {n} reminder{'s' if n != 1 else ''} set, the calendar file is ready, and the "
            f"draft message to {args['employee']} is waiting for you to send."
            if args.get("draft_message")
            else f"Done. {n} reminder{'s' if n != 1 else ''} set and the calendar file is ready."
        ),
    )


COMPLIANCE_OVERVIEW_TOOL = SimpleToolSpec(
    tool_id="compliance_overview",
    description=(
        "List the household's family members with each document's days left and status (ok, due, "
        "urgent, expired): passports, residence visas, Emirates IDs, health insurance, driving licence, "
        "car insurance and registration, tenancy contract. Use for 'what needs attention' questions."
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
        "properties": {"employee": {"type": "string", "description": "Family member's name as the user said it (or 'me')"}},
        "required": ["employee"],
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
        "properties": {"employee": {"type": "string", "description": "Family member's name as the user said it (or 'me')"}},
        "required": ["employee"],
    },
    risk_level=3,
    handler=_execute_pack,
    agent="doer",
    prepare=_prepare_pack,
    approval_ttl_seconds=600,
)
