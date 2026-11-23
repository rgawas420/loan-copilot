"""Stage 2 of REPORT_PATTERNS_PROMPT.md: what the example cases do, per loan family and issue module, by code.

    python scripts/report_patterns_stats.py

Reads var/report_patterns/redacted.jsonl (build split only) and writes var/report_patterns/stats.json. Prints a
summary of counts, never case text."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import report_cases as rc               # noqa: E402
from app.services import report_patterns_build as rb      # noqa: E402

OUT = rc.STORE / "stats.json"


def load():
    if not rc.REDACTED.is_file():
        raise SystemExit("run scripts/report_patterns_extract.py first")
    return [json.loads(line) for line in rc.REDACTED.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> int:
    records = load()
    stats = {"families": rb.by_family(records), "modules": rb.by_module(records)}
    OUT.write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    for kind, groups in stats.items():
        print(kind.upper())
        for k, s in groups.items():
            top = lambda d, n=6: ", ".join(f"{a} {b:.0%}" for a, b in list(d.items())[:n])
            print(f"  {k}: {s['cases']} cases, median {s.get('median_tokens', 0)} tokens")
            if s["cases"]:
                print(f"    order: {' > '.join(s['typical_order'])}")
                print(f"    sections: {top(s['sections_share'], 8)}")
                print(f"    calcs: {top(s['calcs_share'], 9)}")
                if kind == "families":
                    print(f"    modules: {top(s['modules_share'], 8)}")
    print(f"written: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
