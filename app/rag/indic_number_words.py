"""Hindi and Marathi number words, in Devanagari or English letters, as figures (MULTILINGUAL_PROMPT.md, Stage 1).

  "pachchees lakh" / "पच्चीस लाख" / "पंचवीस लाख"  -> "25 lakh"
  "saade teen lakh" / "साडेतीन लाख" / "साढ़े तीन लाख" -> "3.5 lakh"
  "dedh crore" / "दीड कोटी" / "डेढ़ करोड़"          -> "1.5 crore"
  "sava lakh" / "सव्वा लाख"                       -> "1.25 lakh"
  "adhai lakh" / "अडीच लाख" / "ढाई लाख"            -> "2.5 lakh"
  "paanch sau" / "पाचशे" / "पांच सौ"               -> "500" / "5 sau" read as 500 by eligibility.num
  "chauntis" / "चौतीस" (a whole answer, where a number is expected) -> "34"

A number word is changed only where it can only be a number: directly before a unit or time word (lakh, crore,
hazar, sau, saal, varsh, mahine and their Devanagari forms), or when it is the whole answer to something that must
be a number (eligibility.num). "do" (two), "teen", "char", "das", "car" are ordinary words elsewhere; "Saha" may be a
name; "एक customer" stays as written, so a translation of it is not judged to have lost a figure.

Words are matched on a spelling skeleton, so the usual spellings meet: "pachchees", "pachees", "pacchis" and
"पच्चीस" give the same key. The tables are the standard Hindi and Marathi words for 1-100."""
import re
import unicodedata
from functools import lru_cache
from typing import Dict, List, Optional

HI = ("एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस तेईस "
      "चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस "
      "चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन "
      "पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर "
      "बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी "
      "सत्तासी अट्ठासी नवासी नब्बे इक्यानबे बानबे तिरानबे चौरानबे पंचानबे छियानबे सत्तानबे अट्ठानबे निन्यानबे सौ").split()
MR = ("एक दोन तीन चार पाच सहा सात आठ नऊ दहा अकरा बारा तेरा चौदा पंधरा सोळा सतरा अठरा एकोणीस वीस एकवीस बावीस तेवीस "
      "चोवीस पंचवीस सव्वीस सत्तावीस अठ्ठावीस एकोणतीस तीस एकतीस बत्तीस तेहतीस चौतीस पस्तीस छत्तीस सदतीस अडतीस "
      "एकोणचाळीस चाळीस एक्केचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस सेहेचाळीस सत्तेचाळीस अठ्ठेचाळीस एकोणपन्नास "
      "पन्नास एक्कावन्न बावन्न त्रेपन्न चोपन्न पंचावन्न छप्पन्न सत्तावन्न अठ्ठावन्न एकोणसाठ साठ एकसष्ट बासष्ट त्रेसष्ट "
      "चौसष्ट पासष्ट सहासष्ट सदुसष्ट अडुसष्ट एकोणसत्तर सत्तर एक्काहत्तर बाहत्तर त्र्याहत्तर चौऱ्याहत्तर पंच्याहत्तर "
      "शहात्तर सत्त्याहत्तर अठ्ठ्याहत्तर एकोणऐंशी ऐंशी एक्याऐंशी ब्याऐंशी त्र्याऐंशी चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी "
      "सत्त्याऐंशी अठ्ठ्याऐंशी एकोणनव्वद नव्वद एक्क्याण्णव ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंच्याण्णव शहाण्णव सत्त्याण्णव "
      "अठ्ठ्याण्णव नव्व्याण्णव शंभर").split()
