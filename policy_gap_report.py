"""The policy-data gap report for the credit team: for each lender with RMs and each loan type, whether its rules are
loaded and which eligibility criteria (minimum CIBIL, FOIR, LTV, income, ROI, loan amount, tenure, age) the policy
facts give: verified, partial, pending approval, expired or missing. Reads the database only; changes nothing.

    python policy_gap_report.py                          # summary, plus var/policy_gaps.csv
    python policy_gap_report.py --min-rms 3 --out gaps.csv
    docker compose exec app python policy_gap_report.py  # on the server
"""
import argparse
from pathlib import Path

from app.core.config import BASE_DIR
from app.rag import lender_eligibility
from app.services import policy_gaps

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--min-rms", type=int, default=1, help="only lenders with at least this many RMs for the loan type")
    ap.add_argument("--out", default=str(BASE_DIR / "var" / "policy_gaps.csv"), help="where to write the CSV")
    a = ap.parse_args()
    cov = lender_eligibility.coverage(max(1, a.min_rms))
    rows = cov["lenders"]
    Path(a.out).write_text(policy_gaps.to_csv(rows), encoding="utf-8-sig")
    print(f"{len(rows)} lender / loan type pairs, {cov['programs_loaded']} lender programs loaded")
    print(f"{'criterion':<22}" + "".join(f"{s:>10}" for s in policy_gaps.STATES))
    for c, counts in cov["criteria_totals"].items():
        print(f"{c:<22}" + "".join(f"{counts[s]:>10}" for s in policy_gaps.STATES))
    print(f"\nWritten to {a.out}")
