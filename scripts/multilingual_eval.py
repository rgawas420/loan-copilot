"""Multilingual evaluation (MULTILINGUAL_PROMPT.md Stage 8): per-language accuracy for detection, case details,
figures and lenders, on app/assets/language/eval_set.json.

Every message is written five ways (en, hi, hi-latn, mr, mr-latn). The English form is the reference: each other
form must be detected as its own language, and give the same case details, the same figures and the same named
lenders as English.

    venv\\Scripts\\python.exe scripts\\multilingual_eval.py            local code only: no model, no cost
    venv\\Scripts\\python.exe scripts\\multilingual_eval.py --model    also the real translation step (fast model,
                                                                     one call per non-English form, 56 today; ask the
                                                                     owner first)
    ... --json out.json                                              the results as JSON as well

Local mode reads the partner's own words directly (number words, Devanagari digits, glossary). --model reads them as
the chat does: translated to English (app/rag/language.to_english), then read, keeping only figures that are in the
partner's own words (app/rag/indic_numbers.traceable). It never touches the golden tests.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SET = ROOT / "app" / "assets" / "language" / "eval_set.json"
LANGS = ("en", "hi", "hi-latn", "mr", "mr-latn")
CHECKS = ("detection", "details", "figures", "lenders")


def load(path: Path = SET) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    for group in ("cases", "questions"):
        for item in data[group]:
            missing = [l for l in LANGS if not (item.get(l) or "").strip()]
            if missing:
                raise ValueError(f"{group} {item['id']}: no {', '.join(missing)} form")
    return data


def _read(text: str, english: str = ""):
    """(details without figures, figures) as the app keeps them. english: the translation the chat reads from."""
    from app.rag import case_memory
    from app.rag.indic_numbers import traceable
    facts, amounts = case_memory.read(english or text)
    if english:                                   # the chat keeps only figures the partner's own words state
        for k in [k for k, v in amounts.items() if not traceable(v, text)]:
            facts.pop(k, None)
            amounts.pop(k, None)
    details = {k: v for k, v in facts.items() if k not in amounts}
    return details, amounts


def _lenders(text: str, english: str = "") -> list:
    from app.rag import entities
    return sorted(set(entities.find_banks(text)) | set(entities.find_banks(english) if english else ()))


def evaluate(data: dict, model: bool = False, translate=None) -> dict:
    """{"by_language": {lang: {check: [passed, total]}}, "misses": [...], "mode": ...}. translate: text -> English
    (default: the app's own, when model=True)."""
    from app.rag import language
    if model and translate is None:
        translate = language.to_english
    score = {l: {c: [0, 0] for c in CHECKS} for l in LANGS}
    misses = []

    def check(lang, name, ok, item, got=None, want=None):
        score[lang][name][1] += 1
        if ok:
            score[lang][name][0] += 1
        else:
            misses.append({"id": item["id"], "language": lang, "check": name, "text": item[lang],
                           "got": got, "want": want})

    for group in ("cases", "questions"):
        for item in data[group]:
            ref_details, ref_figures = _read(item["en"])
            ref_lenders = _lenders(item["en"])
            for lang in LANGS:
                text = item[lang]
                detected = language.detect(text) or "en"
                check(lang, "detection", detected == lang, item, detected, lang)
                english = translate(text) if (model and lang != "en") else ""
                if group == "cases":
                    details, figures = _read(text, english)
                    check(lang, "details", details == ref_details, item, details, ref_details)
                    check(lang, "figures", figures == ref_figures, item, figures, ref_figures)
                lenders = _lenders(text, english)
                check(lang, "lenders", lenders == ref_lenders, item, lenders, ref_lenders)
    return {"mode": "model" if model else "local", "by_language": score, "misses": misses}


def report(result: dict) -> str:
    lines = [f"Multilingual evaluation ({result['mode']})", "",
             f"{'language':<10}" + "".join(f"{c:>14}" for c in CHECKS)]
    for lang, checks in result["by_language"].items():
        lines.append(f"{lang:<10}" + "".join(f"{f'{p}/{t}':>14}" for p, t in checks.values()))
    if result["misses"]:
        lines += ["", f"Misses ({len(result['misses'])}):"]
        for m in result["misses"]:
            lines.append(f"  [{m['language']}] {m['id']} {m['check']}: got {m['got']} want {m['want']}")
            lines.append(f"      {m['text']}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", action="store_true", help="include the real translation step (costs; ask first)")
    ap.add_argument("--json", help="also write the results to this JSON file")
    args = ap.parse_args(argv)
    result = evaluate(load(), model=args.model)
    out = report(result)
    sys.stdout.buffer.write((out + "\n").encode("utf-8"))
    if args.json:
        Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
