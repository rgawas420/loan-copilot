"""Report patterns in the New Chat customer-case answer (REPORT_PATTERNS_PROMPT.md, Stage 4).

At answer time, code picks the approved blueprint for the case's loan type (app/services/report_blueprints.py), adds
the issue modules the case shows, runs the blueprint's calculations with the formula code (app/rag/formulas.py) on the
customer's figures, and hands the existing answer prompt two things:

  guidance  presentation only: what goes inside each of the seven sections, how deep, which lender columns, which
            document categories and which decisive points. It sits under the admin presentation rules and says the
            fixed layout wins. It holds no figure and no lender.
  figures   the filled calculations, as an app section ("copy exactly"), so the answer's figure check accepts them.
            A missing input stays "unknown" with what would settle it; an assumed input is labelled where it came
            from (the customer, the app's eligibility table, or the admin assumptions table).

No model is asked. Nothing from the example cases is read here: only approved blueprints, the case and the app's
own results. REPORT_PATTERNS=off changes nothing; shadow builds the block and logs its size and blueprint id only
(no customer detail) and sends nothing; on sends it.
"""
import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.rag import calculators as calc
from app.rag import eligibility

log = logging.getLogger(__name__)

OFF, SHADOW, ON = "off", "shadow", "on"
BLOCK_TOKENS = 2300                   # guidance + figures, at most (owner's decision 2026-11-24, after Stage 4 measured
                                      # 1,500-4,000 real tokens in full and a 1,060-2,080 floor; the plan said 1,200)
MAX_MODULES = 3                       # issue modules added to one report, most specific first
MAX_UNKNOWN = 4                       # "unknown" calculation lines shown, at most
CHARS_PER_TOKEN = 4.0                 # measured on these blocks with tiktoken o200k: 4.1-4.9 (so a little high)

# The approved layout's headings for each blueprint section (app/rag/profile.py PROFILE_RULES). Decision 1 of
# REPORT_PATTERNS_AUDIT.md: "Missing information" becomes "What decides this case" when a blueprint is used.
ANCHOR = {"case_summary": "### Case summary", "what_decides": "### What decides this case",
          "eligibility_calculation": "### Eligibility calculation", "suitable_lenders": "### Suitable lenders",
          "documents_required": "### Documents required", "bankers": "### <location> bankers and UM codes",
          "sources": "### Sources and verification status", "closing": "Closing (no heading)"}
# NATURAL_ANSWERS=on: the same blueprint sections placed in the advisor-style layout (profile.NATURAL_PROFILE_RULES)
NATURAL_ANCHOR = {"case_summary": "Opening paragraph", "what_decides": "### What could hold it up",
                  "eligibility_calculation": "### Eligibility", "suitable_lenders": "### Lenders to approach",
                  "documents_required": "### Documents to keep ready", "bankers": "### <location> bankers and UM codes",
                  "sources": "### Sources and verification status", "closing": "### Before we go further"}


def _natural() -> bool:
    from app.rag import detail_states
    return detail_states.is_on()

_ABROAD = re.compile(r"\b(abroad|overseas|foreign|international|usa|u\.s\.a?|uk|u\.k|united (?:states|kingdom)|canada|"
                     r"australia|germany|ireland|france|new zealand|singapore|dubai|europe|i-?20|\bcas\b|ielts|toefl|"
                     r"gre|gmat|student visa)\b", re.I)
_NEG_LINE = re.compile(r"[:\-–]\s*(?:no|nil|none|zero|0|na|n/a|not applicable|clean|no dpd|nil dpd|no bounces?|"
                       r"not available|no issues?)\s*[.;]?\s*$", re.I)
_NEGATED = re.compile(r"\b(?:no|nil|zero|0|without|never)\s+(?:[\w-]+\s+){0,2}?(?:bounces?|dpds?|overdues?|defaults?|"
                      r"enquir(?:y|ies)|settlements?|nach returns?|loans?|emis?|cards?|top[- ]?ups?|bt)\b", re.I)
_DPD_ZERO = re.compile(r"\bdpd\s*[:\-–]?\s*0\b", re.I)
_RULE = re.compile(r"^([a-z_][a-z0-9_]*)\s*(==|!=|>=|<=|>|<|present|absent)\s*(.*)$")
# a module's case_rules name questionnaire keys; a New Chat profile may hold the same detail under another key
_ALIASES = {"bt_outstanding": ("bt_outstanding", "existing_outstanding"), "card_dues": ("card_dues", "outstanding_dues"),
            "co_applicant_income": ("co_applicant_income", "coapplicant_income")}


