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
# a Latin unit word with an Indian-language ending, after a figure: "40 lakhacha", "2 croreche", "85 hazarachi"
_LATIN_UNIT = re.compile(_FIG + r"\s*(lakh|lac|crore|haz+a+r|haja+r)([a-z]*)\b", re.I)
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
    if ending in _LATIN_KEEP:
        return m.group(0)
    return f"{m.group(1)} {unit}"


# what needs work: any Devanagari, or a Latin unit with an ending ("lakhacha", not "lakh" / "lakhs" / "lacs")
_NEEDS = re.compile(r"[ऀ-ॿ]|\d\s*(?:(?:lakh|lac|crore)[a-z]{2}|ha[zj])", re.I)


def normalise(text: str) -> str:
    """The text with Devanagari digits as 0-9 and every unit word after a figure in the English form the amount
    readers know. Everything else is left as written. Plain English returns at once (eligibility.num calls this for
    every figure the rules engine reads)."""
    if not text or not _NEEDS.search(text):
        return text or ""
    return _normalise(text)


@lru_cache(maxsize=4096)
def _normalise(text: str) -> str:
    t = ascii_digits(text)
    t = _DEVA_UNIT.sub(_deva_unit, t)
    t = _DEVA_RUPEES.sub(" rs", t)
    return _LATIN_UNIT.sub(_latin_unit, t)


def figures(text: str) -> list:
    """The figures in a text (digits only, commas removed, Devanagari digits as 0-9), in order."""
    return [f.replace(",", "").rstrip(".") for f in re.findall(r"\d[\d,]*(?:\.\d+)?", ascii_digits(text))]
