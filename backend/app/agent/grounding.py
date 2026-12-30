"""Grounding check on replies (blueprint §10, "AI output validation":
"automated grounding check on replies; Arabic date parsing"; W36, ADR 0037).

After the model writes its answer, code looks for the facts in it that can be
checked mechanically and asks whether each one came from somewhere SPIDY
actually gave the model in this turn:

- **dates**: 2027-03-11, 11/03/2027, "11 March 2027", "March 11", "11 مارس";
- **amounts**: AED 1,792.50, 120 dirhams, ٥٠٠ درهم;
- **day counts**: "in 12 days", "expired 3 days ago", "١٢ يومًا";
- **percentages**: 18%.

Sources are the tool results of the turn, the user's own messages, the
memories given to the model, and today's date. A date without a year
matches any source date on the same day and month; a percentage matches a
source number that rounds to it. Arabic-Indic digits are read as digits.

It is a **measurement**, not a filter: the reply is sent as written and the
result goes into the trace as a Guardian step. Names, weekdays and free text
are not checked, so "all found" means every checkable fact was found, not
that the answer is right.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4, "may": 5,
    "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "إبريل": 4, "مايو": 5, "يونيو": 6, "يوليو": 7,
    "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
}
_MONTH = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"

_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")  # the UAE writes day first
_D_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})\b\.?,?(?:\s+(\d{{4}}))?", re.IGNORECASE)
_MONTH_D = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b,?(?:\s+(\d{{4}}))?", re.IGNORECASE)
_AMOUNT = re.compile(rf"(?:\b(?:aed|dhs?)\s?({_NUM}))|(?:({_NUM})\s?(?:aed|dirhams?|dhs?|درهم|دراهم|د\.إ)(?!\w))",
                     re.IGNORECASE)
_DAYS = re.compile(rf"\b({_NUM})\s?(?:days?|يوم|أيام|ايام|يومًا|يوما)(?!\w)", re.IGNORECASE)
_PERCENT = re.compile(rf"({_NUM})\s?%")
_SOURCE_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


@dataclass(frozen=True)
class Claim:
    kind: str  # date | amount | days | percent
    text: str
    value: tuple


@dataclass
class Grounding:
    claims: list[Claim] = field(default_factory=list)
    ungrounded: list[Claim] = field(default_factory=list)
    where: str = "records"  # where the facts were looked up: records | web | both

    @property
    def grounded(self) -> int:
        return len(self.claims) - len(self.ungrounded)

    def detail(self) -> dict:
        return {"claims": len(self.claims), "grounded": self.grounded, "where": self.where,
                "ungrounded": [{"kind": c.kind, "text": c.text} for c in self.ungrounded]}


def _number(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def _valid(y: int | None, m: int, d: int) -> bool:
    try:
        date(y or 2000, m, d)
        return True
    except ValueError:
        return False


def _dates(text: str) -> list[tuple[str, tuple]]:
    found: list[tuple[str, tuple]] = []
    taken: list[tuple[int, int]] = []

    def add(match: re.Match, y: int | None, m: int, d: int) -> None:
        if any(match.start() < end and start < match.end() for start, end in taken) or not _valid(y, m, d):
            return
        taken.append(match.span())
        found.append((match.group(0).strip(" ,."), (y, m, d)))

    for match in _ISO.finditer(text):
        add(match, int(match[1]), int(match[2]), int(match[3]))
    for match in _DMY.finditer(text):
        add(match, int(match[3]), int(match[2]), int(match[1]))
    for match in _D_MONTH.finditer(text):
        add(match, int(match[3]) if match[3] else None, _MONTHS[match[2].lower()], int(match[1]))
    for match in _MONTH_D.finditer(text):
        add(match, int(match[3]) if match[3] else None, _MONTHS[match[1].lower()], int(match[2]))
    return found


def claims(reply: str) -> list[Claim]:
    """The checkable facts in a reply, in order of kind."""
    text = (reply or "").translate(_DIGITS)
    out = [Claim("date", t, v) for t, v in _dates(text)]
    for match in _AMOUNT.finditer(text):
        value = _number(match[1] or match[2])
        if value is not None:
            out.append(Claim("amount", match.group(0).strip(), (value,)))
    for match in _DAYS.finditer(text):
        value = _number(match[1])
        if value is not None:
            out.append(Claim("days", match.group(0).strip(), (value,)))
    for match in _PERCENT.finditer(text):
        value = _number(match[1])
        if value is not None:
            out.append(Claim("percent", match.group(0).strip(), (value,)))
    return out


def check(reply: str, sources: list, today: date, web: list | None = None, read_records: bool = True) -> Grounding:
    """Each claim in the reply, and those not found in the sources. `web`: what a web search gave, kept apart so
    the step can say where a fact was found. `read_records`: a tool read SPIDY's records in this turn; if not, a
    fact found on the web is the web's, even when a memory happens to hold the same number."""
    result = _check(reply, sources, today)
    if not web:
        return result
    on_web = _check(reply, web, today).ungrounded
    if not result.claims:
        return result
    missing = [c for c in result.ungrounded if c in on_web]
    from_web = [c for c in result.claims if c not in on_web and (c in result.ungrounded or not read_records)]
    from_records = [c for c in result.claims if c not in missing and c not in from_web]
    result.ungrounded = missing
    result.where = "both" if from_records or (missing and read_records) else "web"
    if from_records and not from_web and not missing:
        result.where = "records"
    return result


