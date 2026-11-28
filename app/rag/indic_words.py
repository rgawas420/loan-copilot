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


# glossary words that are already English: left alone by english_terms
_ALREADY_ENGLISH = {"salary", "service", "flat", "plot", "bank", "loan", "finance", "doctor", "emi", "cibil",
                    "credit score", "civil score", "documents", "bank statement", "average balance", "cheque bounce",
                    "check bounce", "chek bounce", "balance transfer", "bt", "loan transfer", "top up", "topup",
                    "sanction", "disbursement", "guarantor", "rupees", "lakh", "lac", "crore", "turnover",
                    "co applicant", "processing fee", "lender", "7/12", "na plot", "kampani"}
# Marathi / Hindi endings a word may carry ("pagarachi", "haptyacha", "पगाराचा", "हप्त्याचा")
_LATIN_ENDING = r"(?:a|ala|at|achi|acha|ache|yacha|yachi|yache|chi|cha|che|la|var|avar|madhe|mein|ka|ki|ke)?"
_DEVA_ENDING = r"[ऀ-ॿ]{0,5}"


@lru_cache(maxsize=1)
def _english_rx():
    words = []
    for w, entry in _terms().items():
        if not w or w in _ALREADY_ENGLISH or w == entry["english"].lower():
            continue
        words.append((w, entry["english"]))
    words.sort(key=lambda x: len(x[0]), reverse=True)
    deva = [w for w, _ in words if re.search(r"[ऀ-ॿ]", w)]
    latin = [w for w, _ in words if not re.search(r"[ऀ-ॿ]", w)]
    parts = []
    if deva:
        parts.append(r"(?<![\wऀ-ॿ])(" + "|".join(map(re.escape, deva)) + ")" + _DEVA_ENDING
                     + r"(?![\wऀ-ॿ])")
    if latin:
        short = [w for w in latin if len(w) <= 3]                 # "vay": no endings (names, English words)
        longer = [w for w in latin if len(w) > 3]
        if longer:
            parts.append(r"(?<![\wऀ-ॿ])(" + "|".join(map(re.escape, longer)) + ")" + _LATIN_ENDING + r"\b")
        if short:
            parts.append(r"(?<![\wऀ-ॿ])(" + "|".join(map(re.escape, short)) + r")\b")
        # Marathi changes a final -a before an ending: hapta -> haptyacha, pagar stays (pagarachi above)
        stems = [w[:-1] for w in latin if w.endswith("a") and len(w) >= 5 and " " not in w]
        if stems:
            parts.append(r"(?<![\wऀ-ॿ])(" + "|".join(map(re.escape, stems)) + r")"
                         r"(?:ya|yacha|yachi|yache|yala|yat|yavar|e|echa|echi|ela)\b")
    return re.compile("|".join(parts), re.I) if parts else None, dict(words)


def english_terms(text: str) -> str:
    """The glossary's partner words replaced by the app's English terms ("pagar 85 hazar, hapta 18000" ->
    "salary 85 hazar, EMI 18000"), for routing and the case reader (case_memory). Not for anything shown to the
    partner or sent to the model as their words."""
    rx, english = _english_rx()
    if not text or rx is None:
        return text or ""

    def one(m: re.Match) -> str:
        hit = _key(next(g for g in m.groups() if g))
        return english.get(hit) or english.get(hit + "a") or m.group(0)
    return rx.sub(one, text)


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
