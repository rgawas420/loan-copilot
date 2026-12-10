"""The lender comparison (BANK_RECOMMENDATION_PROMPT.md sections 3.4-3.6, Stage 3): the app-built table, why each
lender suits the case or not, the missing details ranked by what they unlock, and the documents. Code only.

Every cell is what a lender's loaded rule, an admin-approved policy fact or an admin-verified Document Chat
parameter set states, with that status; anything else is "Not in policy data", never a typical market value
(decision 8). Facts for this loan's product only (a fact naming no product could be any loan's); for this customer's
profile or every customer; for the slab holding the requested amount when the amount is known. Two approved values
for the same lender and column are both shown, marked to confirm. Payout is never a column (decision 9)."""
import logging
import re
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from app.intelligence.fit_score import FitScore, unscored
from app.rag.rules import DEV, FAIL, PASS, UNKNOWN, rupees

log = logging.getLogger(__name__)
NOT_IN_DATA = "Not in policy data"
RULE, FACT, PARAM = "lender rule", "approved fact", "verified parameter"
LEGEND = ("Values come only from lender rules loaded in the app and admin-approved policy facts; \"Not in policy data\" "
          "means neither states it, so confirm it with the RM.")

# column -> (label, fact kinds, Document Chat parameter keys)
COLUMNS: Dict[str, Tuple[str, Tuple[str, ...], Tuple[str, ...]]] = {
    "rate": ("Rate", ("roi",), ()),
    "ltv": ("Max LTV", ("ltv",), ("ltv", "ltv_bands")),
    "foir": ("FOIR", ("foir",), ("foir",)),
    "max_amount": ("Max loan", ("max_amount",), ("max_loan",)),
    "min_amount": ("Min loan", ("min_amount",), ("min_loan",)),
    "tenure": ("Max tenure", ("tenure",), ("max_tenure_months",)),
    "min_cibil": ("Min CIBIL", ("min_cibil",), ()),
    "min_income": ("Min income", ("min_income",), ("min_income",)),
    "age": ("Age", ("age",), ()),
    "fee": ("Processing fee", ("processing_fee",), ()),
    "dscr": ("Min DSCR", ("min_dscr",), ("min_dscr",)),
    "promoter": ("Promoter share", ("min_promoter_share",), ()),
    "property": ("Property accepted", ("property_types",), ()),
}
_SECURED = ["rate", "ltv", "foir", "max_amount", "tenure", "min_cibil", "fee", "property"]
_UNSECURED = ["rate", "max_amount", "min_amount", "foir", "min_income", "min_cibil", "tenure", "fee"]
_ASSET = ["rate", "ltv", "max_amount", "tenure", "min_cibil", "fee"]
_BUSINESS = ["rate", "dscr", "promoter", "max_amount", "tenure", "min_cibil", "fee"]
SETS = {"Home Loan": _SECURED, "LAP": _SECURED, "LRD": _SECURED, "Construction Finance": _BUSINESS,
        "Personal Loan": _UNSECURED, "Business Loan": _UNSECURED, "Professional Loan": _UNSECURED,
        "Education Loan": _UNSECURED, "New Car": _ASSET, "Used Car": _ASSET, "Car Loan": _ASSET,
        "Commercial Vehicle": _ASSET, "Construction Equipment": _ASSET, "Machinery Loan": _ASSET,
        "Medical Equipment Loan": _ASSET, "MSME Loan": _BUSINESS, "Working Capital": _BUSINESS,
        "Project Finance": _BUSINESS}
PARAM_PRODUCT = {"Home Loan": "hl", "LAP": "lap", "Business Loan": "bl", "Machinery Loan": "machinery",
                 "Construction Equipment": "ce", "Commercial Vehicle": "cv"}


def columns_for(loan_type: str) -> List[str]:
    return list(SETS.get(loan_type, _UNSECURED))


@dataclass
class Cell:
    text: str = NOT_IN_DATA
    status: str = ""                 # RULE / FACT / PARAM, "" when not in policy data
    note: str = ""                   # the condition it is stated for ("salaried", "up to ₹75 lakh"), or "confirm"

    def show(self) -> str:
        return f"{self.text} ({self.note})" if self.note else self.text