assert len(HI) == 100 and len(MR) == 100
# Common spellings in English letters that the skeleton of the Devanagari word does not reach.
LATIN_EXTRA = {"ek": 1, "do": 2, "don": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "panch": 5, "paanch": 5,
               "pach": 5, "paach": 5, "chhe": 6, "chhah": 6, "saha": 6, "sat": 7, "saat": 7, "aath": 8, "ath": 8,
               "nau": 9, "nav": 9, "das": 10, "daha": 10, "dus": 10, "bis": 20, "bees": 20, "vees": 20, "vis": 20,
               "pachis": 25, "pachees": 25, "pachchis": 25, "pachchees": 25, "pacchis": 25, "panchvis": 25,
               "pachvis": 25, "panchavis": 25, "tis": 30, "tees": 30, "chalis": 40, "chalees": 40, "chaalis": 40,
               "challis": 40, "pachas": 50, "pachaas": 50, "pannas": 50, "pannaas": 50, "sath": 60, "saath": 60,
               "sattar": 70, "assi": 80, "ainshi": 80, "aenshi": 80, "nabbe": 90, "navvad": 90, "sau": 100,
               "shambhar": 100, "chauntis": 34, "chautis": 34, "chountis": 34, "pachyaanshi": 85, "pachyanshi": 85,
               "pachasi": 85, "panchyaanshi": 85, "pachpan": 55, "pachpann": 55, "pachchhattar": 75,
               "pachhattar": 75, "pachattar": 75}
# words (as typed, or as their skeleton) that are also everyday English / Hindi / Marathi words or names: a number
# only directly before a unit, never as a whole answer
AMBIGUOUS = {"do", "don", "teen", "tin", "char", "car", "das", "dus", "sat", "saha", "ek", "nau", "nav", "sau", "bis",
             "tis", "ath", "pach", "sath", "vis", "assi", "che", "ate", "date", "bara", "bar", "tera", "terah", "sola",
             "sol", "so", "chalis", "ties"}

_NUKTA = str.maketrans({"क़": "क", "ख़": "ख", "ग़": "ग", "ज़": "ज", "ड़": "ड", "ढ़": "ढ",
                        "फ़": "फ", "य़": "य", "़": None})


def _fold(word: str) -> str:
    """One form for Devanagari spellings that look the same (nukta letters, composed or not)."""
    return unicodedata.normalize("NFC", word).translate(_NUKTA).lower()


# fractions: a value alone, or a change to the number that follows ("saade teen" = 3.5, "paune do" = 1.75)
_ALONE = {_fold(k): v for k, v in {
    "dedh": 1.5, "dedd": 1.5, "didh": 1.5, "deedh": 1.5, "डेढ़": 1.5, "डेढ": 1.5, "दीड": 1.5, "adhai": 2.5,
    "adhaai": 2.5, "dhai": 2.5, "dhaai": 2.5, "adich": 2.5, "adeech": 2.5, "ढाई": 2.5, "अढ़ाई": 2.5, "अडीच": 2.5}.items()}
_PLUS = {_fold(k): v for k, v in {
    "sava": 0.25, "savva": 0.25, "sawa": 0.25, "सवा": 0.25, "सव्वा": 0.25,
    "saade": 0.5, "sade": 0.5, "saadhe": 0.5, "sadhe": 0.5, "साढ़े": 0.5, "साढे": 0.5, "साडे": 0.5,
    "paune": -0.25, "pone": -0.25, "paavne": -0.25, "pavne": -0.25, "पौने": -0.25, "पावणे": -0.25}.items()}
_D = r"[ऀ-ॿ]*"
# what may follow a number word: amount units, hundreds, time
_UNIT = (r"lakhs?|lacs?|lakh[a-z]*|crores?|crore[a-z]*|cr|koti[a-z]*|hazaa?r[a-z]*|hajaa?r[a-z]*|thousand|sau|"
         r"saal|sal|varsh[a-z]*|vars|years?|yrs?|mahine|mahina|mahiny[a-z]*|months?|"
         rf"लाख{_D}|लक्ष{_D}|करो{_D}|कोटी{_D}|कोटि|ह{_D}ार{_D}|सौ|शे|साल{_D}|वर्ष{_D}|महिन{_D}|रुपये|रुपए")
