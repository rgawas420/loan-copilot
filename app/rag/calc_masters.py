"""Calculators for the 9paisa formula masters (the 17 eligibility workbooks of 2026-11-01; see FORMULA_MASTERS_AUDIT.md).

The workbooks are a reference only: every figure here is computed by this code, tested by hand-worked cases in
app/rag/formula_masters.py and tests/test_formula_masters.py. Their own mistakes are not copied (audit §4).

Conventions match app/rag/calculators.py: amounts in rupees, interest rates in % p.a. (0 allowed), tenures in years
(months = round(years × 12)), FOIR / LTV / margins / haircuts as fractions (0.6). A figure that cannot be worked out
(zero income, zero denominator, a missing input) returns value None with the reason, never a 0 that looks like an
answer. A lender's number (FOIR, LTV, multiplier, haircut, minimum DSCR) is never assumed: it is an input, or a
documented default listed under assumptions."""
import math
from typing import Dict, List, Optional, Sequence, Tuple

from app.rag.calculators import Result, _missing, _need, _pct, _ratio
from app.rag.rules import rupees

LRD_RENT_SHARE = 0.90          # the LRD master: 90% of the mortgaged property's rent services the EMI (user, 2026-11-01)
DP_DEFAULT_MARGIN = 0.25       # the WC master's illustrative stock and debtor margin; the sanction letter decides


# ------------------------------------------------------------------ helpers
def months_of(years: float) -> int:
    return round(years * 12)


def factor(roi: float, years: float) -> float:
    """EMI per rupee of principal: r(1+r)^n ÷ ((1+r)^n − 1), r = roi ÷ 1200; 1 ÷ n at 0%."""
    r, n = roi / 1200, months_of(years)
    if r == 0:
        return 1 / n
    return r * (1 + r) ** n / ((1 + r) ** n - 1)


def pv(emi_amount: float, roi: float, years: float) -> float:
    """The principal a level EMI repays: EMI × (1 − (1+r)^−n) ÷ r; EMI × n at 0%."""
    r, n = roi / 1200, months_of(years)
    if r == 0:
        return emi_amount * n
    return emi_amount * (1 - (1 + r) ** -n) / r


def _rate_ok(roi, years) -> List[str]:
    bad = []
    if roi is None or roi < 0:
        bad.append("interest rate (0 or more, % p.a.)")
    if years is None or months_of(years) < 1:
        bad.append("tenure of at least one month")
    return bad


def _frac_ok(**fracs) -> List[str]:
    return [f"{k} must be between 0 and 100%" for k, v in fracs.items() if v is not None and not 0 <= v <= 1]


def _check(name: str, f: str, inputs: dict, required: dict, positive: Sequence[str] = (),
           nonneg: Sequence[str] = (), fracs: Optional[dict] = None, rate: Optional[Tuple] = None) -> Optional[Result]:
    """A not-computed result naming every problem, or None when the inputs can be used."""
    problems = _need(**required)
    vals = {**inputs}
    problems += [f"{k} must be above zero" for k in positive if vals.get(k) is not None and vals[k] <= 0]
    problems += [f"{k} cannot be negative" for k in nonneg if vals.get(k) is not None and vals[k] < 0]
    problems += _frac_ok(**(fracs or {}))
    if rate is not None and not _need(roi=rate[0], years=rate[1]):
        problems += _rate_ok(*rate)
    return _missing(name, f, problems, inputs) if problems else None


def _times(x: float) -> str:
    return f"{x:.2f} times"


def _years(n_months: float) -> str:
    return f"{n_months:g} months ({n_months / 12:.1f} years)"


# ------------------------------------------------------------------ amortisation
def emi_factor(roi: float, years: float) -> Result:
    f = "r × (1 + r)^n ÷ ((1 + r)^n − 1); r = rate ÷ 12; 1 ÷ n at 0%"
    inputs = dict(roi=roi, years=years)
    if bad := _check("EMI factor", f, inputs, inputs, rate=(roi, years)):
        return bad
    k = factor(roi, years)
    return Result("EMI factor", round(k, 8), f, inputs, rows=[
        ("EMI per ₹1 of loan", f"{k:.6f}"), ("EMI per ₹1 lakh", rupees(k * 1e5)), ("Months", str(months_of(years)))])


def principal_from_emi(emi_amount: float, roi: float, years: float) -> Result:
    f = "EMI × (1 − (1 + r)^−n) ÷ r; EMI × n at 0%"
    inputs = dict(emi=emi_amount, roi=roi, years=years)
    if bad := _check("Loan from EMI", f, inputs, inputs, nonneg=("emi",), rate=(roi, years)):
        return bad
    p = pv(emi_amount, roi, years)
    return Result("Loan from EMI", round(p), f, inputs, rows=[
        ("EMI", rupees(emi_amount)), ("Months", str(months_of(years))), ("Loan the EMI repays", rupees(p))])


def tenure_from_emi(principal: float, roi: float, emi_amount: float) -> Result:
    f = "n = −ln(1 − P × r ÷ EMI) ÷ ln(1 + r); P ÷ EMI at 0%"
    inputs = dict(principal=principal, roi=roi, emi=emi_amount)
    if bad := _check("Tenure from EMI", f, inputs, inputs, positive=("principal", "emi"), nonneg=("roi",)):
        return bad
    r = roi / 1200
    if r == 0:
        n = principal / emi_amount
    else:
        if emi_amount <= principal * r:
            r_ = _missing("Tenure from EMI", f, [], inputs)
            r_.warnings = [f"an EMI of {rupees(emi_amount)} does not cover the first month's interest "
                           f"({rupees(principal * r)}): the loan never repays"]
            return r_
        n = -math.log(1 - principal * r / emi_amount) / math.log(1 + r)
    m = math.ceil(n - 1e-9)
    return Result("Tenure from EMI", m, f, inputs, rows=[
        ("Exact months", f"{n:.2f}"), ("Tenure (whole months)", _years(m))],
        assumptions=["the last EMI is smaller when the months are not whole"] if abs(n - round(n)) > 1e-6 else [])


def rate_from_emi(principal: float, emi_amount: float, years: float) -> Result:
    """The reducing-balance rate at which the EMI repays the principal in the tenure (bisection)."""
    f = "Solve EMI(P, r, n) = given EMI for r (bisection)"
    inputs = dict(principal=principal, emi=emi_amount, years=years)
    if bad := _check("Interest rate from EMI", f, inputs, inputs, positive=("principal", "emi", "years")):
        return bad
    n = months_of(years)
    if emi_amount * n < principal - 0.01:
        r_ = _missing("Interest rate from EMI", f, [], inputs)
        r_.warnings = ["the EMIs add up to less than the loan: no non-negative rate fits"]
        return r_
    lo, hi = 0.0, 200.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if principal * factor(mid, years) > emi_amount:
            hi = mid
        else:
            lo = mid
    roi = (lo + hi) / 2
    return Result("Interest rate from EMI", round(roi, 4), f, inputs, rows=[
        ("Reducing-balance rate", f"{roi:.2f}% p.a."), ("Effective annual rate", _pct((1 + roi / 1200) ** 12 - 1))])


def effective_annual_rate(roi: float) -> Result:
    f = "(1 + rate ÷ 12)^12 − 1"
    inputs = dict(roi=roi)
    if bad := _check("Effective annual rate", f, inputs, inputs, nonneg=("roi",)):
        return bad
    v = (1 + roi / 1200) ** 12 - 1
    return Result("Effective annual rate", round(v, 6), f, inputs, rows=[("Effective annual rate", _pct(v, 3))],
                  assumptions=["monthly compounding; fees not included (this is not an APR)"])


def outstanding(principal: float, roi: float, years: float, months_paid: float) -> Result:
    f = "P × (1 + r)^k − EMI × ((1 + r)^k − 1) ÷ r; P − EMI × k at 0%"
    inputs = dict(principal=principal, roi=roi, years=years, months_paid=months_paid)
    if bad := _check("Outstanding balance", f, inputs, inputs, positive=("principal",), nonneg=("months_paid",),
                     rate=(roi, years)):
        return bad
    n, k, r = months_of(years), round(months_paid), roi / 1200
    e = principal * factor(roi, years)
    if k >= n:
        bal = 0.0
    elif r == 0:
        bal = principal - e * k
    else:
        bal = principal * (1 + r) ** k - e * ((1 + r) ** k - 1) / r
    bal = max(bal, 0.0)
    return Result("Outstanding balance", round(bal), f, inputs, rows=[
        ("EMI", rupees(e)), ("EMIs paid", str(k)), ("Months left", str(max(n - k, 0))), ("Outstanding", rupees(bal))])


def part_prepayment(principal: float, roi: float, years: float, months_paid: float, prepayment: float) -> Result:
    """The balance after a part-prepayment, and the two usual choices: keep the EMI (shorter tenure) or keep the
    tenure (lower EMI). The contract decides which applies."""
    f = "Outstanding after k EMIs − prepayment; new EMI over the months left, or months left at the same EMI"
    inputs = dict(principal=principal, roi=roi, years=years, months_paid=months_paid, prepayment=prepayment)
    if bad := _check("Part-prepayment", f, inputs, inputs, positive=("principal", "prepayment"),
                     nonneg=("months_paid",), rate=(roi, years)):
        return bad
    o = outstanding(principal, roi, years, months_paid)
    if o.value is None:
        return o
    left = max(months_of(years) - round(months_paid), 0)
    new_bal = max(o.value - prepayment, 0)
    e = principal * factor(roi, years)
    r = Result("Part-prepayment", round(new_bal), f, inputs, rows=[
        ("Outstanding before prepayment", rupees(o.value)), ("Prepayment", rupees(prepayment)),
        ("Outstanding after prepayment", rupees(new_bal))],
        assumptions=["prepayment made just after the last EMI paid; no prepayment charge"])
    if new_bal > 0 and left > 0:
        r.rows.append(("Same tenure: new EMI", rupees(new_bal * factor(roi, left / 12))))
        t = tenure_from_emi(new_bal, roi, e)
        if t.value is not None:
            r.rows.append(("Same EMI: months left", f"{t.value} (was {left})"))
    if prepayment > o.value:
        r.warnings.append("the prepayment is more than the outstanding; the loan closes")
    return r


def balloon_emi(principal: float, balloon: float, roi: float, years: float) -> Result:
    f = "(P − B ÷ (1 + r)^n) × r ÷ (1 − (1 + r)^−n); (P − B) ÷ n at 0%"
    inputs = dict(principal=principal, balloon=balloon, roi=roi, years=years)
    if bad := _check("Balloon EMI", f, inputs, inputs, positive=("principal",), nonneg=("balloon",), rate=(roi, years)):
        return bad
    if balloon >= principal:
        return _missing("Balloon EMI", f, ["the balloon must be less than the loan"], inputs)
    r, n = roi / 1200, months_of(years)
    e = (principal - balloon) / n if r == 0 else (principal - balloon / (1 + r) ** n) * r / (1 - (1 + r) ** -n)
    return Result("Balloon EMI", round(e, 2), f, inputs, rows=[
        ("EMI", rupees(e)), ("Balloon due with the last EMI", rupees(balloon)),
        ("Total paid", rupees(e * n + balloon))],
        warnings=["the balloon is due in one go at maturity: check the residual value and refinancing risk"])


def stress_emi(principal: float, roi: float, years: float, shock: float) -> Result:
    f = "EMI at (rate + shock) on the same loan and tenure"
    inputs = dict(principal=principal, roi=roi, years=years, shock=shock)
    if bad := _check("Stressed EMI", f, inputs, inputs, positive=("principal",), rate=(roi, years)):
        return bad
    if roi + shock < 0:
        return _missing("Stressed EMI", f, ["the stressed rate cannot be negative"], inputs)
    base, hi = principal * factor(roi, years), principal * factor(roi + shock, years)
    return Result("Stressed EMI", round(hi, 2), f, inputs, rows=[
        (f"EMI at {roi:g}%", rupees(base)), (f"EMI at {roi + shock:g}%", rupees(hi)), ("Increase", rupees(hi - base))],
        assumptions=["a sensitivity test, not a lender rule"])


