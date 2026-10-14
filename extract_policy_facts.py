"""Extract policy facts (ROI, fees, LTV, FOIR, minimum CIBIL, amounts, tenure, age, income) from the knowledge
base's rate sheets, eligibility notes and policies. Facts are added as PENDING: approve them in
Admin > Data quality > Policy facts, checking each against its quote and the source image.

    python extract_policy_facts.py                      # every document not yet extracted (or changed since)
    python extract_policy_facts.py --limit 5            # the first 5 (try it out)
    python extract_policy_facts.py --path "HL-LAP policies.xlsx" --force
    docker compose exec app python extract_policy_facts.py    # on the server

One fast-model call per document (more for long ones). On a rate limit it waits and retries.
"""
import argparse
import json

from app.core.logging import setup_logging
from app.services import fact_extraction

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--path", action="append", help="only this document (as listed in the knowledge base); repeatable")
    ap.add_argument("--limit", type=int, help="at most this many documents")
    ap.add_argument("--force", action="store_true", help="extract again even if the document was done before")
    a = ap.parse_args()
    setup_logging()
    paths = a.path
    if a.limit and not paths:
        paths = [d["path"] for d in fact_extraction.documents()][:a.limit]
    report = fact_extraction.extract(paths, force=a.force, progress=lambda p: print("extracting", p, flush=True))
    for f in report.pop("files"):
        print(f"{f['added']:3d} added  {f['path']}" + (f"  rejected: {f['rejected']}" if f["rejected"] else "")
              + (f"  ERROR: {f['error']}" if f["error"] else ""))
    print(json.dumps(report, indent=1))