@dataclass
class Row:
    rank: int
    lender: str
    band: str
    score: str                       # FitScore.label()
    cells: Dict[str, Cell] = field(default_factory=dict)
    lender_type: str = ""
    why: str = ""
    conditions: str = ""
    rm: Optional[bool] = None        # an RM for the customer's city in the RM lists (None: not looked up)
    code: str = ""
    status_code: str = ""            # lender_status code (KNOWLEDGE_GAPS); "code" above is the UM code
    next_step: str = ""              # one line: what to do about this lender (the compact comparison)
    details: str = ""                # the values its policy states, then one grouped "Not in policy data" line


@dataclass
class Comparison:
    loan_type: str
    columns: List[str]
    rows: List[Row]
    missing: List[dict] = field(default_factory=list)
    documents: Dict[str, List[str]] = field(default_factory=dict)
    lender_documents: Dict[str, List[str]] = field(default_factory=dict)
    unstated: List[str] = field(default_factory=list)     # columns no lender here states (left out of the table)

    def to_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------ values from a lender's loaded rule
def _pct(x: float) -> str:
    return f"{x * 100:g}%"


def _yrs(x: float) -> str:
    return f"{x:g} years"


def _slab_for(slabs, amount: Optional[float]) -> Tuple[Optional[float], str]:
    if not amount:
        return None, ""
    lo = 0.0
    for upto, ltv in slabs:
        if upto is None or amount <= upto:
            band = f"above {rupees(lo)}" if upto is None else (f"up to {rupees(upto)}" if not lo else
                                                               f"{rupees(lo)} to {rupees(upto)}")
            return ltv, band
        lo = upto
    return None, ""


def _from_program(col: str, p, amount: Optional[float]) -> Optional[Cell]:
    if p is None:
        return None
    if col == "rate":
        if p.roi_min is not None and p.roi_max is not None and p.roi_min != p.roi_max:
            return Cell(f"{p.roi_min:g}%-{p.roi_max:g}%", RULE)
        return Cell(f"{p.roi:g}%", RULE) if p.roi is not None else None
    if col == "ltv":
        if p.ltv_slabs:
            ltv, band = _slab_for(p.ltv_slabs, amount)
            if ltv is not None:
                return Cell(_pct(ltv), RULE, band)
            return Cell(", ".join(f"{_pct(l)} {'above' if u is None else 'up to ' + rupees(u)}"
                                  for u, l in p.ltv_slabs), RULE)
        return Cell(_pct(p.max_ltv), RULE) if p.max_ltv is not None else None
    simple = {"foir": (p.foir, _pct), "max_amount": (p.amount_max, rupees), "min_amount": (p.amount_min, rupees),
              "min_cibil": (p.min_cibil, lambda v: f"{v:g}"), "min_income": (p.min_monthly_income,
                                                                            lambda v: f"{rupees(v)} a month"),
              "dscr": (p.min_dscr, lambda v: f"{v:g}x"), "promoter": (p.min_promoter_share, _pct)}
    if col in simple:
        v, fmt = simple[col]
        return Cell(fmt(v), RULE) if v is not None else None
    if col == "tenure":
        if p.tenure_max_months is not None:
            return Cell(f"{p.tenure_max_months} months", RULE)
        return Cell(_yrs(p.tenure_years), RULE) if p.tenure_years is not None else None
    if col == "age":
        if p.age_min is None and p.age_max is None:
            return None
        return Cell(f"{p.age_min or 18:g}-{p.age_max:g}" if p.age_max is not None else f"{p.age_min:g}+", RULE)
    if col == "property" and p.property_types_allowed:
        return Cell(", ".join(p.property_types_allowed), RULE)
    return None