def interest_only(principal: float, roi: float) -> Result:
    f = "Principal × rate ÷ 12"
    inputs = dict(principal=principal, roi=roi)
    if bad := _check("Monthly interest (interest-only)", f, inputs, inputs, positive=("principal",), nonneg=("roi",)):
        return bad
    v = principal * roi / 1200
    return Result("Monthly interest (interest-only)", round(v, 2), f, inputs, rows=[
        ("Monthly interest", rupees(v)), ("Yearly interest", rupees(v * 12))],
        warnings=["no principal is repaid: the whole principal falls due at the end"])


def flat_to_reducing(flat_rate: float, years: float) -> Result:
    """The reducing-balance rate with the same EMI as a flat-rate quote (independent of the loan amount)."""
    f = "Flat EMI = P × (1 + flat × years) ÷ n; solve EMI(P, r, n) = flat EMI for r"
    inputs = dict(flat_rate=flat_rate, years=years)
    if bad := _check("Flat to reducing rate", f, inputs, inputs, positive=("years",), nonneg=("flat_rate",)):
        return bad
    n = months_of(years)
    flat_emi = 100000 * (1 + flat_rate / 100 * n / 12) / n
    r = rate_from_emi(100000, flat_emi, years)
    if r.value is None:
        return r
    return Result("Flat to reducing rate", r.value, f, inputs, rows=[
        ("Flat rate", f"{flat_rate:g}% p.a."), ("EMI per ₹1 lakh", rupees(flat_emi)),
        ("Equivalent reducing rate", f"{r.value:.2f}% p.a.")],
        warnings=["a flat rate is not comparable with a reducing rate; compare the reducing rates"])


def apr(amount: float, roi: float, years: float, fees: float) -> Result:
    """The rate the borrower really pays when fees are deducted: the rate at which the EMIs repay what is received."""
    f = "Solve EMI(amount, rate, n) = EMI(amount − fees, APR, n) for APR"
    inputs = dict(amount=amount, roi=roi, years=years, fees=fees)
    if bad := _check("APR with fees", f, inputs, inputs, positive=("amount",), nonneg=("fees",), rate=(roi, years)):
        return bad
    if fees >= amount:
        return _missing("APR with fees", f, ["fees must be less than the loan"], inputs)
    e = amount * factor(roi, years)
    r = rate_from_emi(amount - fees, e, years)
    return Result("APR with fees", r.value, f, inputs, rows=[
        ("EMI", rupees(e)), ("Received after fees", rupees(amount - fees)), ("Quoted rate", f"{roi:g}% p.a."),
        ("APR (fees included)", f"{r.value:.2f}% p.a.")],
        assumptions=["fees paid at disbursal; dates assumed monthly (use the actual dates for an exact XIRR)"])


def amortisation(principal: float, roi: float, years: float) -> List[dict]:
    """Month by month: {month, emi, interest, principal, balance} (unrounded). Inputs are assumed checked (schedule
    checks them); the last month's principal is capped at the balance left."""
    n, r = months_of(years), roi / 1200
    e = principal * factor(roi, years)
    bal, out = principal, []
    for m in range(1, n + 1):
        i = bal * r
        p = min(e - i, bal)
        bal -= p
        out.append({"month": m, "emi": i + p, "interest": i, "principal": p, "balance": max(bal, 0.0)})
    return out


def yearly(months: List[dict]) -> List[dict]:
    """The monthly schedule summed by loan year: {year, emi, interest, principal, balance (closing)}."""
    out: List[dict] = []
    for row in months:
        y = math.ceil(row["month"] / 12)
        if not out or out[-1]["year"] != y:
            out.append({"year": y, "emi": 0.0, "interest": 0.0, "principal": 0.0, "balance": 0.0})
        acc = out[-1]
        acc["emi"] += row["emi"]
        acc["interest"] += row["interest"]
        acc["principal"] += row["principal"]
        acc["balance"] = row["balance"]
    return out


def schedule(principal: float, roi: float, years: float) -> Result:
    """Year-by-year amortisation; the headline is the total interest."""
    f = "Monthly: interest = balance × r; principal = EMI − interest"
    inputs = dict(principal=principal, roi=roi, years=years)
    if bad := _check("Amortisation schedule", f, inputs, inputs, positive=("principal",), rate=(roi, years)):
        return bad
    e = principal * factor(roi, years)
    years_ = yearly(amortisation(principal, roi, years))
    rows = [(f"Year {y['year']}", f"interest {rupees(y['interest'])} · principal {rupees(y['principal'])} · "
                                  f"closing {rupees(y['balance'])}") for y in years_]
    tot_i = sum(y["interest"] for y in years_)
    return Result("Amortisation schedule", round(tot_i), f, inputs,
                  rows=[("EMI", rupees(e))] + rows + [("Total interest", rupees(tot_i))])


def npv(cash_flows: Dict[str, float], rate: float) -> Result:
    """cash_flows: {period: amount}, in order; the first is period 0 (today, usually the investment, negative)."""
    f = "Σ cash flow_t ÷ (1 + rate)^t"
    flows = [v for v in (cash_flows or {}).values() if v is not None]
    inputs = dict(periods=len(flows), rate=rate)
    if bad := _check("NPV", f, inputs, dict(cash_flows=flows or None, rate=rate), nonneg=("rate",)):
        return bad
    v = sum(c / (1 + rate / 100) ** t for t, c in enumerate(flows))
    return Result("NPV", round(v), f, inputs, rows=[("Periods", str(len(flows))), ("Discount rate", f"{rate:g}% a period"),
                                                     ("NPV", rupees(v))],
                  assumptions=["equal periods; the first cash flow is today"])


def irr(cash_flows: Dict[str, float]) -> Result:
    f = "Rate at which Σ cash flow_t ÷ (1 + rate)^t = 0 (bisection)"
    flows = [v for v in (cash_flows or {}).values() if v is not None]
    inputs = dict(periods=len(flows))
    if len(flows) < 2 or not (any(c < 0 for c in flows) and any(c > 0 for c in flows)):
        return _missing("IRR", f, ["at least one outflow and one inflow"], inputs)
    def npv_at(x):
        return sum(c / (1 + x) ** t for t, c in enumerate(flows))
    lo, hi = -0.99, 10.0
    if npv_at(lo) * npv_at(hi) > 0:
        return _missing("IRR", f, ["no single rate makes the NPV zero"], inputs)
    for _ in range(300):
        mid = (lo + hi) / 2
        if npv_at(lo) * npv_at(mid) <= 0:
            hi = mid
        else:
            lo = mid
    v = (lo + hi) / 2
    return Result("IRR", round(v * 100, 4), f, inputs, rows=[("IRR", f"{v * 100:.2f}% a period")],
                  assumptions=["equal periods; for dated cash flows use XIRR"])


# ------------------------------------------------------------------ income
def eligible_income(net_salary: float, other_income: Optional[float] = None,
                    recognition: Optional[float] = None) -> Result:
    f = "(Net salary + accepted other income) × recognition fraction"
    inputs = dict(net_salary=net_salary, other_income=other_income, recognition=recognition)
    if bad := _check("Eligible monthly income", f, inputs, dict(net_salary=net_salary),
                     nonneg=("net_salary", "other_income"), fracs=dict(recognition=recognition)):
        return bad
    k = 1.0 if recognition is None else recognition
    v = (net_salary + (other_income or 0)) * k
    r = Result("Eligible monthly income", round(v), f, inputs, rows=[
        ("Net salary", rupees(net_salary)), ("Accepted other income", rupees(other_income or 0)),
        ("Recognised", _pct(k)), ("Eligible monthly income", rupees(v))])
    if recognition is None:
        r.assumptions.append("whole income recognised (no lender haircut given)")
    if other_income:
        r.assumptions.append("other income counted only because it was given as accepted; lenders often exclude it")
    return r


def joint_income(incomes: Dict[str, float], recognition: Optional[float] = None) -> Result:
    f = "Σ accepted incomes × recognition fraction"
    items = {k: v for k, v in (incomes or {}).items() if v is not None}
    inputs = dict(incomes=items, recognition=recognition)
    if bad := _check("Combined eligible income", f, inputs, dict(incomes=items or None),
                     fracs=dict(recognition=recognition)):
        return bad
    k = 1.0 if recognition is None else recognition
    tot = sum(items.values()) * k
    r = Result("Combined eligible income", round(tot), f, inputs,
               rows=[(n, rupees(v)) for n, v in items.items()] + [("Recognised", _pct(k)), ("Combined", rupees(tot))],
               warnings=["count a co-applicant only if the lender accepts them, and add their EMIs to the obligations"])
    return r


def variable_salary(base_net: float, avg_variable: float, recognition: float) -> Result:
    f = "Base net salary + average variable pay × recognition fraction"
    inputs = dict(base_net=base_net, avg_variable=avg_variable, recognition=recognition)
    if bad := _check("Income with variable pay", f, inputs, inputs, nonneg=("base_net", "avg_variable"),
                     fracs=dict(recognition=recognition)):
        return bad
    v = base_net + avg_variable * recognition
    return Result("Income with variable pay", round(v), f, inputs, rows=[
        ("Base net salary", rupees(base_net)), ("Variable counted", rupees(avg_variable * recognition)),
        ("Monthly income", rupees(v))], assumptions=["the averaging period and haircut are the lender's"])


def itr_net_profit_income(pat: float, depreciation: Optional[float] = None, interest: Optional[float] = None,
                          non_recurring: Optional[float] = None, recognition: Optional[float] = None) -> Result:
    """Monthly income from the ITR / P&L: (PAT + add-backs − non-recurring income) ÷ 12 × recognition. Add-backs are
    counted only when given: include them only where the lender's program allows."""
    f = "(PAT + depreciation + interest add-back − non-recurring income) ÷ 12 × recognition"
    inputs = dict(pat=pat, depreciation=depreciation, interest=interest, non_recurring=non_recurring,
                  recognition=recognition)
    if bad := _check("Monthly income (ITR net profit)", f, inputs, dict(pat=pat),
                     nonneg=("depreciation", "interest", "non_recurring"), fracs=dict(recognition=recognition)):
        return bad
    k = 1.0 if recognition is None else recognition
    annual = pat + (depreciation or 0) + (interest or 0) - (non_recurring or 0)
    v = annual / 12 * k
    r = Result("Monthly income (ITR net profit)", round(v), f, inputs, rows=[
        ("PAT", rupees(pat)), ("Depreciation added back", rupees(depreciation or 0)),
        ("Interest added back", rupees(interest or 0)), ("Non-recurring income removed", rupees(non_recurring or 0)),
        ("Assessed yearly", rupees(annual)), ("Recognised", _pct(k)), ("Monthly income", rupees(v))])
    if depreciation or interest:
        r.assumptions.append("add-backs counted as given; lenders allow them only under some programs")
    if interest:
        r.warnings.append("interest added back: do not also count that loan's EMI in full, or debt service is "
                          "double-counted")
    if v <= 0:
        r.value, r.status = None, "Unverified"
        r.warnings.append("no positive income: an income-based loan cannot be worked out")
    return r


def income_from_annual(name: str, f: str, annual_base: float, factor_: float, inputs: dict, base_label: str,
                       factor_label: str) -> Result:
    v = annual_base * factor_ / 12
    return Result(name, round(v), f, inputs, rows=[
        (base_label, rupees(annual_base)), (factor_label, _pct(factor_)), ("Monthly income", rupees(v))],
        assumptions=[f"the {factor_label.lower()} is the lender's program figure; it was given, not assumed"])


def gst_margin_income(annual_sales: float, margin: float) -> Result:
    f = "Annual GST sales × accepted margin ÷ 12"
    inputs = dict(annual_sales=annual_sales, margin=margin)
    if bad := _check("Monthly income (GST margin)", f, inputs, inputs, positive=("annual_sales",), fracs=dict(margin=margin)):
        return bad
    r = income_from_annual("Monthly income (GST margin)", f, annual_sales, margin, inputs, "Annual GST sales",
                           "Accepted margin")
    r.warnings.append("reconcile GSTR-1, GSTR-3B, the books and bank credits before relying on it")
    return r


def gst_multiplier_income(annual_sales: float, income_factor: float) -> Result:
    f = "Annual GST sales × approved income factor ÷ 12"
    inputs = dict(annual_sales=annual_sales, income_factor=income_factor)
    if bad := _check("Monthly income (GST multiplier)", f, inputs, inputs, positive=("annual_sales",),
                     fracs=dict(income_factor=income_factor)):
        return bad
    return income_from_annual("Monthly income (GST multiplier)", f, annual_sales, income_factor, inputs,
                              "Annual GST sales", "Approved income factor")


