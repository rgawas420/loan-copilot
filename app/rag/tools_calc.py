"""Tools > Calculators (PARTNER_TOOLS_PROMPT.md Stage 1): EMI, FOIR, LTV and DSCR screens.

No new formulas: every figure comes from app/rag/calculators.py and app/rag/calc_masters.py, the same code New Chat
and Document Chat use, so a calculator and a typed question give the same rupee. No model call. This module only
reads the screen's inputs (Indian formats: "10 lakh", "1.5 cr", "10,00,000", "9.5%"), calls the formulas and lays
the result out for the screen, the share text and the PDF.

A limit the user does not give (FOIR limit, minimum DSCR) is a labelled market figure, never a lender's rule; the
LTV cap for a home loan is the RBI ceiling, labelled as such. Every result ends with "Indicative only"."""
import math
from typing import Dict, List, Optional

from app.rag import calc_masters as M
from app.rag import calculators as C
from app.rag.eligibility import num
from app.rag.rules import rupees

TOOLS = {
    "emi": {"title": "EMI Calculator", "description": "EMI, total interest and the repayment schedule"},
    "foir": {"title": "FOIR Calculator", "description": "Income used by EMIs, and the most EMI and loan the income supports"},
    "ltv": {"title": "LTV Calculator", "description": "Loan to value, the most loan on a property and the margin money"},
    "dscr": {"title": "DSCR Calculator", "description": "Debt service cover from the financials, and the cash flow a loan needs"},
}

DISCLAIMER = "Indicative only. The lender makes the final decision."
ROUNDING = "Bank figures may differ by a few rupees due to rounding."
DEFAULT_FOIR = 0.50            # a common market figure for salaried cases; lenders range from about 40% to 70%
DEFAULT_MIN_DSCR = 1.25        # = calculators.DSCR_TYPICAL_MIN
MAX_MONTHS = 480               # 40 years
MAX_RATE = 50.0                # % p.a.
MAX_EMI_ROWS = 20              # existing loans on the FOIR screen


def foir_default() -> float:
    """The FOIR limit used when none is typed: TOOL_FOIR_DEFAULT (DEFAULT_FOIR unless .env says otherwise), or the
    value saved in Admin > Tools."""
    from app.services import tool_settings
    return tool_settings.foir_default()