# The request's holder for the blueprint an answer used: the chat route sets a dict, for_chat fills it ("home_loan
# v2"), and answer monitoring stores it with the answer. A dict, so a value written inside the answer's copied
# context still reaches the route.
used: ContextVar[Optional[dict]] = ContextVar("report_pattern_used", default=None)


def mode() -> str:
    from app.core.config import get_settings
    v = (getattr(get_settings(), "report_patterns", OFF) or OFF).strip().lower()
    return v if v in (OFF, SHADOW, ON) else OFF


def _only() -> str:
    from app.core.config import get_settings
    return (getattr(get_settings(), "report_patterns_only", "") or "").strip()


def allowed(user: Optional[dict]) -> bool:
    """REPORT_PATTERNS_ONLY: whether this account gets the blueprints when the switch is on (release step 4)."""
    only = _only().lower()
    if not only:
        return True
    if not user:
        return False
    if only == "admins":
        return user.get("role") == "admin"
    return (user.get("email") or "").strip().lower() in {e.strip() for e in only.split(",") if e.strip()}


def effective_mode() -> str:
    """The mode for this request: on only for an allowed account when REPORT_PATTERNS_ONLY is set (the chat route
    puts {"allow": ...} in the request's holder); everyone else is treated as shadow, so they get today's answer."""
    m = mode()
    if m == ON and _only():
        holder = used.get()
        if not (holder and holder.get("allow")):
            return SHADOW
    return m


def tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 1 if text else 0


# ------------------------------------------------------------------ pick
def family_for(loan_type: str, text: str = "") -> Optional[str]:
    """The blueprint family of a loan type (education split by where the course is). None: no family."""
    from app.services import report_cases as rc
    lt = (loan_type or "").strip().lower()
    if not lt:
        return None
    if lt.startswith("education"):
        return "education_abroad" if _ABROAD.search(text or "") else "education_domestic"
    for fam, types in rc.FAMILIES.items():
        if any(lt == t.lower() for t in types):
            return fam
    from app.services import report_blueprints as rb       # a loan type a blueprint lists (e.g. "Car Loan")
    try:
        for bid, spec in rb.load_files().items():
            if spec.get("kind") == rb.PRODUCT and any(lt == t.lower() for t in spec.get("loan_types", [])):
                return bid
    except Exception:
        log.exception("Report blueprint files could not be read")
    return None


def pick(product: str, profile: str = "", text: str = "") -> Optional[dict]:
    """The approved blueprint for this loan type (and, for education, where the course is), or None. Only an admin-
    approved stored version is ever returned; profile is recorded, not used to refuse a blueprint."""
    fam = family_for(product, text)
    if not fam:
        return None
    from app.services import report_blueprints as rb
    spec = rb.in_force(fam)
    if spec is None or spec.get("kind") != rb.PRODUCT:
        return None
    return spec


def _clean_text(text: str) -> str:
    """The case text without the details given as absent ("DPD: nil", "no bounces", "no loans")."""
    keep = "\n".join(l for l in (text or "").splitlines() if not _NEG_LINE.search(l))
    return _DPD_ZERO.sub("", _NEGATED.sub("", keep))


def _value(case: dict, key: str):
    for k in _ALIASES.get(key, (key,)):
        if case.get(k) not in (None, ""):
            return case[k]
    return None


def _rule_holds(rule: str, case: dict) -> bool:
    m = _RULE.match(rule.strip())
    if not m:
        return False
    key, op, want = m.group(1), m.group(2), m.group(3).strip()
    v = _value(case, key)
    if op == "present":
        return v is not None
    if op == "absent":
        return v is None
    if v is None:
        return False
    a, b = eligibility.num(v), eligibility.num(want)
    if a is not None and b is not None and op in (">", "<", ">=", "<=", "==", "!="):
        return {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b, "==": a == b, "!=": a != b}[op]
    s, w = str(v).strip().lower(), want.lower()
    return s == w if op == "==" else s != w if op == "!=" else False


