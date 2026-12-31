"""The trip check's findings as SPIDY writes them: every blocked or caution result, from the tool's result.

The model used to write this part and could leave one out: for a trip from 19 to
29 January it did not say that a residence visa runs out on 29 January, the day
the family is back. So code writes the list, and the model writes the rest
(entry rules, weather, offers). The rules stay in app/tools/travel.py.

The Arabic is a DRAFT, written by Claude; not reviewed by a native speaker (W53).
"""

import re
from datetime import date

from app.agent.arabic import DOC_AR, _count

FLAGGED = ("blocked", "caution")  # in the order they are listed

# For the model, beside the tool's result.
NOTE = ("SPIDY writes the blocked and caution results above your answer, complete and in order. Do not repeat or "
        "summarise them and do not say whether the documents are ready. SPIDY also says where to check entry rules and "
        "offers to prepare what is left, so write nothing about visas, an ETA, entry rules or preparing renewals. Write only "
        "what else helps, such as documents that are not recorded or the weather, in at most two plain sentences and no list. "
        "Do not say where any of it came from: the app lists the sources.")

_EN = {
    "passport_expired": "expired on {expiry}. Renew it through the embassy before booking.",
    "passport_before_departure": "expires on {expiry}, before you leave. Renew it through the embassy before booking.",
    "passport_during_trip": "expires on {expiry}, during the trip. Renew it before you travel.",
    "passport_six_months": "expires on {expiry}, {after}. Many countries ask for six months of validity: check the "
                           "destination's entry rules.",
    "visa_before_return": "expires on {expiry}, before you are back. Renew it before you travel, or you may not be "
                          "able to re-enter on it.",
    "visa_margin": "expires on {expiry}, {after}. Consider renewing it first.",
    "long_absence": "the trip is {trip} long. Residents who stay outside the UAE for more than six months can lose "
                    "their residence: check ICP before you go.",
    "emirates_id_before_return": "expires on {expiry}, before you are back. It is renewed with the residence visa.",
    "emirates_id_margin": "expires on {expiry}, {after}. It is renewed with the residence visa.",
}
_AR = {
    "passport_expired": "انتهى في {expiry}. جدّده عن طريق السفارة قبل الحجز.",
    "passport_before_departure": "ينتهي في {expiry}، قبل المغادرة. جدّده عن طريق السفارة قبل الحجز.",
    "passport_during_trip": "ينتهي في {expiry}، أثناء الرحلة. جدّده قبل السفر.",
    "passport_six_months": "ينتهي في {expiry}، {after}. تطلب دول كثيرة صلاحية ستة أشهر: راجع شروط الدخول إلى الوجهة.",
    "visa_before_return": "تنتهي في {expiry}، قبل العودة. جدّدها قبل السفر، وإلا فقد لا تتمكن من الدخول بها.",
    "visa_margin": "تنتهي في {expiry}، {after}. يُفضَّل تجديدها أولاً.",
    "long_absence": "مدة الرحلة {trip}. قد يفقد المقيم إقامته إذا بقي خارج الإمارات أكثر من ستة أشهر: راجع الهيئة "
                    "الاتحادية للهوية والجنسية قبل السفر.",
    "emirates_id_before_return": "تنتهي في {expiry}، قبل العودة. تُجدَّد مع تأشيرة الإقامة.",
    "emirates_id_margin": "تنتهي في {expiry}، {after}. تُجدَّد مع تأشيرة الإقامة.",
}
_LEVEL = {"en": {"blocked": "blocked", "caution": "caution"}, "ar": {"blocked": "يمنع السفر", "caution": "تنبيه"}}
_MONTHS_AR = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
              "ديسمبر")