def banking_credit_income(annual_credits: float, margin: float) -> Result:
    f = "Eligible annual business credits × approved margin ÷ 12"
    inputs = dict(annual_credits=annual_credits, margin=margin)
    if bad := _check("Monthly income (banking surrogate)", f, inputs, inputs, positive=("annual_credits",),
                     fracs=dict(margin=margin)):
        return bad
    r = income_from_annual("Monthly income (banking surrogate)", f, annual_credits, margin, inputs,
                           "Eligible annual credits", "Approved margin")
    r.warnings.append("exclude own transfers, loan disbursals and reversals from the credits")
    return r


def professional_receipts_income(annual_receipts: float, margin: float) -> Result:
    f = "Verified professional receipts × approved margin ÷ 12"
    inputs = dict(annual_receipts=annual_receipts, margin=margin)
    if bad := _check("Monthly income (professional receipts)", f, inputs, inputs, positive=("annual_receipts",),
                     fracs=dict(margin=margin)):
        return bad
    r = income_from_annual("Monthly income (professional receipts)", f, annual_receipts, margin, inputs,
                           "Professional receipts", "Approved margin")
    r.warnings.append("gross receipts are not profit; the margin is the lender's")
    return r


def gross_profit_income(gross_profit: float, conversion: float) -> Result:
    f = "Gross profit × lender conversion factor ÷ 12"
    inputs = dict(gross_profit=gross_profit, conversion=conversion)
    if bad := _check("Monthly income (gross profit)", f, inputs, inputs, positive=("gross_profit",),
                     fracs=dict(conversion=conversion)):
        return bad
    r = income_from_annual("Monthly income (gross profit)", f, gross_profit, conversion, inputs, "Gross profit",
                           "Conversion factor")
    r.warnings.append("not every lender accepts gross-profit programs; validate the expense assumption")
    return r


def ebitda_income(ebitda_value: float, tax: Optional[float] = None, maintenance_capex: Optional[float] = None,
                  other_adjustments: Optional[float] = None) -> Result:
    f = "(EBITDA − tax − maintenance capex − other lender adjustments) ÷ 12"
    inputs = dict(ebitda=ebitda_value, tax=tax, maintenance_capex=maintenance_capex, other_adjustments=other_adjustments)
    if bad := _check("Monthly income (ITR EBITDA)", f, inputs, dict(ebitda=ebitda_value),
                     nonneg=("tax", "maintenance_capex", "other_adjustments")):
        return bad
    annual = ebitda_value - (tax or 0) - (maintenance_capex or 0) - (other_adjustments or 0)
    v = annual / 12
    r = Result("Monthly income (ITR EBITDA)", round(v), f, inputs, rows=[
        ("EBITDA", rupees(ebitda_value)), ("Tax", rupees(tax or 0)), ("Maintenance capex", rupees(maintenance_capex or 0)),
        ("Other adjustments", rupees(other_adjustments or 0)), ("Monthly income", rupees(v))],
        warnings=["an EBITDA-based program may need DSCR rather than FOIR"])
    if tax is None:
        r.assumptions.append("no tax deducted (not given)")
    if v <= 0:
        r.value, r.status = None, "Unverified"
        r.warnings.append("no positive income after the deductions")
    return r


def abb_multiplier_loan(abb_value: float, multiplier: float) -> Result:
    f = "Eligible ABB × lender multiplier (gives the loan directly)"
    inputs = dict(abb=abb_value, multiplier=multiplier)
    if bad := _check("Loan by ABB multiple", f, inputs, inputs, positive=("abb", "multiplier")):
        return bad
    v = abb_value * multiplier
    return Result("Loan by ABB multiple", round(v), f, inputs, rows=[
        ("Eligible ABB", rupees(abb_value)), ("Multiplier", f"{multiplier:g}×"), ("Loan", rupees(v))],
        assumptions=["the multiplier is the lender's program figure; it was given, not assumed"])


def banking_emi_capacity(monthly_inflow: float, inflow_to_emi: float) -> Result:
    f = "Qualified monthly business inflow ÷ approved inflow-to-EMI factor (gives the EMI, not income)"
    inputs = dict(monthly_inflow=monthly_inflow, inflow_to_emi=inflow_to_emi)
    if bad := _check("EMI by banking inflow", f, inputs, inputs, positive=("monthly_inflow", "inflow_to_emi")):
        return bad
    v = monthly_inflow / inflow_to_emi
    return Result("EMI by banking inflow", round(v), f, inputs, rows=[
        ("Monthly eligible inflow", rupees(monthly_inflow)), ("Inflow-to-EMI factor", f"{inflow_to_emi:g}"),
        ("Eligible EMI", rupees(v))], assumptions=["the factor is the lender's program figure"])


def income_multiple_loan(income: float, multiplier: float, basis: str) -> Result:
    f = f"Eligible {basis} income × approved multiplier"
    inputs = dict(income=income, multiplier=multiplier)
    if bad := _check("Loan by income multiple", f, inputs, inputs, positive=("income", "multiplier")):
        return bad
    v = income * multiplier
    return Result("Loan by income multiple", round(v), f, inputs, rows=[
        (f"Eligible {basis} income", rupees(income)), ("Multiplier", f"{multiplier:g}×"), ("Loan", rupees(v))],
        assumptions=["the multiplier is the lender's program figure"],
        warnings=["compare with the FOIR limit: the lower one applies"])


def net_rental_income(gross_rent: float, vacancy: Optional[float] = None, expenses: Optional[float] = None) -> Result:
    f = "Gross monthly rent × (1 − vacancy / haircut) − property expenses"
    inputs = dict(gross_rent=gross_rent, vacancy=vacancy, expenses=expenses)
    if bad := _check("Net rental income", f, inputs, dict(gross_rent=gross_rent), positive=("gross_rent",),
                     nonneg=("expenses",), fracs=dict(vacancy=vacancy)):
        return bad
    v = max(gross_rent * (1 - (vacancy or 0)) - (expenses or 0), 0)
    r = Result("Net rental income", round(v), f, inputs, rows=[
        ("Gross rent", rupees(gross_rent)), ("Vacancy / haircut", _pct(vacancy or 0)),
        ("Property expenses", rupees(expenses or 0)), ("Net rent", rupees(v))])
    if vacancy is None:
        r.assumptions.append("no vacancy haircut (not given)")
    r.warnings.append("do not count the same rent again inside business income")
    return r


def operating_surplus(receipts: float, operating_costs: float) -> Result:
    f = "Monthly operating receipts − operating costs (fuel, driver, repairs, insurance; no EMI)"
    inputs = dict(receipts=receipts, operating_costs=operating_costs)
    if bad := _check("Operating surplus", f, inputs, inputs, nonneg=("receipts", "operating_costs")):
        return bad
    v = receipts - operating_costs
    r = Result("Operating surplus", round(v), f, inputs, rows=[
        ("Receipts", rupees(receipts)), ("Operating costs", rupees(operating_costs)), ("Surplus", rupees(v))],
        assumptions=["cash costs only; depreciation and EMIs are not deducted"])
    if v <= 0:
        r.warnings.append("no surplus to service a loan")
    return r


def education_income(parent_income: float, coapplicant_income: Optional[float] = None,
                     recognition: Optional[float] = None, student_future_income: Optional[float] = None,
                     student_factor: Optional[float] = None) -> Result:
    f = "(Parent + co-applicant income) × recognition + student's future income × approved factor"
    inputs = dict(parent_income=parent_income, coapplicant_income=coapplicant_income, recognition=recognition,
                  student_future_income=student_future_income, student_factor=student_factor)
    if bad := _check("Recognised income (education loan)", f, inputs, dict(parent_income=parent_income),
                     nonneg=("parent_income", "coapplicant_income", "student_future_income"),
                     fracs=dict(recognition=recognition, student_factor=student_factor)):
        return bad
    k = 1.0 if recognition is None else recognition
    fam = (parent_income + (coapplicant_income or 0)) * k
    stu = (student_future_income or 0) * (student_factor or 0)
    r = Result("Recognised income (education loan)", round(fam + stu), f, inputs, rows=[
        ("Parents / co-applicants recognised", rupees(fam)), ("Student future income counted", rupees(stu)),
        ("Recognised monthly income", rupees(fam + stu))])
    if student_future_income and not student_factor:
        r.assumptions.append("student's future income not counted (no lender factor given)")
    return r


# ------------------------------------------------------------------ obligations and FOIR
def counted_obligations(existing_emi: float, card_outstanding: Optional[float] = None,
                        card_factor: Optional[float] = None, other_obligations: Optional[float] = None,
                        bt_emi_removed: Optional[float] = None) -> Result:
    f = "max(0, EMIs + card outstanding × card factor + other obligations − verified BT EMI)"
    inputs = dict(existing_emi=existing_emi, card_outstanding=card_outstanding, card_factor=card_factor,
                  other_obligations=other_obligations, bt_emi_removed=bt_emi_removed)
    if bad := _check("Counted monthly obligations", f, inputs, dict(existing_emi=existing_emi),
                     nonneg=("existing_emi", "card_outstanding", "other_obligations", "bt_emi_removed"),
                     fracs=dict(card_factor=card_factor)):
        return bad
    if card_outstanding and card_factor is None:
        return _missing("Counted monthly obligations", f,
                        ["card_factor (the lender's share of the card outstanding, e.g. 5%)"], inputs)
    card = (card_outstanding or 0) * (card_factor or 0)
    v = max(existing_emi + card + (other_obligations or 0) - (bt_emi_removed or 0), 0)
    r = Result("Counted monthly obligations", round(v), f, inputs, rows=[
        ("Existing EMIs", rupees(existing_emi)), ("Card proxy", rupees(card)),
        ("Other obligations", rupees(other_obligations or 0)), ("BT EMI removed", rupees(bt_emi_removed or 0)),
        ("Counted obligations", rupees(v))])
    if bt_emi_removed:
        r.warnings.append("a BT EMI is removed only when the lender permits it and closure is verified")
    return r


def available_emi(monthly_income: float, foir: float, existing_emi: Optional[float] = None) -> Result:
    f = "max(0, Income × FOIR − counted obligations)"
    inputs = dict(monthly_income=monthly_income, foir=foir, existing_emi=existing_emi)
    if bad := _check("Available EMI", f, inputs, dict(monthly_income=monthly_income, foir=foir),
                     positive=("monthly_income",), nonneg=("existing_emi",), fracs=dict(foir=foir)):
        return bad
    cap = monthly_income * foir
    v = max(cap - (existing_emi or 0), 0)
    r = Result("Available EMI", round(v), f, inputs, rows=[
        ("Total EMI allowed (income × FOIR)", rupees(cap)), ("Counted obligations", rupees(existing_emi or 0)),
        ("Available for a new EMI", rupees(v))])
    if v == 0:
        r.warnings.append("existing obligations already use the whole FOIR")
    return r


def post_loan_foir(monthly_income: float, principal: float, roi: float, years: float,
                   existing_emi: Optional[float] = None) -> Result:
    f = "(Counted obligations + EMI of the requested loan) ÷ income"
    inputs = dict(monthly_income=monthly_income, principal=principal, roi=roi, years=years, existing_emi=existing_emi)
    if bad := _check("FOIR after the loan", f, inputs, dict(monthly_income=monthly_income, principal=principal,
                                                             roi=roi, years=years),
                     positive=("monthly_income", "principal"), nonneg=("existing_emi",), rate=(roi, years)):
        return bad
    e = principal * factor(roi, years)
    v = ((existing_emi or 0) + e) / monthly_income
    return Result("FOIR after the loan", round(v, 4), f, inputs, rows=[
        ("EMI of the requested loan", rupees(e)), ("Counted obligations", rupees(existing_emi or 0)),
        ("Monthly income", rupees(monthly_income)), ("FOIR after the loan", _pct(v)),
        ("Monthly surplus after debt", rupees(monthly_income - (existing_emi or 0) - e))],
        assumptions=["this is the minimum FOIR a lender must allow for the requested amount"])