# ------------------------------------------------------------------ values from approved facts
def _short(s: str, n: int = 48) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def _fact_cell(rows: List[dict], profile: Optional[str], amount: Optional[float]) -> Optional[Cell]:
    """The approved value(s) for one lender and column: this profile's or everyone's; the slab holding the amount."""
    from app.services.fact_programs import SALARIED, SELF, profile_of
    group = SALARIED if profile == "Salaried" else SELF if profile else None
    fit, other = [], []
    for r in rows:
        who = profile_of(r.get("customer_category", ""))
        lo, hi = r.get("amount_min"), r.get("amount_max")
        if amount and ((lo is not None and amount < lo) or (hi is not None and amount > hi)):
            continue                                        # a slab for another loan size
        (fit if who == "" or (who and who == group) or (who and group is None) else other).append(r)
    use = fit or other
    if not use:
        return None
    from app.services.policy_facts import _slab

    def condition(r) -> str:
        bits = []
        cat = (r.get("customer_category") or "").strip()
        if cat and profile_of(cat) != "":
            bits.append(_short(cat, 30).lower() if profile_of(cat) else _short(cat, 30))
        if r.get("amount_min") is not None or r.get("amount_max") is not None:
            bits.append(_slab(r.get("amount_min"), r.get("amount_max")))
        return ", ".join(bits)

    stated, keys = [], set()
    for r in use:                                         # "9.60%" and "9.60%*" are one value
        k = re.sub(r"[\s*]+", "", r["value"].lower())
        if k not in keys:
            keys.add(k)
            stated.append((_short(r["value"]), condition(r)))
    if len(stated) > 1:                                   # two approved values: both, each with what it is for
        return Cell(" / ".join(f"{v} ({c})" if c else v for v, c in stated[:2]), FACT, "values differ: confirm")
    return Cell(stated[0][0], FACT, stated[0][1])


def _facts_by_lender(product: str, kinds: Iterable[str]) -> Dict[str, Dict[str, List[dict]]]:
    """lender key -> fact kind -> approved rows in force for this product (none for payout)."""
    from contextlib import closing
    from datetime import date
    from app.intelligence.bank_case import lender_key
    from app.services import policy_facts
    from app.services.banker_directory import fact_product
    kinds = [k for k in dict.fromkeys(kinds) if k != "payout"]
    if not product or not kinds:
        return {}
    today = date.today().isoformat()
    out: Dict[str, Dict[str, List[dict]]] = {}
    with closing(policy_facts._db()) as db:
        rows = db.execute(
            f"SELECT * FROM policy_facts WHERE status=? AND product=? AND fact IN ({','.join('?' * len(kinds))}) "
            "AND (effective_from IS NULL OR effective_from<=?) AND (effective_until IS NULL OR effective_until>=?) "
            "ORDER BY verified_at DESC", (policy_facts.APPROVED, fact_product(product), *kinds, today, today))
        for r in rows:
            r = dict(r)
            out.setdefault(lender_key(r["lender"]), {}).setdefault(r["fact"], []).append(r)
    return out


def _param_cell(col: str, lender: str, loan_type: str, amount: Optional[float]) -> Optional[Cell]:
    from app.rag import lender_params as lp
    code = PARAM_PRODUCT.get(loan_type)
    keys = COLUMNS[col][2]
    if not code or not keys:
        return None
    s = lp.find(lender, code)
    if not s or s.get("status") != lp.VERIFIED:          # pending flyers and illustrations are never shown (decision 8)
        return None
    params = s.get("params") or {}
    for k in keys:
        v = params.get(k)
        if v is None:
            continue
        if k == "ltv_bands":
            ltv, band = _slab_for(v, amount)
            return Cell(_pct(ltv), PARAM, band) if ltv is not None else None
        fmt = {"fraction": _pct, "₹": rupees, "months": lambda m: f"{m:g} months", "times": lambda x: f"{x:g}x",
               "₹ per month": lambda m: f"{rupees(m)} a month"}[lp.PARAM_KEYS[k]]
        return Cell(fmt(v), PARAM)
    return None


# ------------------------------------------------------------------ why and why not
_WHY_ORDER = ("Repayment capacity (FOIR)", "DSCR", "CIBIL", "LTV", "Loan amount", "Monthly income", "Business vintage",
              "Turnover", "Age", "Profile")


