"""trip_check: are the travellers' documents ready for a trip abroad? (Travel agent, L0, read-only.)

It compares each traveller's passport, residence visa and Emirates ID, as
recorded in the household's vault, with the trip dates. The check is fixed
rules, no model and no network: the same documents and dates always give the
same answer, so it can be tested and its reasons shown. The destination is
only echoed back; this tool sends nothing anywhere.

What the rules are: SPIDY's planning policy, not official requirements
(the same footing as app/compliance/rules.py). Entry rules depend on the
destination and the traveller's nationality, so the agent looks them up
with web_research and says where they came from; the weather comes from
weather_forecast once the forecast is out (14 days ahead).
"""

import dataclasses
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance import service
from app.compliance.rules import DOC_LABELS, MIN_PASSPORT_DAYS_FOR_VISA, OFFICIAL_PORTALS
from app.tools.base import SimpleToolSpec, ToolContext, ToolResult

# The residence visa should still have this many days left when the family is
# back, so a renewal is not squeezed in on landing (SPIDY policy).
VISA_MARGIN_DAYS = 30
# UAE residents who stay abroad longer than this can lose their residence;
# there are exceptions, so it is a caution, never a refusal.
LONG_ABSENCE_DAYS = 180
MAX_TRIP_DAYS = 365
MAX_DAYS_AHEAD = 730
FORECAST_DAYS = 14
TRAVEL_DOCS = ("passport", "residence_visa", "emirates_id")
RANK = {"ready": 0, "check": 1, "caution": 2, "blocked": 3}


@dataclasses.dataclass
class Check:
    document: str
    label: str
    status: str  # ready | check | caution | blocked
    reason: str
    expiry_date: str | None = None
    code: str | None = None  # which rule spoke; app/agent/trip.py has a sentence for each blocked or caution one


def _span(days: int) -> str:
    return f"{days} day{'s' if days != 1 else ''}"


def _after(days: int) -> str:
    return "the day you return" if days == 0 else f"{_span(days)} after you return"


def check_documents(expiries: dict[str, date], depart: date, back: date, today: date) -> list[Check]:
    """The three travel documents of one person against the trip dates. Pure."""
    checks: list[Check] = []
    trip_days = (back - depart).days

    passport = expiries.get("passport")
    if passport is None:
        checks.append(Check("passport", DOC_LABELS["passport"], "check",
                            "No passport is recorded in SPIDY. Add it so SPIDY can check it."))
    elif passport < depart:
        checks.append(Check("passport", DOC_LABELS["passport"], "blocked",
                            ("It has already expired. " if passport < today else
                             f"It expires on {passport.isoformat()}, before you leave. ")
                            + "Renew it through the embassy before booking.", passport.isoformat(),
                            "passport_expired" if passport < today else "passport_before_departure"))
    elif passport < back:
        checks.append(Check("passport", DOC_LABELS["passport"], "blocked",
                            f"It expires on {passport.isoformat()}, during the trip. Renew it before you travel.",
                            passport.isoformat(), "passport_during_trip"))
    elif (passport - back).days < MIN_PASSPORT_DAYS_FOR_VISA:
        checks.append(Check("passport", DOC_LABELS["passport"], "caution",
                            f"It expires on {passport.isoformat()}, {_after((passport - back).days)}. Many countries "
                            "ask for six months of validity: check the destination's entry rules.",
                            passport.isoformat(), "passport_six_months"))
    else:
        checks.append(Check("passport", DOC_LABELS["passport"], "ready",
                            f"Valid until {passport.isoformat()}, more than six months after you return.",
                            passport.isoformat()))

    visa = expiries.get("residence_visa")
    if visa is None:
        checks.append(Check("residence_visa", DOC_LABELS["residence_visa"], "check",
                            "No residence visa is recorded in SPIDY. You need a valid one to come back as a resident."))
    elif visa < back:
        checks.append(Check("residence_visa", DOC_LABELS["residence_visa"], "blocked",
                            f"It expires on {visa.isoformat()}, before you are back. Renew it before you travel, "
                            "or you may not be able to re-enter on it.", visa.isoformat(), "visa_before_return"))
    elif (visa - back).days < VISA_MARGIN_DAYS:
        checks.append(Check("residence_visa", DOC_LABELS["residence_visa"], "caution",
                            f"It expires on {visa.isoformat()}, {_after((visa - back).days)}. Consider renewing first.",
                            visa.isoformat(), "visa_margin"))
    else:
        checks.append(Check("residence_visa", DOC_LABELS["residence_visa"], "ready",
                            f"Valid until {visa.isoformat()}, after you return.", visa.isoformat()))
    if visa is not None and trip_days > LONG_ABSENCE_DAYS:
        checks.append(Check("residence_visa", DOC_LABELS["residence_visa"], "caution",
                            f"The trip is {_span(trip_days)} long. Residents who stay outside the UAE for more "
                            "than six months can lose their residence: check ICP before you go.", code="long_absence"))

    eid = expiries.get("emirates_id")
    if eid is None:
        checks.append(Check("emirates_id", DOC_LABELS["emirates_id"], "check",
                            "No Emirates ID is recorded in SPIDY."))
    elif eid < back:
        checks.append(Check("emirates_id", DOC_LABELS["emirates_id"], "caution",
                            f"It expires on {eid.isoformat()}, before you are back. It is renewed with the "
                            "residence visa.", eid.isoformat(), "emirates_id_before_return"))
    elif (eid - back).days < VISA_MARGIN_DAYS:  # the same margin as the visa it is renewed with
        checks.append(Check("emirates_id", DOC_LABELS["emirates_id"], "caution",
                            f"It expires on {eid.isoformat()}, {_after((eid - back).days)}. It is renewed with the "
                            "residence visa.", eid.isoformat(), "emirates_id_margin"))
    else:
        checks.append(Check("emirates_id", DOC_LABELS["emirates_id"], "ready",
                            f"Valid until {eid.isoformat()}.", eid.isoformat()))
    return checks


