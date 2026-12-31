"""What SPIDY may say about a renewal pack: only what the approval records and the tool say.

Asked again in the same chat after a pack was approved, the model repeated its own earlier "I've prepared your
renewal pack", or said it was still waiting, without calling the tool. So code decides three things here: which
people a request asks a pack for (the tool then always runs), the whole answer when a pack is already approved, and
which sentences claim a pack that no approval holds.

The Arabic is a DRAFT, written by Claude; not reviewed by a native speaker (W53).
"""

import re

from app.agent import arabic
from app.compliance.names import same_in_other_script

# The tools that only look at or prepare renewals: with these alone, the turn was about nothing else.
RENEWAL_TOOLS = frozenset({"prepare_renewal_pack", "renewal_plan", "compliance_overview"})

_MARKS = re.compile("[\u064b-\u0652\u0640]")  # Arabic vowel marks and the stretch sign
_PREPARE = re.compile(
    r"\b(?:sort|handle|take care of|prepare|arrange)\b[^.?!\n]*\brenew(?:als?|ing)\b"
    r"|\bget\b[^.?!\n]*\brenewals?\b[^.?!\n]*\b(?:ready|done|sorted|started|going)\b"
    r"|(?:رتب|جهز|حضر|نظم|أنجز|انجز|اهتم|تجهيز|ترتيب|تحضير|إعداد|اعداد)[^.؟!\n]*تجديد", re.IGNORECASE)
_NOT_A_REQUEST = re.compile(
    r"\b(?:how|why|when|what|which|who|did|didn'?t|don'?t|not|has|have you|was|were|already|remind(?:ers?)?|tasks?|"
    r"costs?|fees?|cancel|stop|explain|by)\b|كيف|لماذا|متى|هل تم|ذكرني|ذكّرني|تكلف|رسوم|(?<!\w)(?:لا|ماذا|كم|ألغ\w*)(?!\w)",
    re.IGNORECASE)
_EVERYONE = re.compile(r"\b(?:family|families|household|everyone|everybody|all|our|us|we)\b|عائل|أسرت|اسرت|جميع|كلنا",
                       re.IGNORECASE)
_RELATIVE = re.compile(r"\bmy\s+(?:\w+\s+)?(?:son|daughter|wife|husband|spouse|mother|father|mum|mom|dad|parents?|child|"
                       r"children|kids?|brother|sister)\b|ابني|ابنتي|زوجتي|زوجي|أمي|أبي|والدتي|والدي|أطفالي", re.IGNORECASE)
_MINE = re.compile(r"\b(?:my|mine|me)\b|تجديداتي|تجديدي|وثائقي|مستنداتي|جوازي|تأشيرتي|هويتي|الخاصة بي", re.IGNORECASE)
_MY_OWN = re.compile(r"\bmy\s+(?:own\s+)?renewals?\b|\bmine\b|تجديداتي", re.IGNORECASE)


def asked_for(text: str, family: list[tuple[str, str]]) -> list[str]:
    """The full names of the people whose renewals the user asks to have prepared, from `family` (full name,
    relationship). [] when the request is another one, or doesn't say for whom: the model works that out."""
    plain = _MARKS.sub("", text or "")
    if not _PREPARE.search(plain) or _NOT_A_REQUEST.search(plain) or _EVERYONE.search(plain):
        return []
    words = re.findall(r"[^\W\d_]+", plain)
    own = [name for name, relation in family if relation == "self"]
    named = [name for name, _ in family if name.split() and (
        re.search(rf"\b{re.escape(name.split()[0])}\b", plain, re.IGNORECASE)
        or any(arabic.language_of(w) == "ar" and same_in_other_script(w, name) for w in words))]
    if named:
        return list(dict.fromkeys([*(own if _MY_OWN.search(plain) else []), *named]))
    return own if _MINE.search(plain) and not _RELATIVE.search(plain) else []


def already_done(errors: list[dict], lang: str, *, offer: bool = True) -> str:
    """The whole answer for packs that are approved: that they are, where their reminders are, and what is left."""
    who = [e["member"] for e in errors] + [n for e in errors for n in e.get("approved") or []]
    who = list(dict.fromkeys(n.split()[0] for n in who))
    said = [_approved(who, lang)]
    if offer:
        left = errors[-1].get("left_to_prepare") or []
        said.append(closing_offer(left, [], lang) if left else arabic.fixed("none_left", lang))
    return " ".join(said)


def _joined(firsts: list[str], lang: str) -> str:
    if lang == "ar":
        return " و".join(firsts)
    whose = [f"{n}'s" for n in firsts]
    return " and ".join([", ".join(whose[:-1]), whose[-1]] if len(whose) > 1 else whose)


def _approved(firsts: list[str], lang: str) -> str:
    if len(firsts) == 1:
        return arabic.fixed("already_prepared", lang).format(who=firsts[0])
    return arabic.fixed("all_prepared", lang).format(who=_joined(firsts, lang))