def why_lines(s: FitScore, loan_type: str = "") -> Tuple[str, str]:
    """(why the lender suits the case, what to clear), only from the rules engine's checks (never a guess)."""
    if not s.findings:
        return "", f"{s.reason or 'Policy not loaded'}: ask the RM for {s.lender}'s {loan_type or 'loan'} criteria"
    own = set(s.scored)
    passed = [(c, d) for c, r, d in s.findings if r == PASS and c in own]
    passed.sort(key=lambda cd: _WHY_ORDER.index(cd[0]) if cd[0] in _WHY_ORDER else len(_WHY_ORDER))
    why = "; ".join(d for _, d in passed[:3])
    fails = [d for c, r, d in s.findings if r == FAIL]
    devs = [d for c, r, d in s.findings if r == DEV]
    opens = [ASK.get(c, c) for c, r, d in s.findings if r == UNKNOWN and c != "Income check"]
    parts = []
    if fails:
        parts.append("Fails: " + "; ".join(fails))
    if devs:
        parts.append("Needs approval: " + "; ".join(devs))
    if opens:
        parts.append("To confirm: " + ", ".join(dict.fromkeys(opens)))
    if s.reason and "property" in s.reason:
        parts.append(s.reason[0].upper() + s.reason[1:])
    return why, ". ".join(parts)


# ------------------------------------------------------------------ missing details
ASK = {"CIBIL": "CIBIL score", "Current overdue / DPD": "Any current overdue (yes / no)",
       "Settled / written-off": "Any settled or written-off loan (yes / no)", "Bounces": "EMI or cheque bounces",
       "Enquiries in 3 months": "Credit enquiries in the last 3 months",
       "Enquiries in 6 months": "Credit enquiries in the last 6 months",
       "Overdues in 6 months": "Overdues in the last 6 months", "Highest DPD in 6 months": "Highest DPD in 6 months",
       "LTV": "Property or asset value", "Loan amount": "Loan amount", "Repayment capacity (FOIR)":
       "Income and existing EMIs", "Age": "Customer's age", "Age at maturity": "Age and loan tenure wanted",
       "Monthly income": "Monthly income", "Business vintage": "Business vintage (years)", "Turnover": "Annual turnover",
       "Profile": "Employment type", "Legal category": "Property's legal category", "Property type": "Property type",
       "Location": "Property location", "PIN code": "PIN code", "Tenure": "Loan tenure wanted",
       "Salary mode": "How the salary is paid", "Constitution": "Business constitution",
       "Unsecured loans running": "Unsecured loans running", "DSCR": "Cash available for repayment",
       "Promoter contribution": "Promoter contribution and project cost"}


def missing_details(scores: Iterable[FitScore]) -> List[dict]:
    """The details the lenders' rules could not check, most decisive first: how many lenders need each and the most
    points it could add to one of them."""
    need: Dict[str, dict] = {}
    for s in scores:
        pts = dict(s.more_points)
        for c, r, _ in s.findings:
            if r != UNKNOWN or c == "Income check":
                continue
            d = need.setdefault(c, {"criterion": c, "detail": ASK.get(c, c), "lenders": [], "points": 0})
            if s.lender not in d["lenders"]:
                d["lenders"].append(s.lender)
            d["points"] = max(d["points"], pts.get(c, 0))
    out = sorted(need.values(), key=lambda d: (-len(d["lenders"]), -d["points"], d["detail"]))
    for d in out:
        n = len(d["lenders"])
        d["text"] = (f"{d['detail']}: needed by {n} " + ("lender's" if n == 1 else "lenders'") + " rules"
                     + (f"; up to {d['points']} more points" if d["points"] else ""))
    return out