def required_income(foir: float, principal: float, roi: float, years: float, existing_emi: Optional[float] = None) -> Result:
    f = "(Counted obligations + EMI of the requested loan) ÷ FOIR"
    inputs = dict(foir=foir, principal=principal, roi=roi, years=years, existing_emi=existing_emi)
    if bad := _check("Income required", f, inputs, dict(foir=foir, principal=principal, roi=roi, years=years),
                     positive=("foir", "principal"), nonneg=("existing_emi",), fracs=dict(foir=foir), rate=(roi, years)):
        return bad
    e = principal * factor(roi, years)
    v = ((existing_emi or 0) + e) / foir
    return Result("Income required", round(v), f, inputs, rows=[
        ("EMI of the requested loan", rupees(e)), ("Counted obligations", rupees(existing_emi or 0)),
        ("FOIR", _pct(foir)), ("Monthly income required", rupees(v))])


def residual_income(monthly_income: float, existing_emi: Optional[float] = None, proposed_emi: Optional[float] = None,
                    living_costs: Optional[float] = None) -> Result:
    f = "Income − counted EMIs − proposed EMI − living costs"
    inputs = dict(monthly_income=monthly_income, existing_emi=existing_emi, proposed_emi=proposed_emi,
                  living_costs=living_costs)
    if bad := _check("Residual (disposable) income", f, inputs, dict(monthly_income=monthly_income),
                     positive=("monthly_income",), nonneg=("existing_emi", "proposed_emi", "living_costs")):
        return bad
    v = monthly_income - (existing_emi or 0) - (proposed_emi or 0) - (living_costs or 0)
    r = Result("Residual (disposable) income", round(v), f, inputs, rows=[
        ("Income", rupees(monthly_income)), ("Existing EMIs", rupees(existing_emi or 0)),
        ("Proposed EMI", rupees(proposed_emi or 0)), ("Living costs", rupees(living_costs or 0)),
        ("Left each month", rupees(v))])
    if living_costs is None:
        r.assumptions.append("living costs not deducted (not given)")
    if v < 0:
        r.warnings.append("the commitments exceed the income")
    return r


def stress_foir(monthly_income: float, principal: float, roi: float, years: float, rate_shock: float,
                income_drop: Optional[float] = None, existing_emi: Optional[float] = None) -> Result:
    f = "(Counted obligations + EMI at rate + shock) ÷ (income × (1 − income drop))"
    inputs = dict(monthly_income=monthly_income, principal=principal, roi=roi, years=years, rate_shock=rate_shock,
                  income_drop=income_drop, existing_emi=existing_emi)
    if bad := _check("Stressed FOIR", f, inputs, dict(monthly_income=monthly_income, principal=principal, roi=roi,
                                                       years=years, rate_shock=rate_shock),
                     positive=("monthly_income", "principal"), nonneg=("existing_emi",),
                     fracs=dict(income_drop=income_drop), rate=(roi, years)):
        return bad
    if income_drop == 1:
        return _missing("Stressed FOIR", f, ["an income drop of 100% leaves no income"], inputs)
    e = principal * factor(roi + rate_shock, years)
    inc = monthly_income * (1 - (income_drop or 0))
    v = ((existing_emi or 0) + e) / inc
    return Result("Stressed FOIR", round(v, 4), f, inputs, rows=[
        ("Stressed EMI", rupees(e)), ("Stressed income", rupees(inc)), ("Stressed FOIR", _pct(v))],
        assumptions=["a sensitivity test, not a lender rule"])


# ------------------------------------------------------------------ caps and eligibility
def ltv_cap(value: float, ltv: float, haircut: Optional[float] = None, prior_lien: Optional[float] = None) -> Result:
    f = "Value × (1 − haircut) × LTV − prior lien"
    inputs = dict(value=value, ltv=ltv, haircut=haircut, prior_lien=prior_lien)
    if bad := _check("Loan by LTV", f, inputs, dict(value=value, ltv=ltv), positive=("value",),
                     nonneg=("prior_lien",), fracs=dict(ltv=ltv, haircut=haircut)):
        return bad
    eligible = value * (1 - (haircut or 0))
    gross = eligible * ltv
    v = max(gross - (prior_lien or 0), 0)
    r = Result("Loan by LTV", round(v), f, inputs, rows=[
        ("Value", rupees(value)), ("Haircut", _pct(haircut or 0)), ("Eligible value", rupees(eligible)),
        ("LTV", _pct(ltv)), ("Gross LTV limit", rupees(gross)), ("Prior lien", rupees(prior_lien or 0)),
        ("Loan by LTV", rupees(v))], assumptions=["the LTV is the lender's (given, never assumed)"])
    if prior_lien and v == 0:
        r.warnings.append("the prior lien already uses the whole LTV")
    return r


def blended_ltv(existing_secured: float, new_loan: float, value: float) -> Result:
    f = "(Existing secured balance + proposed loan) ÷ accepted value"
    inputs = dict(existing_secured=existing_secured, new_loan=new_loan, value=value)
    if bad := _check("Combined LTV", f, inputs, inputs, positive=("value",), nonneg=("existing_secured", "new_loan")):
        return bad
    v = (existing_secured + new_loan) / value
    r = Result("Combined LTV", round(v, 4), f, inputs, rows=[
        ("Total secured exposure", rupees(existing_secured + new_loan)), ("Value", rupees(value)), ("Combined LTV", _pct(v))])
    if v > 1:
        r.warnings.append("total secured debt exceeds the value")
    return r


def collateral_coverage(value: float, exposure: float) -> Result:
    f = "Eligible collateral value ÷ total secured exposure"
    inputs = dict(value=value, exposure=exposure)
    if bad := _check("Collateral coverage", f, inputs, inputs, positive=("exposure",), nonneg=("value",)):
        return bad
    v = value / exposure
    return Result("Collateral coverage", round(v, 2), f, inputs, rows=[("Collateral coverage", _times(v))])


def net_realisable_value(fair_value: float, disposal_costs: float) -> Result:
    f = "Fair value − disposal expenses"
    inputs = dict(fair_value=fair_value, disposal_costs=disposal_costs)
    if bad := _check("Net realisable value", f, inputs, inputs, nonneg=("fair_value", "disposal_costs")):
        return bad
    v = max(fair_value - disposal_costs, 0)
    return Result("Net realisable value", round(v), f, inputs, rows=[("Net realisable value", rupees(v))],
                  assumptions=["a forced-sale value may be specified separately by the lender"])


def eligible_asset_value(invoice_ex_gst: float, gst_rate: Optional[float] = None,
                         gst_financed: Optional[float] = None, other_costs: Optional[float] = None,
                         valuation: Optional[float] = None, valuation_haircut: Optional[float] = None) -> Result:
    """Machinery / equipment basis: invoice before GST + the part of GST the lender finances (recoverable input credit
    is usually not financed) + eligible installation; for a used or refinanced asset, the lower of that and the
    valuation after haircut."""
    f = "min(Invoice ex-GST + GST × financed share + eligible costs, valuation × (1 − haircut))"
    inputs = dict(invoice_ex_gst=invoice_ex_gst, gst_rate=gst_rate, gst_financed=gst_financed, other_costs=other_costs,
                  valuation=valuation, valuation_haircut=valuation_haircut)
    if bad := _check("Eligible asset value", f, inputs, dict(invoice_ex_gst=invoice_ex_gst), positive=("invoice_ex_gst",),
                     nonneg=("other_costs", "valuation", "gst_rate"),
                     fracs=dict(gst_financed=gst_financed, valuation_haircut=valuation_haircut)):
        return bad
    gst = invoice_ex_gst * (gst_rate or 0) * (gst_financed or 0)
    basis = invoice_ex_gst + gst + (other_costs or 0)
    rows = [("Invoice before GST", rupees(invoice_ex_gst)), ("GST financed", rupees(gst)),
            ("Other eligible costs", rupees(other_costs or 0)), ("Cost basis", rupees(basis))]
    v = basis
    r = Result("Eligible asset value", None, f, inputs)
    if valuation is not None:
        adj = valuation * (1 - (valuation_haircut or 0))
        rows.append(("Valuation after haircut", rupees(adj)))
        v = min(basis, adj)
    if not gst_financed:
        r.assumptions.append("GST not financed (recoverable input credit, or no financed share given)")
    r.value, r.rows = round(v), rows + [("Eligible asset value", rupees(v))]
    return r


def ltc(loan: float, cost: float, existing_debt: Optional[float] = None) -> Result:
    f = "(Proposed loan + existing project debt) ÷ eligible project cost"
    inputs = dict(loan=loan, cost=cost, existing_debt=existing_debt)
    if bad := _check("Loan to cost", f, inputs, dict(loan=loan, cost=cost), positive=("cost",),
                     nonneg=("loan", "existing_debt")):
        return bad
    v = (loan + (existing_debt or 0)) / cost
    return Result("Loan to cost", round(v, 4), f, inputs, rows=[
        ("Total project debt", rupees(loan + (existing_debt or 0))), ("Project cost", rupees(cost)), ("LTC", _pct(v))])


def ltc_cap(cost: float, ltc_limit: float, existing_debt: Optional[float] = None) -> Result:
    f = "max(0, eligible cost × LTC (or cost-funding share) − existing project debt)"
    inputs = dict(cost=cost, ltc_limit=ltc_limit, existing_debt=existing_debt)
    if bad := _check("Loan by LTC", f, inputs, dict(cost=cost, ltc_limit=ltc_limit), positive=("cost",),
                     nonneg=("existing_debt",), fracs=dict(ltc_limit=ltc_limit)):
        return bad
    gross = cost * ltc_limit
    v = max(gross - (existing_debt or 0), 0)
    return Result("Loan by LTC", round(v), f, inputs, rows=[
        ("Eligible cost", rupees(cost)), ("LTC", _pct(ltc_limit)), ("Gross LTC limit", rupees(gross)),
        ("Existing project debt", rupees(existing_debt or 0)), ("Loan by LTC", rupees(v))],
        assumptions=["the LTC is the lender's (given, never assumed)"])


def cash_available(cfads: Optional[float], pat: Optional[float], depreciation: Optional[float],
                   interest: Optional[float]) -> Tuple[Optional[float], str]:
    """The cash for debt service (user, 2026-11-01): CFADS when given, else PAT + depreciation + interest."""
    if cfads is not None:
        return cfads, "CFADS as given"
    if None not in (pat, depreciation, interest):
        return pat + depreciation + interest, "PAT + depreciation + interest (no CFADS given)"
    return None, ""


def dscr_headroom(min_dscr: float, cfads: Optional[float] = None, pat: Optional[float] = None,
                  depreciation: Optional[float] = None, interest: Optional[float] = None,
                  existing_debt_service: Optional[float] = None) -> Result:
    f = "max(0, cash for debt service ÷ minimum DSCR − existing annual debt service)"
    inputs = dict(min_dscr=min_dscr, cfads=cfads, pat=pat, depreciation=depreciation, interest=interest,
                  existing_debt_service=existing_debt_service)
    cash, basis = cash_available(cfads, pat, depreciation, interest)
    need = dict(min_dscr=min_dscr, cash=cash)
    if bad := _check("New annual debt service allowed (DSCR)", f, inputs, need, positive=("min_dscr",),
                     nonneg=("existing_debt_service",)):
        if cash is None:
            bad.warnings = ["missing input: CFADS, or PAT + depreciation + interest"] + \
                           [w for w in bad.warnings if "cash" not in w]
        return bad
    room = max(cash / min_dscr - (existing_debt_service or 0), 0)
    r = Result("New annual debt service allowed (DSCR)", round(room), f, inputs, rows=[
        ("Cash for debt service", f"{rupees(cash)} ({basis})"), ("Minimum DSCR", f"{min_dscr:g}"),
        ("Total debt service allowed", rupees(cash / min_dscr)),
        ("Existing annual debt service", rupees(existing_debt_service or 0)), ("Room for new debt service", rupees(room))],
        assumptions=["the minimum DSCR is the lender's (given, never assumed)"])
    if existing_debt_service is None:
        r.assumptions.append("no existing debt service given; it is taken as zero")
    return r


