"""Approved policy values across lenders (Phase 6 of institution intelligence): a question naming a criterion and a
loan type but no lender ("lowest home loan ROI", "LAP lenders accepting CIBIL 650", "max LTV for home loan") gets
every lender's approved value in force today, ranked by the app, as a STRUCTURED FACTS passage the answer must
keep in order and must not add lenders to.

Everything here is deterministic: the values are read as numbers by the rules engine's reader
(fact_programs.parse and its helpers), and the customer's figures come from the chat's loan case (only what the
partner typed) or the question itself ("CIBIL 650", "below 9%"). For each criterion:
    ranking        lowest first for ROI, processing fee, minimum CIBIL / income / amount; highest first for LTV,
                   FOIR, tenure, maximum amount and payout; age and documents are listed by lender
    the customer   a value for the other employment type, or for a loan-amount slab the loan is not in, is left
                   out; each value the customer's figures can be checked against says "meets" or "does not meet",
                   and the lenders the customer meets come first
    EMI            with the loan amount and tenure, each ROI line gives the EMI at its rate(s), computed by the
                   app's EMI formula (app/rag/eligibility.emi), never by the model
A regulator's value is listed apart (a ceiling for every lender), and a value only a public source supports comes
after the official ones. Values that cannot be read as a number are listed after the ranked ones, unranked.
"""
import re
from contextlib import closing
from datetime import date
from types import SimpleNamespace
from typing import Dict, List, Optional, Tuple

from app.services import fact_programs as fp, policy_facts as pf

MAX_PER_FACT = 15                   # lenders listed for one criterion
LOWER_IS_BETTER = {"roi", "processing_fee", "min_cibil", "min_income", "min_amount"}
HIGHER_IS_BETTER = {"ltv", "foir", "tenure", "max_amount", "payout"}
ELIGIBILITY = ["min_cibil", "min_income", "foir", "ltv", "max_amount", "age", "tenure"]


def _num(s) -> Optional[float]:
    from app.rag.eligibility import num
    return num(str(s)) if s not in (None, "") else None


def key_value(fact: str, value: str) -> Optional[float]:
    """The number a value is ranked by (None: not comparable)."""
    pcts = fp._pcts(value)
    if fact == "roi":
        p = [x for x in pcts if 4 <= x <= 40]
        return min(p) if p else None                          # the starting rate
    if fact == "processing_fee":
        return min(pcts) if pcts else (min(fp._amounts(value)) if fp._amounts(value) else None)
    if fact in ("ltv", "foir", "payout"):
        p = [x for x in pcts if 0 < x <= 100]
        return max(p) if p else None
    got = fp.parse(fact, value)
    for k in ("min_cibil", "min_monthly_income", "amount_min", "amount_max", "tenure_years"):
        if k in got:
            return got[k]
    return None


# ------------------------------------------------------------------ the customer's figures
def customer(plan, figures: Dict[str, str], question: str) -> dict:
    """{profile, amount, cibil, income, age, years, roi_below}: the loan case's figures, a figure the question
    states taking their place ("CIBIL 650", "below 9%")."""
    c = {"profile": "", "amount": None, "cibil": None, "income": None, "age": None, "years": None, "roi_below": None}
    emp = figures.get("employment") or (plan.case or {}).get("employment") or ""
    c["profile"] = fp.profile_of(emp) or ""
    c["amount"] = _num(figures.get("loan_amount"))
    if figures.get("cibil"):
        m = re.search(r"(?<!\d)([3-9]\d{2})(?!\d)", str(figures["cibil"]))
        c["cibil"] = int(m.group(1)) if m else None
    if figures.get("monthly_income"):
        c["income"] = _num(figures["monthly_income"])
    elif figures.get("annual_income"):
        n = _num(figures["annual_income"])
        c["income"] = round(n / 12) if n else None
    a = re.search(r"\d{2}", str(figures.get("age") or ""))
    c["age"] = int(a.group(0)) if a else None
    t = fp.parse("tenure", str(figures.get("tenure") or ""))
    c["years"] = t.get("tenure_years")
    q = question or ""
    m = re.search(r"(?:cibil|credit score|bureau score|score)\D{0,15}([3-9]\d{2})(?!\d)|(?<!\d)([3-9]\d{2})\s*(?:cibil|score)", q, re.I)
    if m:
        c["cibil"] = int(m.group(1) or m.group(2))
    m = re.search(r"(?:below|under|less than|lower than|within|upto|up to|<)\s*(\d+(?:\.\d+)?)\s*%", q, re.I)
    if m and "roi" in plan.metrics:
        c["roi_below"] = float(m.group(1))
    return c