def modules_for(family: str, case: dict, text: str = "") -> List[dict]:
    """The approved issue modules this case shows: a module's case rule holds, or its trigger is in what the partner
    wrote (details given as absent do not count). At most MAX_MODULES, those found by a case rule first."""
    from app.services import report_blueprints as rb
    from app.services.report_patterns_build import MODULES
    clean = _clean_text(text)
    hits: List[Tuple[int, str, dict]] = []
    for mid in MODULES:
        spec = rb.in_force(mid)
        if spec is None or spec.get("kind") != rb.MODULE:
            continue
        if "all" not in spec["applies_to"] and family not in spec["applies_to"]:
            continue
        by_rule = any(_rule_holds(r, case) for r in spec.get("case_rules", []))
        by_text = any(re.search(t, clean, re.I) for t in spec.get("triggers", []))
        if by_rule or by_text:
            hits.append((0 if by_rule else 1, mid, spec))
    return [s for _, _, s in sorted(hits, key=lambda h: (h[0], h[1]))[:MAX_MODULES]]


# ------------------------------------------------------------------ fill
@dataclass
class Filled:
    """One blueprint calculation, worked out by the formula code (or unknown)."""
    id: str
    name: str
    show: str
    when: str
    value: Optional[float] = None
    rows: List[Tuple[str, str]] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    needs: List[str] = field(default_factory=list)      # what is missing, in words, when unknown
    status: str = ""                                    # the formula's verification label
    assumed: List[str] = field(default_factory=list)    # its inputs that are not the customer's own figures
    inputs: Optional["Inputs"] = field(default=None, repr=False)

    @property
    def known(self) -> bool:
        return self.value is not None

    def text(self) -> str:
        """Compact lines (a table per calculation cost twice the tokens); the inputs it assumed are stated once,
        above all the calculations (figures())."""
        if not self.known:
            return f"- {self.name}: unknown (needs {', '.join(self.needs)})"
        lines = [f"**{self.name}** ({self.status})"] + [f"- {a}: {b}" for a, b in self.rows]
        lines += [f"- Assumption: {a}" for a in self.assumptions]
        lines += [f"- Check: {w}" for w in self.warnings]
        return "\n".join(lines)

    def trace(self) -> dict:
        return {"id": self.id, "known": self.known, "status": self.status}


@dataclass
class Inputs:
    """The calculation inputs read from the case, and where each assumed one came from."""
    values: Dict[str, object]
    labels: Dict[str, str]          # input -> "customer", "app eligibility table", "assumption (admin table)" ...