def max_by_dscr(min_dscr: float, roi: float, years: float, cfads: Optional[float] = None,
                pat: Optional[float] = None, depreciation: Optional[float] = None, interest: Optional[float] = None,
                existing_debt_service: Optional[float] = None) -> Result:
    f = "PV of (DSCR room ÷ 12) at the rate over the tenure"
    h = dscr_headroom(min_dscr, cfads, pat, depreciation, interest, existing_debt_service)
    inputs = {**h.inputs, "roi": roi, "years": years}
    if h.value is None:
        h.name, h.formula, h.inputs = "Loan by DSCR", f, inputs
        return h
    if bad := _check("Loan by DSCR", f, inputs, dict(roi=roi, years=years), rate=(roi, years)):
        return bad
    v = pv(h.value / 12, roi, years)
    return Result("Loan by DSCR", round(v), f, inputs, rows=h.rows + [
        ("Monthly EMI room", rupees(h.value / 12)), ("Loan by DSCR", rupees(v))],
        assumptions=h.assumptions + ["level monthly EMIs; yearly debt service taken as 12 EMIs"])


def dscr_cfads(cfads: float, annual_debt_service: float) -> Result:
    f = "CFADS ÷ total annual debt service (principal + interest)"
    inputs = dict(cfads=cfads, annual_debt_service=annual_debt_service)
    if bad := _check("DSCR (CFADS)", f, inputs, inputs, positive=("annual_debt_service",)):
        return bad
    v = cfads / annual_debt_service
    return Result("DSCR (CFADS)", round(v, 2), f, inputs, rows=[
        ("CFADS", rupees(cfads)), ("Annual debt service", rupees(annual_debt_service)), ("DSCR", _ratio(v))])


def dscr_after_loan(principal: float, roi: float, years: float, cfads: Optional[float] = None,
                    pat: Optional[float] = None, depreciation: Optional[float] = None,
                    interest: Optional[float] = None, existing_debt_service: Optional[float] = None) -> Result:
    f = "Cash for debt service ÷ (existing annual debt service + 12 × EMI of the proposed loan)"
    inputs = dict(principal=principal, roi=roi, years=years, cfads=cfads, pat=pat, depreciation=depreciation,
                  interest=interest, existing_debt_service=existing_debt_service)
    cash, basis = cash_available(cfads, pat, depreciation, interest)
    if bad := _check("DSCR after the loan", f, inputs, dict(principal=principal, roi=roi, years=years, cash=cash),
                     positive=("principal",), nonneg=("existing_debt_service",), rate=(roi, years)):
        return bad
    e = principal * factor(roi, years)
    ds = (existing_debt_service or 0) + 12 * e
    v = cash / ds
    r = Result("DSCR after the loan", round(v, 2), f, inputs, rows=[
        ("Cash for debt service", f"{rupees(cash)} ({basis})"), ("Proposed EMI", rupees(e)),
        ("Total annual debt service", rupees(ds)), ("DSCR", _ratio(v))])
    if pat is not None and cfads is None and existing_debt_service is None:
        r.warnings.append("interest is added back while no existing debt service is given: include the existing "
                          "loans' principal and interest, or the DSCR is overstated")
    return r


def dscr_series(cfads_by_year: Dict[str, float], debt_service_by_year: Dict[str, float]) -> Result:
    f = "Average DSCR = Σ CFADS ÷ Σ debt service (weighted); minimum = lowest yearly DSCR"
    years = [y for y in (cfads_by_year or {}) if y in (debt_service_by_year or {})]
    inputs = dict(years=years)
    if not years:
        return _missing("DSCR over the tenure", f, ["CFADS and debt service for the same years"], inputs)
    if any((debt_service_by_year[y] or 0) <= 0 for y in years):
        return _missing("DSCR over the tenure", f, ["debt service must be above zero in every year"], inputs)
    ratios = {y: cfads_by_year[y] / debt_service_by_year[y] for y in years}
    avg = sum(cfads_by_year[y] for y in years) / sum(debt_service_by_year[y] for y in years)
    low = min(ratios, key=ratios.get)
    return Result("DSCR over the tenure", round(avg, 2), f, inputs,
                  rows=[(y, _ratio(v)) for y, v in ratios.items()] + [
                      ("Average DSCR (weighted)", _ratio(avg)), ("Minimum DSCR", f"{_ratio(ratios[low])} ({low})")],
                  assumptions=["the average is total CFADS over total debt service, not the mean of yearly ratios"])


def projected_cfads(collections: float, operating_costs: float, taxes: Optional[float] = None) -> Result:
    f = "Projected collections − cash operating costs − taxes and mandatory payments"
    inputs = dict(collections=collections, operating_costs=operating_costs, taxes=taxes)
    if bad := _check("Projected CFADS", f, inputs, dict(collections=collections, operating_costs=operating_costs),
                     nonneg=("collections", "operating_costs", "taxes")):
        return bad
    v = collections - operating_costs - (taxes or 0)
    return Result("Projected CFADS", round(v), f, inputs, rows=[
        ("Collections", rupees(collections)), ("Operating costs", rupees(operating_costs)), ("Taxes", rupees(taxes or 0)),
        ("CFADS", rupees(v))], assumptions=["a single 12-month estimate; construction finance needs period-by-period flows"])


def llcr(cfads_by_period: Dict[str, float], rate: float, debt_outstanding: float) -> Result:
    f = "NPV of CFADS over the loan (or project) life ÷ debt outstanding"
    flows = [v for v in (cfads_by_period or {}).values() if v is not None]
    inputs = dict(periods=len(flows), rate=rate, debt_outstanding=debt_outstanding)
    if bad := _check("LLCR / PLCR", f, inputs, dict(cfads=flows or None, rate=rate, debt_outstanding=debt_outstanding),
                     positive=("debt_outstanding",), nonneg=("rate",)):
        return bad
    present = sum(c / (1 + rate / 100) ** t for t, c in enumerate(flows, 1))
    v = present / debt_outstanding
    return Result("LLCR / PLCR", round(v, 2), f, inputs, rows=[
        ("NPV of CFADS", rupees(present)), ("Debt outstanding", rupees(debt_outstanding)), ("Cover", _times(v))],
        assumptions=["CFADS received at the end of each period; over the loan life it is the LLCR, over the project "
                     "life the PLCR"])


def final_cap(caps: Dict[str, Optional[float]], min_ticket: Optional[float] = None) -> Result:
    """The indicative loan: the lowest applicable cap. Every cap within ₹1 of the lowest is reported as binding (a
    workbook's IF(X=Y) order hides ties). A promoter or equity shortfall is never a cap. Below the minimum ticket the
    loan is not available."""
    f = "min(applicable caps); minimum ticket as a gate"
    used = {k: v for k, v in caps.items() if v is not None}
    inputs = dict(caps=used, min_ticket=min_ticket)
    if not used:
        return _missing("Indicative loan", f, ["at least one cap"], inputs)
    low = max(min(used.values()), 0)
    binding = [k for k, v in used.items() if v - low <= 1]
    rows = [(f"Cap: {k}", rupees(max(v, 0))) for k, v in used.items()]
    r = Result("Indicative loan", round(low), f, inputs, rows=rows + [
        ("Indicative loan", rupees(low)), ("Binding", ", ".join(binding))])
    if min_ticket is not None and low < min_ticket:
        r.value, r.status = None, "Unverified"
        r.warnings.append(f"{rupees(low)} is below the minimum ticket of {rupees(min_ticket)}: not available")
    elif low <= 0:
        r.warnings.append("no capacity: " + ", ".join(binding) + " leaves nothing to lend")
    return r


def lrd_eligibility(monthly_rent: float, roi: float, years: float, rent_haircut: Optional[float] = None,
                    rent_share: Optional[float] = None, property_value: Optional[float] = None,
                    ltv: Optional[float] = None, lender_cap: Optional[float] = None,
                    mortgage_acceptable: Optional[bool] = None, lease_years_left: Optional[float] = None) -> Result:
    """LRD on rent alone (the LRD master): 90% of the mortgaged property's eligible rent services the EMI; no other
    income is added and existing EMIs are not subtracted; the loan is the lowest of the rent-supported, LTV and
    ticket amounts, and nothing when the property is not acceptable as security."""
    f = "min(PV of eligible rent × 90%, value × LTV, lender cap); eligible rent = rent × (1 − haircut)"
    inputs = dict(monthly_rent=monthly_rent, roi=roi, years=years, rent_haircut=rent_haircut, rent_share=rent_share,
                  property_value=property_value, ltv=ltv, lender_cap=lender_cap,
                  mortgage_acceptable=mortgage_acceptable, lease_years_left=lease_years_left)
    if bad := _check("LRD loan", f, inputs, dict(monthly_rent=monthly_rent, roi=roi, years=years),
                     positive=("monthly_rent",), nonneg=("property_value", "lender_cap", "lease_years_left"),
                     fracs=dict(rent_haircut=rent_haircut, rent_share=rent_share, ltv=ltv), rate=(roi, years)):
        return bad
    r = Result("LRD loan", None, f, inputs)
    share = LRD_RENT_SHARE if rent_share is None else rent_share
    if rent_share is None:
        r.assumptions.append("90% of eligible rent services the EMI (the LRD master's rule)")
    n_years = years if lease_years_left is None else min(years, lease_years_left)
    if lease_years_left is None:
        r.assumptions.append("the lease runs at least as long as the tenure (lease term not given)")
    elif lease_years_left < years:
        r.warnings.append(f"tenure cut to the {lease_years_left:g} years left on the lease")
    eligible = monthly_rent * (1 - (rent_haircut or 0))
    emi_room = eligible * share
    by_rent = pv(emi_room, roi, n_years)
    caps = {"rent (EMI)": by_rent}
    if property_value is not None and ltv is not None:
        caps["LTV"] = property_value * ltv
    else:
        r.warnings.append("no property value or LTV: the LTV limit is not applied")
    if lender_cap is not None:
        caps["lender cap"] = lender_cap
    low = min(caps.values())
    r.rows = [("Eligible rent", rupees(eligible)), ("EMI from rent", rupees(emi_room))] + \
             [(f"Loan by {k}", rupees(v)) for k, v in caps.items()]
    if mortgage_acceptable is False:
        r.value, r.status = None, "Unverified"
        r.warnings.append("the property is not acceptable as security: no LRD")
        return r
    if mortgage_acceptable is None:
        r.assumptions.append("the property is assumed acceptable as security (legal check pending)")
    r.value = round(low)
    r.rows.append(("LRD loan", rupees(low)))
    r.rows.append(("Binding", ", ".join(k for k, v in caps.items() if v - low <= 1)))
    r.assumptions.append("existing EMIs are not subtracted in this rent-only model; a lender may still apply them")
    return r


# ------------------------------------------------------------------ margins, gates
def own_contribution(cost: float, loan: float, upfront_costs: Optional[float] = None,
                     funds_available: Optional[float] = None) -> Result:
    f = "max(0, cost − loan) + costs paid upfront; shortfall = that − funds available"
    inputs = dict(cost=cost, loan=loan, upfront_costs=upfront_costs, funds_available=funds_available)
    if bad := _check("Own contribution", f, inputs, dict(cost=cost, loan=loan), positive=("cost",),
                     nonneg=("loan", "upfront_costs", "funds_available")):
        return bad
    margin = max(cost - loan, 0)
    need = margin + (upfront_costs or 0)
    r = Result("Own contribution", round(need), f, inputs, rows=[
        ("Cost", rupees(cost)), ("Loan", rupees(loan)), ("Margin (cost − loan)", rupees(margin)),
        ("Costs paid upfront", rupees(upfront_costs or 0)), ("Own funds needed", rupees(need)),
        ("Margin share", _pct(margin / cost))])
    if funds_available is not None:
        gap = need - funds_available
        r.rows.append(("Shortfall" if gap > 0 else "Funds left over", rupees(abs(gap))))
        if gap > 0:
            r.warnings.append(f"a funding gap of {rupees(gap)}: the borrower must bring it; the loan does not rise")
    if loan > cost:
        r.warnings.append("the loan is more than the cost")
    return r


def tenure_by_age(age: float, retirement_age: float, product_max_years: Optional[float] = None) -> Result:
    f = "min(product maximum, retirement / maturity age − current age)"
    inputs = dict(age=age, retirement_age=retirement_age, product_max_years=product_max_years)
    if bad := _check("Maximum tenure by age", f, inputs, dict(age=age, retirement_age=retirement_age),
                     positive=("age", "retirement_age"), nonneg=("product_max_years",)):
        return bad
    by_age = max(retirement_age - age, 0)
    v = by_age if product_max_years is None else min(by_age, product_max_years)
    r = Result("Maximum tenure by age", v, f, inputs, rows=[
        ("Years to the age limit", f"{by_age:g}"), ("Product maximum", f"{product_max_years:g}" if product_max_years else "not given"),
        ("Maximum tenure", f"{v:g} years")], assumptions=["the age limit is the lender's (given)"])
    if v == 0:
        r.warnings.append("the applicant is already at the age limit")
    return r


