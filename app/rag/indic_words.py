"""Short answers and loan words as Hindi and Marathi partners write them (MULTILINGUAL_PROMPT.md, Stage 1).

answer_kind("हो") -> "yes", answer_kind("माहित नाही") -> "dont_know", answer_kind("check nahi kela") -> "not_checked".
Used by the questionnaire's option matching (questionnaire.match_option), eligibility.unknown_answer and voice
read-back, so every place that reads a yes / no / don't know reads the same words.

The loan glossary (app/assets/language/glossary.json) maps the words partners use to the app's terms ("pagar" ->
salary, "hapta" -> EMI). It is a DRAFT until reviewed (decision 2 of MULTILINGUAL_AUDIT.md): status "draft" entries are
used only to recognise language and routes, never to fill in a case value on their own."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

GLOSSARY_FILE = Path(__file__).resolve().parent.parent / "assets" / "language" / "glossary.json"

_ANSWERS = {
    "yes": ["y", "yes", "yeah", "yep", "haan", "haa", "han", "ha", "ho", "hoy", "hoye", "ji", "haan ji", "ji haan",
            "haanji", "barobar", "barobar aahe", "sahi", "sahi hai", "true", "available", "हो", "होय", "हां", "हाँ",
            "हा", "जी", "हां जी", "हाँ जी", "जी हां", "जी हाँ", "बरोबर", "बरोबर आहे", "सही", "सही है"],
    "no": ["n", "no", "nope", "nahi", "nahin", "nai", "na", "nako", "nahi hai", "nahi ahe", "nahi aahe", "false",
           "none", "nil", "नाही", "नहीं", "नही", "ना", "नको", "नहीं है", "नाही आहे", "नाहीये"],
    "dont_know": ["dk", "dont know", "do not know", "not sure", "unknown", "not known", "maybe", "pata nahi",
                  "pata nahin", "nahi pata", "maloom nahi", "malum nahi", "malum nahin", "mahit nahi", "mahiti nahi",
                  "mahit nai", "thauk nahi", "thaauk nahi", "kalpana nahi", "पता नहीं", "नहीं पता", "मालूम नहीं",
                  "माहित नाही", "माहीत नाही", "माहिती नाही", "ठाऊक नाही", "कल्पना नाही"],
    "not_checked": ["not checked", "not check", "check nahi", "check nahi kela", "check nahi kiya", "check nahi kiya hai",
                    "abhi check nahi kiya", "ajun check nahi kela", "pahila nahi", "dekha nahi", "चेक नाही केला",
                    "चेक नहीं किया", "तपासले नाही", "पाहिले नाही", "देखा नहीं"],
}


def _key(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").lower()
    t = re.sub(r"[^\w\sऀ-ॿ']", " ", t).replace("'", "")
    return re.sub(r"\s+", " ", t).strip().rstrip("।").strip()


_INDEX = {_key(w): kind for kind, words in _ANSWERS.items() for w in words}


def answer_kind(text: str) -> Optional[str]:
    """"yes", "no", "dont_know", "not_checked" for a short answer in any of the five forms, or None."""
    return _INDEX.get(_key(text))


def words(kind: str) -> List[str]:
    return [_key(w) for w in _ANSWERS[kind]]


@lru_cache(maxsize=1)
def glossary() -> List[dict]:
    """[{term, field, value, english, languages, status}] from the glossary file ([] when missing)."""
    try:
        return json.loads(GLOSSARY_FILE.read_text(encoding="utf-8"))["terms"]
    except (OSError, ValueError, KeyError):
        return []


@lru_cache(maxsize=1)
def _terms() -> Dict[str, dict]:
    out = {}
    for entry in glossary():
        for w in entry.get("words", []):
            out[_key(w)] = entry
    return out


def term(word: str) -> Optional[dict]:
    """The glossary entry for one word or phrase ("pagar", "हप्ता"), or None."""
    return _terms().get(_key(word))


def find_terms(text: str) -> List[dict]:
    """Glossary entries named in a text (longest phrase first, each entry once)."""
    t = " " + _key(text) + " "
    found, seen = [], set()
    for w in sorted(_terms(), key=len, reverse=True):
        if f" {w} " in t and _terms()[w]["english"] not in seen:
            found.append(_terms()[w])
            seen.add(_terms()[w]["english"])
            t = t.replace(f" {w} ", " ")
    return found