def inputs(family: str, case: dict, result: Optional[dict]) -> Inputs:
    """Every input the blueprint calculations can take from this case. The app's own figure wins: the rate, tenure,
    income, existing EMIs and FOIR are the eligibility table's (profile.compute), so a report never shows two EMIs
    for one loan. Only what that table does not have comes from the admin assumptions table, labelled."""
    from app.services import report_assumptions as ra
    r = result or {}
    num = eligibility.num
    v: Dict[str, object] = {}
    lab: Dict[str, str] = {}

    def put(key, value, label):
        if value is not None:
            v[key], lab[key] = value, label

    def assumed(key):
        val, src = ra.resolve(family, key)
        return val, src

    income = r.get("income") if r.get("computed") else eligibility._to_monthly(case.get("monthly_income"), "monthly")
    if income is None and num(case.get("annual_income")) is not None:
        income = num(case.get("annual_income")) / 12
    put("monthly_income", income, "customer")
    put("net_salary", income, "customer")
    raw = case.get("existing_emi")
    existing = r.get("existing_emi") if r.get("computed") and r.get("existing_emi_known") else \
        (0.0 if raw and re.match(r"^\s*(nil|none|no|zero|0)\b", str(raw), re.I) else num(raw))
    put("existing_emi", existing, "customer")
    loan = num(case.get("loan_amount"))
    for k in ("principal", "loan", "loan_amount", "requested"):
        put(k, loan, "customer")
    # rate and tenure: the customer's, else the same default the eligibility table used, else the assumptions table
    if r.get("roi") is not None:
        put("roi", r["roi"], "customer" if r.get("roi_source") == "customer" else "app eligibility table default")
    else:
        val, src = assumed("rate_pct")
        put("roi", val, src)
    if r.get("years") is not None:
        put("years", r["years"], "customer" if r.get("tenure_source") == "customer" else "app eligibility table default")
    else:
        val, src = assumed("tenure_years")
        put("years", val, src)
    if r.get("foir") is not None:
        put("foir", r["foir"], "app eligibility table (FOIR policy)")
    limits, src = assumed("foir_limits")
    grid = sorted({round(float(x), 4) for x in list(limits) + ([r["foir"]] if r.get("foir") else [])})
    put("limits", grid, src)
    ltvs, src = assumed("ltv_grid")
    put("ltvs", list(ltvs), src)
    put("ltv", max(ltvs), src)
    put("ltv_cap", max(ltvs), src)
    floor, src = assumed("dscr_floor")
    put("min_dscr", floor, src)
    value = num(case.get("property_value"))
    put("value", value, "customer")
    put("market_value", value, "customer")
    put("property_value", value, "customer")
    put("agreement_value", num(case.get("agreement_value")), "customer")
    put("property_cost", num(case.get("agreement_value")) or value, "customer")
    put("cost", num(case.get("agreement_value")) or value, "customer")
    put("age", num(case.get("age")), "customer")
    put("retirement_age", num(case.get("retirement_age")), "customer")
    put("card_outstanding", num(_value(case, "card_dues")), "customer")
    put("card_limit", num(case.get("card_limit")), "customer")
    put("coapplicant_income", num(_value(case, "co_applicant_income")), "customer")
    put("pat", num(case.get("net_profit")) or num(case.get("pat")), "customer")
    # a balance transfer's own loan
    bt_out = num(_value(case, "bt_outstanding"))
    put("bt_outstanding", bt_out, "customer")
    if case.get("interest_rate") and bt_out:
        put("current_roi", eligibility.num(str(case["interest_rate"]).replace("%", "")), "customer")
    rem = case.get("remaining_tenure")
    if rem:
        n = num(rem)
        put("remaining_years", (n / 12 if n and re.search(r"month", str(rem), re.I) else n), "customer")
    # the lowest-of rule: the limits the app has worked out for this case
    caps = {}
    if r.get("computed") and r.get("max_loan") is not None:
        caps["Income limit (FOIR)"] = r["max_loan"]
    if value and "ltv" in v:
        caps["Collateral limit (LTV)"] = value * v["ltv"]
    if caps:
        put("caps", caps, "app")
    return Inputs(v, lab)


def _for_formula(fid: str, inp: Inputs) -> Dict[str, object]:
    """The input values in the formula's own names (a few formulas name the same thing differently)."""
    v = dict(inp.values)
    if fid in ("card.utilisation", "ratio.cc_utilisation"):
        v["outstanding"], v["limit"] = v.get("card_outstanding"), v.get("card_limit")
    elif fid in ("loan.bt_savings", "loan.top_up", "loan.refinance"):
        v["outstanding"] = v.get("bt_outstanding")
        v["income"] = v.get("monthly_income")
    elif fid == "loan.counted_obligations":
        v.setdefault("existing_emi", None)
    elif fid == "income.joint" and v.get("monthly_income") is not None:
        incomes = {"Applicant": v["monthly_income"]}
        if v.get("coapplicant_income"):
            incomes["Co-applicant"] = v["coapplicant_income"]
        v["incomes"] = incomes if len(incomes) > 1 else None
    elif fid == "education.moratorium_interest":
        v["months"] = None                                   # the course length is not part of a New Chat case
    return v


# Already in the app's eligibility table (profile.compute) when it was calculated: shown there, not twice. The
# masters' eligibility.* would put a second "eligible amount" beside the app's, on other defaults.
IN_ELIGIBILITY_TABLE = {"loan.emi", "loan.max_by_foir", "loan.post_loan_foir", "income.eligible", "loan.foir",
                        "eligibility.bl", "eligibility.lap", "eligibility.lrd", "eligibility.wc"}
_BT = re.compile(r"\b(bt|bal(?:ance)?\.? ?transfer|take ?over|top[- ]?up|refinanc\w*)\b", re.I)
_TOP_UP = re.compile(r"\btop[- ]?up\b", re.I)
_OD = re.compile(r"\b(od|overdraft|flexi|drop ?line)\b", re.I)
# A calculation that applies only to some cases ("when" in the blueprint) and whose inputs every case has: shown
# only when the case is of that kind. Others with a "when" need an input only that kind of case has.
APPLIES = {"loan.interest_only": lambda v, t: bool(_OD.search(t)),
           "loan.bt_savings": lambda v, t: bool(v.get("bt_outstanding")) or bool(_BT.search(t)),
           "loan.bt_break_even": lambda v, t: bool(v.get("bt_outstanding")) or bool(_BT.search(t)),
           "loan.top_up": lambda v, t: bool(_TOP_UP.search(t)),
           "loan.net_disbursal": lambda v, t: bool(_TOP_UP.search(t)) or bool(v.get("bt_outstanding")),
           "loan.refinance": lambda v, t: bool(_BT.search(t)),
           "loan.counted_obligations": lambda v, t: bool(v.get("card_outstanding")) or bool(_BT.search(t))}


