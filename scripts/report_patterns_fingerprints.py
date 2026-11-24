"""Build app/report_patterns/fingerprints.bin: keyed 6-byte hashes of every 12-word run of the 107 example answers
(REPORT_PATTERNS_PROMPT.md, Stage 5). The copying check (app/rag/report_guards.py) reads it; no text from the
examples is written. Reads the private case store var/report_patterns/cases.jsonl (scripts/report_patterns_extract.py).

    python scripts/report_patterns_fingerprints.py

Run it again after a new PDF goes through the extract step. Each answer block is hashed on its own, so a run never
spans two blocks."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import BASE_DIR  # noqa: E402
from app.rag import report_guards as g  # noqa: E402

CASES = BASE_DIR / "var" / "report_patterns" / "cases.jsonl"


def blocks(record: dict):
    for b in record["blocks"]:
        if b["kind"] == "table":
            yield " ".join(b.get("header") or [])
            yield " ".join(b.get("cells") or [])
        else:
            yield b.get("text") or ""


def main() -> int:
    if not CASES.exists():
        print(f"{CASES} not found: run scripts/report_patterns_extract.py first")
        return 1
    records = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    n = g.build_fingerprints(t for r in records for t in blocks(r))
    print(f"{len(records)} answers, {n} runs of {g.RUN_WORDS} words -> {g.FINGERPRINTS} "
          f"({g.FINGERPRINTS.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