def closing_offer(left: list[str], approved: list[str], lang: str) -> str:
    """The last sentence of an answer that lists renewals, from the approval records: an offer for the people whose
    pack is not approved yet; with nobody left, whose packs are approved. "" when there is neither."""
    if left:
        return arabic.fixed("prepare_the_rest", lang).format(who=_joined([n.split()[0] for n in left], lang))
    return _approved([n.split()[0] for n in approved], lang) if approved else ""


_OFFERS = re.compile(
    r"\b(?:shall|should|can|may|could) i\b|\bwould you like\b|\bdo you want\b|\bwant me to\b|\blet me know\b|"
    r"\bi(?:'d be happy to| can| could|'ll| will)\b|\b(?:just )?(?:say|tell me)\b"
    r"|هل (?:تريد|تود|ترغب|تحب|أ|يمكنني)|يمكنني|أستطيع|بإمكاني|أخبرني", re.IGNORECASE)
_OF_RENEWALS = re.compile(r"\brenew\w*|\b(?:renewal )?packs? for\b|تجديد|حزم", re.IGNORECASE)
_OF_THE_LIST = re.compile(r"\brenew\w*|\bpacks?\b|\b(?:prepare|sort|start|set up)\b|\breminders?\b|تجديد|حزم|تجهيز|"
                          r"أ?جه[ّ]?ز|إعداد|أ?عدّ|ترتيب|تذكير", re.IGNORECASE)


def without_offers(text: str, *, beside_list: bool) -> tuple[str, bool]:
    """The text without the model's own offers to prepare renewals: it offered a pack that was approved already.
    `beside_list`: the answer lists renewals, so "Shall I prepare them?" is such an offer too."""
    of = _OF_THE_LIST if beside_list else _OF_RENEWALS
    parts = [m.group(0) for m in _SENTENCE.finditer(text)]
    kept = [p for p in parts if not (_OFFERS.search(p) and of.search(p))]
    if len(kept) == len(parts):
        return text, False
    return re.sub(r"\n{3,}", "\n\n", "".join(kept)).strip(), True


_PACK = re.compile(r"\bpacks?\b|(?:حزمة|باقة|حزم)", re.IGNORECASE)
_STATE = re.compile(r"\b(?:prepared|ready|waiting|pending|awaiting)\b|جهزت|جهزنا|أعددت|حضرت|جاهزة|جاهز|بانتظار|تنتظر|"
                    r"قمت ب(?:إعداد|تجهيز|تحضير)|تم (?:إعداد|تجهيز|تحضير)", re.IGNORECASE)
_I_PREPARED = re.compile(r"\bi(?:'ve|’ve| have)?\s+(?:just\s+|now\s+|already\s+)?(?:prepared|sorted(?: out)?|arranged)\b"
                         r"[^.?!\n]*\brenewals?\b|(?:جهزت|أعددت|حضرت|قمت ب(?:إعداد|تجهيز|تحضير))[^.؟!\n]*تجديد", re.IGNORECASE)
_WAITS_FOR_YOU = re.compile(r"\b(?:waiting for|awaiting|needs?|pending) your (?:approval|ok|confirmation)\b"
                            r"|\byou can (?:now )?(?:review and )?(?:approve|confirm) (?:it|them|this)\b"
                            r"|(?:بانتظار|تنتظر|ينتظر) موافقتك|يمكنك الموافقة", re.IGNORECASE)
_APPROVED = re.compile(r"\bapproved\b|تمت الموافقة", re.IGNORECASE)
_SENTENCE = re.compile(r"[^\n]*?[^\d\s][.!?؟](?=\s|$)\s*|[^\n]+|\n+")


def _claims(sentence: str, any_waiting: bool) -> bool:
    plain = _MARKS.sub("", sentence)
    if plain.rstrip().endswith(("?", "؟")):
        return False
    if _WAITS_FOR_YOU.search(plain) and not any_waiting:
        return True
    if _APPROVED.search(plain) and not re.search(r"\bwaiting\b|بانتظار|تنتظر", plain, re.IGNORECASE):
        return False
    return bool(_I_PREPARED.search(plain) or (_PACK.search(plain) and _STATE.search(plain)))


def without_false_claims(text: str, *, pack_waiting: bool, any_waiting: bool) -> tuple[str, bool]:
    """The text without sentences that say a renewal pack is prepared or waiting when no approval holds one."""
    if pack_waiting or not text:
        return text, False
    parts = [m.group(0) for m in _SENTENCE.finditer(text)]
    kept = [p for p in parts if not _claims(p, any_waiting)]
    if len(kept) == len(parts):
        return text, False
    return re.sub(r"\n{3,}", "\n\n", "".join(kept)).strip(), True
