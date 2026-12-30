"""No "[Your Name]" on an approval card: what the person approves must be complete.

The model leaves a square-bracket placeholder where it has no fact. In an email the sender's name is known, so it is
filled in; any other placeholder goes back to the model, which leaves it out or asks."""

import re

# "[card ending 1111]" is SPIDY's own mask of a card number, not a gap to fill.
_PLACEHOLDER = re.compile(r"\[(?!card ending \d{4}\])[^\]\[\n]*[^\W\d_][^\]\[\n]*\]")
_SENDER = re.compile(
    r"\[\s*(?:(?:insert |add )?(?:your|my|the user'?s?|(?:the )?sender'?s?|(?:the )?parent'?s?|(?:the )?guardian'?s?|"
    r"parent/guardian(?:'s)?)\s+(?:full |first )?name(?:\s+here)?|(?:full )?name|(?:your )?signature|"
    r"اسمك(?: الكامل)?|الاسم(?: الكامل)?|اسم (?:ولي الأمر|المرسل)|توقيعك|التوقيع)\s*\]", re.IGNORECASE)
_CLOSING = re.compile(
    r"^\W*(?:(?:many |with )?(?:thanks|thank you)(?: (?:and|in|for|very|so)\b[^.!?\n]*)?|(?:kind|best|warm|warmest)(?: regards| wishes)?|"
    r"regards|(?:yours )?(?:sincerely|faithfully)|شكر[اً]*(?: (?:لكم|جزيلا|جزيلًا))?|مع (?:التحية|الشكر|أطيب التحيات)[^.\n]*|"
    r"(?:وتفضلوا|تفضلوا)[^.\n]*|تحياتي)\W*$", re.IGNORECASE)


def sign(body: str, name: str | None) -> str:
    """The email signed with the user's name: in place of a "[Your Name]", or after the closing if nobody signed."""
    if not name:
        return body
    filled = _SENDER.sub(lambda _: name, body)
    lines = filled.rstrip().split("\n")
    last = lines[-1].strip()
    if _CLOSING.match(last):
        return "\n".join([*lines, name])
    signed = name.split()[0].casefold() in " ".join(lines[-2:]).casefold() and len(last.split()) <= 5
    after_closing = len(lines) > 1 and any(_CLOSING.match(line.strip()) for line in lines[-4:-1])
    return filled if signed or after_closing else f"{filled.rstrip()}\n\n{name}"


def left_in(value, said: str = "") -> list[str]:
    """The placeholders in anything the person would approve, except brackets they wrote themselves (`said`)."""
    if isinstance(value, dict):
        return [p for v in value.values() for p in left_in(v, said)]
    if isinstance(value, (list, tuple)):
        return [p for v in value for p in left_in(v, said)]
    return [p for p in _PLACEHOLDER.findall(value) if p not in said] if isinstance(value, str) else []


def refusal(found: list[str]) -> dict:
    return {"error": "placeholder_left", "placeholders": found[:5],
            "say": "Nothing was prepared: it still has a square-bracket placeholder. Write it again without that part, "
                   "or ask the user for the missing detail."}
