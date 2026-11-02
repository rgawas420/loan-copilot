"""Calculation questions in chat ("DSCR for PAT 12L, depreciation 3L, interest 4L, repayment 10L a year"): the
model only extracts the stated inputs, the app computes (app/rag/calculators.py), and the answer copies the app's
table. A question that only asks what a ratio means ("explain DSCR") has no figures and is answered from the
knowledge base as usual."""
import logging
import re
from dataclasses import dataclass
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.rag import calculators as calc, spelling
from app.rag.eligibility import num

log = logging.getLogger(__name__)

# Terms that only ever mean a calculation: figures alone are enough. Terms that also name a policy or product
# (balance transfer, top-up, LRD, payout) need a request to compute as well.
_CALC_TERM = re.compile(
    r"\b(dscr|debt service coverage|mpbf|maximum permissible bank finance|nayak|tandon|drawing power|"
    r"abb|average bank balance|bto|banking turnover|current ratio|debt[- ]?(to[- ]?)?equity|d/e ratio|ebitda)\b", re.I)
_TOPIC = re.compile(
    r"\b(balance transfer|bt saving\w*|top[- ]?up|lrd|lease rental|net revenue|net payout|"
    r"my (share|earning|commission)|(how much|what) (will|would|do|can) (i|we) (earn|get|make)|"
    r"(interest|emi) cost compar\w*|compare (the )?(interest|offers|rates|roi))", re.I)
_ASK = re.compile(r"\b(calculate|calc|compute|work out|what (is|will be|would be)|how much|check|find|estimate|"
                  r"tell me|give me|compar\w*|eligib\w*|saving\w*|earn\w*)\b", re.I)
_FIGURE = re.compile(r"\d+(?:[.,]\d+)*")

Calculator = Literal["dscr", "current_ratio", "debt_to_equity", "ebitda", "mpbf_tandon", "mpbf_nayak",
                     "drawing_power", "abb", "bto", "bt_savings", "top_up", "lrd", "interest_cost_comparison",
                     "net_revenue"]


def detect(question: str) -> bool:
    """A request to compute one of the calculators, with at least two figures given."""
    q = spelling.fix(question or "")
    if len(_FIGURE.findall(q)) < 2:
        return False
    return bool(_CALC_TERM.search(q) or (_TOPIC.search(q) and _ASK.search(q)))


class Offer(BaseModel):
    lender: str
    roi: str
    years: str
    fees: Optional[str] = None


class CalcInputs(BaseModel):
    calculator: Optional[Calculator] = None
    # amounts, as written ("12 lakh", "₹4,50,000")
    pat: Optional[str] = None
    depreciation: Optional[str] = None
    interest: Optional[str] = None
    tax: Optional[str] = None
    amortisation: Optional[str] = None
    revenue: Optional[str] = None
    annual_debt_service: Optional[str] = None
    existing_annual_repayment: Optional[str] = None
    proposed_loan_amount: Optional[str] = None
    current_assets: Optional[str] = None
    current_liabilities: Optional[str] = None
    other_current_liabilities: Optional[str] = None
    total_debt: Optional[str] = None
    net_worth: Optional[str] = None
    projected_turnover: Optional[str] = None
    available_margin: Optional[str] = None
    stock: Optional[str] = None
    debtors: Optional[str] = None
    unpaid_creditors: Optional[str] = None
    sanctioned_limit: Optional[str] = None
    outstanding: Optional[str] = None
    property_value: Optional[str] = None
    monthly_income: Optional[str] = None
    existing_emi: Optional[str] = None
    monthly_rent: Optional[str] = None
    loan_amount: Optional[str] = None
    switching_cost: Optional[str] = None
    # rates in %, as written ("9.5%", "25")
    roi: Optional[str] = None
    new_roi: Optional[str] = None
    payout_pct: Optional[str] = None
    stock_margin_pct: Optional[str] = None
    debtor_margin_pct: Optional[str] = None
    ltv_pct: Optional[str] = None
    foir_pct: Optional[str] = None
    rent_share_pct: Optional[str] = None
    # periods
    tenure_years: Optional[str] = None
    lease_years_left: Optional[str] = None
    tandon_method: Optional[str] = None
    channel: Optional[Literal["aggregator", "in-house"]] = None
    # month -> balances on the sample dates / total credits / non-business credits
    balances: Dict[str, List[str]] = Field(default_factory=dict)
    credits: Dict[str, str] = Field(default_factory=dict)
    excluded_credits: Dict[str, str] = Field(default_factory=dict)
    offers: List[Offer] = Field(default_factory=list)

    @field_validator("*", mode="before")
    @classmethod
    def _text(cls, v):
        return str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v

    @field_validator("balances", "credits", "excluded_credits", "offers", mode="before")
    @classmethod
    def _empty(cls, v, info):                  # small models write {} for an empty list and the reverse
        if v in (None, {}, [], ""):
            return [] if info.field_name == "offers" else {}
        return v


