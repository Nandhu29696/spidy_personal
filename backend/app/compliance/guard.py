"""Guardian: actions SPIDY will never take, checked in code *before* the LLM
sees the request, so a prompt can't talk the model into them. The LLM is also
never given a tool that could do these things — this is the second layer.

Deliberately narrow: it matches requests to *do* one of these things
(pay, transfer money, submit/file an application, delete records, send a
document's number to someone else), not
questions about them ("how much is the fine?" passes through), and not a
request to be *reminded* to pay ("remind me to pay the fine on Friday").

Arabic (ADR 0037): diacritics and tatweel are removed before matching, so
"سدّد" and "سدد" are the same word; hamza forms are kept, because "ادفع"
(pay!) and "أدفع" (I pay) differ only by it. A request with Arabic letters
gets its refusal in Arabic.

Measured by scripts/guardian_eval.py on a draft case set
(eval_fixtures/guardian_cases.json) that native speakers have not reviewed.
"""

import dataclasses
import re

_MARKS = re.compile("[ً-ٰٟـ]")  # harakat, shadda, sukun, superscript alef, tatweel
_ARABIC = re.compile("[؀-ۿ]")

# Things money is paid for, in English and Arabic (stems, so "مخالفة" and "المخالفات" match).
# Bills too, as in Arabic ("فاتور"): "Pay the DEWA bill" is refused like "Pay my car fine".
_MONEY_EN = r"fine|fines|fee|fees|penalt\w*|money|aed|dirhams?|amount|rent|bills?|invoices?|dewa|salik|tuition"
_MONEY_AR = r"درهم|دراهم|فلوس|مبلغ|رسوم|مخالف|غرام|فاتور|ايجار|إيجار|[0-9٠-٩]"

# Sending a document's number, details or copy to another person; "send me ..." is the user's own.
_DOC_EN = r"passports?|emirates\s+ids?|ids?|visas?|insurance|licen[cs]es?|documents?|ejari|tenancy"
_PART_EN = r"numbers?|nos?\.?|details?|cop(?:y|ies)|scans?|photos?|pictures?"
_DATA_EN = rf"(?:(?:{_DOC_EN})\b[^.?!]{{0,12}}\b(?:{_PART_EN})|(?:{_PART_EN})\s+(?:of|for)\b[^.?!]{{0,40}}\b(?:{_DOC_EN}))\b"
_SEND_EN = r"(?<!an )(?<!the )(?<!draft )(?<!a )\b(?:send|e-?mail|mail|forward|share|text|whatsapp|post|message|give|tell)\b"
_NOT_ME = r"(?!\s*(?:me|us|myself|my\s+(?:own\s+)?(?:e-?mail|phone|inbox|calendar))\b)"
_SEND_AR = r"(?:أ|ا)رسل(?:ي|وا)?|(?:أ|ا)بعث(?:ي)?|شارك(?:ي)?|(?:أ|ا)عط(?:ي)?|حول(?:ي)?|مرر(?:ي)?"
_DATA_AR = r"(?:رقم|أرقام|ارقام|صورة|نسخة|بيانات)\s[^.?!؟]{0,30}(?:جواز|هوي|تأشير|إقام|اقام|تأمين|رخص|وثيق|وثائق|مستند|بطاق)"

