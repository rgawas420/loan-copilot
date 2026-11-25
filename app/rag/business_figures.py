"""Figures and red flags for the four business loans (NEW_LOAN_TYPES_PROMPT.md stage 3), from the intake answers
(app/rag/business_intake.py). Code only: the model never works out or changes a figure.

Every figure names its inputs. A figure whose input the partner did not give is left out, never filled in (no EMIs
is not zero; no valuation is not the invoice price). The lender numbers used where a lender's own are not loaded
(rate, tenure when none was asked, minimum DSCR, margins, the CGTMSE ceiling) are labelled illustrative or an
assumption, never a lender's rule. A promoter or margin shortfall is a funding gap, never a higher loan.

Red flags are market norms (app/rag/case_flags.py), never lender rules.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional, Tuple

from app.rag import business_intake as bi
from app.rag import calc_masters as cmx
from app.rag.eligibility import ASSUMPTIONS, emi, num, num_list
from app.rag.rules import rupees

USUAL_DSCR = 1.25              # illustrative: a common minimum, not a lender's rule
MIN_PROMOTER_SHARE = 0.20      # illustrative: project lenders usually want 20-25% or more
HIGH_BREAKEVEN = 70.0          # % utilisation above which break-even is fragile (market norm)
HIGH_CCOD_USE = 90.0           # % average CC/OD use that reads as stretched (market norm)
LONG_COLLECTION_DAYS = 90
DK = bi.DO_NOT_KNOW
# EDIT THIS: the CGTMSE cover ceiling per borrower, as an assumption to check against the current scheme (raised to
# ₹10 crore from 1 April 2025). Shown with this label until an admin approves a "CGTMSE cover ceiling" fact
# (cgtmse_ceiling below), which then replaces it.
CGTMSE_CEILING = (10e7, "assumption: the scheme's ceiling of ₹10 crore per borrower (from 1 April 2025); check the "
                        "current CGTMSE guidelines")


@dataclass
class Figure:
    label: str
    value: str
    how: str = ""                       # the formula with its inputs, in words


@dataclass
class Figures:
    loan_type: str
    rows: List[Figure] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)     # what a figure needs, said as what to ask

    def add(self, label: str, value: str, how: str = ""):
        self.rows.append(Figure(label, value, how))

    def get(self, label: str) -> Optional[Figure]:
        return next((f for f in self.rows if f.label == label), None)


def _n(case: dict, key: str) -> Optional[float]:
    """An amount the partner gave; None for missing or "Do Not Know"."""
    v = case.get(key)
    if v in (None, "") or str(v).strip() == DK:
        return None
    return num(v)


def _latest(case: dict, key: str) -> Optional[float]:
    vals = num_list(case.get(key))
    return vals[-1] if vals else None


def _pct(x: float) -> str:
    return f"{x * 100:.1f}".rstrip("0").rstrip(".") + "%"


def _terms(case: dict, f: Figures) -> Tuple[float, float]:
    """(rate, years) for an instalment: the tenure asked where the intake asks it; the rate is always illustrative."""
    a = ASSUMPTIONS.get(case.get("loan_type"), ASSUMPTIONS["default"])
    months = _n(case, "tenure_months")
    years = months / 12 if months else a["years"]
    f.assumptions.append(f"rate {a['roi']:g}% a year (illustrative, not a lender's rate)" +
                         ("" if months else f"; tenure {a['years']:g} years (illustrative: no tenure was asked)"))
    return a["roi"], years


def _months_until(value: str) -> Optional[int]:
    from app.rag.car_intake import parse_date
    d = parse_date(value) if value else None
    if not d:
        return None
    t = date.today()
    return (d.year - t.year) * 12 + d.month - t.month


def _dscr(f: Figures, cash: Optional[float], cash_label: str, new_emi: Optional[float], existing_emi: Optional[float],
          other_monthly: float = 0.0):
    """DSCR = yearly cash ÷ yearly debt service (new instalment + existing EMIs). Needs both: no EMIs given is never
    taken as zero."""
    if cash is None or new_emi is None or existing_emi is None:
        return
    service = (new_emi + existing_emi + other_monthly) * 12
    if service <= 0:
        return
    d = cash / service
    f.add("DSCR", f"{d:.2f}", f"{cash_label} {rupees(cash)} ÷ yearly debt service {rupees(service)} "
                               f"(new instalment {rupees(new_emi)} + existing EMIs {rupees(existing_emi)}"
                               + (f" + lease rentals {rupees(other_monthly)}" if other_monthly else "") +
          f" a month × 12); a usual minimum is {USUAL_DSCR:g} (illustrative)")


# ---------------------------------------------------------------------------------------------- per loan type
def _project(case: dict, f: Figures):
    cost = _n(case, "project_cost")
    loan, wc = _n(case, "loan_amount"), _n(case, "wc_needed")
    land, cash, balance = _n(case, "promoter_land"), _n(case, "promoter_cash"), _n(case, "promoter_balance")
    subsidy, other = _n(case, "subsidy_expected"), _n(case, "other_funding")
    heads = num_list(case.get("cost_heads"))
    if cost:
        f.add("Total project cost", rupees(cost), " + ".join(f"{n} {rupees(x)}" for n, x in
                                                              zip(bi.LIST_PARTS["cost_heads"], heads)))
    promoter = None if None in (land, cash, balance) else land + cash + balance
    if promoter is not None:
        f.add("Promoter contribution", rupees(promoter), f"land {rupees(land)} + cash in {rupees(cash)} + still to "
                                                         f"come {rupees(balance)}")
        if cost:
            share = promoter / cost
            f.add("Promoter share of cost", _pct(share), f"{rupees(promoter)} ÷ {rupees(cost)}; project lenders "
                                                         f"usually want {MIN_PROMOTER_SHARE:.0%}-25% or more")
    if cost and None not in (loan, promoter, subsidy, other):
        means = loan + promoter + subsidy + other
        gap = cost - means
        f.add("Means of finance", rupees(means), f"term loan {rupees(loan)} + promoters {rupees(promoter)} + subsidy "
                                                 f"{rupees(subsidy)} + other {rupees(other)}")
        f.add("Funding gap" if gap > 0 else "Funding surplus", rupees(abs(gap)),
              f"project cost {rupees(cost)} − means of finance {rupees(means)}"
              + ("; a gap must be met by the promoters, never by a larger loan" if gap > 0 else ""))
        if subsidy:
            got = _n(case, "subsidy_received")
            f.assumptions.append(f"the subsidy of {rupees(subsidy)} is counted as expected"
                                 + (f"; {rupees(got)} received so far" if got is not None else "; received amount not known"))
    if loan is not None and promoter:
        f.add("Debt : equity", f"{loan / promoter:.2f} : 1", f"term loan {rupees(loan)} ÷ promoter contribution "
                                                             f"{rupees(promoter)}")
    if cost and loan is not None:
        f.add("Loan to cost", _pct(loan / cost), f"term loan {rupees(loan)} ÷ project cost {rupees(cost)}")
    if wc:
        f.add("Initial working capital asked", rupees(wc), "separate from the term loan")
    m = _months_until(case.get("cod_date"))
    if m is not None:
        f.add("Months to first revenue", str(max(m, 0)), f"from today to {case['cod_date']}; the moratorium usually "
                                                         f"covers this period plus a few months (lender's terms)")
    if loan:
        roi, years = _terms(case, f)
        new = emi(loan, roi, years)
        f.add("Term loan instalment (indicative)", rupees(new), f"{rupees(loan)} at {roi:g}% over {years:g} years")
        _dscr(f, _n(case, "cfads"), "cash for repayment", new, _n(case, "existing_emi"))
    elif loan is None:
        f.missing.append("the term loan amount")
    if _n(case, "cfads") is None:
        f.missing.append("the yearly cash left for repayments after operating costs")


def _machinery(case: dict, f: Figures):
    request = case.get("mach_request", "")
    loan = _n(case, "loan_amount")
    basic, total = _n(case, "basic_cost"), _n(case, "invoice_amt")
    valuation = _n(case, "valuation")
    if basic:
        r = cmx.eligible_asset_value(basic, valuation=valuation if request != "New machine" else None)
        f.add("Eligible asset value", rupees(r.value), "cost before GST" + (
            f" {rupees(basic)}, or the valuation {rupees(valuation)} if lower" if valuation and request != "New machine"
            else f" {rupees(basic)}"))
        f.assumptions += r.assumptions
        if loan:
            f.add("Loan to value", _pct(loan / r.value), f"loan {rupees(loan)} ÷ eligible value {rupees(r.value)}")
    elif valuation and request != "New machine":
        f.add("Eligible asset value", rupees(valuation), "the independent valuation (no invoice for this request)")
        if loan:
            f.add("Loan to value", _pct(loan / valuation), f"loan {rupees(loan)} ÷ valuation {rupees(valuation)}")
    elif request != "New machine":
        f.missing.append("the machine's independent valuation")
    advance, margin = _n(case, "advance_paid"), _n(case, "margin")
    if total and None not in (advance, margin):
        own = advance + margin
        f.add("Customer's own share", _pct(own / total), f"advance {rupees(advance)} + contribution {rupees(margin)} "
                                                         f"÷ total cost {rupees(total)}")
        if loan is not None:
            gap = total - own - loan
            if gap > 0:
                f.add("Funding gap", rupees(gap), f"total cost {rupees(total)} − own share {rupees(own)} − loan "
                                                  f"{rupees(loan)}; met by the customer, never by a larger loan")
    if request == "Takeover of machinery loan":
        out, top = _n(case, "bt_outstanding"), _n(case, "bt_topup")
        if None not in (out, top):
            f.add("Takeover amount", rupees(out + top), f"foreclosure {rupees(out)} + additional {rupees(top)}")
    roi, years = _terms(case, f)
    made = _n(case, "mfg_year")
    if made:
        age_end = date.today().year - made + years
        life = _n(case, "residual_life")
        f.add("Machine age at loan end", f"{age_end:g} years", f"{date.today().year - made:g} years old now + "
                                                                f"{years:g}-year tenure"
              + (f"; useful life left {life:g} years" if life is not None else ""))
    new = emi(loan, roi, years) if loan else None
    if new is not None:
        f.add("New instalment (indicative)", rupees(new), f"{rupees(loan)} at {roi:g}% over {years:g} years")
        cap = _n(case, "emi_capacity")
        if cap is not None:
            f.add("Instalment against what the business can pay", f"{rupees(new)} of {rupees(cap)}",
                  "the partner's estimate of the extra EMI the business can pay")
    _dscr(f, _latest(case, "profit_2y"), "latest net profit (no depreciation or interest added back: a cautious proxy)",
          new, _n(case, "existing_emi"))
    gain = _n(case, "monthly_gain")
    if gain and loan:
        f.add("Payback from the extra cash", f"{loan / gain:.0f} months", f"loan {rupees(loan)} ÷ {rupees(gain)} a month")
    t = num_list(case.get("turnover_2y"))
    if len(t) == 2 and t[0]:
        f.add("Turnover growth", _pct(t[1] / t[0] - 1), f"{rupees(t[0])} to {rupees(t[1])}")


def _medical(case: dict, f: Figures):
    loan = _n(case, "loan_amount")
    basic, total, margin = _n(case, "basic_cost"), _n(case, "invoice_amt"), _n(case, "margin")
    valuation = _n(case, "valuation")
    refurb = case.get("med_cond") in ("Refurbished", "Imported refurbished")
    if basic:
        r = cmx.eligible_asset_value(basic, valuation=valuation if refurb else None)
        f.add("Eligible equipment value", rupees(r.value), f"itemised cost without taxes {rupees(basic)}"
              + (f", or the valuation {rupees(valuation)} if lower" if refurb and valuation else ""))
        if loan:
            f.add("Loan to value", _pct(loan / r.value), f"loan {rupees(loan)} ÷ eligible value {rupees(r.value)}")
    if refurb and valuation is None:
        f.missing.append("an independent valuation of the refurbished equipment")
    if total and margin is not None:
        f.add("Borrower's own share", _pct(margin / total), f"{rupees(margin)} ÷ total cost {rupees(total)}")
        if loan is not None and total - margin - loan > 0:
            f.add("Funding gap", rupees(total - margin - loan), f"total {rupees(total)} − own share {rupees(margin)} − "
                                                                f"loan {rupees(loan)}; met by the borrower")
    vol, fee, cons, fixed = (_n(case, k) for k in ("procedures_month", "fee_per_procedure", "cost_per_procedure",
                                                    "fixed_costs_month"))
    surplus = None
    if None not in (vol, fee, cons, fixed):
        surplus = vol * (fee - cons) - fixed
        f.add("Monthly surplus from the equipment", rupees(surplus),
              f"{vol:g} procedures × (fee {rupees(fee)} − consumables {rupees(cons)}) − staff and maintenance "
              f"{rupees(fixed)}")
    roi, years = _terms(case, f)
    new = emi(loan, roi, years) if loan else None
    if new is not None:
        f.add("New instalment (indicative)", rupees(new), f"{rupees(loan)} at {roi:g}% over {years:g} years")
        if surplus is not None:
            f.add("Instalment cover from the equipment", f"{surplus / new:.2f} times" if new else "",
                  f"monthly surplus {rupees(surplus)} ÷ instalment {rupees(new)}")
        cap = _n(case, "emi_capacity")
        if cap is not None:
            f.add("Instalment against what is available", f"{rupees(new)} of {rupees(cap)}",
                  "the partner's figure for what is available each month")
    _dscr(f, _latest(case, "income_2y"), "latest net income", new, _n(case, "existing_emi"), _n(case, "lease_rentals") or 0)
    days = _n(case, "collection_days")
    if days is not None and surplus is not None and days > 30:
        f.assumptions.append(f"collections take {days:g} days, so the first months' surplus arrives late")


def _msme(case: dict, f: Figures):
    loan = _n(case, "loan_amount")
    facility = case.get("msme_facility", "")
    if facility in ("Term loan", "Both"):
        quote, margin = _n(case, "quotation_total"), _n(case, "margin")
        if None not in (quote, margin):
            need = max(quote - margin, 0)
            f.add("Term loan need", rupees(need), f"quotations {rupees(quote)} − promoter contribution {rupees(margin)}")
            if quote:
                f.add("Promoter share of the assets", _pct(margin / quote), f"{rupees(margin)} ÷ {rupees(quote)}")
    if facility in ("CC or OD", "Both"):
        turnover = _latest(case, "turnover_2y")
        if turnover:
            f.add("Working capital by turnover method", rupees(0.20 * turnover),
                  f"20% of latest turnover {rupees(turnover)} (the turnover method, often used up to ₹5 crore; the "
                  f"lender decides the method)")
            days = [_n(case, k) for k in ("stock_days", "debtor_days", "creditor_days")]
            if None not in days:
                cycle = days[0] + days[1] - days[2]
                need = max(turnover * cycle / 365, 0)
                f.add("Working capital cycle", f"{cycle:g} days", f"stock {days[0]:g} + debtors {days[1]:g} − "
                                                                  f"creditors {days[2]:g} days")
                f.add("Working capital need by holding period", rupees(need),
                      f"latest turnover {rupees(turnover)} × {cycle:g} ÷ 365")
                f.add("Bank finance at 75% of that need", rupees(0.75 * need),
                      "25% from the promoter's own funds (illustrative margin)")
        stock, debtors, creditors = _n(case, "stock"), _n(case, "debtors"), _n(case, "creditors")
        if None not in (stock, debtors):
            overdue = _n(case, "debtors_overdue") or 0
            r = cmx.drawing_power(stock, max(debtors - overdue, 0), creditors)
            f.add("Drawing power", rupees(r.value), f"stock {rupees(stock)} and receivables {rupees(debtors - overdue)}"
                                                    + (" (overdue part left out)" if overdue else "")
                                                    + f" after margins, less supplier dues {rupees(creditors or 0)}")
            f.assumptions += r.assumptions
    limits, outstanding = _n(case, "existing_limits"), _n(case, "existing_outstanding")
    if limits and outstanding is not None:
        f.add("Existing limits used", _pct(outstanding / limits), f"outstanding {rupees(outstanding)} ÷ sanctioned "
                                                                  f"{rupees(limits)}")
    roi, years = _terms(case, f)
    new = emi(loan, roi, years) if loan and facility == "Term loan" else None
    if new is not None:
        f.add("New instalment (indicative)", rupees(new), f"{rupees(loan)} at {roi:g}% over {years:g} years")
    _dscr(f, _latest(case, "profit_2y"), "latest net profit (a cautious proxy)", new, _n(case, "existing_emi"))
    f.add("CGTMSE screen", *cgtmse_screen(case))


CEILING_FACT = "cgtmse_ceiling"


def cgtmse_ceiling() -> Tuple[float, str]:
    """(ceiling in rupees, how it is labelled): the newest approved "CGTMSE cover ceiling" fact in force (filed by an
    admin under the lender "CGTMSE"), else the labelled assumption CGTMSE_CEILING. A scheme figure, never a lender's
    rule: fact_programs never builds a program from it."""
    from app.services import policy_facts
    try:
        rows = policy_facts.current(["CGTMSE"], [CEILING_FACT])
    except Exception:                                    # no database yet (a bare test): the assumption
        rows = []
    for r in sorted(rows, key=lambda r: r.get("effective_from") or "", reverse=True):
        n = num(r.get("value"))
        if n and n >= 1e5:
            since = f" from {r['effective_from']}" if r.get("effective_from") else ""
            return n, f"the scheme's ceiling per borrower{since}, an approved fact"
    return CGTMSE_CEILING


def _share(f: Optional[Figures], *labels: str) -> Optional[float]:
    for label in labels:
        row = f.get(label) if f else None
        if row and row.value.endswith("%"):
            return float(row.value.rstrip("%")) / 100
    return None


def asset_condition(case: dict) -> Optional[str]:
    """New / Used / Refurbished: the condition a lender's LTV-by-condition rule is read for."""
    lt = case.get("loan_type")
    if lt == bi.MACHINERY and case.get("mach_request"):
        return "New" if case["mach_request"] == "New machine" else "Used"
    if lt == bi.MEDICAL and case.get("med_cond"):
        return "Refurbished" if "efurbished" in case["med_cond"] else "New"
    return None


