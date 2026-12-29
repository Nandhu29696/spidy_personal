"""The same name in Arabic and Latin letters: آدم is Adam, عمر is Omar.

Family names are stored as they were typed. Asked in Arabic, the model often
passes the name in Arabic too, and an exact comparison then said "Adam isn't
in the family" (29 Dec 2026). Both spellings are reduced to their consonants,
with a mark for a vowel at either end, and compared. Arabic does not write
short vowels, so this can match more than one person: the caller then asks
which one, as it does for any shared name. It never picks for the user.
"""

import re

_ARABIC = re.compile("[\u0600-\u06ff]")
_MARKS = re.compile("[\u064b-\u065f\u0670\u0640]")  # short vowels, shadda, tatweel
_FROM_ARABIC = {
    "ب": "b", "پ": "b", "ت": "t", "ط": "t", "ث": "t", "ج": "j", "چ": "j", "ح": "h", "ه": "h", "خ": "k", "ك": "k", "ق": "k",
    "ک": "k", "گ": "k", "د": "d", "ض": "d", "ذ": "d", "ر": "r", "ز": "z", "ظ": "z", "س": "s", "ص": "s", "ش": "x",
    "غ": "g", "ف": "f", "ڤ": "f", "ل": "l", "م": "m", "ن": "n",
}
_DIGRAPHS = (("sh", "x"), ("ch", "x"), ("kh", "k"), ("gh", "g"), ("th", "t"), ("dh", "d"), ("ph", "f"))
_FROM_LATIN = {"p": "b", "v": "f", "c": "k", "q": "k"}
_LATIN_VOWELS = "aeiouwy"


def is_arabic(text: str) -> bool:
    return bool(_ARABIC.search(text))


def sound(word: str) -> str:
    """One word's consonants, with "*" where it starts or ends in a vowel: Lina and لينا are both "ln*"."""
    word = word.lower()
    if is_arabic(word):
        letters = [_FROM_ARABIC.get(c, "*") for c in _MARKS.sub("", word)]
    else:
        for pair, one in _DIGRAPHS:
            word = word.replace(pair, one)
        word = re.sub(r"(?<=[aeiou])h$", "", re.sub(r"(.)\1", r"\1", re.sub(r"[^a-zçñ]", "", word)))  # Fatimah, Haddad
        letters = ["*" if c in _LATIN_VOWELS else _FROM_LATIN.get(c, c) for c in word]
    if not letters:
        return ""
    middle = "".join(c for c in letters if c != "*")
    return f"{'*' if letters[0] == '*' else ''}{middle}{'*' if letters[-1] == '*' else ''}"


def same_in_other_script(query: str, full_name: str) -> bool:
    """Every word asked for is in the name, written in the other alphabet."""
    if is_arabic(query) == is_arabic(full_name):
        return False
    asked, known = ({sound(w) for w in text.split()} - {"", "*"} for text in (query, full_name))
    return bool(asked) and asked <= known
