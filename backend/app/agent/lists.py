"""Two answers whose list is written by code, from the tool's result: what the family needs to renew, and what is
coming up. The model used to write these lists and could leave items out: once two renewals of six, and once three
of the week's tasks. As with the trip check (app/agent/trip.py), code writes the list and the model only a sentence
beside it.

The Arabic is a DRAFT, written by Claude; not reviewed by a native speaker (W53).
"""

import re
from datetime import date, timedelta

from app.agent.arabic import DOC_AR, _count
from app.agent.trip import _MONTHS_AR, _day
from app.compliance.rules import DOC_LABELS

RENEWALS_NOTE = ("SPIDY writes the complete list of renewals, with each one's state and order, above your answer. Do not "
                 "list or repeat any of them; write one short closing sentence only. "
                 "SPIDY also offers to prepare what is left, so offer nothing yourself.")
COMING_NOTE = ("SPIDY writes the complete list of these items above your answer. Do not list or repeat any of them; "
               "write one short closing sentence only.")

# --- which question it is ----------------------------------------------------------------

_DOING = re.compile(  # asks for something to be done or explained, not for the list
    r"\b(sort|handle|take care|prepare|get ready|remind|reminders?|set|add|put|create|move|cancel|delete|draft|write|"
    r"book|approve|how|why|cost|fees?|price|much)\b|رتب|جه[ّ]?ز|حض[ّ]?ر|ذك[ّ]?ر|أضف|اضف|احذف|كيف|لماذا|كم|رسوم|اكتب",
    re.IGNORECASE)
_RENEW = re.compile(
    r"\b(needs?|have|has|must|should|due|which|what|list|show|any)\b.*\b(renew(?:ed|ing|als?)?|expir(?:e|es|ing|ed))\b"
    r"|\brenewals?\b.*\b(due|need(?:ed)?|coming|left|outstanding)\b", re.IGNORECASE | re.DOTALL)
_RENEW_AR = re.compile(r"تجديد|[نتي]جدد|[يت]نتهي")
_FAMILY_AR = re.compile(r"عائل|أسرت|اسرت|جميع|كلنا|نحتاج|علينا")
_ONE_PERSON = re.compile(r"\bI\b|\bmy\b(?!\s+(?:whole\s+|entire\s+)?(?:family|household))|\b(he|she|his|her|first)\b",
                         re.IGNORECASE)
_A_DOCUMENT = re.compile(r"\b(passports?|visas?|emirates ids?|insurances?|licen[cs]es?|registrations?|tenancy|ejari)\b"
                         r"|جواز|تأشير|هوي|تأمين|رخص|إيجار", re.IGNORECASE)
_COMING = re.compile(
    r"\bcoming up\b|\bupcoming\b|\bwhat'?s on\b|\bwhat is on\b"
    r"|\bwhat(?:'?s| is| do we have| have we got)\b.*\b(calendar|schedule|agenda|this week|next week|today|tomorrow)\b",
    re.IGNORECASE)
_COMING_AR = re.compile(r"(?:ماذا|ما |ماهي|ما هي).*(?:لدينا|القادم|قادم|المواعيد|التقويم|جدول)")
_NOT_COMING = re.compile(
    r"\b(news|weather|forecast|temperature|rain|renew\w*|expir\w*|trip|travel|date|time|holidays?|"
    r"bills?|birthdays?|budget|spen[dt]\w*|shopping|notifications?|headlines?|football|match|movies?)\b"
    r"|أخبار|طقس|حرارة|تجديد|سفر|رحلة|عطل|فواتير|تاريخ|ميلاد|إشعار", re.IGNORECASE)


def _names_someone(text: str, names: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(n)}\b", text, re.IGNORECASE) for n in names if n)


def asks_renewals(text: str, names: list[str]) -> bool:
    """"What does my family need to renew?": the whole family, every document, and nothing to be done."""
    if _DOING.search(text) or _A_DOCUMENT.search(text) or _names_someone(text, names):
        return False
    if _RENEW_AR.search(text):
        return bool(_FAMILY_AR.search(text))
    return bool(_RENEW.search(text)) and not _ONE_PERSON.search(text)