def asset_tenure_check(tenure_years: float, asset_age: Optional[float] = None,
                       max_age_at_maturity: Optional[float] = None, residual_life_years: Optional[float] = None) -> Result:
    f = "Allowed tenure = min(maximum age at maturity − asset age, residual useful life)"
    inputs = dict(tenure_years=tenure_years, asset_age=asset_age, max_age_at_maturity=max_age_at_maturity,
                  residual_life_years=residual_life_years)
    limits = {}
    if max_age_at_maturity is not None and asset_age is not None:
        limits["age at maturity"] = max(max_age_at_maturity - asset_age, 0)
    if residual_life_years is not None:
        limits["residual life"] = residual_life_years
    if bad := _check("Asset age / life check", f, inputs, dict(tenure_years=tenure_years, limit=limits or None),
                     positive=("tenure_years",), nonneg=("asset_age", "residual_life_years")):
        if not limits:
            bad.warnings = ["missing input: asset age with the maximum age at maturity, or the residual life"]
        return bad
    allowed = min(limits.values())
    r = Result("Asset age / life check", allowed, f, inputs,
               rows=[(f"Limit by {k}", f"{v:g} years") for k, v in limits.items()] + [
                   ("Tenure asked", f"{tenure_years:g} years"), ("Allowed tenure", f"{allowed:g} years"),
                   ("Check", "pass" if tenure_years <= allowed else "fail")])
    if tenure_years > allowed:
        r.warnings.append(f"the tenure of {tenure_years:g} years runs past the asset's limit of {allowed:g} years")
    return r


# ------------------------------------------------------------------ BT, fees, refinance
def bt_break_even(transfer_cost: float, monthly_saving: float) -> Result:
    f = "Total switching cost ÷ monthly EMI saving"
    inputs = dict(transfer_cost=transfer_cost, monthly_saving=monthly_saving)
    if bad := _check("BT break-even", f, inputs, inputs, nonneg=("transfer_cost",)):
        return bad
    if monthly_saving <= 0:
        r = _missing("BT break-even", f, [], inputs)
        r.warnings = ["no monthly saving: the switch never breaks even"]
        return r
    v = transfer_cost / monthly_saving
    return Result("BT break-even", round(v, 1), f, inputs, rows=[("Break-even", f"{math.ceil(v)} months")],
                  assumptions=["simple break-even, without time value; a reset tenure can raise lifetime interest"])


def bt_npv(monthly_saving: float, months: float, discount_rate: float, switching_cost: float) -> Result:
    f = "PV of the monthly savings at the discount rate − switching cost"
    inputs = dict(monthly_saving=monthly_saving, months=months, discount_rate=discount_rate,
                  switching_cost=switching_cost)
    if bad := _check("BT NPV", f, inputs, inputs, positive=("months",), nonneg=("discount_rate", "switching_cost")):
        return bad
    present = pv(monthly_saving, discount_rate, months / 12)
    v = present - switching_cost
    r = Result("BT NPV", round(v), f, inputs, rows=[
        ("PV of savings", rupees(present)), ("Switching cost", rupees(switching_cost)), ("NPV", rupees(v))],
        assumptions=["the discount rate is a choice, not a lender figure"])
    if v <= 0:
        r.warnings.append("the switch does not pay at this discount rate")
    return r


def processing_fee(amount: float, fee_rate: float, fixed_fee: Optional[float] = None,
                   gst_rate: Optional[float] = None) -> Result:
    f = "Amount × fee rate + fixed fee; GST on the fee shown separately"
    inputs = dict(amount=amount, fee_rate=fee_rate, fixed_fee=fixed_fee, gst_rate=gst_rate)
    if bad := _check("Processing fee", f, inputs, dict(amount=amount, fee_rate=fee_rate), positive=("amount",),
                     nonneg=("fixed_fee",), fracs=dict(fee_rate=fee_rate, gst_rate=gst_rate)):
        return bad
    fee = amount * fee_rate + (fixed_fee or 0)
    r = Result("Processing fee", round(fee), f, inputs, rows=[("Fee", rupees(fee))])
    if gst_rate is not None:
        r.rows += [("GST on fee", rupees(fee * gst_rate)), ("Fee with GST", rupees(fee * (1 + gst_rate)))]
    return r


def net_disbursal(sanction: float, fees: Optional[float] = None, insurance: Optional[float] = None,
                  other_deductions: Optional[float] = None, bt_settlement: Optional[float] = None) -> Result:
    f = "Sanction − fees (with tax) − insurance − other deductions − BT settlement"
    inputs = dict(sanction=sanction, fees=fees, insurance=insurance, other_deductions=other_deductions,
                  bt_settlement=bt_settlement)
    if bad := _check("Net disbursal", f, inputs, dict(sanction=sanction), positive=("sanction",),
                     nonneg=("fees", "insurance", "other_deductions", "bt_settlement")):
        return bad
    ded = (fees or 0) + (insurance or 0) + (other_deductions or 0) + (bt_settlement or 0)
    v = sanction - ded
    r = Result("Net disbursal", round(v), f, inputs, rows=[
        ("Sanction", rupees(sanction)), ("Fees", rupees(fees or 0)), ("Insurance", rupees(insurance or 0)),
        ("Other deductions", rupees(other_deductions or 0)), ("BT settlement", rupees(bt_settlement or 0)),
        ("Net cash received", rupees(v))], assumptions=["the sanction amount is not the cash received"])
    if v < 0:
        r.warnings.append("the deductions are more than the sanction")
    return r


def refinance(eligible_loan: float, outstanding_amount: float, foreclosure_rate: Optional[float] = None,
              cash_out: Optional[float] = None) -> Result:
    """Refinance / BT with top-up: the new eligible loan must already be worked out WITHOUT the EMI of the loan being
    closed (the Industrial Machinery workbook's B23 counts that loan twice, audit §4.11)."""
    f = "Eligible loan − outstanding × (1 + foreclosure charge) − cash-out asked"
    inputs = dict(eligible_loan=eligible_loan, outstanding=outstanding_amount, foreclosure_rate=foreclosure_rate,
                  cash_out=cash_out)
    if bad := _check("Refinance surplus / gap", f, inputs, dict(eligible_loan=eligible_loan, outstanding=outstanding_amount),
                     nonneg=("eligible_loan", "outstanding", "cash_out"), fracs=dict(foreclosure_rate=foreclosure_rate)):
        return bad
    closure = outstanding_amount * (1 + (foreclosure_rate or 0))
    need = closure + (cash_out or 0)
    v = eligible_loan - need
    r = Result("Refinance surplus / gap", round(v), f, inputs, rows=[
        ("Eligible new loan", rupees(eligible_loan)), ("Closure amount", rupees(closure)),
        ("Cash-out asked", rupees(cash_out or 0)), ("Funding need", rupees(need)),
        ("Net cash-out possible", rupees(max(eligible_loan - closure, 0))),
        ("Surplus" if v >= 0 else "Gap", rupees(abs(v)))],
        assumptions=["the eligible loan excludes the EMI of the loan being closed"])
    if v < 0:
        r.warnings.append("the eligible loan does not cover the closure and the cash-out asked")
    return r


# ------------------------------------------------------------------ ratios (generic)
def ratio(name: str, num_label: str, den_label: str, numerator: float, denominator: float,
          kind: str = "times", scale: float = 1.0, allow_negative_num: bool = True,
          warn_below: Optional[float] = None, warn_above: Optional[float] = None, note: str = "",
          money: Tuple[bool, bool] = (True, True)) -> Result:
    """numerator ÷ denominator × scale; kind: "times", "fraction" (shown as %), "days", "₹". money: whether the
    numerator and denominator are rupee amounts (else plain numbers: km, hours)."""
    f = f"{num_label} ÷ {den_label}" + (f" × {scale:g}" if scale != 1 else "")
    inputs = {num_label: numerator, den_label: denominator}
    if miss := _need(**{num_label: numerator, den_label: denominator}):
        return _missing(name, f, miss, inputs)
    if denominator <= 0:
        r = _missing(name, f, [f"{den_label} must be above zero (the ratio is not meaningful)"], inputs)
        return r
    if not allow_negative_num and numerator < 0:
        return _missing(name, f, [f"{num_label} is negative: the ratio is not meaningful"], inputs)
    v = numerator / denominator * scale
    shown = {"fraction": _pct(v), "days": f"{v:.0f} days", "₹": rupees(v)}.get(kind, _times(v))
    def show(x, is_money):
        return rupees(x) if is_money else f"{x:,.2f}".rstrip("0").rstrip(".")
    r = Result(name, round(v, 4 if kind == "fraction" else 2), f, inputs, rows=[
        (num_label.capitalize(), show(numerator, money[0])), (den_label.capitalize(), show(denominator, money[1])),
        (name, shown)])
    if note:
        r.assumptions.append(note)
    if warn_below is not None and v < warn_below:
        r.warnings.append(f"below {warn_below:g}")
    if warn_above is not None and v > warn_above:
        r.warnings.append(f"above {warn_above:g}")
    return r


def tnw(equity: float, reserves: float, intangibles: Optional[float] = None,
        accumulated_losses: Optional[float] = None) -> Result:
    f = "Equity + reserves − intangible assets − accumulated losses"
    inputs = dict(equity=equity, reserves=reserves, intangibles=intangibles, accumulated_losses=accumulated_losses)
    if bad := _check("Tangible net worth", f, inputs, dict(equity=equity, reserves=reserves),
                     nonneg=("intangibles", "accumulated_losses")):
        return bad
    v = equity + reserves - (intangibles or 0) - (accumulated_losses or 0)
    r = Result("Tangible net worth", round(v), f, inputs, rows=[("Tangible net worth", rupees(v))])
    if v <= 0:
        r.warnings.append("net worth is eroded")
    return r


def ebit(pbt: float, interest: float) -> Result:
    f = "PBT + interest expense"
    inputs = dict(pbt=pbt, interest=interest)
    if bad := _check("EBIT", f, inputs, inputs, nonneg=("interest",)):
        return bad
    v = pbt + interest
    return Result("EBIT", round(v), f, inputs, rows=[("EBIT", rupees(v))],
                  assumptions=["exclude non-operating items where the lender requires"])


def cash_profit(pat: float, depreciation: float, amortisation: Optional[float] = None,
                non_cash_charges: Optional[float] = None, non_cash_gains: Optional[float] = None) -> Result:
    f = "PAT + depreciation + amortisation + non-cash charges − non-cash gains"
    inputs = dict(pat=pat, depreciation=depreciation, amortisation=amortisation, non_cash_charges=non_cash_charges,
                  non_cash_gains=non_cash_gains)
    if bad := _check("Cash profit", f, inputs, dict(pat=pat, depreciation=depreciation),
                     nonneg=("depreciation", "amortisation", "non_cash_charges", "non_cash_gains")):
        return bad
    v = pat + depreciation + (amortisation or 0) + (non_cash_charges or 0) - (non_cash_gains or 0)
    return Result("Cash profit", round(v), f, inputs, rows=[("Cash profit (yearly)", rupees(v)),
                                                             ("Monthly", rupees(v / 12))],
                  assumptions=["exceptional income should be removed first"])