# ------------------------------------------------------------------ documents
def documents(case: dict, subcategory: str, lenders: Iterable[str], product: str) -> Tuple[Dict[str, List[str]],
                                                                                           Dict[str, List[str]]]:
    """(the standard checklist for this case, each listed lender's own approved "documents" facts)."""
    from app.services import doc_checklist
    try:
        standard = doc_checklist.for_case({**case, "purpose": subcategory} if subcategory else case)
    except Exception:                         # the comparison still stands without the standard list
        log.exception("Document checklist unreadable for the bank comparison")
        standard = {}
    names = {}
    from app.intelligence.bank_case import lender_key
    for l in lenders:
        names.setdefault(lender_key(l), l)
    facts = _facts_by_lender(product, ["documents"])
    own = {names[k]: list(dict.fromkeys(_short(r["value"], 160) for r in kinds.get("documents", [])))[:6]
           for k, kinds in facts.items() if k in names and kinds.get("documents")}
    return standard, own


# ------------------------------------------------------------------ the comparison
def build(loan_type: str, scores: List[FitScore], case: Optional[dict] = None, programs: Optional[list] = None,
          universe: Optional[list] = None, rm_lenders: Optional[Iterable[str]] = None,
          codes: Optional[Dict[str, str]] = None, subcategory: str = "") -> Comparison:
    """The comparison for a ranked list of scores (fit_score.rank). universe: bank_case.universe() lenders, the ones
    not scored are added after the scored ones (Not verified). rm_lenders: lenders with an RM in the city."""
    from app.intelligence.bank_case import lender_key
    from app.rag.eligibility import num
    case = case or {}
    amount = num(case.get("loan_amount"))
    profile = case.get("profile")
    if programs is None:                          # the loan type's programs, as the scores were worked out on
        from app.rag.policies import programs_for
        programs = programs_for(loan_type) if loan_type else []
    by_id = {p.id: p for p in programs}
    seen = {lender_key(s.lender) for s in scores}
    ordered = list(scores) + [unscored(l.name, f"Policy not loaded for {loan_type}", loan_type=loan_type)
                              for l in universe or []
                              if l.key not in seen]
    types = {l.key: l.type for l in universe or []}
    rm = {lender_key(l) for l in rm_lenders} if rm_lenders is not None else None
    codes = {lender_key(k): v for k, v in (codes or {}).items()}
    cols = columns_for(loan_type)
    facts = _facts_by_lender(loan_type, [k for c in cols for k in COLUMNS[c][1]])
    rows = []
    for i, s in enumerate(ordered, 1):
        k, prog = lender_key(s.lender), by_id.get(s.program_id)
        cells = {}
        for c in cols:
            cell = _from_program(c, prog, amount)
            if cell is None:
                lf = facts.get(k, {})
                cell = _fact_cell([r for kind in COLUMNS[c][1] for r in lf.get(kind, [])], profile, amount)
            if cell is None:
                cell = _param_cell(c, s.lender, loan_type, amount)
            cells[c] = cell or Cell()
        why, cond = why_lines(s, loan_type)
        rows.append(Row(rank=i, lender=s.lender, band=s.band, score=s.label(), cells=cells,
                        lender_type=types.get(k, ""), why=why, conditions=cond,
                        rm=(k in rm) if rm is not None else None, code=codes.get(k, ""),
                        status_code=s.status_code, next_step=next_step(s, loan_type)))
    shown = [c for c in cols if any(r.cells[c].status for r in rows)]
    for r in rows:
        r.details = detail_line(r, shown)
    std, own = documents(case, subcategory, [r.lender for r in rows], loan_type)
    return Comparison(loan_type=loan_type, columns=shown, rows=rows, missing=missing_details(scores),
                      documents=std, lender_documents=own, unstated=[COLUMNS[c][0] for c in cols if c not in shown])