def worst(statuses) -> str:
    return max(statuses, key=RANK.__getitem__, default="ready")


def _date(value) -> date | None:
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def _error(error: str, spoken: str, **extra) -> ToolResult:
    return ToolResult(ok=False, data={"error": error, **extra}, spoken_hint=spoken)


async def _handle(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    today = service.uae_today()
    destination = " ".join(str(args.get("destination") or "").split())[:80]
    depart, back = _date(args.get("depart_date")), _date(args.get("return_date"))
    if not destination:
        return _error("missing_destination", "Where are you travelling to?")
    if depart is None or back is None:
        return _error("missing_dates", "Which dates are you leaving and coming back?")
    if back < depart:
        return _error("return_before_departure", "The return date is before the departure date.")
    if depart < today:
        return _error("departure_in_the_past", "That departure date has already passed.", today=today.isoformat())
    if (back - depart).days > MAX_TRIP_DAYS or (depart - today).days > MAX_DAYS_AHEAD:
        return _error("dates_out_of_range", "Those dates are too far apart for me to check.")

    company = await service.get_company(db, context.user_id)
    if company is None:
        return _error("no_household", "You haven't set up your household yet.",
                      hint="No household is set up yet. The user can load the demo family in the app.")
    rows = await service.list_employees_with_docs(db, company.id)

    wanted = [str(n).strip() for n in (args.get("travellers") or []) if str(n).strip()][:12]
    if wanted:
        chosen = []
        for name in wanted:
            member, candidates = await service.find_employee(db, context.user_id, name)
            if member is None:
                return _error("member_not_found" if not candidates else "ambiguous_member",
                              "I couldn't tell which family member you mean.",
                              name=name, candidates=[c.full_name for c in candidates])
            if member.id not in {m.id for m in chosen}:
                chosen.append(member)
        ids = {m.id for m in chosen}
        rows = [(m, docs) for m, docs in rows if m.id in ids]

    travellers = []
    for member, docs in rows:
        expiries: dict[str, date] = {}
        for d in docs:  # a newer record of the same document wins, as in the planner
            if d.doc_type in TRAVEL_DOCS and (d.doc_type not in expiries or d.expiry_date > expiries[d.doc_type]):
                expiries[d.doc_type] = d.expiry_date
        checks = check_documents(expiries, depart, back, today)
        travellers.append({
            "name": member.full_name,
            "verdict": worst(c.status for c in checks),
            "checks": [dataclasses.asdict(c) for c in checks],
        })

    verdict = worst(t["verdict"] for t in travellers)
    ahead = (depart - today).days
    blocked = [t["name"] for t in travellers if t["verdict"] == "blocked"]
    if not travellers:
        hint = "There is no one in the family to check."
    elif verdict == "blocked":
        hint = f"Not ready yet: {', '.join(blocked)} can't travel on the current documents."
    elif verdict in ("caution", "check"):
        hint = "Nearly ready, with a few things to check."
    else:
        hint = "Everyone's documents are fine for these dates."
    return ToolResult(ok=True, data={
        "destination": destination,
        "depart_date": depart.isoformat(),
        "return_date": back.isoformat(),
        "nights": (back - depart).days,
        "days_until_departure": ahead,
        "verdict": verdict,
        "travellers": travellers,
        "forecast_available": ahead < FORECAST_DAYS,
        "synthetic_data": company.synthetic,
        "rules": ("SPIDY's planning policy, not official requirements. Entry rules depend on the destination "
                  "and nationality: check the destination's official site or embassy."),
        "verify_at": [OFFICIAL_PORTALS["icp"], OFFICIAL_PORTALS["gdrfa_dubai"]],
    }, spoken_hint=hint)


TRIP_CHECK_TOOL = SimpleToolSpec(
    tool_id="trip_check",
    description=(
        "Check whether the family's travel documents (passport, residence visa, Emirates ID) are in order "
        "for a trip abroad, against the departure and return dates. Read-only: it books nothing. Use it when "
        "the user plans or asks about a trip. Leave travellers empty for the whole family."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "destination": {"type": "string", "description": "City or country, e.g. 'London'."},
            "depart_date": {"type": "string", "description": "Departure date, YYYY-MM-DD."},
            "return_date": {"type": "string", "description": "Return date to the UAE, YYYY-MM-DD."},
            "travellers": {"type": "array", "items": {"type": "string"},
                           "description": "Names of the family members travelling, or 'me'. Empty: everyone."},
        },
        "required": ["destination", "depart_date", "return_date"],
    },
    risk_level=0,
    handler=_handle,
    agent="travel",
)
