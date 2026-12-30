"""Nationalities in a web search question or an answer: only one the user said, or one in the family's records.

On 30 December 2026 the model searched for "UAE residents holding Indian passports" and answered "Indian nationals
need a visa", though no nationality was recorded or said. Entry rules depend on the passport, so a guess here is a
wrong answer. `strip` cleans a question before it leaves the server; `take_out` removes such a sentence from an answer.

Only a nationality given to a person or a passport counts: "Indian passport holder", "nationals of India", "you are
Indian". A place or a thing ("Indian food", "a trip to India", "UAE residents") does not.
"""

import re

# country: (its names, its adjectives, plural nouns, Arabic adjectives)
_COUNTRIES: dict[str, tuple[str, str, str, str]] = {
    "India": ("india", "indian", "indians", "هندي|هندية|هنود"),
    "Pakistan": ("pakistan", "pakistani", "pakistanis", "باكستاني|باكستانية|باكستانيين|باكستانيون"),
    "Bangladesh": ("bangladesh", "bangladeshi", "bangladeshis", "بنغلاديشي|بنغلاديشية|بنغلاديشيين"),
    "Sri Lanka": ("sri lanka", "sri lankan", "sri lankans", "سريلانكي|سريلانكية|سريلانكيين"),
    "Nepal": ("nepal", "nepali|nepalese", "nepalis", "نيبالي|نيبالية|نيباليين"),
    "Philippines": ("philippines", "filipino|filipina|philippine", "filipinos|filipinas", "فلبيني|فلبينية|فلبينيين"),
    "Jordan": ("jordan", "jordanian", "jordanians", "أردني|أردنية|أردنيين|اردني|اردنية"),
    "Egypt": ("egypt", "egyptian", "egyptians", "مصري|مصرية|مصريين"),
    "Syria": ("syria", "syrian", "syrians", "سوري|سورية|سوريين"),
    "Lebanon": ("lebanon", "lebanese", "", "لبناني|لبنانية|لبنانيين"),
    "Palestine": ("palestine", "palestinian", "palestinians", "فلسطيني|فلسطينية|فلسطينيين"),
    "Iraq": ("iraq", "iraqi", "iraqis", "عراقي|عراقية|عراقيين"),
    "Iran": ("iran", "iranian", "iranians", "إيراني|إيرانية|إيرانيين"),
    "Yemen": ("yemen", "yemeni", "yemenis", "يمني|يمنية|يمنيين"),
    "Saudi Arabia": ("saudi arabia", "saudi|saudi arabian", "saudis", "سعودي|سعودية|سعوديين"),
    "Oman": ("oman", "omani", "omanis", "عماني|عمانية|عمانيين"),
    "Kuwait": ("kuwait", "kuwaiti", "kuwaitis", "كويتي|كويتية|كويتيين"),
    "Qatar": ("qatar", "qatari", "qataris", "قطري|قطرية|قطريين"),
    "Bahrain": ("bahrain", "bahraini", "bahrainis", "بحريني|بحرينية|بحرينيين"),
    "UAE": ("uae|united arab emirates", "emirati", "emiratis", "إماراتي|إماراتية|إماراتيين"),
    "Morocco": ("morocco", "moroccan", "moroccans", "مغربي|مغربية|مغاربة"),
    "Tunisia": ("tunisia", "tunisian", "tunisians", "تونسي|تونسية|تونسيين"),
    "Algeria": ("algeria", "algerian", "algerians", "جزائري|جزائرية|جزائريين"),
    "Sudan": ("sudan", "sudanese", "", "سوداني|سودانية|سودانيين"),
    "Ethiopia": ("ethiopia", "ethiopian", "ethiopians", "إثيوبي|إثيوبية|إثيوبيين"),
    "Kenya": ("kenya", "kenyan", "kenyans", "كيني|كينية|كينيين"),
    "Uganda": ("uganda", "ugandan", "ugandans", "أوغندي|أوغندية|أوغنديين"),
    "Nigeria": ("nigeria", "nigerian", "nigerians", "نيجيري|نيجيرية|نيجيريين"),
    "Ghana": ("ghana", "ghanaian", "ghanaians", "غاني|غانية|غانيين"),
    "South Africa": ("south africa", "south african", "south africans", "جنوب أفريقي|جنوب أفريقية"),
    "UK": ("uk|united kingdom|britain|great britain", "british", "britons|brits", "بريطاني|بريطانية|بريطانيين"),
    "Ireland": ("ireland", "irish", "", "أيرلندي|أيرلندية"),
    "France": ("france", "french", "", "فرنسي|فرنسية|فرنسيين"),
    "Germany": ("germany", "german", "germans", "ألماني|ألمانية|ألمان"),
    "Italy": ("italy", "italian", "italians", "إيطالي|إيطالية|إيطاليين"),
    "Spain": ("spain", "spanish", "spaniards", "إسباني|إسبانية|إسبان"),
    "Portugal": ("portugal", "portuguese", "", "برتغالي|برتغالية"),
    "Netherlands": ("netherlands", "dutch", "", "هولندي|هولندية|هولنديين"),
    "Russia": ("russia", "russian", "russians", "روسي|روسية|روس"),
    "Ukraine": ("ukraine", "ukrainian", "ukrainians", "أوكراني|أوكرانية|أوكرانيين"),
    "Turkey": ("turkey|türkiye", "turkish", "turks", "تركي|تركية|أتراك"),
    "China": ("china", "chinese", "", "صيني|صينية|صينيين"),
    "Japan": ("japan", "japanese", "", "ياباني|يابانية|يابانيين"),
    "South Korea": ("south korea|korea", "korean|south korean", "koreans", "كوري|كورية|كوريين"),
    "Indonesia": ("indonesia", "indonesian", "indonesians", "إندونيسي|إندونيسية|إندونيسيين"),
    "Malaysia": ("malaysia", "malaysian", "malaysians", "ماليزي|ماليزية|ماليزيين"),
    "Thailand": ("thailand", "thai", "thais", "تايلاندي|تايلاندية|تايلانديين"),
    "Vietnam": ("vietnam", "vietnamese", "", "فيتنامي|فيتنامية"),
    "Afghanistan": ("afghanistan", "afghan", "afghans", "أفغاني|أفغانية|أفغان"),
    "US": ("us|usa|u\\.s\\.|united states|america", "american", "americans", "أمريكي|أمريكية|أمريكيين"),
    "Canada": ("canada", "canadian", "canadians", "كندي|كندية|كنديين"),
    "Australia": ("australia", "australian", "australians", "أسترالي|أسترالية|أستراليين"),
    "New Zealand": ("new zealand", "new zealander", "new zealanders", "نيوزيلندي|نيوزيلندية"),
    "Brazil": ("brazil", "brazilian", "brazilians", "برازيلي|برازيلية|برازيليين"),
}


