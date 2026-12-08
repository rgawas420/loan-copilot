"""Deterministic loan calculators: DSCR, MPBF (Tandon and Nayak), drawing power, ABB/BTO, ratios, EBITDA, balance
transfer savings, top-up, LRD eligibility, interest-cost comparison and net revenue on a payout.

Rules decide, the model explains: every figure is computed here, and each result carries its formula, the inputs
used and any assumption, so the answer can show its working. A margin, multiple or share that is not given is
never assumed silently: either the caller passes it, or a documented default is listed under assumptions, or the
result is "Unverified". Amounts are rupees; rates are fractions (0.25) except interest rates, which are % p.a."""
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from app.rag.eligibility import emi, emi_to_principal
from app.rag.rules import rupees

UNVERIFIED = "Unverified"


@dataclass
class Result:
    name: str
    value: Optional[float]                 # the headline figure; None when it could not be computed
    formula: str
    inputs: Dict[str, object] = field(default_factory=dict)
    rows: List[Tuple[str, str]] = field(default_factory=list)       # extra figures for the table
    assumptions: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    status: str = "Computed"               # Computed / Unverified
    formula_id: str = ""                   # the formula's id in app/rag/formulas.py, when it has one

    def table(self) -> str:
        lines = ["| Metric | Value |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in self.rows]
        lines.append(f"| Formula | {self.formula} |")
        lines += [f"| Assumption | {a} |" for a in self.assumptions]
        lines += [f"| Warning | {w} |" for w in self.warnings]
        return "\n".join(lines)

    def as_dict(self) -> dict:
        return {"name": self.name, "value": self.value, "status": self.status, "formula": self.formula,
                "formula_id": self.formula_id, "inputs": self.inputs, "assumptions": self.assumptions,
                "warnings": self.warnings, "rows": [list(r) for r in self.rows], "table": self.table()}


def _pct(x: float, places: int = 2) -> str:
    return f"{x * 100:.{places}f}".rstrip("0").rstrip(".") + "%"


def _ratio(x: float) -> str:
    return f"{x:.2f}"


def _need(**values) -> List[str]:
    """Names of required inputs that are missing."""
    return [k for k, v in values.items() if v is None]


def _missing(name: str, formula: str, missing: List[str], inputs: dict) -> Result:
    return Result(name, None, formula, inputs, rows=[(name, UNVERIFIED)],
                  warnings=["missing input: " + ", ".join(missing)], status=UNVERIFIED)


# ------------------------------------------------------------------ business ratios
DSCR_TYPICAL_MIN = 1.25        # most lenders look for 1.25 to 1.5; the lender's own floor decides


def dscr(pat: float, depreciation: float, interest: float, annual_debt_service: float) -> Result:
    """Debt service coverage. pat, depreciation, interest: annual, from the financials. annual_debt_service:
    principal + interest due in the year on all term debt, including the proposed loan."""
    f = "(PAT + Depreciation + Interest) ÷ (Principal + Interest due)"
    inputs = dict(pat=pat, depreciation=depreciation, interest=interest, annual_debt_service=annual_debt_service)
    if miss := _need(**inputs):
        return _missing("DSCR", f, miss, inputs)
    if annual_debt_service <= 0:
        return _missing("DSCR", f, ["annual_debt_service must be above zero"], inputs)
    # PAT may be a loss; depreciation and interest are added back, so they cannot be negative
    bad = [f"{k} cannot be negative" for k, v in (("depreciation", depreciation), ("interest", interest)) if v < 0]
    if bad:
        return _missing("DSCR", f, bad, inputs)
    cash = pat + depreciation + interest
    v = cash / annual_debt_service
    r = Result("DSCR", round(v, 2), f, inputs, rows=[
        ("Cash available for debt service", rupees(cash)), ("Annual debt service", rupees(annual_debt_service)),
        ("DSCR", _ratio(v))])
    if cash <= 0:
        r.warnings.append("the cash flow is negative or nil: the business cannot service debt from its profits")
    elif v < DSCR_TYPICAL_MIN:
        r.warnings.append(f"DSCR below {DSCR_TYPICAL_MIN}, the floor most lenders use")
    return r


def proposed_debt_service(existing_annual: float, amount: float, roi: float, years: float) -> float:
    """Existing annual repayments plus twelve EMIs of the proposed loan."""
    return existing_annual + 12 * emi(amount, roi, years)


def current_ratio(current_assets: float, current_liabilities: float) -> Result:
    f = "Current assets ÷ Current liabilities"
    inputs = dict(current_assets=current_assets, current_liabilities=current_liabilities)
    if miss := _need(**inputs):
        return _missing("Current ratio", f, miss, inputs)
    if current_liabilities <= 0:
        return _missing("Current ratio", f, ["current_liabilities must be above zero"], inputs)
    v = current_assets / current_liabilities
    r = Result("Current ratio", round(v, 2), f, inputs, rows=[("Current ratio", _ratio(v))])
    if v < 1.33:
        r.warnings.append("below 1.33, the level the Tandon second method expects")
    return r


def debt_to_equity(total_debt: float, net_worth: float) -> Result:
    """total_debt: all borrowings (long and short term). net_worth: capital + reserves, less intangibles."""
    f = "Total debt ÷ Tangible net worth"
    inputs = dict(total_debt=total_debt, net_worth=net_worth)
    if miss := _need(**inputs):
        return _missing("Debt to equity", f, miss, inputs)
    if net_worth <= 0:
        r = _missing("Debt to equity", f, [], inputs)
        r.warnings = ["net worth is zero or negative (eroded); most lenders decline"]
        return r
    v = total_debt / net_worth
    r = Result("Debt to equity", round(v, 2), f, inputs, rows=[("Debt to equity", _ratio(v))])
    if v > 3:
        r.warnings.append("above 3, which most lenders treat as highly leveraged")
    return r


def ebitda(pat: float, tax: float, interest: float, depreciation: float, amortisation: float = 0,
           revenue: Optional[float] = None) -> Result:
    f = "PAT + Tax + Interest + Depreciation + Amortisation"
    inputs = dict(pat=pat, tax=tax, interest=interest, depreciation=depreciation, amortisation=amortisation)
    if miss := _need(**inputs):
        return _missing("EBITDA", f, miss, inputs)
    v = pat + tax + interest + depreciation + amortisation
    r = Result("EBITDA", round(v), f, {**inputs, "revenue": revenue}, rows=[("EBITDA", rupees(v))])
    if revenue:
        r.rows.append(("EBITDA margin", _pct(v / revenue)))
    return r


# ------------------------------------------------------------------ working capital
def mpbf_tandon(current_assets: float, current_liabilities_ex_bank: float, method: int = 2) -> Result:
    """Maximum permissible bank finance. current_liabilities_ex_bank: current liabilities other than bank
    borrowings. Method 1: 75% of the working capital gap. Method 2 (usual): 75% of current assets, less the
    other current liabilities."""
    if method not in (1, 2):
        raise ValueError("method must be 1 or 2")
    f = ("0.75 × (Current assets − Other current liabilities)" if method == 1
         else "0.75 × Current assets − Other current liabilities")
    inputs = dict(current_assets=current_assets, current_liabilities_ex_bank=current_liabilities_ex_bank)
    name = f"MPBF (Tandon method {method})"
    if miss := _need(**inputs):
        return _missing(name, f, miss, inputs)
    gap = current_assets - current_liabilities_ex_bank
    v = 0.75 * gap if method == 1 else 0.75 * current_assets - current_liabilities_ex_bank
    v = max(v, 0)
    return Result(name, round(v), f, inputs, rows=[
        ("Working capital gap", rupees(gap)), ("Promoter margin (25%)",
                                                rupees(0.25 * (gap if method == 1 else current_assets))),
        (name, rupees(v))])


def mpbf_nayak(projected_turnover: float, available_margin: Optional[float] = None) -> Result:
    """Turnover method (Nayak committee): working capital need is 25% of projected annual turnover; the bank
    funds the lower of 20% of turnover and (25% of turnover − the borrower's available margin). A margin above 5%
    lowers the limit; a margin below 5% does not raise it, the borrower must bring in the shortfall."""
    f = "min(20% of turnover, 25% of turnover − available margin)"
    inputs = dict(projected_turnover=projected_turnover, available_margin=available_margin)
    if miss := _need(projected_turnover=projected_turnover):
        return _missing("MPBF (Nayak)", f, miss, inputs)
    need, bank, margin = 0.25 * projected_turnover, 0.20 * projected_turnover, 0.05 * projected_turnover
    r = Result("MPBF (Nayak)", round(bank), f, inputs, rows=[
        ("Working capital requirement (25%)", rupees(need)), ("Borrower margin required (5%)", rupees(margin))])
    if available_margin is None:
        r.assumptions.append("borrower brings the full 5% margin (available margin not given)")
    else:
        r.value = round(max(min(bank, need - available_margin), 0))
        if available_margin < margin:
            r.warnings.append(f"available margin {rupees(available_margin)} is short of {rupees(margin)}; "
                              f"the borrower must bring in {rupees(margin - available_margin)}")
    r.rows.append(("MPBF (Nayak)", rupees(r.value)))
    if projected_turnover > 5e7:
        r.warnings.append("the turnover method is normally used for limits up to ₹5 crore of turnover")
    return r


DEFAULT_STOCK_MARGIN = 0.25    # placeholders: the lender's sanction letter sets the real margins and debtor age
DEFAULT_DEBTOR_MARGIN = 0.40


def drawing_power(stock: float, debtors_eligible: float, unpaid_creditors: float = 0,
                  stock_margin: Optional[float] = None, debtor_margin: Optional[float] = None,
                  sanctioned_limit: Optional[float] = None) -> Result:
    """debtors_eligible: book debts within the lender's age limit (usually 90 days). Drawing power is the lower
    of the computed figure and the sanctioned limit."""
    f = "(Stock − Unpaid creditors) × (1 − stock margin) + Eligible debtors × (1 − debtor margin)"
    inputs = dict(stock=stock, debtors_eligible=debtors_eligible, unpaid_creditors=unpaid_creditors,
                  stock_margin=stock_margin, debtor_margin=debtor_margin, sanctioned_limit=sanctioned_limit)
    if miss := _need(stock=stock, debtors_eligible=debtors_eligible):
        return _missing("Drawing power", f, miss, inputs)
    assumptions = []
    if stock_margin is None:
        stock_margin = DEFAULT_STOCK_MARGIN
        assumptions.append(f"stock margin {_pct(stock_margin)} (not given; the sanction letter decides)")
    if debtor_margin is None:
        debtor_margin = DEFAULT_DEBTOR_MARGIN
        assumptions.append(f"debtor margin {_pct(debtor_margin)} (not given; the sanction letter decides)")
    s = max(stock - (unpaid_creditors or 0), 0) * (1 - stock_margin)
    d = debtors_eligible * (1 - debtor_margin)
    v = s + d
    r = Result("Drawing power", round(v), f, inputs, rows=[
        ("Stock (net of creditors) after margin", rupees(s)), ("Eligible debtors after margin", rupees(d)),
        ("Computed drawing power", rupees(v))], assumptions=assumptions)
    if sanctioned_limit is not None and v > sanctioned_limit:
        r.value = round(sanctioned_limit)
        r.rows.append(("Drawing power (capped at sanctioned limit)", rupees(sanctioned_limit)))
    return r


# ------------------------------------------------------------------ banking
def abb(balances_by_month: Dict[str, Sequence[float]]) -> Result:
    """Average bank balance. balances_by_month: {"2026-04": [balances on the lender's sample dates, e.g. the
    5th, 10th, 15th, 20th, 25th and last day], ...}. Each month is averaged, then the months."""
    f = "Average of each month's average balance on the sample dates"
    inputs = {"months": len(balances_by_month or {})}
    months = {m: list(v) for m, v in (balances_by_month or {}).items() if v}
    if not months:
        return _missing("ABB", f, ["balances"], inputs)
    per = {m: sum(v) / len(v) for m, v in months.items()}
    v = sum(per.values()) / len(per)
    r = Result("ABB", round(v), f, inputs, rows=[(f"ABB {m}", rupees(a)) for m, a in sorted(per.items())]
               + [("ABB (overall)", rupees(v))])
    if len(per) < 6:
        r.warnings.append(f"only {len(per)} month(s) of statements; lenders usually ask for 6 to 12")
    low = [m for m, a in per.items() if a < 0]
    if low:
        r.warnings.append("negative average balance in " + ", ".join(sorted(low)))
    return r


def bto(credits_by_month: Dict[str, float], excluded_by_month: Optional[Dict[str, float]] = None) -> Result:
    """Banking turnover: total credits less non-business credits (loan disbursals, own-account transfers,
    reversals, cash deposited from the same business), annualised from the months given."""
    f = "Σ (Credits − Non-business credits) ÷ months × 12"
    excluded_by_month = excluded_by_month or {}
    inputs = {"months": len(credits_by_month or {})}
    if not credits_by_month:
        return _missing("BTO", f, ["credits"], inputs)
    net = {m: c - excluded_by_month.get(m, 0) for m, c in credits_by_month.items()}
    total = sum(net.values())
    annual = total / len(net) * 12
    r = Result("BTO (annualised)", round(annual), f, inputs, rows=[
        ("Months", str(len(net))), ("Total credits", rupees(sum(credits_by_month.values()))),
        ("Non-business credits excluded", rupees(sum(excluded_by_month.get(m, 0) for m in net))),
        ("Business credits", rupees(total)), ("BTO (annualised)", rupees(annual))])
    if not excluded_by_month:
        r.assumptions.append("no credits excluded; remove loan disbursals and own-account transfers if any")
    return r


# ------------------------------------------------------------------ retail loans
def interest_cost_comparison(amount: float, offers: Sequence[dict]) -> Result:
    """offers: [{"lender": "...", "roi": 8.6, "years": 20, "fees": 10000}, ...]. Ranked by total cost
    (interest + fees) over the full tenure."""
    f = "Total cost = EMI × months − Principal + Fees"
    inputs = {"amount": amount, "offers": list(offers)}
    if amount is None or not offers:
        return _missing("Interest cost comparison", f, _need(amount=amount, offers=offers or None), inputs)
    rows = []
    for o in offers:
        e = emi(amount, o["roi"], o["years"])
        interest = e * round(o["years"] * 12) - amount
        rows.append((o["lender"], o["roi"], o["years"], e, interest, o.get("fees") or 0))
    rows.sort(key=lambda x: x[4] + x[5])
    r = Result("Interest cost comparison", round(rows[0][4] + rows[0][5]), f, inputs)
    r.rows = [(f"{n} ({roi}% · {y:g} yrs)", f"EMI {rupees(e)} · interest {rupees(i)} · fees {rupees(fee)} · "
               f"total {rupees(i + fee)}") for n, roi, y, e, i, fee in rows]
    r.rows.append(("Lowest total cost", rows[0][0]))
    return r


def bt_savings(outstanding: float, current_roi: float, remaining_years: float, new_roi: float,
               switching_cost: float = 0) -> Result:
    """Balance transfer at the same remaining tenure. switching_cost: processing fee, legal/valuation charges,
    foreclosure charge (nil on floating-rate loans to individuals) and stamp duty, all in rupees."""
    f = "Interest saved = (Old EMI − New EMI) × months − Switching cost"
    inputs = dict(outstanding=outstanding, current_roi=current_roi, remaining_years=remaining_years,
                  new_roi=new_roi, switching_cost=switching_cost)
    if miss := _need(**inputs):
        return _missing("BT savings", f, miss, inputs)
    n = round(remaining_years * 12)
    old, new = emi(outstanding, current_roi, remaining_years), emi(outstanding, new_roi, remaining_years)
    monthly = old - new
    net = monthly * n - switching_cost
    r = Result("BT savings", round(net), f, inputs, rows=[
        ("Current EMI", rupees(old)), ("New EMI", rupees(new)), ("Monthly saving", rupees(monthly)),
        ("Gross interest saved", rupees(monthly * n)), ("Switching cost", rupees(switching_cost)),
        ("Net saving", rupees(net))])
    if monthly > 0:
        r.rows.append(("Break-even", f"{math.ceil(switching_cost / monthly)} months" if switching_cost else "immediate"))
    if net <= 0:
        r.warnings.append("the switch does not pay for itself over the remaining tenure")
    if not switching_cost:
        r.assumptions.append("no switching cost given; add processing, legal, valuation and stamp duty")
    return r


def top_up(outstanding: float, property_value: float, ltv_cap: Optional[float], income: Optional[float],
           existing_emi: float, foir: Optional[float], roi: float, years: float) -> Result:
    """Top-up on an existing (or transferred) loan: the lower of the LTV headroom and the income headroom.
    existing_emi: other EMIs, excluding the loan being topped up (its new EMI is part of the total)."""
    f = "min(Property value × LTV cap, Income-based maximum) − Outstanding"
    inputs = dict(outstanding=outstanding, property_value=property_value, ltv_cap=ltv_cap, income=income,
                  existing_emi=existing_emi, foir=foir, roi=roi, years=years)
    if miss := _need(outstanding=outstanding, property_value=property_value, ltv_cap=ltv_cap, roi=roi, years=years):
        return _missing("Top-up", f, miss, inputs)
    by_ltv = property_value * ltv_cap
    rows = [("Maximum total loan by LTV", rupees(by_ltv))]
    caps = [by_ltv]
    r = Result("Top-up", None, f, inputs)
    if income is not None and foir is not None:
        by_income = emi_to_principal(max(income * foir - (existing_emi or 0), 0), roi, years)
        rows.append(("Maximum total loan by income", rupees(by_income)))
        caps.append(by_income)
    else:
        r.warnings.append("income or FOIR not given, so only the LTV limit was applied")
    v = max(min(caps) - outstanding, 0)
    r.value = round(v)
    r.rows = rows + [("Outstanding", rupees(outstanding)), ("Top-up available", rupees(v))]
    return r


def lrd(monthly_rent: float, roi: float, years: float, lease_years_left: Optional[float] = None,
        rent_share: Optional[float] = None, property_value: Optional[float] = None,
        ltv_cap: Optional[float] = None) -> Result:
    """Lease rental discounting. The tenure cannot run past the lease; rent_share is the part of net rent (after
    tax and maintenance) the lender lets service the EMI."""
    from app.rag.eligibility import ASSUMPTIONS
    f = "PV of (Net monthly rent × rent share) over min(tenure, lease left)"
    inputs = dict(monthly_rent=monthly_rent, roi=roi, years=years, lease_years_left=lease_years_left,
                  rent_share=rent_share, property_value=property_value, ltv_cap=ltv_cap)
    if miss := _need(monthly_rent=monthly_rent, roi=roi, years=years):
        return _missing("LRD eligibility", f, miss, inputs)
    r = Result("LRD eligibility", None, f, inputs)
    if rent_share is None:
        rent_share = ASSUMPTIONS["LRD"]["foir"]
        r.assumptions.append(f"rent share {_pct(rent_share)} (not given; app default)")
    if lease_years_left is None:
        r.assumptions.append("lease runs at least as long as the tenure (lease term not given)")
        n_years = years
    else:
        n_years = min(years, lease_years_left)
        if lease_years_left < years:
            r.warnings.append(f"tenure cut to the {lease_years_left:g} years left on the lease")
    by_rent = emi_to_principal(monthly_rent * rent_share, roi, n_years)
    r.rows = [("EMI from rent", rupees(monthly_rent * rent_share)), ("Tenure used", f"{n_years:g} years"),
              ("Maximum loan by rent", rupees(by_rent))]
    v = by_rent
    if property_value is not None and ltv_cap is not None:
        r.rows.append(("Maximum loan by LTV", rupees(property_value * ltv_cap)))
        v = min(v, property_value * ltv_cap)
    r.value = round(v)
    r.rows.append(("LRD eligibility", rupees(v)))
    return r


# ------------------------------------------------------------------ loan formulas (formula library, app/rag/formulas.py)
def _positive(name: str, formula: str, inputs: dict, **values) -> Optional[Result]:
    """A missing-input result when a value is missing, or zero / negative where only a positive value has meaning."""
    if miss := _need(**values):
        return _missing(name, formula, miss, inputs)
    bad = [k for k, v in values.items() if v <= 0]
    if bad:
        return _missing(name, formula, [f"{k} must be above zero" for k in bad], inputs)
    return None


def loan_emi(principal: float, roi: float, years: float) -> Result:
    """Reducing-balance EMI with total repayment and total interest. roi: % p.a. (0 allowed: an interest-free loan);
    years: tenure (months = round(years × 12))."""
    f = "EMI = P × r × (1 + r)^n ÷ ((1 + r)^n − 1), r = annual rate ÷ 12 ÷ 100, n = months"
    inputs = dict(principal=principal, roi=roi, years=years)
    if bad := _positive("EMI", f, inputs, principal=principal, years=years):
        return bad
    if roi is None or roi < 0:
        return _missing("EMI", f, ["roi (0 or more, % p.a.)"], inputs)
    n = round(years * 12)
    if n < 1:
        return _missing("EMI", f, ["tenure of at least one month"], inputs)
    e = emi(principal, roi, n / 12)
    total = e * n
    r = Result("EMI", round(e, 2), f, inputs, rows=[
        ("EMI", rupees(e)), ("Months", str(n)), ("Total repayment", rupees(total)),
        ("Total interest", rupees(total - principal))])
    r.rows.insert(0, ("Loan amount", rupees(principal)))
    if roi == 0:
        r.assumptions.append("0% interest: the EMI is the loan amount divided by the months")
    return r


INCOME_BASES = ("net", "gross")


def foir(monthly_income: float, existing_emis: Optional[Dict[str, float]] = None, proposed_emi: Optional[float] = None,
         income_basis: str = "net") -> Result:
    """Fixed obligations to income: monthly EMIs (existing, by name, plus the proposed loan's) ÷ monthly income.
    income_basis: "net" (FOIR, take-home) or "gross" (DBR, before deductions); lenders differ on which they use
    and on which obligations count, so the caller says what was included."""
    if income_basis not in INCOME_BASES:
        raise ValueError(f"income_basis must be one of {INCOME_BASES}")
    name = "FOIR" if income_basis == "net" else "DBR"
    f = f"(Existing EMIs + Proposed EMI) ÷ {'Net' if income_basis == 'net' else 'Gross'} monthly income"
    existing = {k: v for k, v in (existing_emis or {}).items() if v is not None}
    inputs = dict(monthly_income=monthly_income, existing_emis=existing, proposed_emi=proposed_emi, income_basis=income_basis)
    if bad := _positive(name, f, inputs, monthly_income=monthly_income):
        return bad
    if any(v < 0 for v in existing.values()) or (proposed_emi or 0) < 0:
        return _missing(name, f, ["EMIs cannot be negative"], inputs)
    total = sum(existing.values()) + (proposed_emi or 0)
    v = total / monthly_income
    r = Result(name, round(v, 4), f, inputs, rows=[(f"EMI: {k}", rupees(x)) for k, x in existing.items()])
    if proposed_emi is not None:
        r.rows.append(("Proposed EMI", rupees(proposed_emi)))
    r.rows += [("Total monthly obligations", rupees(total)),
               (f"{'Net' if income_basis == 'net' else 'Gross'} monthly income", rupees(monthly_income)),
               (name, _pct(v))]
    if not existing and proposed_emi is None:
        r.warnings.append("no EMIs given: the ratio is 0%")
    if proposed_emi is None:
        r.assumptions.append("no proposed loan included: this is the existing obligations only")
    return r


LTV_BASES = ("market_value", "agreement_value", "lower_of")


def ltv(loan_amount: float, market_value: Optional[float] = None, agreement_value: Optional[float] = None,
        basis: str = "market_value") -> Result:
    """Loan to value. basis: the valuation the lender uses: the valuer's market value, the agreement / sale value,
    or the lower of the two (common for home loans). The ceiling itself is the lender's, within the regulator's."""
    if basis not in LTV_BASES:
        raise ValueError(f"basis must be one of {LTV_BASES}")
    f = {"market_value": "Loan amount ÷ Market value", "agreement_value": "Loan amount ÷ Agreement value",
         "lower_of": "Loan amount ÷ lower of (Market value, Agreement value)"}[basis]
    inputs = dict(loan_amount=loan_amount, market_value=market_value, agreement_value=agreement_value, basis=basis)
    need = {"market_value": dict(market_value=market_value), "agreement_value": dict(agreement_value=agreement_value),
            "lower_of": dict(market_value=market_value, agreement_value=agreement_value)}[basis]
    if bad := _positive("LTV", f, inputs, loan_amount=loan_amount, **need):
        return bad
    value = min(need.values())
    v = loan_amount / value
    r = Result("LTV", round(v, 4), f, inputs, rows=[("Loan amount", rupees(loan_amount))]
               + [(k.replace("_", " ").capitalize(), rupees(x)) for k, x in need.items()]
               + [("Value used", rupees(value)), ("LTV", _pct(v))])
    if v > 1:
        r.warnings.append("the loan is more than the property value")
    return r


# RBI ceilings on individual housing loans, by the loan amount: up to ₹30 lakh 90%, above ₹30 lakh up to ₹75 lakh
# 80%, above ₹75 lakh 75%. A lender's own cap may be lower; this is the regulator's ceiling, never a lender's rule.
RBI_HOME_LTV = ((30_00_000, 0.90), (75_00_000, 0.80), (None, 0.75))
RBI_HOME_LTV_NOTE = ("RBI ceiling for home loans: loan up to ₹30 lakh 90%, up to ₹75 lakh 80%, above ₹75 lakh 75% "
                     "(the lender's own cap may be lower)")


def rbi_home_ltv_cap(loan_amount: float) -> float:
    """The RBI LTV ceiling for a home loan of this amount."""
    for upto, cap in RBI_HOME_LTV:
        if upto is None or loan_amount <= upto:
            return cap
    return RBI_HOME_LTV[-1][1]


def rbi_home_max_loan(value: float) -> float:
    """The largest home loan the RBI ceilings allow on a property of this value: the best of each slab's loan (value ×
    the slab's LTV, kept inside the slab), since the cap depends on the loan itself."""
    best, low = 0.0, 0.0
    for upto, cap in RBI_HOME_LTV:
        loan = value * cap if upto is None else min(value * cap, upto)
        if loan > low:                        # the slab applies only to loans above the previous slab's limit
            best = max(best, loan)
        low = upto or low
    return best


def margin_money(property_cost: float, loan_amount: Optional[float] = None, ltv_cap: Optional[float] = None) -> Result:
    """Own contribution (down payment) on a purchase: cost less the loan. With no loan amount, the loan is the cost
    × ltv_cap (a fraction, the lender's cap: never assumed)."""
    f = "Margin money = Property cost − Loan amount (Loan amount = Property cost × LTV cap when not given)"
    inputs = dict(property_cost=property_cost, loan_amount=loan_amount, ltv_cap=ltv_cap)
    if bad := _positive("Margin money", f, inputs, property_cost=property_cost):
        return bad
    if loan_amount is None:
        if ltv_cap is None or not 0 < ltv_cap <= 1:
            return _missing("Margin money", f, ["loan_amount, or the lender's LTV cap (0-100%)"], inputs)
        loan_amount = property_cost * ltv_cap
    m = property_cost - loan_amount
    r = Result("Margin money", round(m), f, inputs, rows=[
        ("Property cost", rupees(property_cost)), ("Loan amount", rupees(loan_amount)),
        ("Margin money (own contribution)", rupees(m)), ("Own contribution", _pct(m / property_cost))])
    if m < 0:
        r.warnings.append("the loan is more than the property cost")
    return r


# ------------------------------------------------------------------ ratios (formula library)
def quick_ratio(current_assets: float, inventories: float, current_liabilities: float) -> Result:
    f = "(Current assets − Inventories) ÷ Current liabilities"
    inputs = dict(current_assets=current_assets, inventories=inventories, current_liabilities=current_liabilities)
    if miss := _need(**inputs):
        return _missing("Quick ratio", f, miss, inputs)
    if current_liabilities <= 0:
        return _missing("Quick ratio", f, ["current_liabilities must be above zero"], inputs)
    v = (current_assets - inventories) / current_liabilities
    return Result("Quick ratio", round(v, 2), f, inputs, rows=[
        ("Liquid assets (current assets − inventories)", rupees(current_assets - inventories)), ("Quick ratio", _ratio(v))])


def working_capital(current_assets: float, current_liabilities: float) -> Result:
    f = "Current assets − Current liabilities"
    inputs = dict(current_assets=current_assets, current_liabilities=current_liabilities)
    if miss := _need(**inputs):
        return _missing("Net working capital", f, miss, inputs)
    v = current_assets - current_liabilities
    r = Result("Net working capital", round(v), f, inputs, rows=[("Net working capital", rupees(v))])
    if v < 0:
        r.warnings.append("negative: current liabilities exceed current assets")
    return r


def interest_coverage(ebitda_value: float, interest: float) -> Result:
    f = "EBITDA ÷ Interest (finance costs)"
    inputs = dict(ebitda=ebitda_value, interest=interest)
    if miss := _need(**inputs):
        return _missing("Interest coverage", f, miss, inputs)
    if interest <= 0:
        return _missing("Interest coverage", f, ["interest must be above zero (no interest: nothing to cover)"], inputs)
    v = ebitda_value / interest
    return Result("Interest coverage", round(v, 2), f, inputs, rows=[("Interest coverage", f"{v:.2f} times")])


def margin(profit: float, revenue: float, kind: str = "Net profit") -> Result:
    """A profit margin: kind names the profit used ("Net profit" = PAT, "PBT", "EBITDA", "Gross profit")."""
    f = f"{kind} ÷ Revenue"
    inputs = dict(profit=profit, revenue=revenue)
    if miss := _need(**inputs):
        return _missing(f"{kind} margin", f, miss, inputs)
    if revenue <= 0:
        return _missing(f"{kind} margin", f, ["revenue must be above zero"], inputs)
    v = profit / revenue
    return Result(f"{kind} margin", round(v, 4), f, inputs, rows=[(f"{kind} margin", _pct(v))])


def annualised_turnover(monthly: Dict[str, float]) -> Result:
    """Turnover per month (GST returns, sales register, bank credits) as a yearly figure: the months' total ÷ the
    number of months × 12."""
    f = "Σ monthly turnover ÷ months × 12"
    months = {m: v for m, v in (monthly or {}).items() if v is not None}
    inputs = {"months": len(months)}
    if not months:
        return _missing("Annualised turnover", f, ["monthly turnover"], inputs)
    total = sum(months.values())
    v = total / len(months) * 12
    r = Result("Annualised turnover", round(v), f, inputs, rows=[
        ("Months", str(len(months))), ("Total", rupees(total)), ("Monthly average", rupees(total / len(months))),
        ("Annualised", rupees(v))])
    if len(months) < 12:
        r.assumptions.append(f"{len(months)} month(s) scaled to a year; seasonality is not taken into account")
    return r


def monthly_obligations(emis: Dict[str, float]) -> Result:
    """The monthly total of the EMIs named (each lender's latest instalment)."""
    f = "Σ monthly EMIs"
    items = {k: v for k, v in (emis or {}).items() if v is not None}
    inputs = {"emis": items}
    if not items:
        return _missing("Monthly obligations", f, ["EMIs"], inputs)
    total = sum(items.values())
    return Result("Monthly obligations", round(total, 2), f, inputs,
                  rows=[(k, rupees(v)) for k, v in items.items()] + [("Total monthly obligations", rupees(total))])


def abb_daily(eod: Dict[str, Sequence[float]]) -> Result:
    """Average bank balance over every day: eod {"2026-04": [the end-of-day balance of each calendar day]}; each
    month averaged, then the months."""
    r = abb(eod)
    r.formula = "Average of each month's average end-of-day balance over every calendar day"
    return r


def balance_reconciliation(opening: float, credits: float, debits: float, closing: float) -> Result:
    """Opening + credits − debits should equal closing: a gap means transactions were missed or misread."""
    f = "Opening balance + Total credits − Total debits = Closing balance"
    inputs = dict(opening=opening, credits=credits, debits=debits, closing=closing)
    if miss := _need(**inputs):
        return _missing("Balance reconciliation", f, miss, inputs)
    expected = opening + credits - debits
    gap = closing - expected
    ok = abs(gap) <= max(1.0, abs(closing) * 0.0005)
    r = Result("Balance reconciliation", round(gap, 2), f, inputs, rows=[
        ("Opening balance", rupees(opening)), ("Total credits", rupees(credits)), ("Total debits", rupees(debits)),
        ("Expected closing balance", rupees(expected)), ("Closing balance", rupees(closing)),
        ("Difference", rupees(gap)), ("Reconciles", "yes" if ok else "no")])
    if not ok:
        r.warnings.append(f"the balances do not reconcile by {rupees(abs(gap))}: pages or entries may be missing")
    return r


# ------------------------------------------------------------------ commercial
def net_revenue(loan_amount: float, payout_pct: Optional[float], share_pct: Optional[float],
                gst_rate: Optional[float] = None, tds_rate: Optional[float] = None,
                clawback_months: Optional[int] = None) -> Result:
    """Net revenue to the partner on a disbursal. payout_pct: the gross payout from the lender's payout grid (as a
    fraction, 0.0065 for 0.65%). share_pct: the partner's share of the gross payout under their agreement
    (aggregator or in-house); never assumed. GST and TDS are shown separately, only when rates are given, and
    never folded into the net figure: whether a grid is inclusive of GST depends on the grid."""
    f = "Loan amount × Payout % × Partner share"
    inputs = dict(loan_amount=loan_amount, payout_pct=payout_pct, share_pct=share_pct, gst_rate=gst_rate,
                  tds_rate=tds_rate, clawback_months=clawback_months)
    if miss := _need(loan_amount=loan_amount, payout_pct=payout_pct):
        r = _missing("Net revenue", f, miss, inputs)
        why = "payout % not given; check the lender's payout grid" if payout_pct is None else "loan amount not given"
        r.rows = [("Net revenue", f"{UNVERIFIED} ({why})")]
        return r
    gross = loan_amount * payout_pct
    r = Result("Net revenue", None, f, inputs, rows=[("Gross payout", f"{rupees(gross)} ({_pct(payout_pct, 3)})")])
    if share_pct is None:
        r.status = UNVERIFIED
        r.rows.append(("Net revenue", UNVERIFIED + " (sharing terms not set; ask the admin to enter them)"))
        return r
    net = gross * share_pct
    r.value = round(net)
    r.rows += [("Partner share", _pct(share_pct)), ("Net revenue", rupees(net))]
    if gst_rate is not None:
        r.rows.append(("GST on invoice (if registered)", rupees(net * gst_rate)))
    if tds_rate is not None:
        r.rows.append(("TDS deducted", rupees(net * tds_rate)))
        r.rows.append(("Received in bank (before GST)", rupees(net * (1 - tds_rate))))
    if clawback_months:
        r.warnings.append(f"clawback applies if the loan closes or transfers within {clawback_months} months")
    return r


# ------------------------------------------------------------------ report scenarios (REPORT_PATTERNS_PROMPT.md, Stage 3)
# The examples show a figure at several assumed limits ("at 50%, 60% and 70% FOIR"). The limits are never invented
# here: the caller passes the matched lender's own limit or the admin assumptions table's grid
# (app/services/report_assumptions.py), and every row names the limit it used.

def _as_list(values) -> list:
    return [values] if isinstance(values, (int, float)) else list(values or [])


def _limits(values, low: float, high: float) -> Optional[List[float]]:
    """The limits as fractions, sorted and de-duplicated; None when one is out of range. A single number is one limit
    (Document Chat's planner passes one figure per input)."""
    if isinstance(values, (int, float)):
        values = [values]
    try:
        out = sorted({float(x) for x in values})
    except (TypeError, ValueError):
        return None
    return out if out and all(low < x <= high for x in out) else None


def foir_grid(monthly_income: Optional[float], existing_emi: Optional[float], principal: Optional[float],
              roi_pct: Optional[float], years: Optional[float], limits: Sequence[float]) -> Result:
    """FOIR after the requested loan, and at each FOIR limit: the EMI room it leaves and the loan that room supports,
    and whether the requested loan fits. The headline value is the FOIR after the requested loan."""
    f = "(Existing EMIs + EMI of the requested loan) ÷ Net monthly income; at each limit, room = Income × limit − Existing EMIs"
    inputs = dict(monthly_income=monthly_income, existing_emi=existing_emi, principal=principal, roi=roi_pct,
                  years=years, limits=_as_list(limits))
    if bad := _positive("FOIR at assumed limits", f, inputs, monthly_income=monthly_income, principal=principal,
                        years=years):
        return bad
    if roi_pct is None or roi_pct < 0 or (existing_emi or 0) < 0:
        return _missing("FOIR at assumed limits", f, ["rate 0 or more, existing EMIs not negative"], inputs)
    grid = _limits(limits, 0, 1)
    if grid is None:
        return _missing("FOIR at assumed limits", f, ["FOIR limits between 0 and 100%"], inputs)
    existing = existing_emi or 0
    new_emi = emi(principal, roi_pct, years)
    post = (existing + new_emi) / monthly_income
    r = Result("FOIR at assumed limits", round(post, 4), f, inputs,
               rows=[("EMI of the requested loan", rupees(new_emi)), ("Existing EMIs", rupees(existing)),
                     ("FOIR after the requested loan", _pct(post))])
    for lim in grid:
        room = max(monthly_income * lim - existing, 0)
        loan = emi_to_principal(room, roi_pct, years) if room else 0
        fits = "fits" if post <= lim + 1e-9 else "does not fit"
        r.rows.append((f"At {_pct(lim)} FOIR", f"EMI room {rupees(room)}; loan {rupees(loan)}; requested loan {fits}"))
    r.assumptions.append("FOIR limits: " + ", ".join(_pct(x) for x in grid) + " (assumed unless the lender's own)")
    if existing_emi is None:
        r.warnings.append("existing EMIs not given: none deducted")
    return r


def dscr_required_cash(principal: Optional[float], roi_pct: Optional[float], years: Optional[float],
                       existing_emi: Optional[float], min_dscr: Optional[float]) -> Result:
    """The cash flow available for debt service that the EMIs (existing plus the requested loan's) need at a DSCR
    floor: a year's debt service × the floor. Headline value: the yearly cash flow needed."""
    f = "(EMI of the requested loan + Existing EMIs) × 12 × DSCR floor"
    inputs = dict(principal=principal, roi=roi_pct, years=years, existing_emi=existing_emi, min_dscr=min_dscr)
    if bad := _positive("Cash flow needed at the DSCR floor", f, inputs, principal=principal, years=years,
                        min_dscr=min_dscr):
        return bad
    if roi_pct is None or roi_pct < 0 or (existing_emi or 0) < 0:
        return _missing("Cash flow needed at the DSCR floor", f, ["rate 0 or more, existing EMIs not negative"], inputs)
    new_emi = emi(principal, roi_pct, years)
    service = (new_emi + (existing_emi or 0)) * 12
    need = service * min_dscr
    r = Result("Cash flow needed at the DSCR floor", round(need), f, inputs,
               rows=[("EMI of the requested loan", rupees(new_emi)), ("Existing EMIs", rupees(existing_emi or 0)),
                     ("Debt service in a year", rupees(service)), ("DSCR floor", _ratio(min_dscr)),
                     ("Cash flow needed in a year", rupees(need)), ("Cash flow needed a month", rupees(need / 12))])
    r.assumptions.append(f"DSCR floor {_ratio(min_dscr)} (assumed unless the lender's own)")
    if existing_emi is None:
        r.warnings.append("existing EMIs not given: none included")
    return r


def min_property_value(loan: Optional[float], ltvs: Sequence[float]) -> Result:
    """The property value a loan needs at each LTV, and the own contribution at that value (before stamp duty and
    other costs). Headline value: the lowest property value that works, at the highest LTV given."""
    f = "Loan ÷ LTV; own contribution = property value − loan"
    inputs = dict(loan=loan, ltvs=_as_list(ltvs))
    if bad := _positive("Property value needed", f, inputs, loan=loan):
        return bad
    grid = _limits(ltvs, 0, 1)
    if grid is None:
        return _missing("Property value needed", f, ["LTVs between 0 and 100%"], inputs)
    r = Result("Property value needed", round(loan / grid[-1]), f, inputs, rows=[("Loan", rupees(loan))])
    for lim in reversed(grid):
        value = loan / lim
        r.rows.append((f"At {_pct(lim)} LTV", f"property value {rupees(value)}; own contribution {rupees(value - loan)}"))
    r.assumptions.append("LTVs: " + ", ".join(_pct(x) for x in grid) + " (assumed unless the lender's own)")
    r.assumptions.append("own contribution excludes stamp duty, registration and other costs")
    return r


def card_utilisation(outstanding: Optional[float], limit: Optional[float]) -> Result:
    """Credit card outstanding against the card limits (all cards together)."""
    f = "Card outstanding ÷ Card limits"
    inputs = dict(outstanding=outstanding, limit=limit)
    if outstanding is None or outstanding < 0:
        return _missing("Card utilisation", f, ["card outstanding (0 or more)"], inputs)
    if bad := _positive("Card utilisation", f, inputs, limit=limit):
        return bad
    v = outstanding / limit
    r = Result("Card utilisation", round(v, 4), f, inputs,
               rows=[("Card outstanding", rupees(outstanding)), ("Card limits", rupees(limit)), ("Utilisation", _pct(v))])
    if v > 1:
        r.warnings.append("outstanding is above the limit: check the figures, or the card is over its limit")
    return r
