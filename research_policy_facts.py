"""Read lenders' own websites for missing eligibility criteria (minimum CIBIL, FOIR, LTV, income, ROI, loan amount,
tenure, age) into PENDING policy facts. Approve them in Admin > Data quality > Policy facts.

    python research_policy_facts.py --lender "AU Small Finance Bank" --loan-type "Home Loan"
    python research_policy_facts.py --gaps 10        # the 10 lender / loan types with most RMs and a known site
    docker compose exec app python research_policy_facts.py --gaps 10    # on the server

Only lenders with a known official domain are searched; the query holds the lender, the loan type and criterion
words, nothing else. One web search and up to three model calls per lender and loan type.
"""
import argparse
import json

from app.core.logging import setup_logging
from app.services import policy_research

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lender")
    ap.add_argument("--loan-type")
    ap.add_argument("--gaps", type=int, help="research this many lender / loan types with missing criteria")
    a = ap.parse_args()
    setup_logging()
    if a.lender and a.loan_type:
        pairs = [{"lender": a.lender, "loan_type": a.loan_type, "criteria": None}]
    elif a.gaps:
        from app.rag import lender_eligibility
        rows = sorted(lender_eligibility.coverage()["lenders"], key=lambda r: -r["rms"])
        pairs = [{"lender": r["lender"], "loan_type": r["loan_type"],
                  "criteria": [c for c, s in r["criteria"].items() if s in ("missing", "expired")]}
                 for r in rows if r["official_site"] and any(s in ("missing", "expired") for s in r["criteria"].values())]
        pairs = pairs[:a.gaps]
    else:
        ap.error("give --lender and --loan-type, or --gaps N")
    for p in pairs:
        r = policy_research.research(p["lender"], p["loan_type"], p["criteria"])
        print(json.dumps({k: r.get(k) for k in ("lender", "loan_type", "status", "added", "error", "pages")}, indent=1,
                         ensure_ascii=False), flush=True)
        if "per day" in str(r.get("error", "")) or "insufficient_quota" in str(r.get("error", "")):
            break
