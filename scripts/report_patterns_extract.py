"""Stage 1 of REPORT_PATTERNS_PROMPT.md: split the example-case PDF into records, redact them, prove the redaction.

    python scripts/report_patterns_extract.py [--pdf PATH]

Writes, all under var/report_patterns/ (git-ignored, never read by the knowledge base, vectors or Document Chat):
    cases.jsonl      raw records (personal details still in them: private)
    denylist.json    the names and places removed (private)
    redacted.jsonl   what later stages may read

Prints counts only, never case text. Exits 1 when any redacted record still holds a phone number, PAN, email,
workbook or row reference, web address, or a name from the deny list.
"""
import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import report_cases as rc            # noqa: E402
from app.services import report_redact as rr           # noqa: E402


def _write_jsonl(path: Path, rows):
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _rm_names():
    """Banker names from the app's RM list (structured package contacts), so a banker the answers name without a
    phone number is still removed. Empty when the package is not on this machine."""
    import csv
    from app.services import structured_package
    path = structured_package.data_dir() / "contacts.csv"
    if not path.is_file():
        print("RM list not found: banker names are found from the cases alone")
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return [row.get("name") or "" for row in csv.DictReader(f)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pdf", type=Path, default=rc.SOURCE_PDF)
    args = ap.parse_args(argv)
    if not args.pdf.is_file():
        print(f"not found: {args.pdf}")
        return 2
    rc.STORE.mkdir(parents=True, exist_ok=True)

    records = rc.parse(args.pdf)
    nos = sorted(r["no"] for r in records)
    if nos != list(range(1, rc.TOTAL + 1)):
        print(f"expected cases 1-{rc.TOTAL}, found {len(nos)}: check the PDF")
        return 1
    _write_jsonl(rc.RAW, records)

    deny = rr.build_denylist(records, _rm_names())
    rc.DENY.write_text(json.dumps(deny, ensure_ascii=False, indent=1), encoding="utf-8")
    red = rr.Redactor(deny)
    redacted = [red.record(r) for r in records]
    _write_jsonl(rc.REDACTED, redacted)

    bad = {}
    for r in redacted:
        found = sorted({x for t in rc.text_of(r) for x in rr.leaks(t, deny)})
        if found:
            bad[r["no"]] = found
    kinds = collections.Counter(b["kind"] for r in redacted for b in r["blocks"])
    removed = sum(1 for r in redacted for b in r["blocks"] if b.get("removed"))
    slots = collections.Counter()
    for r in redacted:
        for t in rc.text_of(r):
            for s in ("PHONE", "EMAIL", "PERSON", "PARTNER", "BUSINESS", "EMPLOYER", "PLACE", "UM_CODE", "PAYOUT",
                      "SOURCE_REF", "WEB", "ACCOUNT", "PAN", "AADHAAR"):
                slots[s] += t.count(f"[{s}]")
    print(f"cases: {len(records)}  split: {dict(collections.Counter(r['split'] for r in records))}")
    print(f"blocks: {dict(kinds)}  contact/code/payout tables dropped: {removed}")
    print(f"deny list: { {k: len(v) for k, v in deny.items()} }")
    print(f"slots: {dict(slots)}")
    print(f"written: {rc.RAW.name}, {rc.DENY.name}, {rc.REDACTED.name} in {rc.STORE}")
    if bad:
        print(f"LEAKS in {len(bad)} cases: {bad}")
        return 1
    print("leak check: none found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