def rule_inputs(case: dict) -> dict:
    """What the lender rules for these loans are checked against (rules.business_checks), read from the same figures
    the partner sees. A value the figures could not work out is None: the check is then unknown, never a pass."""
    f = figures(case)
    dscr = f.get("DSCR") if f else None
    ltv = _share(f, "Loan to value")
    age = f.get("Machine age at loan end") if f else None
    return {"dscr": float(dscr.value) if dscr else None,
            "own_share": _share(f, "Promoter share of cost", "Promoter share of the assets", "Customer's own share",
                                "Borrower's own share"),
            "ltv": ltv, "condition": asset_condition(case),
            "asset_age_at_end": float(age.value.split()[0]) if age else None}


def cgtmse_screen(case: dict) -> Tuple[str, str]:
    """(result, why): whether the case looks eligible to be SCREENED for CGTMSE cover. Cover is the lender's and
    CGTMSE's decision; the ceiling is an approved fact or the labelled assumption (cgtmse_ceiling), never a rule."""
    cls, free = case.get("udyam_class"), case.get("collateral_free")
    loan = _n(case, "loan_amount")
    ceiling, label = cgtmse_ceiling()
    if cls == "Medium":
        return "Not likely", "CGTMSE covers micro and small enterprises; the Udyam class given is Medium"
    if cls in ("Not registered", DK) or not cls:
        return "Check Udyam first", "CGTMSE needs the enterprise to be a micro or small enterprise on Udyam"
    if free != "Yes, without collateral":
        return "Not needed", "collateral is available; CGTMSE is for credit without collateral"
    if loan and loan > ceiling:
        return "Above the ceiling", f"{rupees(loan)} is above {rupees(ceiling)} ({label})"
    why = f"{cls} enterprise on Udyam, funding without collateral" + (f", within {rupees(ceiling)} ({label})" if loan
                                                                     else "")
    if case.get("cgtmse_existing") == "Yes":
        why += "; an existing CGTMSE cover is in place: the lender checks the combined cover"
    return "Looks eligible to be screened", why + ". The lender applies for the cover; it is not given by the app."


