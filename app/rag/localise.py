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
            out.append(rf"(?P<{m.group(1)}>[^\n|]*?)")                # may be empty: the "s" of a plural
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
    # the answers' own catalogue, then the questionnaire's longer phrases (a checklist item in "still to confirm")
    return _apply(_apply(text, _rules(lang)), _ui_rules(lang)[2])


def to_english(text: str) -> str:
    """An answer the app translated, back in the catalogue's English (for code that reads earlier answers)."""
    if not text or not re.search(r"[ऀ-ॿ]|[a-z]{3,}", text):
        return text or ""
    return _apply(text, _reverse())


# ------------------------------------------------------------------ the questionnaire (Stage 4)
QUESTIONS_FILE = STRINGS_FILE.parent / "questions.json"


@lru_cache(maxsize=1)
def questions_catalogue() -> List[dict]:
    """Questionnaire, checklist and intake text (scripts/draft_language_catalogue.py)."""
    try:
        return json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))["strings"]
    except (OSError, ValueError, KeyError):
        return []


def _words(s: str) -> int:
    return len(re.findall(r"[A-Za-z]{2,}", _PLACEHOLDER.sub("", s)))


@lru_cache(maxsize=8)
def _ui_rules(lang: str):
    """(exact, templates, fragments) for lang. Exact: whole strings (a question, an option, a label). Templates: whole
    messages with {p1}-style values. Fragments: pieces of 3+ words (never an option or a short label, which could be
    part of a name: "Bank" in "HDFC Bank"), replaced inside a message built from pieces."""
    exact, templates, fragments = {}, [], []
    for e in questions_catalogue() + catalogue():
        t = e.get(lang)
        if not t or t == e["en"]:
            continue
        if _PLACEHOLDER.search(e["en"]):
            templates.append((re.compile(r"\s*" + _pattern(e["en"]).pattern + r"\s*"), t, e["en"]))
        else:
            exact.setdefault(e["en"].strip(), t)
        if _words(e["en"]) >= 3 and e.get("where") != "option":
            fragments.append((e["en"], t))
    fragments.sort(key=lambda r: len(r[0]), reverse=True)
    return exact, tuple(templates), tuple((_pattern(en), out) for en, out in fragments)


def _template_words(lang: str) -> Dict[str, str]:
    """Admin Hindi / Marathi wording of the customer input templates (QUESTION_TEMPLATES=on), else nothing."""
    try:
        from app.rag.qtemplates import flow
        if not flow.is_on():
            return {}
        return flow.translations().get(lang.split("-")[0], {}) if "-" not in lang else {}
    except Exception:
        return {}


def ui(text: Optional[str], lang: Optional[str]) -> Optional[str]:
    """One piece of questionnaire text in lang: the whole string, a whole message with values, or (a message built
    from pieces) its longer pieces. English when the catalogue has no form for it."""
    if not text or lang not in LANGS:
        return text
    s = text.strip()
    admin = _template_words(lang)                         # the admins' wording for the 9PAISA templates wins
    if s in admin:
        return admin[s]
    exact, templates, fragments = _ui_rules(lang)
    if s in exact:
        return exact[s]
    for rx, out, en in templates:
        m = rx.fullmatch(s)
        if m:
            values = m.groupdict()
            for name in re.findall(r"(?<=[A-Za-z])\{(\w+)\}", en):     # "question{p2}": the English plural "s"
                values[name] = ""
            return _fill(out, values)
    return _apply(text, fragments)


def ui_payload(payload: dict, lang: Optional[str]) -> dict:
    """A questionnaire response (/api/questionnaire/next, /answer) with its text in lang. Keys, option values and the
    partner's answers never change; option_labels / quick_labels carry the shown words beside the values."""
    if not payload or lang not in LANGS:
        return payload
    out = dict(payload)
    q = out.get("question")
    if q:
        q = dict(q)
        for k in ("text", "placeholder", "required_note"):
            if q.get(k):
                q[k] = ui(q[k], lang)
        if q.get("options"):
            q["option_labels"] = [ui(o, lang) for o in q["options"]]
        if q.get("quick"):
            q["quick_labels"] = [ui(o, lang) for o in q["quick"]]
        if isinstance(q.get("checkpoint"), dict) and q["checkpoint"].get("heading"):
            q["checkpoint"] = {**q["checkpoint"],
                               "heading": " · ".join(ui(p, lang) for p in q["checkpoint"]["heading"].split(" · "))}
        out["question"] = q
    if out.get("message"):
        out["message"] = ui(out["message"], lang)
    if isinstance(out.get("summary"), list):
        out["summary"] = [{**s, "label": ui(s.get("label"), lang)} if isinstance(s, dict) else s for s in out["summary"]]
    out["language"] = lang
    return out


@lru_cache(maxsize=1)
def _option_words() -> Dict[str, List[str]]:
    """Every catalogue form of a short label (an option) -> the English labels it translates (several English
    options can share one translation: "New" and "Fresh" are both "नया")."""
    from app.rag.indic_words import _key
    out: Dict[str, List[str]] = {}
    for e in questions_catalogue():
        if _words(e["en"]) > 4:
            continue
        for lang in LANGS:
            if e.get(lang) and e["en"] not in out.setdefault(_key(e[lang]), []):
                out[_key(e[lang])].append(e["en"])
    return out


def option_english(value: str, options: Optional[List[str]] = None) -> Optional[str]:
    """The English option a typed label means ("स्वयंरोजगार व्यवसाय" -> "Self-Employed Business"): among the offered
    options when given; None when none fits, or when two offered options share the label."""
    from app.rag.indic_words import _key
    found = list(_option_words().get(_key(value or ""), []))
    for lang in LANGS:                                      # an admin's template option wording, typed back
        for en, t in _template_words(lang).items():
            if _key(t) == _key(value or "") and en not in found:
                found.append(en)
    if options is not None:
        # the offered option's own spelling: catalogue entries that differ only in capitals ("New car purchase" from
        # the car intake, "New Car Purchase" from the 9PAISA templates) are one option, not two
        flat = {o.lower().replace("-", " "): o for o in options}
        found = list(dict.fromkeys(flat[f.lower().replace("-", " ")] for f in found
                                   if f.lower().replace("-", " ") in flat))
    return found[0] if len(found) == 1 else None


def missing(lang: str) -> List[str]:
    """English strings with no translation in lang (for the catalogue check and the review sheet)."""
    return [e["en"] for e in catalogue() if not e.get(lang)]
