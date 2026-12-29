"""Deterministic renewal planner. Pure functions, no I/O and no LLM: the
same documents and date always give the same plan, so it can be tested and
its reasoning shown to the user step by step. The LLM only phrases results."""

import dataclasses
from datetime import date, timedelta

from app.compliance.rules import (
    DOC_LABELS,
    GATES,
    MIN_PASSPORT_DAYS_FOR_VISA,
    PERSONAL_DOC_TYPES,
    PERSONAL_RENEWAL_ORDER,
    RULES,
    STEP_GAP_DAYS,
)

SEVERITY_RANK = {"ok": 0, "due": 1, "urgent": 2, "expired": 3}


@dataclasses.dataclass
class DocInput:
    doc_type: str
    expiry_date: date
    number: str | None = None


@dataclasses.dataclass
class DocStatus:
    doc_type: str
    label: str
    expiry_date: str
    days_left: int
    status: str  # ok | due | urgent | expired


@dataclasses.dataclass
class PlanStep:
    order: int
    doc_type: str
    action: str
    start_by: str
    reason: str
    blocked_by: str | None
    verify_at: list[str]
    # Everything this step waits for: doc types of the same person, and
    # "sponsor:<name>" for the sponsor's visa. `blocked_by` keeps the first.
    after: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class MemberPlan:
    name: str
    severity: str
    documents: list[DocStatus]
    steps: list[PlanStep]
    warnings: list[str]

    def as_dict(self) -> dict:
        return dataclasses.asdict(self)


def classify(doc_type: str, expiry: date, today: date) -> tuple[int, str]:
    rule = RULES[doc_type]
    days_left = (expiry - today).days
    if days_left < 0:
        return days_left, "expired"
    if days_left <= rule.urgent_days:
        return days_left, "urgent"
    if days_left <= rule.lead_days:
        return days_left, "due"
    return days_left, "ok"


def _when(days_left: int) -> str:
    if days_left < 0:
        return f"expired {-days_left} day{'s' if days_left != -1 else ''} ago"
    if days_left == 0:
        return "expires today"
    return f"expires in {days_left} day{'s' if days_left != 1 else ''}"


# ---------------------------------------------------------------- personal edition

# How much validity a gate document must still have beyond the document it
# gates, at renewal time (SPIDY planning policy).
_GATE_MARGIN_DAYS = {"passport": MIN_PASSPORT_DAYS_FOR_VISA}
_DEFAULT_GATE_MARGIN_DAYS = 30
_IDENTITY = ("passport", "residence_visa", "emirates_id")


@dataclasses.dataclass
class SponsorInfo:
    """The family member whose residence sponsors this person."""

    name: str
    visa: DocStatus | None
    # When the sponsor's own visa step starts, if it is due for renewal.
    visa_start: date | None = None


