"""Amounts as Hindi and Marathi partners write them, made readable by the app's English amount readers
(eligibility.num, case_memory) and kept intact through translation (language.to_english).

  "२५ लाख"            -> "25 lakh"        Devanagari digits and unit words
  "८५ हज़ार रुपये"     -> "85 thousand rs"
  "1.5 करोड़" / "1.5 कोटी" -> "1.5 crore"
  "40 lakhacha flat"  -> "40 lakh flat"   Marathi / Hindi endings on a unit after a figure (lakhacha, lakhavar,
  "२५ लाखावर"          -> "25 lakh"         लाखांचे, हजाराची ...)
  "85 hazar"          -> "85 thousand"

Before this, "25 लाख" was read as ₹25 and "40 lakhacha" as ₹40. Only a unit word directly after a figure is
changed; number words ("pachchees lakh") are not read here."""
import re
from functools import lru_cache

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_FIG = r"(\d[\d,]*(?:\.\d+)?)"
_DEVA_LETTERS = r"[ऀ-ॿ]*"
# nukta letters come precomposed (ज़ U+095B, ड़ U+095C) or as letter + U+093C
_DEVA_UNITS = [
    (r"(?:लाख|लक्ष)", "lakh"),
    (r"(?:करो(?:ड़?|ड़|ड)|कोटी|कोटि)", "crore"),
    (r"(?:ह(?:ज़?|ज़)ार)", "thousand"),
]
_DEVA_UNIT = re.compile(_FIG + r"\s*(" + "|".join(p for p, _ in _DEVA_UNITS) + r")" + _DEVA_LETTERS)
_DEVA_RUPEES = re.compile(r"[ \t]?(?<![ऀ-ॿ])(?:रुपये|रुपए|रुपया|रुपयांचा|रुपयांची|रुपयांचे|रु\.)(?![ऀ-ॿ])")
# a Latin unit word with an Indian-language ending, after a figure: "40 lakhacha", "2 croreche", "85 hazarachi";
# "koti" is Marathi for crore ("2 koti", "1.5 koticha")
_LATIN_UNIT = re.compile(_FIG + r"\s*(lakh|lac|crore|koti|haz+a+r|haja+r)([a-z]*)\b", re.I)
_LATIN_KEEP = {"", "s"}          # "lakhs", "crores": already read; "lacs" is lac + s


def ascii_digits(text: str) -> str:
    """Devanagari digits (०-९) as 0-9."""
    return (text or "").translate(_DIGITS)


def _deva_unit(m: re.Match) -> str:
    word = m.group(2)
    unit = next(u for p, u in _DEVA_UNITS if re.fullmatch(p, word))
    return f"{m.group(1)} {unit}"


def _latin_unit(m: re.Match) -> str:
    unit, ending = m.group(2).lower(), m.group(3).lower()
    if unit.startswith(("haz", "haj")):
        return f"{m.group(1)} thousand"
    if unit == "koti":
        return f"{m.group(1)} crore"
    if ending in _LATIN_KEEP:
        return m.group(0)
    return f"{m.group(1)} {unit}"


# what needs work: any Devanagari; a Latin unit with an ending ("lakhacha", not "lakh" / "lakhs" / "lacs"); a word
# before a unit or time word (maybe a number word: "pachchees lakh", "chauntis saal"); hundreds ("5 sau")
_NEEDS = re.compile(r"[ऀ-ॿ]|\d\s*(?:(?:lakh|lac|crore)[a-z]{2}|ha[zj]|sau\b|koti)|"
                    r"\b(?:saade|sade|saadhe|sadhe|sava|savva|sawa|paune|pone|pavne)\s*\d|"
                    r"[a-z]\s+(?:lakh|lac|crore|koti|haz|haj|sau|saal|sal\b|varsh|mahin|years?\b)", re.I)
# a fraction word before digits: "saade 3 lakh" = 3.5 lakh, "sava 2 lakh" = 2.25 lakh, "paune 2" = 1.75
_FRACTION_DIGITS = re.compile(r"(?<![a-zऀ-ॿ])(saade|sade|saadhe|sadhe|साढ़े|साढे|साडे|sava|savva|sawa|सवा|"
                              r"सव्वा|paune|pone|pavne|पौने|पावणे)\s*(\d+(?:\.\d+)?)", re.I)
_FRACTION = {"saade": .5, "sade": .5, "saadhe": .5, "sadhe": .5, "साढ़े": .5, "साढे": .5, "साडे": .5, "sava": .25,
             "savva": .25, "sawa": .25, "सवा": .25, "सव्वा": .25, "paune": -.25, "pone": -.25, "pavne": -.25,
             "पौने": -.25, "पावणे": -.25}
_SAU = re.compile(r"(\d+(?:\.\d+)?)\s*(?:sau|सौ)(?![a-zऀ-ॿ])", re.I)


def normalise(text: str, whole: bool = False) -> str:
    """The text with Devanagari digits as 0-9, number words before a unit as figures (indic_number_words), and every
    unit word after a figure in the English form the amount readers know. Everything else is left as written.
    whole=True (a value that must be a number): a text that is only a number in words ("chauntis") is read too.
    Plain English returns at once (eligibility.num calls this for every figure the rules engine reads)."""
    if not text:
        return text or ""
    if not _NEEDS.search(text) and not (whole and not re.search(r"\d", text) and len(text) <= 40):
        return text
    return _normalise(text, whole)


@lru_cache(maxsize=4096)
def _normalise(text: str, whole: bool) -> str:
    from app.rag import indic_number_words
    t = indic_number_words.replace(ascii_digits(text), whole=whole)
    t = _FRACTION_DIGITS.sub(lambda m: f"{float(m.group(2)) + _FRACTION.get(indic_number_words._fold(m.group(1)), 0):g}", t)
    t = _DEVA_UNIT.sub(_deva_unit, t)
    t = _DEVA_RUPEES.sub(" rs", t)
    t = _SAU.sub(lambda m: f"{float(m.group(1)) * 100:g}", t)
    return _LATIN_UNIT.sub(_latin_unit, t)


_SCALE = {"crore": 1e7, "crores": 1e7, "cr": 1e7, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5,
          "lpa": 1e5, "thousand": 1e3, "k": 1e3}
_AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|lpa|l|thousand|k)?(?![a-z])", re.I)


def amounts(text: str) -> set:
    """Every value a text states, as the partner meant it: each figure alone and with its unit ("25 lakh" gives 25
    and 2,500,000; "पच्चीस लाख" gives 25 and 2,500,000). For checking that a stored value came from the text."""
    out = set()
    for m in _AMOUNT.finditer(normalise(text or "")):
        try:
            v = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        out.add(v)
        if m.group(2):
            out.add(v * _SCALE.get(m.group(2).lower(), 1))
    return out


def traceable(value, text: str) -> bool:
    """True when the value (a number, or text with a figure such as "₹25,00,000" / "25 lakh") is one the text states.
    A value read from a translation is kept only when this holds for the partner's own words (MULTILINGUAL_PROMPT.md
    section 2: a figure must be traceable to what the partner said)."""
    if value is None:
        return False
    if isinstance(value, (int, float)):
        want = {float(value)}
    else:
        want = amounts(str(value))
    if not want:
        return False
    stated = amounts(text)
    return any(any(abs(w - s) <= 0.005 * abs(s) for s in stated) for w in want)


def figures(text: str) -> list:
    """The figures in a text (digits only, commas removed, Devanagari digits as 0-9), in order."""
    return [f.replace(",", "").rstrip(".") for f in re.findall(r"\d[\d,]*(?:\.\d+)?", ascii_digits(text))]