_BUILD = {bi.PROJECT: _project, bi.MACHINERY: _machinery, bi.MEDICAL: _medical, bi.MSME: _msme}


def figures(case: dict) -> Optional[Figures]:
    """The figures for a case of the four business loans (switch on), or None for any other case."""
    if not bi.applies(case):
        return None
    f = Figures(case["loan_type"])
    _BUILD[case["loan_type"]](case, f)
    f.assumptions = list(dict.fromkeys(f.assumptions))
    return f


# ---------------------------------------------------------------------------------------------- red flags
def red_flags(case: dict) -> List[str]:
    """Points a lender will look at closely in these cases (market norms, never lender rules)."""
    if not bi.applies(case):
        return []
    out: List[str] = []
    lt, f = case.get("loan_type"), figures(case)
    share = f.get("Promoter share of cost") if f else None
    if share and float(share.value.rstrip("%")) < MIN_PROMOTER_SHARE * 100:
        out.append(f"Promoter contribution is {share.value} of the project cost: project lenders usually want "
                   f"{MIN_PROMOTER_SHARE:.0%}-25% or more.")
    gap = f.get("Funding gap") if f else None
    if gap:
        out.append(f"Funding gap of {gap.value}: the customer must show where it comes from; the loan does not grow "
                   f"to cover it.")
    dscr = f.get("DSCR") if f else None
    if dscr and float(dscr.value) < USUAL_DSCR:
        out.append(f"DSCR {dscr.value} is below the usual {USUAL_DSCR:g}: the cash may not cover the repayments.")
    if lt == bi.PROJECT:
        if case.get("approvals_delay") in ("Yes", DK):
            out.append("Pending approvals could delay construction or the start of operations: lenders usually "
                       "disburse only after the key approvals.")
        if (_n(case, "promoter_balance") or 0) > 0:
            out.append(f"Promoters still have to bring in {rupees(_n(case, 'promoter_balance'))}"
                       + (f" by {case['promoter_balance_by']}" if case.get("promoter_balance_by") else "")
                       + ": lenders usually want it in before or alongside the first disbursement.")
        got, exp = _n(case, "subsidy_received"), _n(case, "subsidy_expected")
        if exp and (got is None or got < exp):
            out.append("A subsidy not yet received is counted in the funding: lenders usually bridge it only with a "
                       "sanction letter from the scheme.")
        if case.get("offtake_evidence") == "None yet":
            out.append("No orders or agreements support the projected sales yet.")
        u = _n(case, "breakeven_util")
        if u is not None and u > HIGH_BREAKEVEN:
            out.append(f"Break-even at {u:g}% capacity utilisation: above about {HIGH_BREAKEVEN:g}% a slow start leaves "
                       f"little room.")
        if case.get("late_start_cover") in ("Not covered", DK):
            out.append("No plan yet to meet the repayments if sales start late.")
        lease, rights = _n(case, "lease_years_left"), case.get("lease_renewal")
        if lease is not None and rights != "Renewal right in the lease":
            out.append(f"The site lease has {lease:g} years left and no renewal right: lenders want the lease to run "
                       f"beyond the loan.")
    if lt == bi.MACHINERY:
        req = case.get("mach_request", "")
        if req == "Refinance of owned machine":
            docs = case.get("ownership_docs", "")
            if "Purchase invoice" not in docs or "Payment proof" not in docs:
                out.append("Refinance without both the purchase invoice and the payment proof: ownership is hard to "
                           "establish.")
        if case.get("machine_charged") in ("An existing machinery loan", "A bank's charge over the fixed assets"):
            out.append(f"The machine is already charged ({case['machine_charged'].lower()}): a NOC or the charge's "
                       f"release is needed.")
        if req in ("Used machine", "Refinance of owned machine", "Takeover of machinery loan"):
            if DK in (case.get("valuation"), case.get("residual_life")):
                out.append("No independent valuation or remaining life for the machine yet: lenders need both for a "
                           "used or owned machine.")
            age = f.get("Machine age at loan end") if f else None
            life = _n(case, "residual_life")
            if life is not None and _n(case, "tenure_months") and life < _n(case, "tenure_months") / 12:
                out.append(f"The repayment period is longer than the machine's remaining life of {life:g} years.")
            elif age and float(age.value.split()[0]) > 15:
                out.append(f"The machine would be {age.value} old at the end of the loan: lenders usually keep it "
                           f"within its useful life.")
        if case.get("machine_condition") == "Poor":
            out.append("The machine's condition is poor: lenders may not finance it or may cut the value.")
    if lt == bi.MEDICAL:
        if case.get("registration") in ("No", DK):
            out.append("The practitioner's medical registration is not confirmed: lenders need it for medical "
                       "equipment loans.")
        if case.get("med_cond") in ("Refurbished", "Imported refurbished"):
            if case.get("service_history") == "No records" or _n(case, "warranty_months") == 0:
                out.append("Refurbished equipment with no service records or no warranty: many lenders decline it.")
        if bi._given("approvals_pending")(case):
            out.append(f"Equipment approvals pending ({case['approvals_pending']}): lenders usually disburse after "
                       f"them (e.g. AERB for X-ray and CT, PCPNDT for ultrasound).")
        if case.get("operator_available") in ("No", DK):
            out.append("Qualified operators are not yet in place.")
        if case.get("volume_basis") == "Estimate only":
            out.append("The expected volumes are an estimate only, with no current volumes or referral tie-ups.")
        cover = f.get("Instalment cover from the equipment") if f else None
        if cover and cover.value and float(cover.value.split()[0]) < 1.5:
            out.append(f"The equipment's own surplus covers the instalment only {cover.value}.")
        days = _n(case, "collection_days")
        if days is not None and days > LONG_COLLECTION_DAYS:
            out.append(f"Collections take {days:g} days: insurers and schemes pay late, so cash runs short early on.")
        if case.get("itr_bank_available") in ("Neither", "ITRs only", "Bank statements only"):
            out.append("ITRs and bank statements are not both available: most lenders need both.")
    if lt == bi.MSME:
        if case.get("udyam_class") in ("Not registered", DK):
            out.append("No Udyam registration confirmed: needed for MSME schemes and CGTMSE.")
        use = _n(case, "ccod_util_pct")
        if use is not None and use > HIGH_CCOD_USE:
            out.append(f"CC/OD used {use:g}% on average: lenders read near-full use as stretched liquidity.")
        if case.get("excess_drawings") in ("Yes", DK):
            out.append("Excess drawings over the CC/OD limit in the last 6 months" + (" (not known)" if
                       case.get("excess_drawings") == DK else "") + ": lenders check the account conduct closely.")
        od, debtors = _n(case, "debtors_overdue"), _n(case, "debtors")
        if od and debtors and od / debtors > 0.2:
            out.append(f"{_pct(od / debtors)} of receivables is overdue: aged receivables are left out of the "
                       f"drawing power.")
        if case.get("cgtmse_existing") == "Yes":
            out.append("An existing CGTMSE cover is in place: the lender checks the combined cover for the borrower.")
    if case.get("bounces_6m") == "Yes":
        out.append("EMI bounces or cheque returns in the last 6 months: lenders check the bank statements closely.")
    return out
