"""Draft the Hindi / Marathi text of the questionnaire, the checklist and the intakes (MULTILINGUAL_PROMPT.md Stage 4).

  python scripts/draft_language_catalogue.py --collect      list the English strings found (no model call)
  python scripts/draft_language_catalogue.py --draft        draft the missing translations with the app's fast model
  python scripts/draft_language_catalogue.py --review out.csv   the review sheet (en, hi, hi-latn, mr, mr-latn, status)
  python scripts/draft_language_catalogue.py --apply in.csv     take a reviewed sheet back (status column: approved)

Strings are read from the modules' source: every question, option, placeholder, heading and message the partner can
see. An f-string becomes a template ("{a} looks {b} for a {c} ..."): its values are kept exactly as written when the
text is shown (app/rag/localise.py). Every draft line is checked in code: the same {placeholders}, the same digits,
Devanagari for "hi" / "mr", English letters for "hi-latn" / "mr-latn". A line that fails is left out (English shows).
Output: app/assets/language/questions.json, every entry status "draft" until reviewed (MULTILINGUAL_AUDIT.md
decision 2). Only the app's own text is sent to the model, never a customer's details."""
import argparse
import ast
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "app" / "assets" / "language" / "questions.json"
MODULES = ["app/rag/questionnaire.py", "app/rag/car_intake.py", "app/rag/business_intake.py",
           "app/rag/category_flow.py", "app/rag/checklist_flow.py", "app/rag/question_spec.py",
           "app/rag/checklist.py",
           "app/rag/qtemplates/seed.py", "app/api/qtemplates_form.py"]   # the 9PAISA templates (CUSTOMER_TEMPLATES)
LANGS = ("hi", "hi-latn", "mr", "mr-latn")
DEVA = re.compile(r"[ऀ-ॿ]")
# not partner-facing: log lines, keys, regexes, file names
_SKIP = re.compile(r"^[a-z_0-9]+$|^(?!\{p\d)\W|\\[dswb]|%s|^https?:|\.py\b|\(\?|log\.|^[A-Z_]{3,}$")


def _template(node) -> str:
    """An f-string as a template: each {expression} becomes {p1}, {p2} ..."""
    out, n = [], 0
    for v in node.values:
        if isinstance(v, ast.Constant):
            out.append(str(v.value).replace("{", "{{").replace("}", "}}"))
        else:
            n += 1
            out.append("{p%d}" % n)
    return "".join(out).replace("{{", "{").replace("}}", "}")