_UNIT_RX = re.compile(rf"^(?:{_UNIT})$", re.I)
_ENGLISH_UNIT = re.compile(r"^(?:years?|yrs?|months?|thousand|cr)$", re.I)


def _translit(word: str) -> str:
    """Devanagari to rough English letters, with the inherent 'a' dropped where Hindi and Marathi drop it."""
    cons = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh",
            "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh",
            "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ऱ": "r", "ल": "l",
            "ळ": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h"}
    vowels = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai",
              "ओ": "o", "औ": "au", "ऑ": "o"}
    matras = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o",
              "ौ": "au", "ॉ": "o"}
    w = _fold(word)
    out: List[list] = []                        # [text, is_inherent_a]
    for i, ch in enumerate(w):
        if ch in cons:
            out.append([cons[ch], False])
            nxt = w[i + 1] if i + 1 < len(w) else ""
            if nxt not in matras and nxt != "्":
                out.append(["a", True])
        elif ch in matras:
            out.append([matras[ch], False])
        elif ch in vowels:
            out.append([vowels[ch], False])
        elif ch in "ंँ":
            out.append(["n", False])
    if out and out[-1][1]:                      # final inherent a is silent
        out.pop()
    # an inherent a between consonants is silent when a vowel comes before and after it (पचपन -> pachpan)
    for k in range(len(out) - 2, 1, -1):
        if out[k][1] and not out[k - 2][1] and out[k - 2][0][-1:] in "aeiou" and k + 2 < len(out) \
                and out[k + 2][0][:1] in "aeiou":
            out.pop(k)
    return "".join(t for t, _ in out)


def skeleton(word: str) -> str:
    """A spelling-tolerant key: "pachchees", "pacchis", "पच्चीस" -> the same."""
    w = _translit(word) if re.search(r"[ऀ-ॿ]", word) else word.lower()
    for a, b in (("chh", "c"), ("ch", "c"), ("sh", "s"), ("w", "v"), ("z", "j"), ("ph", "f"), ("ee", "i"),
                 ("ii", "i"), ("oo", "u"), ("aa", "a"), ("ou", "au")):
        w = w.replace(a, b)
    w = re.sub(r"(.)\1+", r"\1", w)             # doubled letters
    w = re.sub(r"(?<=[aeiou])h$", "", w)        # "barah" = "bara"; "sath" (60) keeps its th
    return re.sub(r"a$", "", w) if len(w) > 2 else w


@lru_cache(maxsize=1)
def table() -> Dict[str, int]:
    """skeleton -> value; a key two different numbers share is left out (ambiguous)."""
    seen: Dict[str, set] = {}
    for words in (HI, MR):
        for n, w in enumerate(words, 1):
            seen.setdefault(skeleton(w), set()).add(n)
    for w, n in LATIN_EXTRA.items():
        seen.setdefault(skeleton(w), set()).add(n)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1 and k}


@lru_cache(maxsize=1)
def exact() -> Dict[str, int]:
    """Words as written (Devanagari folded, English letters lower case): checked before the skeleton, so words whose
    skeletons meet still read right (सतरा 17 / सत्तर 70, "satara" / "sattar")."""
    out: Dict[str, int] = {}
    for words in (HI, MR):
        for n, w in enumerate(words, 1):
            out[_fold(w)] = n
    out.update({k: v for k, v in LATIN_EXTRA.items()})
    out.update({"satra": 17, "satara": 17, "satrah": 17, "sattar": 70, "sattur": 70})
    return out


@lru_cache(maxsize=1)
def _ambiguous() -> set:
    return AMBIGUOUS | {skeleton(a) for a in AMBIGUOUS}


def _is_ambiguous(word: str) -> bool:
    w = _fold(word)
    return not re.search(r"[ऀ-ॿ]", w) and (w in _ambiguous() or skeleton(w) in _ambiguous())