# The countries' names in Arabic, without "ال": "مواطنو الإمارات", "حاملو جواز سفر الهند".
_NAMES_AR: dict[str, str] = {
    "India": "هند", "Pakistan": "باكستان", "Bangladesh": "بنغلاديش", "Sri Lanka": "سريلانكا", "Nepal": "نيبال",
    "Philippines": "فلبين", "Jordan": "أردن|اردن", "Egypt": "مصر", "Syria": "سوريا", "Lebanon": "لبنان",
    "Palestine": "فلسطين", "Iraq": "عراق", "Iran": "إيران", "Yemen": "يمن", "Saudi Arabia": "سعودية",
    "Oman": "عمان|عُمان", "Kuwait": "كويت", "Qatar": "قطر", "Bahrain": "بحرين", "UAE": "إمارات|امارات",
    "Morocco": "مغرب", "Tunisia": "تونس", "Algeria": "جزائر", "Sudan": "سودان", "Ethiopia": "إثيوبيا",
    "Kenya": "كينيا", "Uganda": "أوغندا", "Nigeria": "نيجيريا", "Ghana": "غانا", "South Africa": "جنوب أفريقيا",
    "UK": "مملكة المتحدة|بريطانيا", "Ireland": "أيرلندا", "France": "فرنسا", "Germany": "ألمانيا",
    "Italy": "إيطاليا", "Spain": "إسبانيا", "Portugal": "برتغال", "Netherlands": "هولندا", "Russia": "روسيا",
    "Ukraine": "أوكرانيا", "Turkey": "تركيا", "China": "صين", "Japan": "يابان", "South Korea": "كوريا الجنوبية",
    "Indonesia": "إندونيسيا", "Malaysia": "ماليزيا", "Thailand": "تايلاند", "Vietnam": "فيتنام",
    "Afghanistan": "أفغانستان", "US": "ولايات المتحدة|أمريكا", "Canada": "كندا", "Australia": "أستراليا",
    "New Zealand": "نيوزيلندا", "Brazil": "برازيل",
}


def _words(row: tuple, column: int) -> list[str]:
    """One column's words; an Arabic plural in both its forms ("إماراتيين" and "إماراتيون")."""
    words = [w for w in row[column].split("|") if w]
    return words + [w[:-2] + "ون" for w in words if w.endswith("يين")]


def _any(column: int) -> str:
    words = [w for row in _COUNTRIES.values() for w in _words(row, column)]
    return "|".join(sorted(words, key=len, reverse=True))


_OF = {w.replace("\\", ""): country for country, row in _COUNTRIES.items()
       for column in range(len(row)) for w in _words(row, column)}