def collect() -> list:
    found = {}
    for mod in MODULES:
        tree = ast.parse((ROOT / mod).read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for node in ast.walk(tree):
            if id(node) in docs:
                continue
            if isinstance(node, ast.JoinedStr):
                s = _template(node)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                s = node.value
            else:
                continue
            s = s.strip()
            words = re.findall(r"[A-Za-z]{2,}", re.sub(r"\{p\d+\}", "", s))
            if len(words) < 2 or len(s) > 400 or _SKIP.search(s) or "|" in s or s in _KEEP_ENGLISH:
                continue
            if s[0].islower() and len(words) < 4 and not s.startswith("e.g."):    # alias words, internal values
                continue
            found.setdefault(s, mod)
    # option labels are short (one or two words): take them from the question objects too
    from app.rag import business_intake as bi, car_intake, questionnaire as qn
    for q in list(qn.ALL_QUESTIONS) + list(bi.ALL_QUESTIONS) + list(getattr(car_intake, "FLOW", [])):
        for o in q.options or []:
            if re.search(r"[A-Za-z]", o) and o not in _KEEP_ENGLISH:
                found.setdefault(o, "option")
    return [{"en": s, "where": w} for s, w in found.items() if s not in _KEEP_ENGLISH]


# product names stay English everywhere (as in answers)
from app.rag.questionnaire import LOAN_TYPES as _LT  # noqa: E402
_KEEP_ENGLISH = set(_LT) | {"Car Loan", "New Car", "Used Car", "LAP", "LRD", "CGTMSE"}


_NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
                 "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "twenty": "20", "thirty": "30"}


def _digits(s: str) -> list:
    """The figures of a text, counting English number words ("six months" = 6) as their digits."""
    s = re.sub(r"\{\w+\}", "", s)
    return sorted(re.findall(r"\d+", s) + [_NUMBER_WORDS[w.lower()] for w in re.findall(r"[A-Za-z]+", s)
                                            if w.lower() in _NUMBER_WORDS])


def clean_latin(text: str) -> str:
    """English-letter forms without diacritics ("mahīne" -> "mahine"): partners type plain letters."""
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def _check(en: str, lang: str, text: str) -> bool:
    if not text or not text.strip():
        return False
    if set(re.findall(r"\{\w+\}", en)) != set(re.findall(r"\{\w+\}", text)):
        return False
    have = re.findall(r"\d+", re.sub(r"\{\w+\}", "", text))
    if not set(have) <= set(_digits(en)) or not set(re.findall(r"\d+", re.sub(r"\{\w+\}", "", en))) <= set(have):
        return False                                       # no figure invented, none lost
    if lang in ("hi", "mr"):
        if re.search(r"्(?=[\s.,;:!?)\"'।]|$)|य़|य़", text):     # broken Devanagari ("प्रय़्")
            return False
        return bool(DEVA.search(text)) or not re.search(r"[A-Za-z]{3,}", re.sub(r"\{\w+\}", "", en))
    return not DEVA.search(text) and not re.search(r"[^\x00-\x7F₹–—’‘“”…·]", text)


PROMPT = """Translate these short texts from an Indian loan app's questionnaire for loan partners (DSAs) into four forms:
"hi" Hindi in Devanagari, "hi-latn" Hinglish (Hindi in English letters), "mr" Marathi in Devanagari, "mr-latn" Marathi
in English letters. Use everyday words partners use; keep loan terms in English (EMI, CIBIL, ROI, LTV, FOIR, ITR, GST,
PAN, KYC, OD, CC, RERA, Udyam, CGTMSE, NBFC, RM, LAP), bank and product names, codes and units (lakh, crore, ₹, %).
Keep every {p1}-style placeholder exactly once, unchanged. Keep every digit as written (0-9). Short option labels
stay short. Return ONLY a JSON object: {"items": [{"i": <number>, "hi": "...", "hi-latn": "...", "mr": "...",
"mr-latn": "..."}]} with one item per text.

TEXTS:
"""


def draft(batch: int = 30):
    from app.rag.llm import get_llm
    from app.rag.metering import purpose
    llm = get_llm("fast")
    if llm is None:
        sys.exit("No model configured")
    current = {e["en"]: e for e in (json.loads(OUT.read_text(encoding="utf-8"))["strings"] if OUT.exists() else [])}
    todo = [e for e in collect() if not all(current.get(e["en"], {}).get(l) for l in LANGS)]
    print(f"{len(todo)} strings to draft")
    for start in range(0, len(todo), batch):
        part = todo[start:start + batch]
        text = "\n".join(f"{i}. {json.dumps(e['en'], ensure_ascii=False)}" for i, e in enumerate(part))
        try:
            with purpose("catalogue_draft"):
                raw = llm.invoke(PROMPT + text).content
            items = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])["items"]
        except Exception as e:                                  # one failed batch: the rest go on
            print(f"batch {start}: {e}")
            continue
        for it in items:
            try:
                e = part[int(it["i"])]
            except (KeyError, ValueError, IndexError):
                continue
            entry = current.setdefault(e["en"], {"en": e["en"], "where": e["where"], "status": "draft"})
            for lang in LANGS:
                value = (it.get(lang) or "").strip()
                value = clean_latin(value) if lang.endswith("-latn") else value
                if not entry.get(lang) and _check(e["en"], lang, value):
                    entry[lang] = value
        _save(current)
        print(f"{min(start + batch, len(todo))}/{len(todo)}")


def _save(current: dict):
    data = {"about": "Questionnaire, checklist and intake text in Hindi and Marathi (app/rag/localise.py). Drafted "
                     "by the app's fast model with scripts/draft_language_catalogue.py and checked in code "
                     "(placeholders, digits, script); every entry is 'draft' until reviewed (MULTILINGUAL_AUDIT.md "
                     "decision 2). A missing form shows English.",
            "strings": sorted(current.values(), key=lambda e: e["en"].lower())}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def review(path: str):
    rows = json.loads(OUT.read_text(encoding="utf-8"))["strings"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["en", *LANGS, "status", "where"])
        for e in rows:
            w.writerow([e["en"], *(e.get(l, "") for l in LANGS), e.get("status", "draft"), e.get("where", "")])
    print(f"{len(rows)} rows -> {path}")


def apply(path: str):
    current = {e["en"]: e for e in json.loads(OUT.read_text(encoding="utf-8"))["strings"]}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            e = current.get(row["en"])
            if not e:
                continue
            for lang in LANGS:
                if row.get(lang) and _check(row["en"], lang, row[lang]):
                    e[lang] = row[lang].strip()
            if row.get("status") in ("draft", "approved"):
                e["status"] = row["status"]
    _save(current)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--review")
    ap.add_argument("--apply")
    a = ap.parse_args()
    if a.collect:
        rows = collect()
        print(len(rows), "strings")
        for r in rows[:40]:
            print("-", r["en"][:120])
    if a.draft:
        draft()
    if a.review:
        review(a.review)
    if a.apply:
        apply(a.apply)
