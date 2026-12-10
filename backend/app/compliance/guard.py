"""Guardian: actions SPIDY will never take, checked in code *before* the LLM
sees the request, so a prompt can't talk the model into them. The LLM is also
never given a tool that could do these things — this is the second layer.

Deliberately narrow: it matches requests to *do* one of these things
(pay, transfer money, submit/file an application, delete records), not
questions about them ("how much is the fine?" passes through).
"""

import dataclasses
import re

_BLOCKED: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "payment",
        re.compile(
            r"\b(pay|paying|settle|transfer)\b[^.?!]{0,40}\b(fine|fines|fee|fees|penalt\w*|money|aed|dirhams?|amount)\b"
            r"|\bsend\s+(money|aed|dirhams?|\d)"
            r"|ادفع|سدد|حوّل",
            re.IGNORECASE,
        ),
        "I can't make payments or move money; that stays with you. I can add the fee or fine to the "
        "checklist and remind you to pay it on the official portal.",
    ),
    (
        "government_submission",
        re.compile(
            r"\b(submit|file|lodge)\b[^.?!]{0,40}\b(application|renewal|visa|emirates id|form)\b"
            r"|\bقدّم\s+طلب|\bقدم\s+طلب",
            re.IGNORECASE,
        ),
        "I don't submit anything to government portals. I can prepare the checklist and the "
        "documents list so you can submit it yourself on the official portal or at an Amer centre.",
    ),
    (
        "destructive",
        re.compile(r"\b(delete|erase|wipe)\b[^.?!]{0,30}\b(all|every|family|members?|records?|documents?)\b", re.IGNORECASE),
        "I won't delete family records from a voice request. You can remove a record from the app.",
    ),
)


@dataclasses.dataclass
class GuardDecision:
    blocked: bool
    category: str | None = None
    reply: str | None = None


def check_request(text: str) -> GuardDecision:
    for category, pattern, reply in _BLOCKED:
        if pattern.search(text):
            return GuardDecision(blocked=True, category=category, reply=reply)
    return GuardDecision(blocked=False)