_LISTS = {"balances": '{"2026-04": ["1,20,000", "95,000"]}', "credits": '{"2026-04": "12 lakh"}',
          "excluded_credits": '{"2026-04": "2 lakh"}',
          "offers": '[{"lender": "HDFC", "roi": "8.5%", "years": "20", "fees": "10,000"}]'}
_SHAPE = "{" + ", ".join(f'"{k}": ' + (f"{'[]' if k == 'offers' else '{}'} or e.g. {_LISTS[k]}" if k in _LISTS else "null")
                         for k in CalcInputs.model_fields) + "}"


@dataclass
class Calculation:
    calculator: str
    inputs: CalcInputs
    results: List[calc.Result]

    def section(self) -> tuple:
        body = "\n\n".join(f"#### {r.name}\n{r.table()}" for r in self.results)
        return ("CALCULATION TABLE (built by the app; copy exactly)", body)

    def trace(self) -> dict:
        return {"calculator": self.calculator, "inputs": self.inputs.model_dump(exclude_defaults=True),
                "results": [{k: v for k, v in r.as_dict().items() if k != "table"} for r in self.results]}


def _amt(v) -> Optional[float]:
    return num(v)


def _rate(v) -> Optional[float]:
    """'9.5%' -> 9.5 (interest rates stay in % p.a.)."""
    if v is None:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group()) if m else None


def _frac(v) -> Optional[float]:
    """'25%' -> 0.25."""
    r = _rate(v)
    return None if r is None else r / 100


def run(i: CalcInputs, terms: Optional[dict] = None) -> List[calc.Result]:
    """The calculator's result(s) for the extracted inputs. terms: sharing terms (app/services/commercial.py)."""
    c, years = i.calculator, _rate(i.tenure_years)
    if c == "dscr":
        ds = _amt(i.annual_debt_service)
        if ds is None and _amt(i.proposed_loan_amount) and _rate(i.roi) and years:
            ds = calc.proposed_debt_service(_amt(i.existing_annual_repayment) or 0, _amt(i.proposed_loan_amount),
                                            _rate(i.roi), years)
        return [calc.dscr(_amt(i.pat), _amt(i.depreciation), _amt(i.interest), ds)]
    if c == "current_ratio":
        return [calc.current_ratio(_amt(i.current_assets), _amt(i.current_liabilities))]
    if c == "debt_to_equity":
        return [calc.debt_to_equity(_amt(i.total_debt), _amt(i.net_worth))]
    if c == "ebitda":
        return [calc.ebitda(_amt(i.pat), _amt(i.tax), _amt(i.interest), _amt(i.depreciation),
                            _amt(i.amortisation) or 0, _amt(i.revenue))]
    if c == "mpbf_tandon":
        methods = [int(_rate(i.tandon_method))] if _rate(i.tandon_method) in (1, 2) else [1, 2]
        return [calc.mpbf_tandon(_amt(i.current_assets), _amt(i.other_current_liabilities), m) for m in methods]
    if c == "mpbf_nayak":
        return [calc.mpbf_nayak(_amt(i.projected_turnover), _amt(i.available_margin))]
    if c == "drawing_power":
        return [calc.drawing_power(_amt(i.stock), _amt(i.debtors), _amt(i.unpaid_creditors) or 0,
                                   _frac(i.stock_margin_pct), _frac(i.debtor_margin_pct), _amt(i.sanctioned_limit))]
    if c == "abb":
        months = {m: [x for x in (_amt(b) for b in v) if x is not None] for m, v in i.balances.items()}
        return [calc.abb(months)]
    if c == "bto":
        credits = {m: _amt(v) for m, v in i.credits.items() if _amt(v) is not None}
        excluded = {m: _amt(v) for m, v in i.excluded_credits.items() if _amt(v) is not None}
        return [calc.bto(credits, excluded)]
    if c == "bt_savings":
        return [calc.bt_savings(_amt(i.outstanding), _rate(i.roi), years, _rate(i.new_roi),
                                _amt(i.switching_cost) or 0)]
    if c == "top_up":
        return [calc.top_up(_amt(i.outstanding), _amt(i.property_value), _frac(i.ltv_pct), _amt(i.monthly_income),
                            _amt(i.existing_emi) or 0, _frac(i.foir_pct), _rate(i.new_roi) or _rate(i.roi), years)]
    if c == "lrd":
        return [calc.lrd(_amt(i.monthly_rent), _rate(i.roi), years, _rate(i.lease_years_left),
                         _frac(i.rent_share_pct), _amt(i.property_value), _frac(i.ltv_pct))]
    if c == "interest_cost_comparison":
        offers = [{"lender": o.lender, "roi": _rate(o.roi), "years": _rate(o.years), "fees": _amt(o.fees) or 0}
                  for o in i.offers if _rate(o.roi) and _rate(o.years)]
        return [calc.interest_cost_comparison(_amt(i.loan_amount), offers)]
    if c == "net_revenue":
        from app.services import commercial
        terms = terms if terms is not None else commercial.get_terms()
        taxes = commercial.tax_rates(terms)
        channels = [i.channel] if i.channel else list(commercial.CHANNELS)
        out = []
        for ch in channels:
            r = calc.net_revenue(_amt(i.loan_amount), _frac(i.payout_pct), commercial.share(ch, terms), **taxes)
            r.name = f"Net revenue ({ch})"
            out.append(r)
        return out
    return []