_BESIDES = re.compile(
    r"\b(and|also|then|plus|weather|news|trips?|travel\w*|before|after|if|when|who|where|email|tasks?|bills?|budget|shopping|"
    r"calendar|picture)\b|طقس|أخبار|سفر|رحلة|متى|أيض|ثم|قبل|بعد|إذا", re.IGNORECASE)


def asks_one_thing(text: str) -> bool:
    """A short message with nothing beside its one request."""
    return not _BESIDES.search(text) and len(re.findall(r"[?؟]", text)) <= 1 and len(text.split()) <= 14


def only_renewals(text: str, names: list[str]) -> bool:
    """Whether the message asks for the family's renewals and nothing else: the whole answer is then written by code."""
    return asks_renewals(text, names) and asks_one_thing(text)


def asks_coming_up(text: str, names: list[str]) -> int | None:
    """How many days ahead "what's coming up" asks about, or None when it is another question."""
    if _DOING.search(text) or _NOT_COMING.search(text) or _names_someone(text, names):
        return None
    if not (_COMING.search(text) or _COMING_AR.search(text)):
        return None
    if re.search(r"\bnext (?:two|2) weeks\b|\bnext week\b|الأسبوع القادم|أسبوعين", text, re.IGNORECASE):
        return 14
    if re.search(r"\bmonth\b|شهر", text, re.IGNORECASE):
        return 30
    if re.search(r"\b(today|tomorrow|tonight)\b|اليوم|غد", text, re.IGNORECASE):
        return 1
    return 7


# --- the lists ---------------------------------------------------------------------------

_HER = {"residence visa", "Emirates ID", "driving licence"}  # feminine nouns in Arabic


def _state(label: str, days_left: int, lang: str) -> str:
    n = abs(days_left)
    if lang == "ar":
        days = _count(n, "يوم واحد", "يومين", "أيام", "يومًا")
        ends, ended = ("تنتهي", "انتهت") if label in _HER else ("ينتهي", "انتهى")
        return f"{ended} منذ {days}" if days_left < 0 else f"{ends} اليوم" if n == 0 else f"{ends} خلال {days}"
    days = f"{n} day{'s' if n != 1 else ''}"
    return f"expired {days} ago" if days_left < 0 else "expires today" if n == 0 else f"expires in {days}"


def _whose(name: str, label: str, lang: str) -> str:
    return f"{DOC_AR.get(label, label)}، {name}" if lang == "ar" else f"{name}'s {label}"


def renewals(result: dict, lang: str = "en") -> str:
    """Every renewal in compliance_overview's order, numbered, with its state and what it waits for."""
    order = result.get("renewal_order")
    if order is None:
        return ""
    left = {(m["name"], d["type"]): d["days_left"] for m in result.get("members") or [] for d in m["documents"]}
    people = [m["name"] for m in result.get("members") or []]
    firsts = [n.split()[0] for n in people]

    def short(name: str) -> str:
        return name if firsts.count(name.split()[0]) > 1 else name.split()[0]

    lines = []
    for group in order:
        for r in group["renewals"]:
            waits = [_whose(short(w.split(":", 1)[1]), "residence visa", lang) if w.startswith("sponsor:")
                     else _whose(short(r["name"]), DOC_LABELS.get(w, w), lang) for w in r["waits_for"]]
            if lang == "ar":
                then = f"بعد: {' + '.join(waits)}." if waits else "يمكن البدء الآن."
            else:
                then = f"After {' and '.join(waits)}." if waits else "Can start now."
            lines.append(f"{len(lines) + 1}. {_whose(short(r['name']), r['type'], lang)}: "
                         f"{_state(r['type'], left[(r['name'], r['type'])], lang)}. {then}")
    n = len(lines)
    if not n:
        return "لا يوجد ما يحتاج إلى تجديد الآن." if lang == "ar" else "Nothing needs renewing right now."
    if lang == "ar":
        head = f"تحتاج عائلتك إلى {_count(n, 'تجديد واحد', 'تجديدين', 'تجديدات', 'تجديدًا')}، بهذا الترتيب:"
    else:
        head = f"Your family has {n} renewal{'s' if n != 1 else ''} to do{', in this order' if n > 1 else ''}:"
    return "\n".join([head, *lines])


