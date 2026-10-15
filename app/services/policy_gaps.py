"""Which eligibility criteria (minimum CIBIL, FOIR, LTV, income, ROI, loan amount, tenure, age) each lender and loan
type has as policy facts, and how far each is verified: the credit team's work list (Admin > Data quality > Lender
rules, and `python policy_gap_report.py`).

Each criterion of a lender and loan type gets the best state any of its facts reaches:
    verified   an approved fact in force, from an internal document, the lender or a regulator
    partial    approved, but only a public source supports it, or a regulator's ceiling (not the lender's own limit)
    pending    a fact is waiting for an admin's approval (or approved, but not in force yet)
    expired    only facts whose effective_until has passed
    missing    no fact at all: the app does not know it (never read as zero or as a rejection)
    n/a        does not apply (LTV for an unsecured loan)
A fact naming no product counts for every product of its lender.
"""
import csv
import io
from contextlib import closing
from datetime import date
from typing import Dict, Iterable, List, Optional, Tuple

from app.services import policy_facts

CRITERIA = ["min_cibil", "foir", "ltv", "min_income", "roi", "max_amount", "tenure", "age"]
VERIFIED, PARTIAL, PENDING, EXPIRED, MISSING, NA = "verified", "partial", "pending", "expired", "missing", "n/a"
STATES = [VERIFIED, PARTIAL, PENDING, EXPIRED, MISSING, NA]
_RANK = {VERIFIED: 0, PARTIAL: 1, PENDING: 2, EXPIRED: 3, MISSING: 4}
UNSECURED = {"Personal Loan", "Business Loan", "Professional Loan"}       # no collateral: no LTV


def applies(criterion: str, loan_type: str) -> bool:
    return not (criterion == "ltv" and loan_type in UNSECURED)


def _state(row: dict, today: date) -> str:
    v = policy_facts.verification(row, today)
    if v == policy_facts.UNVERIFIED or (row.get("effective_from") or "") > today.isoformat():
        return PENDING
    if v == policy_facts.EXPIRED:
        return EXPIRED
    if v == policy_facts.PARTIALLY_VERIFIED or row.get("source_type") == policy_facts.REGULATOR:
        return PARTIAL
    return VERIFIED


def _facts() -> List[dict]:
    with closing(policy_facts._db()) as db:
        return [dict(r) for r in db.execute(
            f"SELECT * FROM policy_facts WHERE fact IN ({','.join('?' * len(CRITERIA))})", CRITERIA)]


def criteria(pairs: Iterable[Tuple[str, str]], facts: Optional[List[dict]] = None,
             today: Optional[date] = None) -> Dict[Tuple[str, str], Dict[str, str]]:
    """{(lender key, loan type): {criterion: state}} for these (lender key, loan type) pairs."""
    today = today or date.today()
    best: Dict[Tuple[str, str, str], str] = {}
    for f in (_facts() if facts is None else facts):
        st = _state(f, today)
        k = (f["lender_key"], f.get("product") or "", f["fact"])
        if k not in best or _RANK[st] < _RANK[best[k]]:
            best[k] = st
    out = {}
    for lender_key, loan_type in pairs:
        row = {}
        for c in CRITERIA:
            if not applies(c, loan_type):
                row[c] = NA
                continue
            got = [s for s in (best.get((lender_key, loan_type, c)), best.get((lender_key, "", c))) if s]
            row[c] = min(got, key=_RANK.get) if got else MISSING
        out[(lender_key, loan_type)] = row
    return out


def totals(rows: List[dict]) -> Dict[str, Dict[str, int]]:
    """{criterion: {state: count}} over coverage rows that carry "criteria"."""
    out = {c: {s: 0 for s in STATES} for c in CRITERIA}
    for r in rows:
        for c, s in r.get("criteria", {}).items():
            out[c][s] += 1
    return out


def to_csv(rows: List[dict]) -> str:
    """The coverage rows as a CSV for the credit team: one line per lender and loan type."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["loan_type", "lender", "rms", "cities", "rules", *[policy_facts.FACTS[c] for c in CRITERIA]])
    for r in rows:
        w.writerow([r["loan_type"], r["lender"], r.get("rms", ""), r.get("cities", ""), r.get("rules", ""),
                    *[r.get("criteria", {}).get(c, "") for c in CRITERIA]])
    return buf.getvalue()