_OF |= {w: country for country, words in _NAMES_AR.items() for w in words.split("|")}
_NAMES, _ADJ, _PLURAL, _AR = (_any(n) for n in range(4))
_AR_NAMES = "|".join(sorted((w for words in _NAMES_AR.values() for w in words.split("|")), key=len, reverse=True))
_HOLDS = r"passports?|nationals?|citizens?|citizenship|nationality|nationalities"
_PEOPLE = rf"{_HOLDS}|expats?|expatriates?|residents?|famil(?:y|ies)|travell?ers?|visitors?|applicants?|parents?|people"
_LIST = r"(?:\s*(?:,|/|and|or)\s*(?:and\s+|or\s+)?)"
# Each group "who" holds the nationality, or several in a row ("Indian and Pakistani nationals").
_PATTERNS = [re.compile(p, re.IGNORECASE) for p in (
    rf"\b(?P<who>(?:{_ADJ})(?:{_LIST}(?:{_ADJ}))*)(?=[\s-]+(?:{_PEOPLE})\b)",
    rf"\b(?P<who>(?:{_NAMES}))(?=[\s-]+(?:{_HOLDS})\b)",
    rf"\b(?:{_HOLDS}|passport holders?)(?P<who>\s+(?:of|from)\s+(?:the\s+)?(?:{_NAMES}))\b",
    rf"\bnationality\s*(?:is|:|as)?\s+(?P<who>{_ADJ})\b",
    rf"\b(?P<who>{_PLURAL})\b",
    rf",\s*(?P<who>{_ADJ})(?=\s*(?:[,.)]|$))",
    rf"\b(?:i'm|i am|we're|we are|you're|you are|is|are|as)\s+(?:all\s+|both\s+|an?\s+)?(?P<who>{_ADJ})\b(?!\s+(?!and\b|or\b|so\b|but\b)\w)",
    rf"\b(?:i'm|i am|we're|we are|you're|you are|family is|come)\s+(?:all\s+|both\s+)?from\s+(?P<who>{_NAMES})\b",
    rf"(?:جواز|جوازات|مواطن\w*|مواطني|رعايا|جنسي\w*|حامل\w*|حملة|الجنسية)\s+(?:\w+\s+)?(?P<who>(?:ال)?(?:{_AR}))(?!\w)",
    rf"(?:مواطن(?:و|ي|ين|ون)?|رعايا|جواز(?:ات)?\s+سفر|جنسية)\s+(?:من\s+)?(?:دولة\s+|جمهورية\s+)?"
    rf"(?P<who>(?:ال)?(?:{_AR_NAMES}))(?!\w)",
    r"(?<!\w)(?P<who>(?:ال|لل|وال)(?:هنود|باكستانيين|فلبينيين|أردنيين|مصريين|سوريين|لبنانيين|بريطانيين))(?!\w)",
    rf"(?:نحن|أنا|أنتم|أنت|عائلتك|عائلتي)\s+(?P<who>{_AR})(?!\w)",
)]
_WORD = re.compile(rf"(?<!\w)(?:ال|لل|وال)?({_PLURAL}|{_ADJ}|{_NAMES}|{_AR}|{_AR_NAMES})(?!\w)", re.IGNORECASE)


def _countries(phrase: str) -> set[str]:
    return {_OF[w.casefold()] for w in _WORD.findall(phrase) if w.casefold() in _OF}


def _found(text: str) -> list[tuple[int, int, set[str]]]:
    """(start, end, countries) of every nationality given to a person or a passport."""
    out = []
    for pattern in _PATTERNS:
        for m in pattern.finditer(text or ""):
            if countries := _countries(m["who"]):
                out.append((*m.span("who"), countries))
    return out


def named(*texts: str | None) -> frozenset[str]:
    """The countries whose nationality these texts give to someone."""
    return frozenset(c for text in texts for *_, found in _found(text or "") for c in found)


def recorded(values) -> frozenset[str]:
    """The countries in the records' own nationality field: "Indian" or "India"."""
    return frozenset(c for v in values if v for c in _countries(v))


def strip(question: str, allowed: frozenset[str]) -> str:
    """The question without a nationality nobody gave: "UAE residents holding Indian passports" loses "Indian"."""
    spans = sorted((s for s in _found(question) if s[2] - allowed), reverse=True)
    end = len(question) + 1
    for start, stop, _ in spans:
        if stop > end:
            continue  # inside one already taken out
        word = question[start:stop]
        noun = "people" if re.fullmatch(_PLURAL, word, re.IGNORECASE) else ""
        question, end = question[:start] + noun + question[stop:], start
    if spans:
        question = re.sub(r"\ban(?=\s+(?:passport|national|citizen))", "a", re.sub(r"\s{2,}", " ", question))
    return question.strip()


_SENTENCE = re.compile(r"[^\n]*?[^\d\s][.!?؟](?=\s|$)\s*|[^\n]+|\n+")
_ITEM_ONLY = re.compile(r"\s*(?:•|\d+[.)])\s*")


def take_out(reply: str, allowed: frozenset[str], about=None) -> tuple[str, list[str]]:
    """The reply without the sentences that give someone a nationality nobody gave, and those nationalities.
    `about(sentence)`: only sentences it says yes to are looked at."""
    kept, wrong = [], []
    for m in _SENTENCE.finditer(reply):
        found = named(m.group(0)) - allowed if about is None or about(m.group(0)) else frozenset()
        if found:
            wrong += sorted(found - set(wrong))
        else:
            kept.append(m.group(0))
    if not wrong:
        return reply, []
    lines = [line.rstrip() for line in "".join(kept).split("\n") if not line.strip() or not _ITEM_ONLY.fullmatch(line)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), wrong
