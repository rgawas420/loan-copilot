"""Check the decision card against the partner case test set (evals/partner_cases.yaml). No AI model is called.

    python scripts/partner_cases_check.py             # amount, what to clear first, missing details (seconds)
    python scripts/partner_cases_check.py --bankers   # also lenders and RMs from the local RM lists (slow first load)
    python scripts/partner_cases_check.py --show      # print every card's main lines

Exit code 1 when a case fails. See PARTNER_ANSWERS_PLAN.md, Stage 6.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals" / "partner_cases.yaml"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load(path: Path = CASES) -> List[dict]:
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = data["cases"]
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case id in " + str(path))
    return cases


def profile_of(case: dict):
    from app.rag import profile as P
    fields = {k: str(v) for k, v in case["fields"].items()}
    p = P.Profile(question=case.get("question") or case["id"], fields=fields)
    p.calc = P.compute(fields)
    return p


def _lakh(text: str) -> Optional[float]:
    """"₹62.03 lakh" / "₹1.25 crore" -> lakh."""
    import re
    m = re.search(r"([\d.]+)\s*(lakh|crore)", text or "")
    if not m:
        m2 = re.search(r"₹\s*([\d,]+)", text or "")              # below a lakh: rupees ("₹0", "₹30,017")
        return float(m2.group(1).replace(",", "")) / 1e5 if m2 else None
    return float(m.group(1)) * (100 if m.group(2) == "crore" else 1)


def check(case: dict, match=None) -> Tuple[Optional[dict], List[str]]:
    """The card for one case and what is wrong with it ([] = passes). match: the bankers (None = an empty match,
    so only the amount, the clear-first line and the missing details are checked)."""
    from app.rag import bankers, decision_card
    p = profile_of(case)
    m = match if match is not None else bankers.Match(loan_type=p.loan_type, city=p.city)
    card = decision_card.build(p, m)
    if card is None:
        return None, ["no card was built"]
    exp, bad = case.get("expect") or {}, []
    a = card["amount"]
    if "status" in exp and a["status"] != exp["status"]:
        bad.append(f"status {a['status']} (expected {exp['status']})")
    if "max_loan" in exp:
        lo, hi = exp["max_loan"]
        got = _lakh(str(a.get("max_loan") or ""))
        if got is None or not lo <= got <= hi:
            bad.append(f"max loan {a.get('max_loan')} outside {lo}-{hi} lakh")
    if "clear_first" in exp:
        want = exp["clear_first"]
        if want == "" and card["clear_first"]:
            bad.append(f"clear first should be empty: {card['clear_first']!r}")
        elif want and want.lower() not in card["clear_first"].lower():
            bad.append(f"clear first {card['clear_first']!r} lacks {want!r}")
    for want in exp.get("missing") or []:
        if not any(want.lower() in x.lower() for x in card["missing"]):
            bad.append(f"missing details {card['missing']} lack {want!r}")
    # every card, whatever the case: what a partner must never see
    if a.get("headline") and "nil" not in str(a["headline"]) and not a.get("max_loan"):
        bad.append("headline without a maximum loan")
    if a["status"] == "not_calculated" and a.get("headline"):
        bad.append("an amount shown although nothing was calculated")
    if match is not None:
        n = len(card["lenders"])
        if n < int(exp.get("min_lenders") or 0):
            bad.append(f"{n} lenders (expected at least {exp['min_lenders']})")
        names = [x["lender"] for x in card["lenders"]]
        if len(names) != len(set(names)):
            bad.append("a lender appears twice")
        for x in card["lenders"]:
            if x["rm"] and x["rm"]["tel"] and len(x["rm"]["tel"]) != 13:
                bad.append(f"bad call link for {x['lender']}")
    return card, bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bankers", action="store_true", help="also match lenders and RMs from the local RM lists")
    ap.add_argument("--show", action="store_true", help="print each card's main lines")
    args = ap.parse_args(argv)
    os.environ.setdefault("PARTNER_CARD", "on")
    from app.core.config import get_settings
    get_settings().partner_card = "on"
    from app.rag import bankers
    cases, failed = load(), 0
    for case in cases:
        match = None
        if args.bankers:
            p = profile_of(case)
            match = bankers.find(p.loan_type, p.city)
        card, bad = check(case, match)
        failed += bool(bad)
        print(f"{'FAIL' if bad else 'ok  '} {case['id']}" + (f": {'; '.join(bad)}" if bad else ""))
        if args.show and card:
            a = card["amount"]
            print(f"       amount: {a['status']} | {a.get('headline', '')} | max {a.get('max_loan', '')} | {a['text']}")
            if card["clear_first"]:
                print(f"       clear first: {card['clear_first']}")
            if card["missing"]:
                print(f"       missing: {'; '.join(card['missing'])}")
            for x in card["lenders"]:
                print(f"       lender: {x['lender']} | {x['rm']['name'] + ' ' + x['rm']['phone'] if x['rm'] else 'no RM'}")
    print(f"\n{len(cases) - failed} of {len(cases)} cases pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