def pack(member: str, documents: list[dict], lang: str = "en") -> str:
    """The answer beside a renewal pack that waits for approval: one sentence, then its renewals in the pack's order,
    each with the days left. `documents`: type and days_left, in that order."""
    who = member.split()[0]
    if lang == "ar":
        head = f"جهّزت تجديدات {who} لموافقتك، بالترتيب الآمن:"
    else:
        head = f"I've prepared {who}'s renewals for your approval, in the safe order:"

    def item(d: dict) -> str:
        label = DOC_AR.get(d["type"], d["type"]) if lang == "ar" else d["type"][0].upper() + d["type"][1:]
        return f"{label}: {_state(d['type'], d['days_left'], lang)}"

    return "\n".join([head, *(f"{i}. {item(d)}" for i, d in enumerate(documents, 1))])


_WEEKDAYS_AR = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")


def _on(day: date, today: date, lang: str) -> str:
    if lang == "ar":
        near = {today: "اليوم", today + timedelta(days=1): "غدًا"}.get(day)
        return near or f"{_WEEKDAYS_AR[day.weekday()]} {day.day} {_MONTHS_AR[day.month - 1]}"
    near = {today: "Today", today + timedelta(days=1): "Tomorrow"}.get(day)
    return near or f"{day:%a} {day.day} {day:%b}"


def coming_up(result: dict, lang: str = "en") -> str:
    """Every item calendar_list returned, in time order: the same items as Plan's calendar for those days."""
    today = date.fromisoformat(result["from"])
    until = today + timedelta(days=result["days"])
    lines = []
    for i in result["items"]:
        at, title = i["at"], i["title"]
        when = _on(date.fromisoformat(at[:10]), today, lang)
        if len(at) > 10:
            when += f"{'،' if lang == 'ar' else ','} {at[11:16]}"
        who = [m.split()[0] for m in i.get("members") or []]
        extra = [", ".join(who)] if who and not any(re.search(rf"\b{re.escape(w)}\b", title) for w in who) else []
        extra += [i["location"]] if i.get("location") else []
        extra += [f"AED {i['amount']:,.2f}"] if i.get("amount") else []
        lines.append(f"• {when}: {title}" + (f" ({'; '.join(extra)})" if extra else ""))
    more = result.get("total", len(lines)) - len(lines)
    if more > 0:
        lines.append(f"• وهناك {more} أخرى في الخطة." if lang == "ar" else f"• And {more} more in Plan.")
    start, end = _day(today.isoformat(), lang), _day(until.isoformat(), lang)
    if not lines:
        return f"لا يوجد شيء في الخطة من {start} إلى {end}." if lang == "ar" else f"Nothing is in Plan from {start} to {end}."
    return "\n".join([f"القادم من {start} إلى {end}:" if lang == "ar" else f"Coming up, {start} to {end}:", *lines])


# --- the model's sentence beside the list --------------------------------------------------

_ITEM = re.compile(r"\s*(?:[•\-–*]|\d+[.)])\s+\S")
_ENDS = re.compile(r"(?<=[^\d\s][.!?؟])\s+")


def with_list(text: str, listed: str) -> str:
    """The list, then the model's closing sentence as its own paragraph: at most two sentences, and none of its own
    list or of the line that opened it."""
    kept: list[str] = []
    for line in text.split("\n"):
        if _ITEM.match(line):
            if kept and kept[-1].rstrip().endswith((":", "：")):
                kept.pop()
        elif line.strip() and line.strip() not in listed:
            kept.append(line.strip())
    said = " ".join(line for line in kept if not line.endswith(":"))
    said = " ".join(_ENDS.split(said)[-2:]).strip() if said else ""
    return f"{listed}\n\n{said}" if said else listed