def plan_for_person(
    person: str, docs: list[DocInput], today: date, sponsor: SponsorInfo | None = None, is_sponsor: bool = False
) -> MemberPlan:
    """Household plan for one person: identity documents plus everyday-life
    renewals, ordered by GATES, and a dependant's visa held behind the
    sponsor's visa. Pure function, same output shape for every family member."""
    known = {d.doc_type: d for d in docs if d.doc_type in PERSONAL_DOC_TYPES}
    statuses: dict[str, DocStatus] = {}
    for doc_type in PERSONAL_RENEWAL_ORDER:
        doc = known.get(doc_type)
        if doc is None:
            continue
        days_left, status = classify(doc_type, doc.expiry_date, today)
        statuses[doc_type] = DocStatus(doc_type, DOC_LABELS[doc_type], doc.expiry_date.isoformat(), days_left, status)

    warnings = [f"No {DOC_LABELS[t]} on file." for t in _IDENTITY if t not in known]
    needs = {t for t, s in statuses.items() if s.status != "ok"}
    blocked_by: dict[str, str] = {}
    after: dict[str, list[str]] = {}
    reasons: dict[str, str] = {}

    def wait(gated: str, gate: str) -> None:
        if gate not in after.setdefault(gated, []):
            after[gated].append(gate)

    # Gates inside one person; iterate until stable (a gate can pull in another gate).
    changed = True
    while changed:
        changed = False
        for gated in list(needs):
            for gate in GATES.get(gated, ()):
                gate_status = statuses.get(gate)
                if gate_status is None:
                    continue
                if gated == "emirates_id":
                    continue  # handled below: the Emirates ID follows the visa
                margin = _GATE_MARGIN_DAYS.get(gate, _DEFAULT_GATE_MARGIN_DAYS)
                if gate in needs or gate_status.days_left < statuses[gated].days_left + margin:
                    if gate not in needs:
                        needs.add(gate)
                        changed = True
                        warnings.append(
                            f"The {gate_status.label} has {max(gate_status.days_left, 0)} days left; SPIDY renews it "
                            f"before the {DOC_LABELS[gated]} (planning policy)."
                        )
                    blocked_by.setdefault(gated, gate)
                    wait(gated, gate)
    if "residence_visa" in needs and "emirates_id" in statuses:
        needs.add("emirates_id")
        blocked_by["emirates_id"] = "residence_visa"
        wait("emirates_id", "residence_visa")

    # Across the family: a dependant's visa follows the sponsor's visa.
    if sponsor is not None and "residence_visa" in needs and sponsor.visa is not None:
        own = statuses["residence_visa"]
        if sponsor.visa.status != "ok" or sponsor.visa.days_left < own.days_left + _DEFAULT_GATE_MARGIN_DAYS:
            blocked_by["residence_visa"] = f"sponsor:{sponsor.name}"
            wait("residence_visa", f"sponsor:{sponsor.name}")
            reasons["residence_visa"] = (
                f" {sponsor.name} sponsors this visa, so {sponsor.name}'s residence visa is renewed first."
            )
    if is_sponsor and "residence_visa" in needs:
        reasons["residence_visa"] = reasons.get("residence_visa", "") + " Family members' visas depend on this one."

    starts: dict[str, date] = {}
    steps: list[PlanStep] = []
    for doc_type in PERSONAL_RENEWAL_ORDER:
        if doc_type not in needs:
            continue
        status = statuses[doc_type]
        rule = RULES[doc_type]
        expiry = date.fromisoformat(status.expiry_date)
        start_by = max(today, expiry - timedelta(days=rule.lead_days))
        # Never before the steps it waits for: each of those gets STEP_GAP_DAYS first, but a step is
        # not planned past its own expiry while there is still time.
        before = [sponsor.visa_start if g.startswith("sponsor:") and sponsor else starts.get(g) for g in after.get(doc_type, [])]
        if any(before):
            last = max(d for d in before if d)
            start_by = max(start_by, last, min(last + timedelta(days=STEP_GAP_DAYS), max(expiry, last)))
        starts[doc_type] = start_by
        reason = f"The {status.label} {_when(status.days_left)}."
        gate = blocked_by.get(doc_type)
        for own_gate in (g for g in after.get(doc_type, []) if not g.startswith("sponsor:")):
            reason += f" Needs the {DOC_LABELS[own_gate]} step first."
        reason += reasons.get(doc_type, "")
        steps.append(
            PlanStep(
                order=len(steps) + 1,
                doc_type=doc_type,
                action=f"Renew {status.label}",
                start_by=start_by.isoformat(),
                reason=reason,
                blocked_by=gate,
                verify_at=list(rule.verify_at),
                after=[g for g in after.get(doc_type, []) if g.startswith("sponsor:") or g in needs],
            )
        )

    severity = max((s.status for s in statuses.values()), key=SEVERITY_RANK.__getitem__, default="ok")
    return MemberPlan(name=person, severity=severity, documents=list(statuses.values()), steps=steps, warnings=warnings)