# ------------------------------------------------------------------ the compact comparison (KNOWLEDGE_GAPS decision 12)
def next_step(s: FitScore, loan_type: str = "") -> str:
    """One line: what to do about this lender, from its status code and the rules engine's checks."""
    from app.intelligence import lender_status as ls
    lt = loan_type or "loan"
    code = s.status_code
    first = lambda res: next((d for c, r, d in s.findings if r == res and c != "Income check"), "")
    if code == ls.DOES_NOT_MATCH:
        return _short("Not met: " + (first(FAIL) or "a condition in its policy"), 90)
    if code == ls.POSSIBLE_MATCH:
        return _short("Needs approval: " + (first(DEV) or "a deviation"), 90)
    if code == ls.MORE_INFORMATION_REQUIRED:
        opens = [ASK.get(c, c) for c, r, _ in s.findings if r == UNKNOWN and c != "Income check"]
        if opens:
            return _short("Share: " + ", ".join(dict.fromkeys(opens[:2])), 90)
        return "Confirm with the RM the condition its policy does not state"
    if code == ls.STRONG_MATCH:
        return "Meets every condition: confirm with the RM before login"
    if code == ls.POLICY_OUTDATED:
        return f"Confirm the current {lt} criteria with the RM"
    if code == ls.POLICY_CONFLICT:
        return "Policy values disagree: confirm with the RM"
    if code == ls.RETRIEVAL_FAILURE:
        return "Policy could not be read: confirm with the RM"
    return f"Ask the RM for the {lt} criteria"


def detail_line(r: Row, columns: List[str]) -> str:
    """The values this lender's policy states, then the shown columns it does not state, as one grouped line."""
    stated = [f"{COLUMNS[c][0]} {r.cells[c].show()}" for c in columns if r.cells[c].status]
    unstated = [COLUMNS[c][0] for c in columns if not r.cells[c].status]
    parts = ["; ".join(stated)] if stated else []
    if unstated:
        parts.append(f"{NOT_IN_DATA}: {', '.join(unstated)}" if stated else f"{NOT_IN_DATA} for any of: "
                     + ", ".join(unstated))
    return ". ".join(parts)


COMPACT_LEGEND = ("Status and values come only from lender rules loaded in the app and admin-approved policy facts. "
                  "\"Policy not available\" means the app has no verified policy for that lender: it is not a "
                  "rejection, so confirm the criteria with the RM.")


def compact_table(comp: Comparison, top: int = 5) -> str:
    """The comparison as short rows (lender, fit, status, one next step); each lender's values go in its detail
    line (detail_line), never one "Not in policy data" cell per column. Built by the app: the model copies it."""
    from app.intelligence import lender_status as ls
    if not comp.rows:
        return ""
    head = ["#", "Lender", "Fit", "Status", "Next step"]
    with_rm = any(r.rm is not None for r in comp.rows)
    with_code = any(r.code for r in comp.rows)
    head += (["RM in city"] if with_rm else []) + (["UM code"] if with_code else [])
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in comp.rows[:top]:
        fit = r.score.split(" (")[0] if r.score and r.score[0].isdigit() else "Not scored"
        cells = [str(r.rank), _md(r.lender + (f" ({r.lender_type})" if r.lender_type else "")), _md(fit),
                 _md(ls.label(r.status_code) if r.status_code else r.band), _md(r.next_step)]
        if with_rm:
            cells.append("Yes" if r.rm else "No" if r.rm is False else "")
        if with_code:
            cells.append(_md(r.code))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def _md(s: str) -> str:
    return (s or "").replace("|", "/").replace("\n", " ")


def table(comp: Comparison, top: int = 5) -> str:
    """The comparison as a markdown table (the answer shows the first `top` rows; the rest come from "Show all
    lenders"). Built by the app: the model copies it, never edits it."""
    if not comp.rows:
        return ""
    head = ["#", "Lender", "Fit"] + [COLUMNS[c][0] for c in comp.columns]
    with_rm = any(r.rm is not None for r in comp.rows)
    with_code = any(r.code for r in comp.rows)
    head += (["RM in city"] if with_rm else []) + (["UM code"] if with_code else [])
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in comp.rows[:top]:
        fit = f"{r.band}" + (f", {r.score.split(' (')[0]}" if r.score and r.score[0].isdigit() else "")
        cells = [str(r.rank), _md(r.lender + (f" ({r.lender_type})" if r.lender_type else "")), _md(fit)]
        cells += [_md(r.cells[c].show()) for c in comp.columns]
        if with_rm:
            cells.append("Yes" if r.rm else "No" if r.rm is False else "")
        if with_code:
            cells.append(_md(r.code))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)