def fill(blueprint: dict, case: dict, result: Optional[dict], modules: Optional[List[dict]] = None,
         text: str = "") -> List[Filled]:
    """The blueprint's (and its modules') calculations worked out by the formula code, in the blueprint's order. A
    calculation that applies only sometimes ("when" set) and lacks an input, or that this kind of case does not need,
    is left out; one that always applies and lacks an input is "unknown" with what it needs. A figure the app's
    eligibility table already shows is not repeated. Never a figure of the model's."""
    from app.rag import formulas
    family = blueprint["id"]
    inp = inputs(family, case or {}, result)
    approvals = formulas._approvals()
    clean = _clean_text(text)
    seen, out = set(), []
    for c in list(blueprint.get("calculations", [])) + [x for m in (modules or []) for x in m.get("calculations", [])]:
        fid = c["id"]
        if fid in seen:
            continue
        seen.add(fid)
        f = formulas.get(fid)
        if f is None:
            continue
        if fid in IN_ELIGIBILITY_TABLE and (result or {}).get("computed"):
            continue
        if fid in APPLIES and not APPLIES[fid](inp.values, clean):
            continue
        values = _for_formula(fid, inp)
        missing = [i for i in f.inputs if i.required and values.get(i.name) in (None, {}, [])]
        item = Filled(fid, f.name, c.get("show", ""), c.get("when", ""), status=formulas.LABEL[formulas.status(f, approvals)])
        if missing:
            if c.get("when"):
                continue
            item.needs = [i.description for i in missing]
            out.append(item)
            continue
        try:
            res = f.compute({i.name: values.get(i.name) for i in f.inputs})
        except Exception:
            log.exception("Report calculation %s failed", fid)
            continue
        if res.value is None:
            if c.get("when"):
                continue
            item.needs = [w.replace("missing input: ", "") for w in res.warnings] or ["more details"]
            out.append(item)
            continue
        item.value, item.rows, item.warnings = res.value, list(res.rows), list(res.warnings)
        # the assumed inputs are stated once for all calculations (figures()); keep only what is the formula's own
        item.assumptions = [a for a in res.assumptions if "assumed unless the lender" not in a]
        item.assumed = [k for k in (i.name for i in f.inputs)
                        if values.get(k) is not None and inp.labels.get(k) not in (None, "customer", "app")]
        item.inputs = inp
        out.append(item)
    return out


_SHOWN_INPUTS = (("roi", "interest rate", lambda x: f"{x:g}% a year"), ("years", "tenure", lambda x: f"{x:g} years"),
                 ("foir", "FOIR", lambda x: calc._pct(x)),
                 ("limits", "FOIR limits", lambda xs: ", ".join(calc._pct(x) for x in xs)),
                 ("ltvs", "LTVs", lambda xs: ", ".join(calc._pct(x) for x in xs)),
                 ("ltv", "LTV", lambda x: calc._pct(x)), ("ltv_cap", "LTV", lambda x: calc._pct(x)),
                 ("min_dscr", "DSCR floor", lambda x: f"{x:.2f}"))


def assumed_inputs(filled: List[Filled]) -> List[str]:
    """The inputs the shown calculations assumed, once each: "interest rate 12% a year (app eligibility table
    default)"."""
    out: Dict[str, str] = {}
    for f in filled:
        if not f.known or f.inputs is None:
            continue
        for key, name, fmt in _SHOWN_INPUTS:
            if key in f.assumed and name not in out:
                out[name] = f"{name} {fmt(f.inputs.values[key])} ({f.inputs.labels[key]})"
    return list(out.values())


# ------------------------------------------------------------------ guidance
def _lines(title: str, items: List[str]) -> str:
    items = [i for i in items if i]
    return (title + "\n" + "\n".join(f"- {i}" for i in items)) if items else ""


