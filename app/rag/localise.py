"""Answers the app writes itself (no model) in the partner's language (MULTILINGUAL_PROMPT.md, Stage 3).

localise(text, "mr") replaces the catalogue's English phrases and templates (app/assets/language/strings.json) with
their Marathi form. {name} parts of a template keep the value exactly as written, so names, figures, codes and
citations never change. Text the catalogue does not know stays English: a missing translation is visible, never
guessed.

to_english(text) does the reverse for every language, for code that reads an earlier answer back (the follow-up
reader looks for the "Customer Profile" table and the bankers table): a translated answer reads exactly like the
English one."""
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

STRINGS_FILE = Path(__file__).resolve().parent.parent / "assets" / "language" / "strings.json"
LANGS = ("hi", "hi-latn", "mr", "mr-latn")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_NUMBERS = {"n", "total", "met"}


@lru_cache(maxsize=1)
def catalogue() -> List[dict]:
    try:
        return json.loads(STRINGS_FILE.read_text(encoding="utf-8"))["strings"]
    except (OSError, ValueError, KeyError):
        return []


def _pattern(template: str) -> re.Pattern:
    """A template as a regex: literal text exactly, each {name} any text on the same line (shortest first), word
    boundaries where the template starts or ends with a letter."""
    out, pos = [], 0
    for m in _PLACEHOLDER.finditer(template):
        out.append(re.escape(template[pos:m.start()]))
        if m.group(1) in _NUMBERS:                                 # counts: digits only
            out.append(rf"(?P<{m.group(1)}>\d[\d,]*)")
        else:
            out.append(rf"(?P<{m.group(1)}>[^\n|]+?)")
        pos = m.end()
    out.append(re.escape(template[pos:]))
    body = "".join(out)
    if re.match(r"\w", template):
        body = r"(?<![\wऀ-ॿ])" + body
    if re.search(r"\w$", template) and not template.endswith("}"):
        body += r"(?![\wऀ-ॿ])"
    return re.compile(body)


def _fill(template: str, values: Dict[str, str]) -> str:
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template)


@lru_cache(maxsize=8)
def _rules(lang: str) -> Tuple[Tuple[re.Pattern, str], ...]:
    rules = [(e["en"], e[lang]) for e in catalogue() if e.get(lang) and e[lang] != e["en"]]
    rules.sort(key=lambda r: len(r[0]), reverse=True)            # longest first: "Property Location" before "Location"
    return tuple((_pattern(en), out) for en, out in rules)


@lru_cache(maxsize=1)
def _reverse() -> Tuple[Tuple[re.Pattern, str], ...]:
    rules = [(e[lang], e["en"]) for e in catalogue() for lang in LANGS if e.get(lang) and e[lang] != e["en"]]
    rules = list(dict.fromkeys(rules))
    rules.sort(key=lambda r: len(r[0]), reverse=True)
    return tuple((_pattern(src), en) for src, en in rules)


def _apply(text: str, rules) -> str:
    for rx, out in rules:
        text = rx.sub(lambda m: _fill(out, m.groupdict()), text)
    return text


def localise(text: str, lang: Optional[str]) -> str:
    """The app's own answer text in lang ("hi", "hi-latn", "mr", "mr-latn"); English (None) is returned as is."""
    if not text or lang not in LANGS:
        return text or ""
    return _apply(text, _rules(lang))


def to_english(text: str) -> str:
    """An answer the app translated, back in the catalogue's English (for code that reads earlier answers)."""
    if not text or not re.search(r"[ऀ-ॿ]|[a-z]{3,}", text):
        return text or ""
    return _apply(text, _reverse())


def missing(lang: str) -> List[str]:
    """English strings with no translation in lang (for the catalogue check and the review sheet)."""
    return [e["en"] for e in catalogue() if not e.get(lang)]