# Marathi joins the fraction or the hundreds to the number: "साडेतीन", "पाचशे", "sadetin", "panchshe"
_JOINED_PLUS = re.compile(r"^(साडे|सव्वा|पावणे|sade|saade|sadhe|savva|sava)(.+)$")
_JOINED_SHE = re.compile(r"^(.+?)(शे|she)$")


def word_value(word: str) -> Optional[float]:
    """The number one word means ("pachchees", "चौतीस", "dedh", "साडेतीन", "पाचशे"), or None."""
    w = _fold(word)
    if w in _ALONE:
        return _ALONE[w]
    v = _one(w)
    if v is not None:
        return float(v)
    m = _JOINED_PLUS.match(w)
    if m and (n := _one(m.group(2))) is not None and _fold(m.group(1)) in _PLUS:
        return n + _PLUS[_fold(m.group(1))]
    m = _JOINED_SHE.match(w)
    if m and (n := _one(m.group(1))) is not None and n < 100:
        return n * 100.0
    return None


def _one(w: str) -> Optional[int]:
    return exact().get(w, table().get(skeleton(w)))


def phrase_value(words: List[str], before_unit: bool) -> Optional[float]:
    """The value of one or two words ("saade teen", "paune do", "das", "dedh"), or None if they are not a number.
    Away from a unit, a word that is also an everyday word or name ("do", "car", "Saha") is not a number."""
    if not words or len(words) > 2:
        return None
    mod = 0.0
    if len(words) == 2:
        if _fold(words[0]) not in _PLUS:
            return None
        mod, words = _PLUS[_fold(words[0])], words[1:]
    w = words[0]
    if not before_unit and _is_ambiguous(w):
        return None
    n = word_value(w)
    return None if n is None else n + mod


def _fmt(x: float) -> str:
    return str(int(x)) if x == int(x) else f"{x:g}"


def replace(text: str, whole: bool = False) -> str:
    """Number words before a unit as figures; with whole=True, also a text that is nothing but a number in words
    ("chauntis", "saade teen"). Everything else stays as written."""
    if not text:
        return text or ""
    if whole:
        toks = text.split()
        if 1 <= len(toks) <= 2 and not re.search(r"\d", text):
            v = phrase_value(toks, before_unit=False)
            if v is not None:
                return _fmt(v)
    parts = re.split(r"(\s+)", text)            # words and the spaces between them, kept as they were
    words = [i for i, p in enumerate(parts) if p and not p.isspace()]
    for n, i in enumerate(words):
        if n + 1 >= len(words) or not _UNIT_RX.match(parts[words[n + 1]].strip(".,;:!?()")):
            continue
        english_unit = _ENGLISH_UNIT.match(parts[words[n + 1]].strip(".,;:!?()")) is not None
        for k in (2, 1):                        # "saade teen lakh" before "teen lakh"
            if n - k + 1 < 0:
                continue
            idx = words[n - k + 1:n + 1]
            # "do years ago" is English: an everyday word is a number only before an Indian unit ("do lakh", "do saal")
            v = phrase_value([parts[j] for j in idx], before_unit=not english_unit)
            if v is not None:
                for j in idx[:-1]:
                    parts[j] = ""
                    if j + 1 < len(parts) and parts[j + 1].isspace():
                        parts[j + 1] = ""
                unit = words[n + 1]
                if _fold(parts[unit].strip(".,;:!?()")) in ("sau", "सौ"):          # "paanch sau" -> 500
                    v *= 100
                    parts[unit] = parts[unit][len(parts[unit].rstrip(".,;:!?()")):]
                    parts[unit - 1] = ""
                parts[idx[-1]] = _fmt(v)
                break
        else:
            if _fold(parts[i]) in ("sava", "savva", "sawa", "सवा", "सव्वा"):     # "sava lakh": 1.25 lakh
                parts[i] = "1.25"
    return "".join(parts)
