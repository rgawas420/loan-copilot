"""Import the owner's ChatGPT export (see app/services/chat_history.py). Never touches the knowledge base.

    python import_chat_history.py import                       # copy the export into var/chat_history.db (+ report)
    python import_chat_history.py questions                    # draft golden candidates (private yaml under data/)
    python import_chat_history.py flyers                       # list the pasted lender flyers found (no model calls)
    python import_chat_history.py facts --provider openai      # flyers -> PENDING policy facts (model calls)
    python import_chat_history.py facts --limit 5              # try a few first

Adding a newer export: put its files in the same folder (or pass --folder) and run "import" again; changed
conversations are replaced, unchanged ones skipped. "facts" only reads flyers it has not read before.
"""
import argparse
import json
from pathlib import Path

from app.core.config import BASE_DIR
from app.core.logging import setup_logging
from app.services import chat_history

def _folder() -> Path:
    return chat_history.history_dir()


def _derived(folder: Path) -> Path:
    return folder / "derived"


def _llm(provider: str):
    from app.rag import llm
    from app.services import fact_extraction
    if provider == "default":
        return fact_extraction._model()
    return llm._model("fast", provider, fact_extraction.MAX_TOKENS)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["import", "questions", "flyers", "facts"])
    ap.add_argument("--folder", type=Path, default=_folder())
    ap.add_argument("--provider", choices=["default", "openai", "groq"], default="default",
                    help="model provider for 'facts' (default: LLM_PROVIDER)")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--force", action="store_true", help="'facts': read flyers again")
    a = ap.parse_args()
    setup_logging()
    if a.step == "import":
        r = chat_history.import_export(a.folder)
        derived = _derived(a.folder)
        derived.mkdir(parents=True, exist_ok=True)
        (derived / "import_report.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(r, indent=1, ensure_ascii=False))
    elif a.step == "questions":
        cases = chat_history.question_candidates()
        n = chat_history.write_candidates(_derived(a.folder) / "golden_candidates_chat.yaml", cases)
        cats = {}
        for c in cases:
            cats[c["category"]] = cats.get(c["category"], 0) + 1
        print(f"{n} candidate questions -> {_derived(a.folder) / 'golden_candidates_chat.yaml'}")
        print(json.dumps(dict(sorted(cats.items(), key=lambda x: -x[1])), indent=1))
    elif a.step == "flyers":
        fl = chat_history.flyers()
        for f in fl:
            print(f"{f['date']}  x{f['copies']}  {f['title'][:50]:50}  {f['text'][:70]!r}")
        print(f"\n{len(fl)} distinct pasted flyers")
    else:
        llm = _llm(a.provider)
        if llm is None:
            raise SystemExit(f"No API key for provider '{a.provider}'.")
        r = chat_history.extract_flyer_facts(llm, limit=a.limit, force=a.force, progress=lambda s: print("..", s, flush=True))
        print(json.dumps(r, indent=1, ensure_ascii=False))