DECISIVE_TRIMMED = 4                  # decisive points kept when the budget is tight


def guidance(blueprint: dict, filled: List[Filled], modules: Optional[List[dict]] = None,
             open_points: Optional[List[str]] = None, trim: frozenset = frozenset()) -> str:
    """The presentation block for the answer prompt: inside the seven sections, never instead of them. It holds no
    figure; the figures go in figures(). trim: parts the token budget left out (build())."""
    modules = modules or []
    natural = _natural()
    anchor = NATURAL_ANCHOR if natural else ANCHOR
    target = blueprint.get("target_tokens", 1200)
    if len(modules) >= 2:
        from app.services.report_blueprints import MAX_REPORT_TOKENS_MODULES
        target = MAX_REPORT_TOKENS_MODULES
    head = (f"REPORT BLUEPRINT \"{blueprint['title']}\" v{blueprint.get('_version', blueprint['version'])}: presentation "
            "only, under every rule above. ")
    parts = [
        head + ("Keep the layout above, its parts and order, the Customer Profile table, the bankers table and UM "
                "codes exactly; the points below go inside those parts (\"What decides this case\" goes in \"### What "
                "could hold it up\"), and the two-question limit still applies." if natural else
                "Keep the seven sections, their order and \"###\" headings, the Customer "
                "Profile table, the bankers table and UM codes exactly; one change: title \"### Missing information\" as "
                "\"### What decides this case\" (it keeps that section's content and adds the points below)."),
        "Copy figures exactly from REPORT FIGURES or the app's tables; calculate nothing yourself; mark a figure "
        "built on an assumed input as an assumption; an unknown stays unknown, with what settles it. Lenders, "
        "statuses and open points come only from the app's tables; never state a lender term no passage states.",
        f"Length about {target} tokens; direct and specific to this case, no general loan explanations or "
        "boilerplate.",
    ]
    if "opening" not in trim:
        parts.append(_lines("Opening (in the opening paragraph):" if natural else "Opening (in Case summary):",
                            blueprint.get("opening", [])))
    for s in blueprint.get("sections", []):
        parts.append(_lines(f"{anchor[s['id']]}:", s["blocks"]))
    if blueprint.get("lender_table_columns"):
        parts.append(("Lenders to approach, when a table helps: " if natural else "Suitable lenders table: ") + " | ".join(blueprint["lender_table_columns"])
                     + " (only lenders in the app's tables; Status in the app's words).")
    parts.append(_lines("Placement notes:", blueprint.get("placement_notes", [])))
    if open_points is not None:
        parts.append(_lines("What decides this case: these open checkpoints from the 21-point checklist for the top "
                            "lenders, each with the evidence that settles it; add no point of your own:",
                            open_points) or "What decides this case: the checklist has no open checkpoint for the top "
                            "lenders; say so in one line.")
    else:
        points = blueprint.get("decisive_points", [])
        parts.append(_lines("What decides this case (only those this case raises, most decisive first, each with the "
                            "evidence that settles it):", points[:DECISIVE_TRIMMED] if "decisive" in trim else points))
    semi = lambda xs: "; ".join(x.rstrip(". ") for x in xs) + "."
    for m in modules:
        body = [f"Why it matters: {' '.join(m['why_it_matters'])}", f"Evidence: {semi(m['evidence'])}"]
        if "module_detail" not in trim:
            body[1:1] = [f"Lenders check: {semi(m['lender_checks'])}"]
            body += [f"Effect: {' '.join(m['effect'])}"]
            if m.get("structuring_options"):
                body.append(f"Structuring options (in {'Lenders to approach' if natural else 'Suitable lenders'}): "
                            f"{semi(m['structuring_options'])}")
        parts.append(_lines(f"Issue block in What decides this case, \"**{m['heading']}**\":", body))
    if "red_flags" not in trim:
        parts.append(_lines("Red flags (raise only those present):", blueprint.get("red_flags", [])))
    parts.append(_lines("Cautions:", blueprint.get("cautions", [])))
    cats = blueprint.get("document_categories", [])
    if "doc_items" in trim:
        names = [d["category"] for d in cats]
        docs = [", ".join(names + [m["title"] for m in modules if m.get("documents") and m["title"] not in names])]
    else:
        docs = [f"{d['category']}: {', '.join(d['items'])}" for d in cats]
        docs += [f"{m['title']}: {', '.join(m['documents'])}" for m in modules if m.get("documents")]
    parts.append(_lines("Documents required by category (only what applies to this customer):", docs))
    if filled:
        parts.append(_lines(("Eligibility" if natural else "Eligibility calculation") + ": after the app's table, the REPORT FIGURES in this order, one line "
                            "each on what it means here:", [f"{f.name}: {f.show}" for f in filled]))
    if "exemplars" not in trim:
        ex = list(blueprint.get("exemplars", [])) + [m["exemplar"] for m in modules if m.get("exemplar")]
        if ex:
            parts.append(_lines("Exemplars (shape only; never copy the wording; fill each {slot} from this case or "
                                "leave the sentence out):", [f"[{anchor[e['section']]}] {e['text']}" for e in ex]))
    return "\n\n".join(p for p in parts if p)


