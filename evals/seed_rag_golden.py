"""Load golden cases into the golden tests (Admin > RAG quality).

    python -m evals.seed_rag_golden                               # evals/rag_golden_seed.yaml
    python -m evals.seed_rag_golden --file evals/rag_golden_v2.yaml
    python -m evals.seed_rag_golden --file evals/rag_golden_v2.yaml --dry   # only list what would be added

A case already there (same question and same history) is skipped. A case marked pending_review is added inactive:
it shows in the admin list for a person to confirm, and does not run until it is switched on.

The golden tests then run from the admin console, or automatically when the configuration or documents change
(RAG_EVAL_AUTORUN). Each run calls the real LLM once per case and once per earlier message of a follow-up case
(more when an answer is corrected), plus the judge.
"""
import sys
from pathlib import Path

import yaml

SEED = Path(__file__).with_name("rag_golden_seed.yaml")


def load(path: Path = SEED) -> list:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["cases"]


def _history(c: dict) -> str:
    h = c.get("history") or ""
    return "\n".join(x.strip() for x in h if str(x).strip()) if isinstance(h, list) else str(h).strip()


def _key(question: str, history: str) -> tuple:
    return (question or "").strip().lower(), (history or "").strip().lower()


def seed(dry: bool = False, path: Path = SEED) -> list:
    from app.services import rag_debug
    rag_debug.init_db()
    have = {_key(g["question"], g.get("history") or "") for g in rag_debug.golden_list()}
    added = []
    for c in load(path):
        history = _history(c)
        if _key(c["question"], history) in have:
            continue
        cat = c.get("category") or ""
        item = {"question": c["question"], "expected_answer": c.get("expected_answer") or "",
                "expected_document": c.get("expected_document") or "", "loan_type": c.get("loan_type") or "",
                "notes": f"seed: {cat}" + (f" | {c['notes']}" if c.get("notes") else ""), "category": cat,
                "reference_answer": c.get("reference_answer") or "", "history": history,
                "active": 0 if c.get("pending_review") else 1}
        if not dry:
            rag_debug.golden_save(item)
        added.append(item)
    return added


def main():
    dry = "--dry" in sys.argv
    path = Path(sys.argv[sys.argv.index("--file") + 1]) if "--file" in sys.argv else SEED
    added = seed(dry, path)
    for a in added:
        print(f"{'would add' if dry else 'added'}  [{a['category']}]{'' if a['active'] else ' (inactive: pending review)'}"
              f" {a['question'][:90]}")
    print(f"\n{len(added)} case(s) {'to add' if dry else 'added'}; {len(load(path)) - len(added)} already present.")


if __name__ == "__main__":
    main()