def _check(reply: str, sources: list, today: date) -> Grounding:
    text = " ".join(s if isinstance(s, str) else json.dumps(s, ensure_ascii=False, default=str)
                    for s in sources).translate(_DIGITS)
    days = {(y, m, d) for _, (y, m, d) in _dates(text)} | {(today.year, today.month, today.day)}
    numbers = set()
    for raw in _SOURCE_NUMBER.findall(text.replace(",", "")):
        value = _number(raw)
        if value is not None:
            numbers.update({value, abs(value)})
    result = Grounding(claims=claims(reply))
    for claim in result.claims:
        if not _found(claim, days, numbers):
            result.ungrounded.append(claim)
    return result


def _found(claim: Claim, days: set, numbers: set) -> bool:
    if claim.kind == "date":
        y, m, d = claim.value
        return any(dm == m and dd == d and (y is None or dy is None or dy == y) for dy, dm, dd in days)
    value = claim.value[0]
    if claim.kind == "percent":
        places = -value.as_tuple().exponent if value.as_tuple().exponent < 0 else 0
        return any(abs(n.quantize(Decimal(1).scaleb(-places)) - value) == 0 for n in numbers) or value in numbers
    return any(abs(n - value) < Decimal("0.005") for n in numbers)


# --- the renewals named beside a renewal pack --------------------------------------------

_RENEWALS = {
    "passport": r"\bpassports?\b|جواز",
    "residence visa": r"\bvisas?\b|\bresidency\b|تأشيرة|الإقامة",
    "Emirates ID": r"\bemirates ids?\b|الهوية",
    "health insurance": r"\b(?:health|medical) insurance\b|التأمين الصحي|تأمينه الصحي|تأمينها الصحي",
    "driving licence": r"\bdriving licen[cs]es?\b|رخصة القيادة",
    "car insurance": r"\b(?:car|vehicle|motor) insurance\b|تأمين السيارة",
    "car registration": r"\b(?:car|vehicle) registration\b|\bmulkiya\b|تسجيل السيارة",
    "tenancy contract": r"\btenancy contract\b|\bejari\b|عقد الإيجار",
}
_RENEWALS_RE = {name: re.compile(p, re.IGNORECASE) for name, p in _RENEWALS.items()}
_SEQUENCE = re.compile(r"\b(first|then|next|second|third|followed by|finally|last(ly)?)\b|أولا|ثم|أخير", re.IGNORECASE)
_WAITS = re.compile(r"\b(waits?|after|before|until|once|depends?|needs?)\b|بعد|قبل|حتى|ينتظر|تنتظر", re.IGNORECASE)
# "His health insurance is still valid" explains why it is not in the pack.
_NOT_NEEDED = re.compile(r"\b(valid|not|no need|fine)\b|n[\'’]t\b|صالح|سارٍ|ليس|لا يحتاج", re.IGNORECASE)
_ITEM = re.compile(r"[ \t]*(?:•|\d+[.)])[ \t]+")


@dataclass
class PackCheck:
    """`text`: the reply, without sentences that name renewals the pack doesn't have, or in another order.
    The approval's own summary, built from the pack, then names the right ones."""

    text: str
    claims: list[Claim]
    wrong: list[Claim]
    corrected: bool


def _named(text: str) -> list[str]:
    """The renewals a text names, in the order it first names them."""
    found = {name: m.start() for name, p in _RENEWALS_RE.items() if (m := p.search(text))}
    return sorted(found, key=found.get)


def check_packs(reply: str, packs: list[dict], first_names: list[str]) -> PackCheck:
    """The reply's renewals against the packs prepared with it (`renewals`, in the card's order)."""
    ours = [r for pack in packs for r in pack["renewals"]]
    members = {str(pack.get("member", "")).split(" ")[0].casefold() for pack in packs}
    others = [n for n in first_names if n.casefold() not in members]
    order = packs[0]["renewals"] if len(packs) == 1 else None
    wrong: list[str] = []

    def about_others(text: str) -> bool:
        def says(names) -> bool:
            return any(re.search(rf"\b{re.escape(n)}\b", text, re.IGNORECASE) for n in names if n)
        return says(others) and not says(members)

    def bad(text: str) -> bool:
        named = _named(text)
        if not named or about_others(text):
            return False
        extra = [r for r in named if r not in ours]
        if extra and not (_NOT_NEEDED.search(text) and len(named) == len(extra)):
            wrong.extend(r for r in extra if r not in wrong)
            return True
        listed = len(named) >= 3 or (_SEQUENCE.search(text) and not _WAITS.search(text))
        return bool(order and listed and [r for r in order if r in named] != [r for r in named if r in order])

    # A numbered or bulleted list is judged as one; other lines sentence by sentence.
    blocks: list[tuple[bool, list[str]]] = []
    for line in reply.split("\n"):
        item = bool(_ITEM.match(line))
        if item and blocks and blocks[-1][0]:
            blocks[-1][1].append(line)
        else:
            blocks.append((item, [line]))
    kept: list[str] = []
    corrected = False
    for item, lines in blocks:
        if item:
            if bad("\n".join(lines)):
                corrected = True
                if kept and kept[-1].rstrip().endswith(":"):
                    kept.pop()  # the heading of the list
            else:
                kept += lines
            continue
        sentences = re.split(r"(?<=[^\d\s][.!?؟])\s+", lines[0])
        good = [s for s in sentences if not bad(s)]
        if len(good) != len(sentences):
            corrected = True
            if good:
                kept.append(" ".join(good))
        else:
            kept.append(lines[0])
    unique = list(dict.fromkeys(ours))
    return PackCheck(
        text=re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip() if corrected else reply,
        claims=[Claim("renewal", r, (r,)) for r in (*unique, *wrong)],
        wrong=[Claim("renewal", r, (r,)) for r in wrong], corrected=corrected)