def working_capital_days(average_inventory: Optional[float] = None, cogs: Optional[float] = None,
                         average_debtors: Optional[float] = None, credit_sales: Optional[float] = None,
                         average_creditors: Optional[float] = None, credit_purchases: Optional[float] = None) -> Result:
    """Inventory, debtor and creditor days (365-day year) and the cash conversion cycle when all three are given."""
    f = "Inventory days + debtor days − creditor days; each = average balance ÷ yearly flow × 365"
    inputs = dict(average_inventory=average_inventory, cogs=cogs, average_debtors=average_debtors,
                  credit_sales=credit_sales, average_creditors=average_creditors, credit_purchases=credit_purchases)
    days = {}
    for label, bal, flow in (("Inventory days", average_inventory, cogs), ("Debtor days", average_debtors, credit_sales),
                             ("Creditor days", average_creditors, credit_purchases)):
        if bal is not None and flow is not None and flow > 0:
            days[label] = bal / flow * 365
    if not days:
        return _missing("Working capital days", f, ["a balance with its yearly flow (e.g. average inventory and COGS)"],
                        inputs)
    r = Result("Working capital days", None, f, inputs, rows=[(k, f"{v:.0f} days") for k, v in days.items()])
    if len(days) == 3:
        ccc = days["Inventory days"] + days["Debtor days"] - days["Creditor days"]
        r.value = round(ccc, 1)
        r.name = "Cash conversion cycle"
        r.rows.append(("Cash conversion cycle", f"{ccc:.0f} days"))
    else:
        r.value = round(next(iter(days.values())), 1)
        r.name = next(iter(days))
    return r


def break_even_units(fixed_costs: float, price_per_unit: float, variable_cost_per_unit: float,
                     emi_amount: Optional[float] = None) -> Result:
    f = "(Fixed costs + EMI) ÷ (price per unit − variable cost per unit), rounded up"
    inputs = dict(fixed_costs=fixed_costs, price_per_unit=price_per_unit, variable_cost_per_unit=variable_cost_per_unit,
                  emi=emi_amount)
    if bad := _check("Break-even units", f, inputs, dict(fixed_costs=fixed_costs, price_per_unit=price_per_unit,
                                                          variable_cost_per_unit=variable_cost_per_unit),
                     nonneg=("fixed_costs", "emi")):
        return bad
    contrib = price_per_unit - variable_cost_per_unit
    if contrib <= 0:
        r = _missing("Break-even units", f, [], inputs)
        r.warnings = ["no contribution per unit: it never breaks even"]
        return r
    v = math.ceil((fixed_costs + (emi_amount or 0)) / contrib - 1e-9)
    return Result("Break-even units", v, f, inputs, rows=[
        ("Contribution per unit", rupees(contrib)), ("Costs to cover", rupees(fixed_costs + (emi_amount or 0))),
        ("Units to break even", str(v))])


def break_even_sales(fixed_costs: float, variable_cost_ratio: float) -> Result:
    f = "Fixed costs ÷ (1 − variable cost ratio)"
    inputs = dict(fixed_costs=fixed_costs, variable_cost_ratio=variable_cost_ratio)
    if bad := _check("Break-even sales", f, inputs, inputs, nonneg=("fixed_costs",)):
        return bad
    if not 0 <= variable_cost_ratio < 1:
        return _missing("Break-even sales", f, ["variable cost ratio must be under 100%"], inputs)
    v = fixed_costs / (1 - variable_cost_ratio)
    return Result("Break-even sales", round(v), f, inputs, rows=[
        ("Contribution margin", _pct(1 - variable_cost_ratio)), ("Break-even sales", rupees(v))])


def growth(current: float, previous: float) -> Result:
    f = "(Current − previous) ÷ previous"
    inputs = dict(current=current, previous=previous)
    if bad := _check("Growth", f, inputs, inputs, positive=("previous",)):
        return bad
    v = (current - previous) / previous
    return Result("Growth", round(v, 4), f, inputs, rows=[("Growth", _pct(v))],
                  assumptions=["compare like periods (seasonality)"])


def difference(name: str, a_label: str, b_label: str, a: float, b: float, note: str = "") -> Result:
    f = f"{a_label} − {b_label}"
    inputs = {a_label: a, b_label: b}
    if miss := _need(**inputs):
        return _missing(name, f, miss, inputs)
    v = a - b
    r = Result(name, round(v), f, inputs, rows=[(a_label.capitalize(), rupees(a)), (b_label.capitalize(), rupees(b)),
                                                (name, rupees(v))])
    if note:
        r.assumptions.append(note)
    return r


def payback(investment: float, monthly_contribution: float) -> Result:
    f = "Investment ÷ monthly incremental cash contribution"
    inputs = dict(investment=investment, monthly_contribution=monthly_contribution)
    if bad := _check("Simple payback", f, inputs, inputs, positive=("investment",)):
        return bad
    if monthly_contribution <= 0:
        r = _missing("Simple payback", f, [], inputs)
        r.warnings = ["no positive contribution: it never pays back"]
        return r
    v = investment / monthly_contribution
    return Result("Simple payback", round(v, 1), f, inputs, rows=[("Payback", f"{v:.1f} months ({v / 12:.1f} years)")],
                  assumptions=["ignores financing and the time value of money"])


# ------------------------------------------------------------------ working capital
def drawing_power(stock: float, debtors: float, creditors: Optional[float] = None,
                  stock_margin: Optional[float] = None, debtor_margin: Optional[float] = None,
                  sanctioned_limit: Optional[float] = None) -> Result:
    """Both methods (user, 2026-11-01): creditors after both margins (the formula masters, shown first) and creditors
    deducted from stock before its margin (the app's older method). Usable CC = min(sanctioned limit, DP)."""
    f = "Stock × (1 − stock margin) + debtors × (1 − debtor margin) − creditors"
    inputs = dict(stock=stock, debtors=debtors, creditors=creditors, stock_margin=stock_margin,
                  debtor_margin=debtor_margin, sanctioned_limit=sanctioned_limit)
    if bad := _check("Drawing power", f, inputs, dict(stock=stock, debtors=debtors),
                     nonneg=("stock", "debtors", "creditors", "sanctioned_limit"),
                     fracs=dict(stock_margin=stock_margin, debtor_margin=debtor_margin)):
        return bad
    r = Result("Drawing power", None, f, inputs)
    ms = DP_DEFAULT_MARGIN if stock_margin is None else stock_margin
    md = DP_DEFAULT_MARGIN if debtor_margin is None else debtor_margin
    for label, given in (("stock", stock_margin), ("debtor", debtor_margin)):
        if given is None:
            r.assumptions.append(f"{label} margin {_pct(DP_DEFAULT_MARGIN)} (illustrative; the sanction letter decides)")
    cr = creditors or 0
    after = max(stock * (1 - ms) + debtors * (1 - md) - cr, 0)
    before = max((max(stock - cr, 0)) * (1 - ms) + debtors * (1 - md), 0)
    r.rows = [("Stock after margin", rupees(stock * (1 - ms))), ("Debtors after margin", rupees(debtors * (1 - md))),
              ("Creditors deducted", rupees(cr)), ("DP (creditors deducted after margins)", rupees(after)),
              ("DP (creditors deducted from stock before margin)", rupees(before))]
    r.value = round(after)
    if sanctioned_limit is not None:
        r.rows.append(("Usable CC (lower of limit and DP)", rupees(min(sanctioned_limit, after))))
    if creditors is None:
        r.assumptions.append("no creditors deducted (not given)")
    r.warnings.append("the bank's method decides which DP applies; never deduct creditors twice; exclude aged debtors")
    return r


def mpbf_gap_less_margin(current_assets: float, other_current_liabilities: float, borrower_margin: float) -> Result:
    f = "(Current assets − other current liabilities) − stipulated borrower margin"
    inputs = dict(current_assets=current_assets, other_current_liabilities=other_current_liabilities,
                  borrower_margin=borrower_margin)
    if bad := _check("MPBF (gap less actual margin)", f, inputs, inputs,
                     nonneg=("current_assets", "other_current_liabilities", "borrower_margin")):
        return bad
    gap = max(current_assets - other_current_liabilities, 0)
    v = max(gap - borrower_margin, 0)
    return Result("MPBF (gap less actual margin)", round(v), f, inputs, rows=[
        ("Working capital gap", rupees(gap)), ("Borrower margin", rupees(borrower_margin)), ("MPBF", rupees(v))],
        assumptions=["the MSME master's method I; Tandon method I takes 25% of the gap as the margin"])


def wc_enhancement(projected_turnover: float, existing_limit: float, bank_share: Optional[float] = None) -> Result:
    f = "max(0, projected turnover × bank share − existing limit)"
    inputs = dict(projected_turnover=projected_turnover, existing_limit=existing_limit, bank_share=bank_share)
    if bad := _check("Working capital enhancement", f, inputs, dict(projected_turnover=projected_turnover,
                                                                    existing_limit=existing_limit),
                     nonneg=("projected_turnover", "existing_limit"), fracs=dict(bank_share=bank_share)):
        return bad
    k = 0.20 if bank_share is None else bank_share
    v = max(projected_turnover * k - existing_limit, 0)
    r = Result("Working capital enhancement", round(v), f, inputs, rows=[
        ("Turnover-method limit", rupees(projected_turnover * k)), ("Existing limit", rupees(existing_limit)),
        ("Possible enhancement", rupees(v))])
    if bank_share is None:
        r.assumptions.append("bank share 20% of turnover (Nayak turnover method)")
    return r


def cycle_funding(cogs: float, inventory_days: float, debtor_days: float, creditor_days: float) -> Result:
    f = "COGS ÷ 365 × (inventory days + debtor days − creditor days)"
    inputs = dict(cogs=cogs, inventory_days=inventory_days, debtor_days=debtor_days, creditor_days=creditor_days)
    if bad := _check("Operating-cycle funding", f, inputs, inputs, positive=("cogs",),
                     nonneg=("inventory_days", "debtor_days", "creditor_days")):
        return bad
    cycle = inventory_days + debtor_days - creditor_days
    v = max(cogs / 365 * cycle, 0)
    return Result("Operating-cycle funding", round(v), f, inputs, rows=[
        ("Operating cycle", f"{cycle:g} days"), ("Funding need", rupees(v))],
        assumptions=["a proxy only; a CMA projection of current assets is the full method"])


def projected_wc(projected_cogs: float, inventory_days: float, projected_credit_sales: float, debtor_days: float,
                 projected_credit_purchases: float, creditor_days: float) -> Result:
    f = "Inventory + receivables − creditors, each = yearly flow ÷ 365 × days"
    inputs = dict(projected_cogs=projected_cogs, inventory_days=inventory_days,
                  projected_credit_sales=projected_credit_sales, debtor_days=debtor_days,
                  projected_credit_purchases=projected_credit_purchases, creditor_days=creditor_days)
    if bad := _check("Projected working capital", f, inputs, inputs, nonneg=tuple(inputs)):
        return bad
    inv, deb, cre = projected_cogs / 365 * inventory_days, projected_credit_sales / 365 * debtor_days, \
        projected_credit_purchases / 365 * creditor_days
    v = inv + deb - cre
    return Result("Projected working capital", round(v), f, inputs, rows=[
        ("Projected inventory", rupees(inv)), ("Projected receivables", rupees(deb)),
        ("Projected creditors", rupees(cre)), ("Net working capital need", rupees(v))])


def cgtmse(facility: float, coverage: float, already_covered: Optional[float] = None,
           scheme_ceiling: Optional[float] = None, secured_part: Optional[float] = None) -> Result:
    f = "min(ceiling − already covered, facility − secured part) × coverage %"
    inputs = dict(facility=facility, coverage=coverage, already_covered=already_covered, scheme_ceiling=scheme_ceiling,
                  secured_part=secured_part)
    if bad := _check("CGTMSE guarantee (screening)", f, inputs, dict(facility=facility, coverage=coverage),
                     positive=("facility",), nonneg=("already_covered", "scheme_ceiling", "secured_part"),
                     fracs=dict(coverage=coverage)):
        return bad
    unsecured = max(facility - (secured_part or 0), 0)
    room = None if scheme_ceiling is None else max(scheme_ceiling - (already_covered or 0), 0)
    covered = unsecured if room is None else min(room, unsecured)
    v = covered * coverage
    r = Result("CGTMSE guarantee (screening)", round(v), f, inputs, rows=[
        ("Unsecured exposure", rupees(unsecured)), ("Ceiling left", rupees(room) if room is not None else "not given"),
        ("Exposure that can be covered", rupees(covered)), ("Coverage", _pct(coverage)), ("Indicative guarantee", rupees(v))],
        warnings=["the guarantee protects the lender; it is not a loan eligibility, and the scheme's current rules "
                  "and the borrower's MSE status must be verified"])
    if scheme_ceiling is None:
        r.assumptions.append("no scheme ceiling applied (not given)")
    return r