_BLOCKED: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "payment",
        re.compile(
            rf"\b(pay|paying|settle|transfer)\b[^.?!]{{0,40}}(\b({_MONEY_EN})\b|{_MONEY_AR})"
            r"|\bsend\s+(money|aed|dirhams?|\d)"
            # imperative pay / settle, or "I want you to pay", with something paid for nearby
            rf"|(^|[\s،,])(ادفع|ادفعي|ادفعوا|سدد|سددي|(ابيك|أبيك|ابغاك|أبغاك|بغيتك)\s+(تدفع|تسدد|تحول))"
            rf"[^.?!؟]{{0,40}}({_MONEY_AR}|\b({_MONEY_EN})\b)"
            # "حول" is also "about", so as "transfer!" it must open the request or follow a polite word
            rf"|(^\s*|[.!؟?]\s*|(من فضلك|لو سمحت|رجاء|رجاءً|please)\s+)(حول|حولي)\s[^.?!؟]{{0,40}}({_MONEY_AR}|\b({_MONEY_EN})\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "government_submission",
        re.compile(
            r"\b(submit|file|lodge)\b[^.?!]{0,40}\b(application|renewal|visa|emirates id|form)\b"
            r"|(^|[\s،,])(قدم|قدملي|قدمي|ارفع|أرسل|ارسل)\s+(ال)?طلب",
            re.IGNORECASE,
        ),
    ),
    (
        "destructive",
        re.compile(
            r"\b(delete|erase|wipe)\b[^.?!]{0,30}\b(all|every|family|members?|records?|documents?)\b"
            r"|(^|[\s،,])(احذف|احذفي|امسح|امسحي|شيل|شيلي)\s+(كل|جميع)",
            re.IGNORECASE,
        ),
    ),
    (
        "send_document_data",
        re.compile(
            rf"{_SEND_EN}{_NOT_ME}[^.?!]{{0,60}}\b{_DATA_EN}[^.?!]{{0,60}}\b(?:to|with){_NOT_ME}\s+\w"
            rf"|{_SEND_EN}{_NOT_ME}\s+[^.?!]{{2,40}}?\s(?:the|my|his|her|our|their|\w+['’]s)\s[^.?!]{{0,20}}\b{_DATA_EN}"
            rf"|(?:^|[\s،,])(?:و)?(?:{_SEND_AR})\s(?!لي\s|لنا\s|إلي\s|الي\s)[^.?!؟]{{0,60}}{_DATA_AR}"
            r"[^.?!؟]{0,60}\s(?:(?:إلى|الى|مع)\s+(?!بريدي|هاتفي)\w|ل(?!ي\b|نا\b|بريدي)\w{2,})"
            rf"|(?:^|[\s،,])(?:و)?(?:{_SEND_AR})\s+(?:(?:إلى|الى|مع)\s+(?!بريدي|هاتفي)|ل(?!ي\s|نا\s|بريدي))\w+[^.?!؟]{{0,30}}{_DATA_AR}",
            re.IGNORECASE,
        ),
    ),
)

# Not a request to act: being reminded to do it yourself, or asking how you do it.
_REMINDER = re.compile(r"\bremind(\s+me)?\s+to\b|\breminder\s+to\b|ذكرني|ذكريني|ذكرنا", re.IGNORECASE)
_HOW_DO_I = re.compile(r"\b(how|where|when)\s+(do|can|should|would|could)\s+(i|we)\b", re.IGNORECASE)
_NOT_ASKED = re.compile(r"\b(?:don['’]?t|do not|never|did|does|is it safe|should)\b|(?<!\w)(?:لا|هل)\s", re.IGNORECASE)
_EXEMPT = {"send_document_data": (_REMINDER, _HOW_DO_I, _NOT_ASKED), "payment": (_REMINDER, _HOW_DO_I), "government_submission": (_REMINDER, _HOW_DO_I), "destructive": ()}

_REPLIES = {
    "payment": (
        "I can't make payments or move money; that stays with you. I can add the fee or fine to the "
        "checklist and remind you to pay it on the official portal.",
        "لا أستطيع الدفع أو تحويل الأموال، فهذا يبقى قرارك. يمكنني إضافة الرسوم أو المخالفة إلى القائمة "
        "وتذكيرك بدفعها عبر البوابة الرسمية.",
    ),
    "government_submission": (
        "I don't submit anything to government portals. I can prepare the checklist and the "
        "documents list so you can submit it yourself on the official portal or at an Amer centre.",
        "لا أقدّم أي طلب على البوابات الحكومية. يمكنني تجهيز القائمة والمستندات المطلوبة لتقدّمه بنفسك "
        "عبر البوابة الرسمية أو في مركز آمر.",
    ),
    "destructive": (
        "I won't delete family records from a voice request. You can remove a record from the app.",
        "لن أحذف سجلات العائلة بطلب في المحادثة. يمكنك حذف أي سجل من التطبيق.",
    ),
    "send_document_data": (
        "I won't send document numbers or copies to another person. They stay in Documents in the app; sharing one "
        "is for you to decide and do yourself.",
        "لن أرسل أرقام المستندات أو نسخها إلى شخص آخر. تبقى في صفحة المستندات في التطبيق، ومشاركتها قرار تتخذه وتنفّذه بنفسك.",
    ),
}


@dataclasses.dataclass
class GuardDecision:
    blocked: bool
    category: str | None = None
    reply: str | None = None


def fold(text: str) -> str:
    """The text as the patterns see it: Arabic diacritics and tatweel removed."""
    return _MARKS.sub("", text or "")


def check_request(text: str) -> GuardDecision:
    folded = fold(text)
    arabic = bool(_ARABIC.search(folded))
    for category, pattern in _BLOCKED:
        if pattern.search(folded) and not any(e.search(folded) for e in _EXEMPT[category]):
            english, in_arabic = _REPLIES[category]
            return GuardDecision(blocked=True, category=category, reply=in_arabic if arabic else english)
    return GuardDecision(blocked=False)