def check(fact: str, value: str, c: dict) -> Optional[Tuple[bool, str]]:
    """(meets, why) for a value the customer's figures can be compared with, else None."""
    from app.rag.rules import rupees
    got = fp.parse(fact, value)
    if fact == "min_cibil" and c["cibil"] and "min_cibil" in got:
        return c["cibil"] >= got["min_cibil"], f"CIBIL {c['cibil']} vs minimum {got['min_cibil']:.0f}"
    if fact == "min_income" and c["income"] and "min_monthly_income" in got:
        return (c["income"] >= got["min_monthly_income"],
                f"monthly income {rupees(c['income'])} vs minimum {rupees(got['min_monthly_income'])}")
    if fact == "max_amount" and c["amount"] and "amount_max" in got:
        return c["amount"] <= got["amount_max"], f"loan {rupees(c['amount'])} vs maximum {rupees(got['amount_max'])}"
    if fact == "min_amount" and c["amount"] and "amount_min" in got:
        return c["amount"] >= got["amount_min"], f"loan {rupees(c['amount'])} vs minimum {rupees(got['amount_min'])}"
    if fact == "tenure" and c["years"] and "tenure_years" in got:
        return c["years"] <= got["tenure_years"], f"tenure {c['years']:g} years vs maximum {got['tenure_years']:g}"
    if fact == "age" and c["age"] and ("age_min" in got or "age_max" in got):
        ok = got.get("age_min", 0) <= c["age"] <= got.get("age_max", 200)
        return ok, f"age {c['age']} vs {value}"
    if fact == "roi" and c["roi_below"] is not None:
        k = key_value("roi", value)
        if k is not None:
            return k < c["roi_below"], f"starting rate {k:g}% vs below {c['roi_below']:g}% asked"
    return None


def _emi(value: str, c: dict) -> str:
    from app.rag.eligibility import emi
    from app.rag.rules import rupees
    if not (c["amount"] and c["years"]):
        return ""
    rates = sorted({x for x in fp._pcts(value) if 4 <= x <= 40})
    if not rates:
        return ""
    lo, hi = rates[0], rates[-1]
    at = (f"{rupees(emi(c['amount'], lo, c['years']))} at {lo:g}%" if lo == hi else
          f"{rupees(emi(c['amount'], lo, c['years']))} at {lo:g}% to {rupees(emi(c['amount'], hi, c['years']))} at {hi:g}%")
    return f"EMI (app's calculation) for {rupees(c['amount'])} over {c['years']:g} years: {at}"


# ------------------------------------------------------------------ the search
def _rows(product: str, facts: List[str]) -> List[dict]:
    today = date.today().isoformat()
    with closing(pf._db()) as db:
        return [dict(r) for r in db.execute(
            f"SELECT * FROM policy_facts WHERE status=? AND fact IN ({','.join('?' * len(facts))}) "
            "AND product IN (?, '') AND (effective_from IS NULL OR effective_from<=?) "
            "AND (effective_until IS NULL OR effective_until>=?)", (pf.APPROVED, *facts, product, today, today))]


LENDER_CRITERIA = ["roi", "min_cibil", "min_income", "foir", "ltv", "max_amount", "tenure", "processing_fee"]


def for_lenders(lenders: List[str], product: str, figures: Dict[str, str]) -> Tuple[List[str], set]:
    """Document Chat's lender matching (app/rag/doc_lenders.py): a table of these lenders' approved values for the
    main criteria, each checked against the customer's profile (figures: the profile's fields), with the EMI at the
    lender's rate, the source and the official-page status. Returns (table lines, lender keys that have values);
    ([], set()) when none has an approved value."""
    from app.services.banker_directory import canonical_product
    if not lenders or not product:
        return [], set()
    keys = {fp.lender_group(n): n for n in lenders}
    c = customer(SimpleNamespace(case={}, metrics=[]), figures, "")
    rows = [r for r in _rows(canonical_product(product), LENDER_CRITERIA)
            if fp.lender_group(r["lender"]) in keys and r["source_type"] != pf.REGULATOR and _fits(r, c)]
    if not rows:
        return [], set()
    changing = pf._changing([r["fact_id"] for r in rows])
    order = {k: i for i, k in enumerate(keys)}
    rows.sort(key=lambda r: (order[fp.lender_group(r["lender"])], LENDER_CRITERIA.index(r["fact"])))
    out = ["| Lender | Criterion | Approved value | This customer | Source | Note |", "|---|---|---|---|---|---|"]
    for r in rows:
        ok = check(r["fact"], r["value"], c)
        cust = "–" if ok is None else ("Meets" if ok[0] else "Does not meet") + f" ({ok[1]})"
        notes = []
        if r["fact"] == "roi" and (e := _emi(r["value"], c)):
            notes.append(e)
        if r["fact_id"] in changing:
            notes.append("Check with the lender: the official page now states a different value")
        elif r.get("missing_since"):
            notes.append(f"Check with the lender: the official page no longer states it (since {pf.day(r['missing_since'])})")
        elif r.get("last_seen"):
            notes.append(f"Confirmed on the official page {pf.day(r['last_seen'])}")
        if r.get("source_type") == pf.PUBLIC:
            notes.append("Public source only: confirm with the lender")
        if r["customer_category"]:
            notes.append(f"For: {r['customer_category']}")
        src = (r["source"] or r.get("source_url") or "").replace("|", "/")
        if r.get("source_url") and r["source"]:
            src += f" ({r['source_url']})"
        value = (r["value"] + (f" {r['unit']}" if r["unit"] else "")).replace("|", "/")
        out.append(f"| {r['lender']} | {pf.FACTS[r['fact']]} | {value} | {cust} | {src} | "
                   f"{'; '.join(notes).replace('|', '/') or '–'} |")
    return out, {fp.lender_group(r["lender"]) for r in rows}