def figures(filled: List[Filled], blueprint: dict) -> str:
    """REPORT FIGURES: the assumed inputs once, the filled calculations and the planning TAT (the only figures the
    blueprint brings)."""
    known = [f.text() for f in filled if f.known]
    unknown = [f.text() for f in filled if not f.known][:MAX_UNKNOWN]
    parts = ([_lines("Inputs not given by the customer (say \"assumption\" beside figures built on them):",
                     assumed_inputs(filled))] if assumed_inputs(filled) else [])
    parts += known + (["Not calculated (inputs missing):\n" + "\n".join(unknown)] if unknown else [])
    tat = blueprint.get("tat")
    if tat:
        from app.services.report_blueprints import Tat
        t = Tat.model_validate(tat)                  # the file may leave the note out: the schema's wording then
        parts.append(f"Planning TAT: {t.low}-{t.high} {t.unit} ({t.note}).")
    return "\n\n".join(parts)


# ------------------------------------------------------------------ the answer path
@dataclass
class Report:
    """What one answer uses: the blueprint, its modules, the filled figures and the two prompt texts."""
    blueprint: dict
    modules: List[dict]
    filled: List[Filled]
    rules: str
    section: Tuple[str, str]
    dropped: List[str] = field(default_factory=list)      # what the token budget left out
    checklist: bool = False

    @property
    def tokens(self) -> int:
        return tokens(self.rules) + tokens(self.section[1])

    def trace(self) -> dict:
        """No customer detail: ids, versions, sizes and counts only."""
        return {"blueprint": self.blueprint["id"], "version": self.blueprint.get("_version"),
                "digest": self.blueprint.get("_digest"),
                "modules": [{"id": m["id"], "version": m.get("_version")} for m in self.modules],
                "calculations": [f.trace() for f in self.filled], "tokens": self.tokens, "dropped": self.dropped,
                "checklist": self.checklist}


SECTION_TITLE = "REPORT FIGURES (calculated by the app with the formula library; copy exactly, do not recalculate)"
TRIM_ORDER = ("exemplars", "opening", "red_flags", "unknown", "decisive", "doc_items", "module_detail", "module",
              "module")


def build(product: str, case: dict, result: Optional[dict], text: str = "", profile: str = "",
          open_points: Optional[List[str]] = None, budget: int = BLOCK_TOKENS,
          blueprint: Optional[dict] = None) -> Optional[Report]:
    """The report for this case, or None (no approved blueprint for the loan type). Fits the token budget by leaving
    out, one step at a time and in this order, TRIM_ORDER: the exemplars first, the modules last. The figures, the
    section plan and the cautions are never left out. blueprint: a given version instead of the approved one (the
    admin preview only; answers always use pick())."""
    bp = blueprint or pick(product, profile, text)
    if bp is None:
        return None
    mods = modules_for(bp["id"], case or {}, text)
    filled = fill(bp, case or {}, result, mods, text)
    dropped: List[str] = []

    def make():
        trim = frozenset(dropped)
        shown = [f for f in filled if f.known] if "unknown" in trim else filled
        rules = guidance(bp, shown, mods, open_points, trim)
        return Report(bp, list(mods), filled, rules, (SECTION_TITLE, figures(shown, bp)), list(dropped),
                      open_points is not None)

    rep = make()
    steps = list(TRIM_ORDER)
    while rep.tokens > budget and steps:
        step = steps.pop(0)
        if step == "module":
            if not mods:
                continue
            mods = mods[:-1]
        dropped.append(step)
        rep = make()
    if rep.tokens > budget:
        log.warning("Report block over its budget: %s v%s, %d tokens", bp["id"], bp.get("_version"), rep.tokens)
    return rep


