"""What SPIDY refuses to keep in long-term memory, checked in code (ADR 0060).

The system prompt already tells the model not to save these. This is the check that doesn't depend on the
model: every way a memory is saved or edited (the memory_save tool, and the app's add and edit routes) runs
`refused_kind` first. Documents keep their numbers encrypted in the document records instead; memory is
plain text that also goes to the model and to embeddings, so these never belong there.

Refused: payment card numbers (Luhn), IBANs (mod 97), Emirates ID numbers (784-YYYY-NNNNNNN-N), passport
numbers (a number next to the word passport), passwords and PINs, and health details (conditions,
medicines, diagnoses). The matched value itself is never logged or returned.
"""

from __future__ import annotations

import re

from app.household.service import contains_card_number

# 784-1990-1234567-1, with or without separators.
_EMIRATES_ID = re.compile(r"(?<!\d)784[\s-]?\d{4}[\s-]?\d{7}[\s-]?\d(?!\d)")
# Two letters, two check digits, then 11 to 30 letters or digits, spaces allowed every few characters.
_IBAN = re.compile(r"\b[A-Za-z]{2}\d{2}(?:[\s-]?[A-Za-z0-9]){11,30}\b")
_PASSPORT_WORD = re.compile(r"passport|جواز", re.IGNORECASE)
# A passport-shaped number: optional one or two letters, then 6 to 9 digits.
_PASSPORT_NUMBER = re.compile(r"\b[A-Za-z]{0,2}\d{6,9}\b")
_SECRET = re.compile(
    r"\b(?:password|passcode|passwd|pin(?:\s*code)?|otp|cvv|cvc)\b|كلمة\s*(?:ال)?(?:مرور|سر)|الرقم\s*السري",
    re.IGNORECASE)
_HEALTH = re.compile(
    r"\b(?:diagnos\w*|disease|disorder|illness|cancer|tumou?r|diabet\w*|hiv|hepatitis|asthma|epilep\w*|"
    r"depress\w*|anxiety|bipolar|adhd|autis\w*|dementia|pregnan\w*|miscarriage|ivf|chemo\w*|"
    r"medication|medicine|prescri\w*|insulin|antidepressant\w*|dosage|therapy|therapist|psychiatr\w*|"
    r"surgery|allerg\w*|blood\s+(?:type|pressure|sugar|test)|cholesterol)\b"
    r"|مرض|سكري|سرطان|دواء|أدوية|تشخيص|حساسية|اكتئاب|علاج|جراحة",
    re.IGNORECASE)

MESSAGES = {
    "card_number": "That looks like a card number. SPIDY never keeps card numbers.",
    "iban": "That looks like a bank account number (IBAN). SPIDY doesn't keep bank account numbers in memory.",
    "emirates_id": "That looks like an Emirates ID number. ID numbers belong in Documents, where they are encrypted.",
    "passport_number": "That looks like a passport number. Passport numbers belong in Documents, where they are "
                       "encrypted.",
    "secret": "That looks like a password or PIN. SPIDY never keeps passwords or PINs.",
    "health": "That looks like a health detail. SPIDY doesn't keep health details in memory.",
}


def _iban_ok(candidate: str) -> bool:
    iban = re.sub(r"[\s-]", "", candidate).upper()
    if not 15 <= len(iban) <= 34 or not iban[:2].isalpha():
        return False
    moved = iban[4:] + iban[:4]
    digits = "".join(str(int(ch, 36)) for ch in moved)
    return int(digits) % 97 == 1


def refused_kind(text: str | None) -> str | None:
    """Why this text may not be stored as a memory, or None when it may."""
    if not text:
        return None
    if contains_card_number(text):
        return "card_number"
    if any(_iban_ok(m.group()) for m in _IBAN.finditer(text)):
        return "iban"
    if _EMIRATES_ID.search(text):
        return "emirates_id"
    if _PASSPORT_WORD.search(text) and _PASSPORT_NUMBER.search(text):
        return "passport_number"
    if _SECRET.search(text):
        return "secret"
    if _HEALTH.search(text):
        return "health"
    return None