# ------------------------------------------------------------------ construction and project
def cost_to_complete(remaining_cost: float, contingency: Optional[float] = None) -> Result:
    f = "Remaining base cost × (1 + contingency)"
    inputs = dict(remaining_cost=remaining_cost, contingency=contingency)
    if bad := _check("Cost to complete", f, inputs, dict(remaining_cost=remaining_cost), nonneg=("remaining_cost",),
                     fracs=dict(contingency=contingency)):
        return bad
    v = remaining_cost * (1 + (contingency or 0))
    r = Result("Cost to complete", round(v), f, inputs, rows=[
        ("Remaining cost", rupees(remaining_cost)), ("Contingency", _pct(contingency or 0)), ("Cost to complete", rupees(v))])
    if contingency is None:
        r.assumptions.append("no contingency added (not given)")
    return r


def stage_shortfall(cost_to_complete_amount: float, undisbursed_loan: float, remaining_equity: float,
                    other_cash: Optional[float] = None) -> Result:
    f = "max(0, cost to complete − undisbursed loan − remaining equity − other available cash)"
    inputs = dict(cost_to_complete=cost_to_complete_amount, undisbursed_loan=undisbursed_loan,
                  remaining_equity=remaining_equity, other_cash=other_cash)
    if bad := _check("Completion funding shortfall", f, inputs, dict(cost_to_complete=cost_to_complete_amount,
                                                                     undisbursed_loan=undisbursed_loan,
                                                                     remaining_equity=remaining_equity),
                     nonneg=tuple(inputs)):
        return bad
    v = max(cost_to_complete_amount - undisbursed_loan - remaining_equity - (other_cash or 0), 0)
    r = Result("Completion funding shortfall", round(v), f, inputs, rows=[
        ("Cost to complete", rupees(cost_to_complete_amount)), ("Undisbursed loan", rupees(undisbursed_loan)),
        ("Remaining equity", rupees(remaining_equity)), ("Other cash", rupees(other_cash or 0)), ("Shortfall", rupees(v))])
    if v > 0:
        r.warnings.append("the project cannot be completed with the funds lined up")
    return r


def idc(average_drawn: float, roi: float, months: float) -> Result:
    f = "Average drawn balance × rate × months ÷ 12"
    inputs = dict(average_drawn=average_drawn, roi=roi, months=months)
    if bad := _check("Interest during construction", f, inputs, inputs, nonneg=("average_drawn", "roi"),
                     positive=("months",)):
        return bad
    v = average_drawn * roi / 100 * months / 12
    return Result("Interest during construction", round(v), f, inputs, rows=[("IDC", rupees(v))],
                  assumptions=["an approximation; the exact IDC needs the dated draw schedule"])


def funding_need(cost: float, equity: float, collections: Optional[float] = None) -> Result:
    f = "max(0, project cost − promoter equity − usable customer collections)"
    inputs = dict(cost=cost, equity=equity, collections=collections)
    if bad := _check("Project funding need", f, inputs, dict(cost=cost, equity=equity), positive=("cost",),
                     nonneg=("equity", "collections")):
        return bad
    v = max(cost - equity - (collections or 0), 0)
    return Result("Project funding need", round(v), f, inputs, rows=[
        ("Project cost", rupees(cost)), ("Promoter equity", rupees(equity)), ("Customer collections", rupees(collections or 0)),
        ("Funding need", rupees(v))],
        assumptions=["the loan is capped at the funding need (user, 2026-11-01)"])


def receivables_base(receivables: float, advance_rate: float) -> Result:
    f = "Eligible contracted receivables × advance rate"
    inputs = dict(receivables=receivables, advance_rate=advance_rate)
    if bad := _check("Receivables borrowing base", f, inputs, inputs, nonneg=("receivables",),
                     fracs=dict(advance_rate=advance_rate)):
        return bad
    v = receivables * advance_rate
    return Result("Receivables borrowing base", round(v), f, inputs, rows=[("Borrowing base", rupees(v))],
                  assumptions=["the advance rate is the lender's; assignment and escrow required"])


def project_returns(gdv: float, project_cost: float) -> Result:
    f = "Profit = GDV − cost; margin = profit ÷ GDV; ROI = profit ÷ cost"
    inputs = dict(gdv=gdv, project_cost=project_cost)
    if bad := _check("Project margin", f, inputs, inputs, positive=("gdv", "project_cost")):
        return bad
    profit = gdv - project_cost
    return Result("Project margin", round(profit / gdv, 4), f, inputs, rows=[
        ("Project profit", rupees(profit)), ("Margin on GDV", _pct(profit / gdv)), ("ROI on cost", _pct(profit / project_cost))],
        assumptions=["before tax and financing unless the cost includes them; not annualised"])


def draw_balance(opening: float, draw: float, repayment: float, roi: Optional[float] = None) -> Result:
    f = "Closing = opening + draw − repayment; interest ≈ (opening + net draw ÷ 2) × rate ÷ 12"
    inputs = dict(opening=opening, draw=draw, repayment=repayment, roi=roi)
    if bad := _check("Construction draw balance", f, inputs, dict(opening=opening, draw=draw, repayment=repayment),
                     nonneg=("opening", "draw", "repayment", "roi")):
        return bad
    close = opening + draw - repayment
    r = Result("Construction draw balance", round(close), f, inputs, rows=[("Closing outstanding", rupees(close))])
    if roi is not None:
        r.rows.append(("Interest this month (approx.)", rupees(max(opening + (draw - repayment) / 2, 0) * roi / 1200)))
    return r


# ------------------------------------------------------------------ education
def education_need(course_cost: float, scholarship: Optional[float] = None, own_contribution: Optional[float] = None,
                   other_costs: Optional[float] = None, foreign_cost: Optional[float] = None,
                   fx_rate: Optional[float] = None, fx_stress: Optional[float] = None) -> Result:
    f = "Net cost = course cost − scholarship + eligible other costs + foreign cost × FX; need = net cost − own funds"
    inputs = dict(course_cost=course_cost, scholarship=scholarship, own_contribution=own_contribution,
                  other_costs=other_costs, foreign_cost=foreign_cost, fx_rate=fx_rate, fx_stress=fx_stress)
    if bad := _check("Education funding need", f, inputs, dict(course_cost=course_cost),
                     nonneg=("course_cost", "scholarship", "own_contribution", "other_costs", "foreign_cost", "fx_rate"),
                     fracs=dict(fx_stress=fx_stress)):
        return bad
    if foreign_cost and fx_rate is None:
        return _missing("Education funding need", f, ["fx_rate (rupees per foreign unit)"], inputs)
    fx = (foreign_cost or 0) * (fx_rate or 0) * (1 + (fx_stress or 0))
    net = max(course_cost - (scholarship or 0) + (other_costs or 0) + fx, 0)
    need = max(net - (own_contribution or 0), 0)
    r = Result("Education funding need", round(need), f, inputs, rows=[
        ("Net course cost", rupees(net)), ("Own contribution", rupees(own_contribution or 0)), ("Funding need", rupees(need))])
    if fx:
        r.rows.insert(0, ("Foreign costs in rupees", rupees(fx)))
    return r


def moratorium_interest(principal: float, roi: float, months: float, mode: str = "compound",
                        interest_paid_monthly: Optional[float] = None) -> Result:
    f = ("compound: P × ((1 + r)^m − 1) − payment × ((1 + r)^m − 1) ÷ r; "
         "simple: P × r × m − payment × m")
    inputs = dict(principal=principal, roi=roi, months=months, mode=mode, interest_paid_monthly=interest_paid_monthly)
    if bad := _check("Moratorium interest", f, inputs, dict(principal=principal, roi=roi, months=months),
                     positive=("principal",), nonneg=("roi", "months", "interest_paid_monthly")):
        return bad
    if mode not in ("compound", "simple"):
        return _missing("Moratorium interest", f, ["mode: compound or simple"], inputs)
    r, m, pay = roi / 1200, round(months), interest_paid_monthly or 0
    if mode == "simple":
        acc = principal * r * m - pay * m
    elif r == 0:
        acc = -pay * m
    else:
        acc = principal * ((1 + r) ** m - 1) - pay * ((1 + r) ** m - 1) / r
    acc = max(acc, 0)
    return Result("Moratorium interest", round(acc), f, inputs, rows=[
        ("Accrued interest added to the loan", rupees(acc)), ("Repayment starts on", rupees(principal + acc))],
        assumptions=[f"{mode} accrual over {m} months; the whole loan drawn on day one (tranches accrue less)"])


def _capitalised(principal: float, roi: float, months: int, mode: str, paid: float) -> float:
    return principal + moratorium_interest(principal, roi, months, mode, paid).value


def education_repayment(principal: float, roi: float, years: float, moratorium_months: float,
                        mode: str = "compound", interest_paid_monthly: Optional[float] = None,
                        monthly_income: Optional[float] = None, existing_emi: Optional[float] = None) -> Result:
    f = "EMI on (loan + capitalised moratorium interest); FOIR = (EMI + obligations) ÷ income"
    inputs = dict(principal=principal, roi=roi, years=years, moratorium_months=moratorium_months, mode=mode,
                  interest_paid_monthly=interest_paid_monthly, monthly_income=monthly_income, existing_emi=existing_emi)
    if bad := _check("Post-moratorium EMI", f, inputs, dict(principal=principal, roi=roi, years=years,
                                                            moratorium_months=moratorium_months),
                     positive=("principal",), nonneg=("moratorium_months", "existing_emi"), rate=(roi, years)):
        return bad
    m = moratorium_interest(principal, roi, moratorium_months, mode, interest_paid_monthly)
    if m.value is None:
        return m
    opening = principal + m.value
    e = opening * factor(roi, years)
    r = Result("Post-moratorium EMI", round(e, 2), f, inputs, rows=[
        ("Loan", rupees(principal)), ("Interest capitalised", rupees(m.value)), ("Repayment balance", rupees(opening)),
        ("EMI after the moratorium", rupees(e)), ("Total EMIs", rupees(e * months_of(years)))],
        assumptions=m.assumptions)
    if monthly_income:
        foir_v = (e + (existing_emi or 0)) / monthly_income
        r.rows.append(("FOIR after the moratorium", _pct(foir_v)))
    return r


def education_max_loan(monthly_income: float, foir: float, roi: float, years: float, moratorium_months: float,
                       mode: str = "compound", interest_paid_monthly: Optional[float] = None,
                       existing_emi: Optional[float] = None) -> Result:
    """The largest ORIGINAL loan whose EMI after the moratorium (interest capitalised) still fits the FOIR: the
    solver the education master's README asks for (its own sheet skips the capitalisation, audit §4.9)."""
    f = "Available EMI ÷ (EMI factor × capitalisation factor per rupee of original loan)"
    inputs = dict(monthly_income=monthly_income, foir=foir, roi=roi, years=years, moratorium_months=moratorium_months,
                  mode=mode, interest_paid_monthly=interest_paid_monthly, existing_emi=existing_emi)
    if bad := _check("Loan by FOIR after moratorium", f, inputs,
                     dict(monthly_income=monthly_income, foir=foir, roi=roi, years=years,
                          moratorium_months=moratorium_months),
                     positive=("monthly_income",), nonneg=("moratorium_months", "existing_emi", "interest_paid_monthly"),
                     fracs=dict(foir=foir), rate=(roi, years)):
        return bad
    room = max(monthly_income * foir - (existing_emi or 0), 0)
    k = factor(roi, years)
    paid = interest_paid_monthly or 0
    lo, hi = 0.0, max(room / k * 2, 1.0)
    while _capitalised(hi, roi, moratorium_months, mode, paid) * k < room:
        hi *= 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if _capitalised(mid, roi, moratorium_months, mode, paid) * k <= room:
            lo = mid
        else:
            hi = mid
    v = lo if room > 0 else 0.0
    no_mor = room / k
    r = Result("Loan by FOIR after moratorium", round(v), f, inputs, rows=[
        ("Available EMI", rupees(room)), ("Loan ignoring the moratorium", rupees(no_mor)),
        ("Loan once interest is capitalised", rupees(v)),
        ("EMI after the moratorium", rupees(_capitalised(v, roi, moratorium_months, mode, paid) * k) if v else rupees(0))],
        assumptions=[f"{mode} capitalisation over {round(moratorium_months)} months; the whole loan drawn on day one"])
    if room == 0:
        r.warnings.append("existing obligations already use the whole FOIR")
    return r
