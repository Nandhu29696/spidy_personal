"""Email agent (ADR 0065): `email_draft` writes an email for the person to send
themselves, to a school, a landlord or a typing centre.

It is a Level 2 proposal, so nothing happens until the person taps approve.
Approving keeps the draft under Done, ready to copy or open in their own mail
app. When the person has a verified address (ADR 0054), approving also emails
the draft to that address, once, from the worker, so they can forward it.
SPIDY never sends to the recipient: `to_address` only fills the "To" field of
the person's own mail app.
"""

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.membership import access_for, first_household_id
from app.db.models.compliance import FamilyMember
from app.delivery import service as delivery
from app.household.service import mask_card_numbers
from app.tools.base import Proposal, SimpleToolSpec, ToolContext, ToolResult
from app.tools.placeholders import left_in, refusal, sign

MAX_SUBJECT = 150
MAX_BODY = 3000
MAX_TO = 80

# The same shape the verified-address form accepts (delivery.normalise).
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}$")


def _line(value) -> str:
    """One line, spaces collapsed, card numbers masked."""
    return mask_card_numbers(" ".join(str(value or "").split()))


def _text(value) -> str:
    """The body keeps its line breaks, also when the model wrote them as the two characters "\\n"; card numbers masked."""
    return mask_card_numbers(re.sub(r"(?:\\r)?\\n", "\n", str(value or "")).strip())


def _summary(args: dict) -> str:
    text = f"Email draft to {args['to']}: “{args['subject']}”."
    if args.get("email_to"):
        return (f"{text} If you approve, SPIDY emails it to you at {args['email_to']['masked']} so you can forward "
                f"it. Nothing goes to {args['to']}.")
    return (f"{text} If you approve, it is kept under Done, ready to copy or open in your mail app. "
            "SPIDY doesn't send it.")


async def _sender(context: ToolContext, db: AsyncSession) -> str | None:
    """The user's own name, from their person in the household."""
    household = await first_household_id(db, context.user_id)
    if household is None:
        return None
    access = await access_for(db, context.user_id, household)
    if access is not None and access.member_id is not None:
        me = await db.get(FamilyMember, access.member_id)
        return me.full_name if me is not None else None
    if access is not None and access.role != "owner":
        return None
    return await db.scalar(select(FamilyMember.full_name).where(
        FamilyMember.tenant_id == household, FamilyMember.relationship == "self").limit(1))


async def _prepare_draft(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    to, subject, body = _line(args.get("to")), _line(args.get("subject")), _text(args.get("body"))
    if not to or not subject or not body:
        return Proposal(args=None, error={"error": "missing_fields",
                                          "say": "Ask who the email is for and what it should say."})
    body = sign(body, await _sender(context, db))
    if found := left_in([to, subject, body]):
        return Proposal(args=None, error=refusal(found))
    if len(to) > MAX_TO or len(subject) > MAX_SUBJECT or len(body) > MAX_BODY:
        return Proposal(args=None, error={"error": "too_long", "limits": {"to": MAX_TO, "subject": MAX_SUBJECT,
                                                                           "body": MAX_BODY}})
    payload = {"to": to, "subject": subject, "body": body}
    to_address = str(args.get("to_address") or "").strip()
    if to_address:
        if len(to_address) > 254 or not _EMAIL.match(to_address):
            return Proposal(args=None, error={"error": "invalid_to_address",
                                              "say": "That recipient address doesn't look right; leave it out."})
        payload["to_address"] = to_address
    # The worker sends per household (job scope), so without one there is no email to promise.
    address = await delivery.verified_email(db, context.user_id)
    if address is not None and await first_household_id(db, context.user_id) is not None:  # named in the approved payload, so bound to the approval (ADR 0054)
        payload["email_to"] = {"address_id": str(address.id), "masked": delivery.mask(address.address)}
    return Proposal(args=payload, summary=_summary(payload))


async def _execute_draft(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    draft = {k: args[k] for k in ("to", "to_address", "subject", "body") if args.get(k)}
    if not draft.get("subject") or not draft.get("body"):
        return ToolResult(ok=False, data={"error": "empty_draft"}, spoken_hint="There was nothing to keep.")
    hint = "Done. The draft is under Done, ready to copy or open in your mail app."
    if args.get("email_to"):
        hint += f" It is on its way to you at {args['email_to']['masked']}."
    return ToolResult(ok=True, data={"draft": draft}, spoken_hint=hint)


EMAIL_DRAFT_TOOL = SimpleToolSpec(
    tool_id="email_draft",
    description=(
        "Draft an email the user will send themselves, for example to their child's school, their landlord or "
        "a typing centre. You write the subject and body; keep it short and polite, in the user's language, and do not "
        "invent facts, dates or reference numbers the user did not give, and never leave a square-bracket placeholder. "
        "End with a closing line such as 'Kind regards,': SPIDY signs it with the user's name. The user approves the draft, then copies "
        "it or opens it in their own mail app; if they have a verified address, SPIDY also emails the draft to "
        "them. SPIDY never sends it to the recipient."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "to": {"type": "string", "description": "Who it is for, in words, e.g. 'the school', 'our landlord'"},
            "subject": {"type": "string", "description": f"Subject line, at most {MAX_SUBJECT} characters"},
            "body": {"type": "string", "description": f"The email text, at most {MAX_BODY} characters"},
            "to_address": {"type": "string",
                           "description": "The recipient's email address, only if the user gave it"},
        },
        "required": ["to", "subject", "body"],
    },
    risk_level=2,
    handler=_execute_draft,
    agent="email",
    prepare=_prepare_draft,
    approval_ttl_seconds=600,
    emits="email_draft.executed",
)