def checklist_points(case: Optional[dict], top: int = 3) -> Optional[List[str]]:
    """LOAN_CHECKLIST=on: the open checkpoints of the top lenders, as "name: what to ask". None when the checklist is
    off or the chat has no case it can read; [] when nothing is open."""
    from app.core.config import get_settings
    if get_settings().loan_checklist != "on" or not case or not case.get("loan_type"):
        return None
    try:
        from app.rag import checklist
        v = checklist.view(case)
    except Exception:
        log.exception("Checklist could not be read for the report")
        return None
    if not v["lenders"]:
        return None
    first = {l["lender"] for l in v["lenders"][:top]}
    return [f"{a['name']}: {a['ask']}" if a.get("ask") else a["name"] for a in v["asks"]
            if first & set(a["lenders"])]


def for_chat(profile, memory=None, case: Optional[dict] = None) -> Optional[Report]:
    """The New Chat customer-case answer's report (app/rag/chat.py Prepared). None when REPORT_PATTERNS is off, for a
    what-if or "why not" follow-up (they keep today's layout), a construction equipment case (its own credit report),
    or a loan type with no approved blueprint. In shadow the report is built and logged (ids and sizes only) and
    None is returned, so nothing reaches the model. A failure here never breaks the answer."""
    m = effective_mode()
    if m == OFF or profile is None:
        return None
    if profile.hypothetical or profile.explain or profile.exclude or profile.equipment:
        return None
    try:
        from app.intelligence.instructions import customer_profile
        from app.rag import checklist
        points = checklist_points(checklist.chat_case(case, memory))
        rep = build(profile.loan_type, profile.fields, profile.calc,
                    text="\n".join([profile.question, *profile.other]), profile=customer_profile(profile.fields),
                    open_points=points)
    except Exception:
        log.exception("Report pattern failed; answering with today's layout")
        return None
    if rep is None:
        return None
    t = rep.trace()
    log.info("Report pattern %s: %s v%s, modules %s, %d calculations (%d unknown), %d tokens, dropped %s",
             m, t["blueprint"], t["version"], [x["id"] for x in t["modules"]], len(rep.filled),
             sum(not f.known for f in rep.filled), t["tokens"], t["dropped"] or "nothing")
    if m == SHADOW:
        _shadow(t)
        return None
    _note_use(rep)
    return rep


def _note_use(rep: Report):
    """An answer used this blueprint: monitoring's holder, and the version's last-used date (never fails the answer)."""
    label = f"{rep.blueprint['id']} v{rep.blueprint.get('_version')}"
    holder = used.get()
    if holder is not None:
        holder["report_pattern"] = label
    try:
        from app.services import report_blueprints as rb
        rb.mark_used(rep.blueprint["id"], rep.blueprint.get("_version"))
    except Exception:
        log.exception("Could not record the blueprint's use")


def followup_section(memory) -> Optional[Tuple[str, str]]:
    """A follow-up about the chat's loan case ("explain the FOIR", "why is the EMI so high"): the same REPORT FIGURES
    the report showed, worked out by the same code from the case's stored details, so a follow-up never recomputes
    them differently. REPORT_PATTERNS=on only; None without a case or an approved blueprint."""
    if effective_mode() != ON or memory is None or getattr(memory, "case", None) is None:
        return None
    try:
        from app.rag.profile import compute
        facts = dict(memory.case.facts or {})
        text = getattr(memory.case, "original_question", "") or ""
        bp = pick(facts.get("loan_type") or "", text=text)
        if bp is None:
            return None
        filled = fill(bp, facts, compute(facts), modules_for(bp["id"], facts, text), text)
        body = figures([f for f in filled if f.known], bp)
        return (SECTION_TITLE + "; the figures the report on this case showed", body) if body else None
    except Exception:
        log.exception("Report figures for the follow-up failed")
        return None


_SHADOW_LOG: List[dict] = []            # the last shadow builds (ids and sizes only), for tests and the admin screen


def _shadow(t: dict):
    _SHADOW_LOG.append({k: t[k] for k in ("blueprint", "version", "modules", "tokens", "dropped")})
    del _SHADOW_LOG[:-50]
