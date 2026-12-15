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

    @property
    def grounded(self) -> int:
        return len(self.claims) - len(self.ungrounded)

    def detail(self) -> dict:
        return {"claims": len(self.claims), "grounded": self.grounded,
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


def check(reply: str, sources: list, today: date) -> Grounding:
    """Each claim in the reply, and those not found in the sources."""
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