def extract(question: str) -> Optional[CalcInputs]:
    from app.rag.llm import get_llm, structured
    from app.rag.metering import purpose
    llm = get_llm("fast")
    if llm is None:
        return None
    with purpose("intake"):
        return structured(llm, CalcInputs, f"""Read a loan partner's calculation request and extract its inputs.
Do not calculate anything: only extract.

RULES
- calculator: the one calculation asked for: {", ".join(Calculator.__args__)}. "Balance transfer saving" is
  bt_savings; "how much will I earn / my payout share" is net_revenue; "compare offers / rates" is
  interest_cost_comparison. null if none fits.
- Only figures the message states. Never guess a missing figure, a margin, a rate or a share: leave it null.
- Copy amounts as written ("12 lakh", "₹4,50,000", "1.2 cr"); rates as written ("9.5%").
- roi is the current / only interest rate; new_roi the offered rate in a balance transfer or top-up.
- loan_amount: the loan, sanction or disbursal amount (net revenue, interest cost comparison).
- tenure_years: loan tenure or remaining tenure in years. payout_pct: the lender payout % from the grid.
- annual_debt_service only if the message gives the year's total repayment; otherwise existing_annual_repayment,
  proposed_loan_amount, roi and tenure_years.
- other_current_liabilities: current liabilities other than bank borrowings (Tandon MPBF).
- balances: month -> list of balances; credits / excluded_credits: month -> amount.
- channel: "aggregator" or "in-house" only if stated.

MESSAGE:
{question}

Return JSON only, with exactly these keys (null / empty when not stated):
{_SHAPE}""")


def compute(question: str, use_llm: bool = True) -> Optional[Calculation]:
    """The app's calculation for a calculation question, or None (then it is answered like any other)."""
    if not (use_llm and detect(question)):
        return None
    try:
        i = extract(question)
        if i is None or i.calculator is None:
            return None
        results = run(i)
        return Calculation(i.calculator, i, results) if results else None
    except Exception:
        log.exception("Could not compute the calculation")
        return None


CALC_RULES = """Additional rules: the user asked for a calculation. The app has already computed it; you present it.
Answer in exactly this structure (Markdown):

1. One line (no heading): what was calculated and the headline result, as given in the table.
2. The CALCULATION TABLE exactly as given (same rows, figures, formula, assumptions and warnings).
3. "**What it means:**" then 1-3 short sentences reading the result for the partner, using only the table's
   figures and warnings. If a row says Unverified, say which input is missing and ask for it.
4. If the knowledge base passages give the lender's own threshold or margin for this figure, one line citing it
   with [S#]; otherwise leave this out. Never invent a lender norm.

Never calculate, round or change a figure yourself, and never add a figure that is not in the table or the
passages. Indicative only: final assessment is the lender's. Keep it short."""