class ToolInputError(ValueError):
    """The inputs cannot be used: problems is one plain sentence per field."""

    def __init__(self, problems: List[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


# ------------------------------------------------------------------ reading the inputs
def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _amount(v, label: str, problems: List[str], required: bool = True, allow_zero: bool = False) -> Optional[float]:
    if _blank(v):
        if required:
            problems.append(f"{label}: enter an amount")
        return None
    x = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else num(str(v))
    if x is None or math.isnan(x) or math.isinf(x):
        problems.append(f"{label}: enter a number, such as 10 lakh or 10,00,000")
        return None
    if x < 0 or (x == 0 and not allow_zero):
        problems.append(f"{label}: must be {'0 or more' if allow_zero else 'more than 0'}")
        return None
    return x


def _signed(v, label: str, problems: List[str]) -> Optional[float]:
    """An amount that may be negative (a loss)."""
    if _blank(v):
        problems.append(f"{label}: enter an amount (use a minus sign for a loss)")
        return None
    x = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else num(str(v))
    if x is None or math.isnan(x) or math.isinf(x):
        problems.append(f"{label}: enter a number, such as 12 lakh or -2 lakh")
    return x


def _rate(v, label: str, problems: List[str], required: bool = True) -> Optional[float]:
    if _blank(v):
        if required:
            problems.append(f"{label}: enter the interest rate, such as 9.5")
        return None
    x = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else num(str(v).replace("%", " "))
    if x is None or not 0 <= x <= MAX_RATE:
        problems.append(f"{label}: enter a rate between 0 and {MAX_RATE:g}% a year")
        return None
    return x


def _percent(v, label: str, problems: List[str], default: Optional[float] = None) -> Optional[float]:
    """A percentage typed as 50 or 50% -> 0.5; blank -> default."""
    if _blank(v):
        return default
    x = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else num(str(v).replace("%", " "))
    if x is None or not 0 < x <= 100:
        problems.append(f"{label}: enter a percentage between 1 and 100")
        return None
    return x / 100


def _years(v, unit, label: str, problems: List[str], required: bool = True) -> Optional[float]:
    """Tenure in years, from a number of years or months (whole months only)."""
    if _blank(v):
        if required:
            problems.append(f"{label}: enter the tenure")
        return None
    x = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else num(str(v))
    months = None if x is None else (x if (unit or "years") == "months" else x * 12)
    if months is None or months < 1 or months > MAX_MONTHS or abs(months - round(months)) > 1e-6:
        problems.append(f"{label}: enter whole months between 1 and {MAX_MONTHS} (up to {MAX_MONTHS // 12} years)")
        return None
    return round(months) / 12


def _ratio(v, label: str, problems: List[str], default: float) -> Optional[float]:
    if _blank(v):
        return default
    x = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else num(str(v))
    if x is None or not 0.5 <= x <= 5:
        problems.append(f"{label}: enter a ratio between 0.5 and 5, such as 1.25")
        return None
    return x


def _done(problems: List[str]):
    if problems:
        raise ToolInputError(problems)


def _check(r: C.Result):
    """A formula refused its inputs (a not-computed result): its reasons become the user's problems."""
    if r.value is None:
        raise ToolInputError([w.replace("missing input: ", "Check: ") for w in r.warnings] or ["Check the inputs."])
    return r


def _pct(x: float) -> str:
    return f"{x * 100:.2f}".rstrip("0").rstrip(".") + "%"


def _tenure_text(years: float) -> str:
    m = round(years * 12)
    y, r = divmod(m, 12)
    parts = ([f"{y} year{'s' if y != 1 else ''}"] if y else []) + ([f"{r} month{'s' if r != 1 else ''}"] if r else [])
    return " ".join(parts) + f" ({m} months)"


def _short(years: float) -> str:
    return f"{round(years * 12)} months"


def _result(tool: str, headline: tuple, rows: List[list], formula: str, assumptions: List[str],
            warnings: List[str], extra: Optional[dict] = None, sections: Optional[List[dict]] = None) -> dict:
    """The one shape every calculator returns (the screen, the share text and the PDF read it)."""
    label, value, text = headline
    out = {"tool": tool, "title": TOOLS[tool]["title"], "headline": {"label": label, "value": value, "text": text},
           "rows": rows, "sections": sections or [], "formula": formula,
           "assumptions": list(dict.fromkeys(assumptions)), "warnings": list(dict.fromkeys(warnings)),
           "disclaimer": DISCLAIMER, "extra": extra or {}}
    out["share_text"] = share_text(out)
    return out


def share_text(r: dict) -> str:
    """Plain text for WhatsApp / copy: the headline, the figures, the warnings and the disclaimer."""
    lines = [f"*{r['title']}*", f"{r['headline']['label']}: *{r['headline']['text']}*", ""]
    lines += [f"{k}: {v}" for k, v in r["rows"]]
    for s in r["sections"]:
        lines += ["", f"_{s['title']}_"] + [f"{k}: {v}" for k, v in s["rows"]]
    if r["warnings"]:
        lines += [""] + [f"! {w}" for w in r["warnings"]]
    lines += ["", r["disclaimer"], "- 9paisa Loan Copilot"]
    return "\n".join(lines)


# ------------------------------------------------------------------ EMI
def emi(data: dict) -> dict:
    p: List[str] = []
    amount = _amount(data.get("amount"), "Loan amount", p)
    roi = _rate(data.get("rate"), "Interest rate", p)
    years = _years(data.get("tenure"), data.get("tenure_unit"), "Tenure", p)
    prepay = _amount(data.get("prepayment"), "Part-prepayment", p, required=False)
    after = None
    if prepay is not None:
        after = _amount(data.get("prepay_after"), "Prepayment after (EMIs paid)", p, allow_zero=True)
        if after is not None and years is not None and not after < round(years * 12):
            p.append("Prepayment after (EMIs paid): must be fewer than the months of the loan")
        if after is not None and after != round(after):
            p.append("Prepayment after (EMIs paid): enter a whole number of EMIs")
    _done(p)
    r = _check(C.loan_emi(amount, roi, years))
    months = M.amortisation(amount, roi, years)
    total = sum(m["emi"] for m in months)
    interest = total - amount
    rows = [["Loan amount", rupees(amount)], ["Interest rate", f"{roi:g}% a year"], ["Tenure", _tenure_text(years)],
            ["Monthly EMI", rupees(r.value)], ["Total interest", rupees(interest)], ["Total payment", rupees(total)]]
    sections = []
    warnings = list(r.warnings)
    if prepay is not None:
        pr = _check(M.part_prepayment(amount, roi, years, after, prepay))
        sections.append({"title": f"Part-prepayment of {rupees(prepay)} after {round(after)} EMIs",
                         "rows": [list(x) for x in pr.rows]})
        warnings += pr.warnings
    yearly = [{k: (round(v) if k != "year" else v) for k, v in y.items()} for y in M.yearly(months)]
    monthly = [{k: (round(v) if k != "month" else v) for k, v in m.items()} for m in months]
    return _result("emi", ("Monthly EMI", round(r.value), rupees(r.value)), rows, r.formula,
                   r.assumptions + [ROUNDING] + (["assumes no prepayment charge"] if prepay else []), warnings,
                   extra={"principal": round(amount), "interest": round(interest), "total": round(total),
                          "months": len(months), "yearly": yearly, "monthly": monthly},
                   sections=sections)


# ------------------------------------------------------------------ FOIR
def foir(data: dict) -> dict:
    p: List[str] = []
    income = _amount(data.get("income"), "Monthly income", p)
    basis = "gross" if data.get("income_basis") == "gross" else "net"
    existing: Dict[str, float] = {}
    raw = data.get("existing_emis") or []
    if not isinstance(raw, list) or len(raw) > MAX_EMI_ROWS:
        p.append(f"Existing EMIs: up to {MAX_EMI_ROWS} loans")
        raw = []
    for i, row in enumerate(raw, 1):
        row = row if isinstance(row, dict) else {"amount": row}
        if _blank(row.get("amount")):
            continue
        v = _amount(row.get("amount"), f"Existing EMI {i}", p, allow_zero=True)
        if v is not None:
            name = str(row.get("name") or "").strip()[:60] or f"Loan {i}"
            while name in existing:
                name += " (2)"
            existing[name] = v
    default_foir = foir_default()
    limit = _percent(data.get("foir_limit"), "FOIR limit", p, default_foir)
    proposed = _amount(data.get("proposed_emi"), "Proposed EMI", p, required=False)
    loan = _amount(data.get("loan_amount"), "Proposed loan amount", p, required=False)
    roi = _rate(data.get("rate"), "Interest rate", p, required=False)
    years = _years(data.get("tenure"), data.get("tenure_unit"), "Tenure", p, required=False)
    if loan is not None and proposed is None and (roi is None or years is None):
        p.append("To work out the proposed EMI from the loan amount, also enter the interest rate and the tenure")
    _done(p)
    if proposed is None and loan is not None:
        proposed = _check(C.loan_emi(loan, roi, years)).value
    total_existing = sum(existing.values())
    name = "FOIR" if basis == "net" else "DBR"
    now = _check(C.foir(income, existing, None, basis))
    room = _check(M.available_emi(income, limit, total_existing))
    rows = [[f"{'Net' if basis == 'net' else 'Gross'} monthly income", rupees(income)],
            ["Existing EMIs (total)", rupees(total_existing)], [f"{name} now", _pct(now.value)]]
    warnings: List[str] = []
    if not existing:
        warnings.append("No existing EMIs entered: none are counted. Enter every running loan and card EMI.")
    headline = None
    if proposed is not None:
        after = _check(C.foir(income, existing, proposed, basis))
        rows += [["Proposed EMI", rupees(proposed)], [f"{name} after the new loan", _pct(after.value)]]
        fits = after.value <= limit + 1e-9
        over = (total_existing + proposed) - income * limit
        rows.append(["Against the limit", "Within the limit" if fits else f"Above the limit by {rupees(over)} a month"])
        headline = (f"{name} after the new loan", round(after.value * 100, 2), _pct(after.value))
    rows += [[f"{name} limit used", _pct(limit)], ["Most total EMI at the limit", rupees(income * limit)],
             ["Room for a new EMI", rupees(room.value)]]
    if roi is not None and years is not None:
        most = _check(M.principal_from_emi(room.value, roi, years))
        rows.append([f"Loan that room supports ({roi:g}%, {_short(years)})", rupees(most.value)])
        if headline is None:
            headline = ("Loan the income supports", round(most.value), rupees(most.value))
    if headline is None:
        headline = ("Room for a new EMI", round(room.value), rupees(room.value))
    assumptions = []
    if _blank(data.get("foir_limit")):
        assumptions.append(f"{name} limit {_pct(default_foir)} is a common market figure, not a lender's rule "
                           "(lenders use about 40% to 70%, by income)")
    else:
        assumptions.append(f"{name} limit {_pct(limit)} as entered")
    assumptions.append("lenders differ on which obligations count (card dues, loans closing soon)")
    return _result("foir", headline, rows, now.formula, assumptions, warnings + room.warnings,
                   extra={"income": round(income), "existing": round(total_existing),
                          "proposed": round(proposed) if proposed is not None else None, "limit": limit})


# ------------------------------------------------------------------ LTV
def ltv(data: dict) -> dict:
    p: List[str] = []
    mv = _amount(data.get("market_value"), "Market value", p, required=False)
    av = _amount(data.get("agreement_value"), "Agreement value", p, required=False)
    loan = _amount(data.get("loan_amount"), "Loan amount", p, required=False)
    cap = _percent(data.get("ltv_cap"), "LTV cap", p)
    home = data.get("purpose", "home") == "home"
    if mv is None and av is None and not p:
        p.append("Enter the market value or the agreement value (or both)")
    _done(p)
    basis = data.get("basis") if data.get("basis") in C.LTV_BASES else None
    if basis is None or (basis == "lower_of" and None in (mv, av)) or \
            (basis == "market_value" and mv is None) or (basis == "agreement_value" and av is None):
        basis = "lower_of" if None not in (mv, av) else "market_value" if mv is not None else "agreement_value"
    value = {"market_value": mv, "agreement_value": av, "lower_of": min(x for x in (mv, av) if x is not None)}[basis]
    basis_text = {"market_value": "Market value", "agreement_value": "Agreement value",
                  "lower_of": "Lower of market and agreement value"}[basis]
    rows = [["Value used", f"{rupees(value)} ({basis_text})"]]
    assumptions, warnings = [], []
    rbi = cap is None and home
    if cap is not None:
        max_loan = value * cap
        rows.append(["LTV cap used", f"{_pct(cap)} (as entered)"])
    elif rbi:
        max_loan = C.rbi_home_max_loan(value)
        rows.append(["LTV cap used", "RBI ceiling for home loans"])
        assumptions.append(C.RBI_HOME_LTV_NOTE)
    else:
        max_loan = None
        assumptions.append("No LTV cap entered: enter the lender's cap to see the most loan")
    headline = None
    formula = "LTV = Loan amount ÷ Value used"
    if loan is not None:
        r = _check(C.ltv(loan, mv, av, basis))
        formula = r.formula
        rows += [["Loan amount", rupees(loan)], ["LTV", _pct(r.value)]]
        warnings += r.warnings
        limit = cap if cap is not None else C.rbi_home_ltv_cap(loan) if rbi else None
        if limit is not None:
            fits = r.value <= limit + 1e-9
            rows.append(["Against the cap", f"Within the {_pct(limit)} cap" if fits
                         else f"Above the {_pct(limit)} cap: the loan can be at most {rupees(max_loan)}"])
        headline = ("LTV", round(r.value * 100, 2), _pct(r.value))
    if max_loan is not None:
        rows.append(["Most loan on this value", rupees(max_loan)])
        cost = av if av is not None else value
        mm = _check(C.margin_money(cost, min(loan, max_loan) if loan is not None else max_loan))
        rows.append([f"Own contribution on {rupees(cost)}", rupees(mm.value)])
        if headline is None:
            headline = ("Most loan on this value", round(max_loan), rupees(max_loan))
    if headline is None:
        raise ToolInputError(["Enter the loan amount, or an LTV cap, to see a result"])
    assumptions.append("value excludes stamp duty, registration and other charges (for homes up to ₹10 lakh, RBI lets "
                       "lenders include them)")
    return _result("ltv", headline, rows, formula, assumptions, warnings,
                   extra={"value": round(value), "basis": basis, "loan": round(loan) if loan is not None else None,
                          "max_loan": round(max_loan) if max_loan is not None else None})


# ------------------------------------------------------------------ DSCR
def _band(v: float) -> str:
    if v < 1:
        return "Weak: below 1.00"
    if v < DEFAULT_MIN_DSCR:
        return "Tight: 1.00 to 1.25"
    return "Comfortable: 1.25 or more"


def dscr(data: dict) -> dict:
    p: List[str] = []
    pat = _signed(data.get("pat"), "Profit after tax (PAT)", p)
    dep = _amount(data.get("depreciation"), "Depreciation", p, allow_zero=True)
    interest = _amount(data.get("interest"), "Interest paid in the year", p, allow_zero=True)
    existing = _amount(data.get("existing_emi"), "Existing EMIs (monthly)", p, required=False, allow_zero=True)
    loan = _amount(data.get("loan_amount"), "Proposed loan amount", p, required=False)
    roi = _rate(data.get("rate"), "Interest rate", p, required=False)
    years = _years(data.get("tenure"), data.get("tenure_unit"), "Tenure", p, required=False)
    min_dscr = _ratio(data.get("min_dscr"), "Minimum DSCR", p, DEFAULT_MIN_DSCR)
    if loan is not None and (roi is None or years is None):
        p.append("For the proposed loan, also enter the interest rate and the tenure")
    if loan is None and not existing:
        p.append("Enter the existing EMIs or a proposed loan: DSCR needs the debt to be repaid")
    _done(p)
    existing_ds = (existing or 0) * 12
    new_emi = _check(C.loan_emi(loan, roi, years)).value if loan is not None else 0.0
    service = existing_ds + 12 * new_emi
    r = _check(C.dscr(pat, dep, interest, service))
    cash = pat + dep + interest
    rows = [["Cash for debt service (PAT + depreciation + interest)", rupees(cash)],
            ["Existing EMIs a year", rupees(existing_ds)]]
    if loan is not None:
        rows.append(["Proposed EMI", f"{rupees(new_emi)} a month ({rupees(loan)} at {roi:g}%, {_short(years)})"])
    rows += [["Total debt service a year", rupees(service)], ["DSCR", f"{r.value:.2f}"], ["Reading", _band(r.value)]]
    rows.append([f"Cash flow needed for {min_dscr:g}", f"{rupees(service * min_dscr)} a year "
                                                     f"({rupees(service * min_dscr / 12)} a month)"])
    if roi is not None and years is not None:
        most = M.max_by_dscr(min_dscr, roi, years, pat=pat, depreciation=dep, interest=interest,
                             existing_debt_service=existing_ds)
        if most.value is not None:
            rows.append([f"Most new loan at DSCR {min_dscr:g} ({roi:g}%, {_short(years)})", rupees(most.value)])
    assumptions = ["figures for one financial year, from the audited financials or the ITR",
                   "the reading (weak / tight / comfortable) is a market norm, not a lender's rule"]
    if _blank(data.get("min_dscr")):
        assumptions.append(f"minimum DSCR {DEFAULT_MIN_DSCR:g} is a common market figure (lenders use about 1.2 to 1.5)")
    warnings = [w for w in r.warnings if "floor most lenders use" not in w]
    if existing is None:
        warnings.append("Existing EMIs not entered: interest is added back but no existing repayments are counted, "
                        "so the DSCR may be overstated")
    return _result("dscr", ("DSCR", r.value, f"{r.value:.2f}"), rows, r.formula, assumptions, warnings,
                   extra={"cash": round(cash), "service": round(service), "band": _band(r.value).split(":")[0]})


CALCULATORS = {"emi": emi, "foir": foir, "ltv": ltv, "dscr": dscr}


def run(tool: str, data: dict) -> dict:
    if tool not in CALCULATORS:
        raise KeyError(tool)
    return CALCULATORS[tool](data if isinstance(data, dict) else {})