def _day(iso: str, lang: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {_MONTHS_AR[d.month - 1] if lang == 'ar' else d.strftime('%B')} {d.year}"


def _days(n: int, lang: str) -> str:
    if lang == "ar":
        return _count(n, "يوم واحد", "يومان", "أيام", "يومًا")
    return f"{n} day{'s' if n != 1 else ''}"


def _after(n: int, lang: str) -> str:
    if n == 0:
        return "في يوم العودة نفسه" if lang == "ar" else "the day you return"
    if lang == "ar":
        return f"بعد العودة بـ{'يومين' if n == 2 else _days(n, lang)}"
    return f"{_days(n, lang)} after you return"


def _line(who: str, check: dict, depart: str, back: str, lang: str) -> str:
    said = (_AR if lang == "ar" else _EN).get(check.get("code") or "")
    expiry = check.get("expiry_date")
    if said is None or ("{expiry}" in said and not expiry):
        said = check["reason"]  # a rule without a sentence here is still told, in the tool's own words
    else:
        left = (date.fromisoformat(expiry) - date.fromisoformat(back)).days if expiry else 0
        said = said.format(expiry=_day(expiry, lang) if expiry else "", after=_after(left, lang),
                           trip=_days((date.fromisoformat(back) - date.fromisoformat(depart)).days, lang))
    level = _LEVEL[lang][check["status"]]
    if lang == "ar":
        return f"• {DOC_AR.get(check['label'], check['label'])}، {who} ({level}): {said}"
    return f"• {who}'s {check['label']} ({level}): {said}"


def flagged(result: dict) -> list[tuple[str, dict]]:
    """(traveller, check) for each blocked or caution result: blocked first, else in the tool's order."""
    found = [(t["name"], c) for t in result.get("travellers") or [] for c in t["checks"] if c["status"] in FLAGGED]
    return sorted(found, key=lambda f: FLAGGED.index(f[1]["status"]))


def findings(results: list[dict], lang: str = "en") -> str:
    """The list for the answer, one part per trip checked in the turn; "" when nothing is blocked or a caution."""
    trips: dict[tuple, dict[str, dict]] = {}
    for r in results:  # the same trip checked again, person by person, is one list
        if r.get("travellers"):
            key = (r["destination"].casefold(), r["depart_date"], r["return_date"])
            trips.setdefault(key, {"destination": r["destination"], "people": {}})["people"].update(
                {t["name"]: t for t in r["travellers"]})
    parts = []
    for (_, depart, back), trip in trips.items():
        found = flagged({"travellers": list(trip["people"].values())})
        if not found:
            continue
        firsts = [n.split()[0] for n in trip["people"]]
        lines = [_line(n if firsts.count(n.split()[0]) > 1 else n.split()[0], c, depart, back, lang) for n, c in found]
        blocked = found[0][1]["status"] == "blocked"
        where, leave, home = trip["destination"], _day(depart, lang), _day(back, lang)
        if lang == "ar":
            head = f"{'المستندات غير جاهزة بعد' if blocked else 'المستندات شبه جاهزة، مع تنبيهات'} لرحلة {where}، من {leave} إلى {home}:"
        else:
            head = f"{'Not ready yet' if blocked else 'Nearly ready, with cautions'} for {where}, {leave} to {home}:"
        parts.append("\n".join([head, *dict.fromkeys(lines)]))
    return "\n\n".join(parts)


_UK = re.compile(r"\b(uk|u\.k\.|united kingdom|(?:great )?britain|england|scotland|wales|london|manchester|birmingham|"
                 r"liverpool|leeds|glasgow|edinburgh|bristol|belfast|cardiff)\b|لندن|بريطانيا|المملكة المتحدة", re.IGNORECASE)
_ABOUT_ENTRY = re.compile(
    r"\b(visas?|visa-free|entry|enter(?:ing)?|etas?|electronic travel authori[sz]ations?|travel authori[sz]ations?|"
    r"immigration|border|passport holders?|nationalit(?:y|ies)|nationals|citizens(?:hip)?|uae residents?|"
    r"residen(?:ts?|ce permits?)|(?:standard|ordinary|valid) passport|gov\.uk|uk (?:rules|requirements)|"
    r"(?:official|embassy|government) (?:web)?site)\b"
    r"|تأشير|دخول|تدخل|تصريح (?:ال)?سفر|جنسي|مواطن|(?:ال)?مقيم|الموقع الرسمي|(?:ال)?سفارة", re.IGNORECASE)
# The family's own documents are not entry rules: "Omar's residence visa".
_OWN_VISA = re.compile(r"\b(?:residen(?:ce|cy)|uae)\s+visas?\b|تأشير(?:ة|ات)\s+(?:ال)?إقام(?:ة|ات)", re.IGNORECASE)


def about_entry(text: str) -> bool:
    return bool(_ABOUT_ENTRY.search(_OWN_VISA.sub(" ", text)))


def without(text: str, unwanted) -> str:
    """The text without the sentences `unwanted` says yes to."""
    kept = [m.group(0) for m in _SENTENCE.finditer(text) if not unwanted(m.group(0))]
    return re.sub(r"\n{3,}", "\n\n", "".join(kept)).strip()


def about_weather(text: str) -> bool:
    """Whether it speaks of the weather on the trip, not of what is usual there."""
    return bool(_FORECAST.search(text)) and not _USUAL.search(text)


# "Are our documents ready?" and no more: everything in its answer is written by code.
_READY = re.compile(
    r"\b(?:documents?|papers?|paperwork|passports?)\b[^.?!\n]*\b(?:ready|ok|okay|valid|in order|fine|good)\b"
    r"|(?:مستند|وثائق|أوراق|جواز)\w*[^.؟!\n]*(?:جاهز|صالح|ساري|سارية)", re.IGNORECASE)
_MORE = re.compile(
    r"\b(?:also|then|plus|remind\w*|prepare|pack(?:ing)?|sort|book\w*|weather|forecast|visas?|entry|enter|eta|how|why|what|"
    r"which|who|where|costs?|if|need|add|email|draft|news|hotels?|flights?)\b"
    r"|طقس|تأشير|دخول|ذك[ّ]?ر|جه[ّ]?ز|رت[ّ]?ب|ماذا|كيف|لماذا|متى|(?<!\w)كم(?!\w)|أين|ثم|أيض|حجز|احجز|فندق|أضف|اكتب", re.IGNORECASE)


def only_documents(text: str) -> bool:
    """Whether the message asks only if the documents are ready for a trip."""
    return (bool(_READY.search(text)) and not _MORE.search(text) and len(re.findall(r"[?؟]", text)) <= 1
            and len(text.split()) <= 30)


def entry_rules(results: list[dict], text: str, lang: str, looked_up: bool) -> str:
    """The one sentence about entry rules in a trip answer: they depend on each passport, and where to check them.
    The model's own are taken out: it once said a UAE resident needs no visa for the UK. "" when the answer says
    nothing about the trip's documents or entry."""
    trips = [r for r in results if r.get("travellers")]
    if not trips or not (looked_up or about_entry(text) or any(flagged(r) for r in trips)):
        return ""
    uk = any(_UK.search(r["destination"]) for r in trips)
    if lang == "ar":
        where = "GOV.UK (gov.uk/check-uk-visa)" if uk else "الموقع الرسمي للهجرة في بلد الوجهة أو سفارته"
        return f"تعتمد شروط الدخول على جواز السفر الذي يحمله كل شخص: تحقّق منها على {where} قبل الحجز."
    where = "GOV.UK (gov.uk/check-uk-visa)" if uk else "the destination's official immigration site or embassy"
    return f"Entry rules depend on the passport each person holds: check {where} before you book."


_ORIGIN = re.compile(r"\b(web|internet|online|search results?|planning policy)\b|الويب|الإنترنت|الانترنت|نتائج البحث|سياسة التخطيط", re.IGNORECASE)
_ORIGIN_FIRST = re.compile(
    r"^(\s*)(?:(?:according to|based on|from)\s[^,\n]{0,45}\b(?:web|internet|online|search)\b[^,\n]{0,20},\s*"
    r"|(?:وفق|بحسب|حسب|بناء|استناد)[^،,\n]{0,45}(?:الويب|الإنترنت|الانترنت|البحث)[^،,\n]{0,20}[،,]\s*(?:فإن\s+)?)",
    re.IGNORECASE)
_SENTENCE = re.compile(r"[^\n]*?[^\d\s][.!?؟](?=\s|$)\s*|[^\n]+|\n+")
_FORECAST = re.compile(r"\b(forecasts?|weather)\b|°|طقس|توقعات|درجة مئوية", re.IGNORECASE)
_USUAL = re.compile(r"\b(usual(?:ly)?|typical(?:ly)?|on average|normally)\b|عادة", re.IGNORECASE)


def without_origin(text: str) -> str:
    """A trip's closing words without saying that they come from the web: the documents' dates are the family's own
    records, and the sources are listed under the answer. What the sentence tells besides that is kept."""
    kept = []
    for m in _SENTENCE.finditer(text):
        said = _ORIGIN_FIRST.sub(r"\1", m.group(0))
        if not _ORIGIN.search(said):
            kept.append(said[:1].upper() + said[1:] if said != m.group(0) else said)
    return re.sub(r"\n{3,}", "\n\n", "".join(kept)).strip()


def no_forecast(results: list[dict], text: str) -> bool:
    """Whether the answer says, in SPIDY's own words, that no weather forecast reaches the trip yet: beside a list of
    findings, or when the model wrote about the weather itself."""
    late = [r for r in results if r.get("travellers") and r.get("forecast_available") is False]
    return bool(late) and (any(flagged(r) for r in late) or about_weather(text))


def with_findings(text: str, listed: str) -> str:
    """The list, then the model's own words, without any line of the list it copied."""
    if not listed:
        return text
    ours = set(listed.split("\n"))
    rest = "\n".join(line for line in text.split("\n") if line.strip() not in ours).strip()
    return f"{listed}\n\n{rest}" if rest else listed