def _fits(r: dict, c: dict) -> bool:
    """False for a value meant for another customer: the other employment type, or another loan-amount slab."""
    p = fp.profile_of(r["customer_category"])
    if c["profile"] and p and p != c["profile"]:
        return False
    if c["amount"] is not None:
        lo, hi = r.get("amount_min"), r.get("amount_max")
        if (lo is not None and c["amount"] < lo) or (hi is not None and c["amount"] > hi):
            return False
    return True


def across_lenders(plan, figures: Dict[str, str]) -> Optional[object]:
    """The STRUCTURED FACTS passage for a question naming no lender, or None (no criterion, no loan type, or no
    approved value)."""
    from app.services.banker_directory import canonical_product
    facts = list(dict.fromkeys(pf.FACT_FOR_METRIC[m] for m in plan.metrics if m in pf.FACT_FOR_METRIC))
    if not facts and "eligibility" in plan.metrics:
        facts = ELIGIBILITY
    product = (plan.products[0] if plan.products else "") or plan.loan_type or (plan.case or {}).get("loan_type") \
        or figures.get("loan_type") or ""
    if not facts or not product:
        return None
    product = canonical_product(product)
    c = customer(plan, figures, plan.question)
    rows = [r for r in _rows(product, facts) if _fits(r, c)]
    if not rows:
        return None
    changing = pf._changing([r["fact_id"] for r in rows])
    lines = list(pf.HEADER)
    lines.append(f"ACROSS LENDERS: {product}, every lender's approved value for the criteria asked, RANKED BY THE APP "
                 "(best for the customer first; lenders the customer's figures meet before those they do not). Keep "
                 "this order, say the ranking is from approved values, and do not add a lender that is not listed. "
                 "'Customer meets' / 'Customer does not meet' and EMI figures are the app's calculations: quote them "
                 "as given.")
    told = [f"{k}: {v}" for k, v in (("Employment", c["profile"]), ("Loan amount", figures.get("loan_amount")),
                                     ("CIBIL", c["cibil"]), ("Monthly income", figures.get("monthly_income")),
                                     ("Tenure", figures.get("tenure")), ("Age", c["age"]),
                                     ("ROI below", f"{c['roi_below']:g}%" if c["roi_below"] else None)) if v]
    if told:
        lines.append("Customer's figures used (as the partner gave them): " + "; ".join(told))
    for fact in facts:
        of = [r for r in rows if r["fact"] == fact]
        if not of:
            continue
        lines.append(f"## {pf.FACTS[fact]} ({len({r['lender_key'] for r in of if r['source_type'] != pf.REGULATOR})} "
                     f"lender(s))")
        ceilings = [r for r in of if r["source_type"] == pf.REGULATOR]
        ranked = []
        for r in of:
            if r["source_type"] == pf.REGULATOR:
                continue
            k = key_value(fact, r["value"])
            ok = check(fact, r["value"], c)
            sign = -1 if fact in HIGHER_IS_BETTER else 1
            order = (ok is not None and not ok[0], k is None, r["source_type"] == pf.PUBLIC,
                     sign * k if k is not None and fact in LOWER_IS_BETTER | HIGHER_IS_BETTER else 0, r["lender"])
            ranked.append((order, r, ok))
        ranked.sort(key=lambda x: x[0])
        for n, (_, r, ok) in enumerate(ranked[:MAX_PER_FACT], 1):
            extra = [f"Rank: {n}"]
            if ok is not None:
                extra.append(("Customer meets" if ok[0] else "Customer does not meet") + f" ({ok[1]})")
            if fact == "roi" and (e := _emi(r["value"], c)):
                extra.append(e)
            lines.append(pf.line(r, changing, extra))
        if len(ranked) > MAX_PER_FACT:
            lines.append(f"(and {len(ranked) - MAX_PER_FACT} more lender value(s) not listed)")
        for r in ceilings:
            lines.append(pf.line(r, changing, ["Regulator's ceiling for every lender (not one lender's rule)"]))
    lines += pf._conflicts(rows)
    return pf.passage(lines)
