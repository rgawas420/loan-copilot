"""Deterministic rules engine: checks a case against every structured lender program for its loan type.

Each check is pass / fail / deviation / unknown / warn. Program status:
  any fail                 -> Not Suitable
  any deviation or unknown -> Possible - Credit Check Required
  otherwise                -> Strong Match
'warn' (stale or sample policy) is shown as a concern but does not change the status.
The LLM never decides status, lender, contacts or codes; it only explains these results.
"""
import re
from datetime import date
from typing import List, Optional

from app.core.config import get_settings
from app.intelligence import context
from app.rag.eligibility import (MAX_PLAUSIBLE_MONTHLY_INCOME, _latest, age_at_maturity, indicative_eligibility,
                                 ltv_base, monthly_income, num, unknown_answer)
from app.rag.policies import Program, programs_for

PASS, FAIL, DEV, UNKNOWN, WARN = "pass", "fail", "deviation", "unknown", "warn"
STATUS_ORDER = {"Strong Match": 0, "Possible - Credit Check Required": 1, "Not Suitable": 2}
LEGAL_ALIASES = {"GP": "Gram Panchayat"}
LTV_BASE_KEYS = ["agreement_value", "market_value", "valuation", "onroad", "veh_cost", "equip_cost", "invoice_amt"]
PROPERTY_CHECK, LOCATION_CHECK = "Property type", "Location"
_PROPERTY_WORDS = [("Agricultural", r"agri|sheti|farm"), ("Industrial", r"industr|factory|warehouse|godown"),
                   ("Commercial", r"commerc|shop|office|showroom"), ("Plot", r"\bplot|\bland\b"),
                   ("Residential", r"resi|flat|apartment|house|bungalow|villa|\bhome\b")]


def property_text(case: dict) -> str:
    """The customer's property as written; "Other" says nothing."""
    for k in ("property_type", "prop_use", "prop_type"):
        v = str(case.get(k) or "").strip()
        if v and v.lower() != "other":
            return v
    return ""


def property_category(text: str) -> Optional[str]:
    """A category of policies.PROPERTY_CATEGORIES, or None for a kind no rule can be read for ("school building")."""
    for cat, words in _PROPERTY_WORDS:
        if re.search(words, text or "", re.I):
            return cat
    return None


def _property_check(checks, p: Program, case: dict):
    if p.property_types_allowed is None and not p.property_types_excluded:
        return
    text = property_text(case)
    cat = property_category(text)
    if not text:
        checks.append((PROPERTY_CHECK, UNKNOWN, "Property type not captured"))
    elif cat is None:
        checks.append((PROPERTY_CHECK, UNKNOWN, f"{text} is not a type the policy lists; confirm with the lender"))
    elif cat in p.property_types_excluded or (p.property_types_allowed is not None and cat not in p.property_types_allowed):
        checks.append((PROPERTY_CHECK, FAIL, f"{cat} property not accepted"))
    else:
        checks.append((PROPERTY_CHECK, PASS, f"{cat} property accepted"))


def _location_check(checks, p: Program, case: dict):
    if p.locations_allowed is None and not p.locations_excluded:
        return
    place = " ".join(str(case.get("property_location") or "").split())
    allowed = [x.lower() for x in p.locations_allowed] if p.locations_allowed is not None else None
    if not place:
        checks.append((LOCATION_CHECK, UNKNOWN, "Property location not captured"))
    elif place.lower() in [x.lower() for x in p.locations_excluded] or (allowed is not None and place.lower() not in allowed):
        checks.append((LOCATION_CHECK, FAIL, f"{place} is outside the program's locations"))
    else:
        checks.append((LOCATION_CHECK, PASS, f"{place} accepted"))


def _pct(x: float, exact: bool) -> str:
    """exact: never rounded so that a limit looks met (80.3% is not "80%")."""
    return f"{round(x * 100, 2):g}%" if exact else f"{x:.0%}"


def rupees(v) -> str:
    if v is None:
        return "not computed"
    v = round(v)
    s = str(abs(v))
    if len(s) > 3:                                   # Indian grouping: 12,34,56,789
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        s = ",".join(([head] if head else []) + parts) + "," + tail
    return ("-" if v < 0 else "") + "₹" + s


def _yes_no_check(checks, criterion, answer, hard: bool, bad_msg: str):
    if answer == "Yes":
        checks.append((criterion, FAIL if hard else DEV, bad_msg + ("" if hard else " (policy is silent; lender discretion)")))
    elif answer == "No":
        checks.append((criterion, PASS, "None reported"))
    else:
        checks.append((criterion, UNKNOWN, "Not known yet; confirm from the CIBIL report"))


def _min_check(checks, criterion, value, minimum, unit=""):
    if value is None:
        checks.append((criterion, UNKNOWN, f"Not captured (minimum {minimum:g}{unit})"))
    elif value < minimum:
        checks.append((criterion, FAIL, f"{value:g}{unit} is below the minimum {minimum:g}{unit}"))
    else:
        checks.append((criterion, PASS, f"{value:g}{unit} meets the minimum {minimum:g}{unit}"))


# ------------------------------------------------------------------ 21-point checklist rules (LOAN_CHECKLIST=on)
def checkpoint_rules_on() -> bool:
    return get_settings().loan_checklist == "on"


def _norm(s) -> str:
    return " ".join(str(s or "").lower().split())


# Answer options worded for partners, read as the words lender rules use: older answers ("Pvt Ltd") and the
# checklist questions' labels ("Term loan (TL)", app/rag/checklist_flow.py)
_ANSWER_ALIASES = {"pvt ltd": "private limited", "pvt. ltd.": "private limited", "ltd": "public limited",
                   "term loan (tl)": "tl", "cash credit (cc)": "cc", "overdraft (od)": "od",
                   "bank statement (banking surrogate)": "banking surrogate",
                   "gst returns (gst surrogate)": "gst surrogate"}


def _listed(value, allowed: List[str]) -> bool:
    v = _norm(value)
    v = _ANSWER_ALIASES.get(v, v)
    return any(v == _norm(a) or v.startswith(_norm(a)) or _norm(a).startswith(v) for a in allowed if _norm(a))


def _list_check(checks, criterion, value, allowed: List[str], what: str):
    if unknown_answer(value):
        checks.append((criterion, UNKNOWN, f"{what} not known; the lender accepts {', '.join(allowed)}"))
    elif _listed(value, allowed):
        checks.append((criterion, PASS, f"{value} accepted"))
    else:
        checks.append((criterion, FAIL, f"{value} not accepted (accepted: {', '.join(allowed)})"))


def _count_check(checks, criterion, value, maximum, unit=""):
    n = None if unknown_answer(value) else num(value)
    if n is None:
        checks.append((criterion, UNKNOWN, f"Not known yet (maximum {maximum:g}{unit}); confirm from the credit report"))
    else:
        checks.append((criterion, PASS if n <= maximum else FAIL,
                       f"{n:g}{unit}; maximum {maximum:g}{unit}"))


_PIN_KEYS = {"residence": ("pin",), "workplace": ("office_pin",), "business": ("biz_pin",),
             "property": ("prop_pin", "project_pin", "install_pin")}
_SELF_EMPLOYED = ("Self-Employed Professional", "Self-Employed Business")


def _pin_check(checks, p: Program, case: dict):
    if p.pins_allowed is None and not p.pins_excluded:
        return
    places = p.location_applies_to or [k for k, keys in _PIN_KEYS.items() if any(case.get(x) for x in keys)] or ["residence"]
    for place in places:
        pin = next((str(case[k]).strip() for k in _PIN_KEYS[place] if case.get(k)), None)
        if not pin:
            checks.append(("PIN code", UNKNOWN, f"{place.capitalize()} PIN code not captured"))
        elif any(pin.startswith(x) for x in p.pins_excluded) or \
                (p.pins_allowed is not None and not any(pin.startswith(x) for x in p.pins_allowed)):
            checks.append(("PIN code", FAIL, f"{place.capitalize()} PIN {pin} is outside the lender's PIN codes"))
        else:
            checks.append(("PIN code", PASS, f"{place.capitalize()} PIN {pin} is covered"))


def _pin_list_check(checks, p: Program, case: dict):
    """The lender's PIN lists (Admin > Lender lists, TOOL_PINCODE=on) for this loan type, on the residence and
    workplace PINs: a negative-area PIN fails the lender; OGL or a PIN not in its list is for the lender to confirm;
    a lender with only a negative-area list says nothing about a PIN outside it."""
    from app.services import lender_lists
    if lender_lists.pin_mode() != "on":
        return
    from app.services import pin_lists
    pins = [(place, str(case[k]).strip()) for place, k in (("residence", "pin"), ("workplace", "office_pin"))
            if not unknown_answer(case.get(k)) and str(case.get(k) or "").strip()]
    if not pins:
        from app.services.banker_directory import canonical_lender
        if canonical_lender(p.lender)[0].lower() in {x.lower() for x in pin_lists.active_lenders(p.loan_type)}:
            checks.append(("PIN code", UNKNOWN, f"PIN code not captured; {p.lender} has a PIN list loaded"))
        return
    for place, pin in pins:
        st = pin_lists.pin_status(pin, p.lender, p.loan_type)
        if st is None or st["status"] == "not_negative":
            continue
        when = f" (list of {st['list_date']})" if st["list_date"] else ""
        where = f"{place.capitalize()} PIN {pin}"
        if st["status"] == pin_lists.NEGATIVE:
            checks.append(("PIN code", FAIL, f"{where} is in {st['lender']}'s negative-area list{when}"))
        elif st["status"] == pin_lists.OGL:
            checks.append(("PIN code", UNKNOWN, f"{where} is marked OGL (outside geographic limits) in "
                                                f"{st['lender']}'s list{when}; ask the lender"))
        elif st["status"] == pin_lists.SERVICEABLE:
            checks.append(("PIN code", PASS, f"{where} is serviceable in {st['lender']}'s list{when}"))
        else:
            checks.append(("PIN code", UNKNOWN, f"{where}: {st['text']}{when}; ask the lender"))


COMPANY_LIST = "Company list"


def _company_list_check(checks, p: Program, case: dict):
    """The lender's approved company list (Admin > Lender lists, TOOL_COMPANY_CATEGORY=on), for a personal loan:
    the employer's category with this lender and, when the program has no salary table of its own, the list's
    minimum take-home salary for that category. A company not in a category list is not a fail (the lender may
    still place it); not in an approved-company list is."""
    if p.loan_type != "Personal Loan":
        return
    from app.services import lender_lists
    if lender_lists.company_mode() != "on":
        return
    emp = case.get("employer")
    if unknown_answer(emp):
        from app.services.banker_directory import canonical_lender
        if canonical_lender(p.lender)[0].lower() in {x.lower() for x in lender_lists.active_lenders()}:
            checks.append((COMPANY_LIST, UNKNOWN, f"Employer not captured; {p.lender} has a company list loaded"))
        return
    st = lender_lists.company_status(str(emp), p.lender)
    if st is None:
        return
    when = f" (list of {st['list_date']})" if st["list_date"] else ""
    if not st["listed"]:
        text = f"{lender_lists.not_listed_text(st['lender'])}{when}"
        if st["kind"] == "approved":
            checks.append((COMPANY_LIST, FAIL, f"{text}; this lender lends only to companies on its list"))
        else:
            checks.append((COMPANY_LIST, UNKNOWN, f"{text}; ask the lender for the company's category"))
        return
    cat = st["category"]
    checks.append((COMPANY_LIST, PASS, f"{st['matched']} is {cat or 'on the list'} with {st['lender']}{when}"))
    need = st["min_salary"].get(cat) if cat else None
    if need is None or p.min_salary_by_category:           # the program's own table is checked below
        return
    inc = num(case.get("net_salary"))
    if inc is None:
        checks.append(("Salary for employer category", UNKNOWN,
                       f"Take-home salary not captured (minimum {rupees(need)} for {cat})"))
    else:
        ok = inc >= need
        checks.append(("Salary for employer category", PASS if ok else FAIL,
                       f"{rupees(inc)} {'meets' if ok else 'is below'} the minimum {rupees(need)} for {cat}"))


def checkpoint_checks(p: Program, case: dict) -> List[tuple]:
    """The checks for the lender rules added for the 21-point checklist. Only a rule the lender has is checked; a
    missing answer or "Do Not Know" is unknown (never a pass); profile-specific rules are checked only for that
    profile."""
    checks: List[tuple] = []
    profile = case.get("profile")
    if p.age_max_at_maturity is not None:
        a = age_at_maturity(case)
        if a is None:
            checks.append(("Age at maturity", UNKNOWN, f"Age or loan tenure not captured (maximum age at maturity "
                                                       f"{p.age_max_at_maturity:g})"))
        else:
            ok = a <= p.age_max_at_maturity
            checks.append(("Age at maturity", PASS if ok else FAIL, f"{a:g} at the end of the loan; maximum "
                                                                    f"{p.age_max_at_maturity:g}"))
    _pin_check(checks, p, case)
    _pin_list_check(checks, p, case)
    if p.ownership_proof_required:
        v = case.get("ownership_proof")
        if unknown_answer(v):
            checks.append(("Ownership proof", UNKNOWN, "Ownership proof not known; the lender requires it"))
        elif _norm(v) in ("none", "no", "not available"):
            checks.append(("Ownership proof", DEV if p.ownership_proof_waivable else FAIL,
                           "No ownership proof" + ("; the lender may consider it as a deviation"
                                                   if p.ownership_proof_waivable else "; the lender requires it")))
        else:
            checks.append(("Ownership proof", PASS, f"Ownership proof available: {v}"))
    if p.overdue_6m_max_count is not None:
        _count_check(checks, "Overdues in 6 months", case.get("overdue_6m"), p.overdue_6m_max_count)
    if p.overdue_max_dpd is not None:
        if not unknown_answer(case.get("overdue_6m")) and num(case.get("overdue_6m")) == 0:
            checks.append(("Highest DPD in 6 months", PASS, "No overdue in the last 6 months"))
        else:
            _count_check(checks, "Highest DPD in 6 months", case.get("max_dpd_6m"), p.overdue_max_dpd, " days")
    if p.enquiries_6m_max is not None:
        _count_check(checks, "Enquiries in 6 months", case.get("enquiries_6m"), p.enquiries_6m_max)
    if p.assessment_methods and profile in _SELF_EMPLOYED:
        _list_check(checks, "Assessment method", case.get("income_method"), p.assessment_methods, "How income is shown")
    if p.facility_types:
        _list_check(checks, "Facility type", case.get("facility"), list(p.facility_types), "Facility wanted")
    if p.tenure_min_months is not None or p.tenure_max_months is not None:
        m = None if unknown_answer(case.get("tenure_months")) else num(case.get("tenure_months"))
        lo, hi = p.tenure_min_months or 0, p.tenure_max_months or 10_000
        if m is None:
            checks.append(("Tenure", UNKNOWN, "Loan tenure wanted not captured"))
        else:
            ok = lo <= m <= hi
            checks.append(("Tenure", PASS if ok else FAIL, f"{m:g} months {'within' if ok else 'outside'} "
                                                           f"{lo:g}-{hi:g} months"))
    if p.min_salary_credits is not None and profile == "Salaried":
        v = case.get("salary_credits")
        n = None if unknown_answer(v) else num(v)
        _min_check(checks, "Salary credits", n, p.min_salary_credits, " months")
    if p.constitutions_allowed and profile in _SELF_EMPLOYED:
        _list_check(checks, "Constitution", case.get("constitution"), p.constitutions_allowed, "Business constitution")
    if profile == "Self-Employed Professional":
        if p.qualifications_accepted:
            _list_check(checks, "Qualification", case.get("qualification"), p.qualifications_accepted, "Qualification")
        if p.registration_required:
            r = case.get("registration")
            checks.append(("Professional registration", PASS if r == "Yes" else FAIL if r == "No" else UNKNOWN,
                           {"Yes": "Registration available", "No": "The lender requires a professional registration"}
                           .get(r, "Registration not known; the lender requires one")))
        if p.min_gross_receipts is not None:
            v = case.get("gross_receipts")
            if unknown_answer(v) or num(v) is None:
                checks.append(("Gross receipts", UNKNOWN, f"Not captured (minimum {rupees(p.min_gross_receipts)} a year)"))
            else:
                ok = num(v) >= p.min_gross_receipts
                checks.append(("Gross receipts", PASS if ok else FAIL, f"{rupees(num(v))} a year "
                                                                      f"{'meets' if ok else 'is below'} the minimum "
                                                                      f"{rupees(p.min_gross_receipts)}"))
    if p.occupancy_allowed:
        _list_check(checks, "Occupancy", case.get("occupancy"), list(p.occupancy_allowed), "Property occupancy")
    if profile == "Salaried":
        if p.employer_categories:
            _list_check(checks, "Employer category", case.get("employer_category"), p.employer_categories,
                        "Employer category")
        if p.approved_companies:
            emp = case.get("employer")
            if unknown_answer(emp):
                checks.append(("Approved company", UNKNOWN, "Employer not captured; the lender has an approved company list"))
            else:
                from app.rag import company_names       # "Infosys Ltd" is "INFOSYS LIMITED" (TOOLS_AUDIT.md 3)
                ok = company_names.key(emp) in {company_names.key(c) for c in p.approved_companies}
                checks.append(("Approved company", PASS if ok else FAIL,
                               "Employer is on the lender's approved company list" if ok
                               else "Employer is not on the lender's approved company list"))
        _company_list_check(checks, p, case)
        if p.min_salary_by_category:
            cat = case.get("employer_category")
            need = next((v for k, v in p.min_salary_by_category.items() if not unknown_answer(cat) and _norm(k) == _norm(cat)),
                        None)
            inc = num(case.get("net_salary"))
            if unknown_answer(cat) or inc is None:
                checks.append(("Salary for employer category", UNKNOWN, "Employer category or take-home salary not captured"))
            elif need is not None:
                ok = inc >= need
                checks.append(("Salary for employer category", PASS if ok else FAIL,
                               f"{rupees(inc)} {'meets' if ok else 'is below'} the minimum {rupees(need)} for {cat}"))
    for criterion, key, allowed, what in (("Lending-app loan transfer", "bt_app_loan", p.bt_app_loans, "a lending-app loan"),
                                          ("Credit card transfer", "bt_credit_card", p.bt_credit_card,
                                           "credit card balances or EMIs")):
        if allowed is None:
            continue
        v = case.get(key)
        if unknown_answer(v):
            checks.append((criterion, UNKNOWN, f"Not known whether {what} is to be transferred"))
        elif _norm(v) in ("no", "none"):
            checks.append((criterion, PASS, f"No {what} to transfer"))
        else:
            checks.append((criterion, PASS if allowed else FAIL,
                           f"The lender {'takes over' if allowed else 'does not take over'} {what}"))
    return checks


# ------------------------------------------------------------------ the four business loans (NEW_LOAN_TYPES=on)
def _business_rules(p: Program) -> bool:
    return any(x is not None for x in (p.min_dscr, p.min_promoter_share, p.max_ltv_by_condition,
                                       p.max_asset_age_at_maturity, p.cgtmse_accepted, p.udyam_classes))


def business_checks(p: Program, case: dict) -> List[tuple]:
    """The lender's rules for Project Finance, Machinery, Medical Equipment and MSME loans, against the figures the
    code works out (business_figures.rule_inputs). Only a rule the lender has is checked; a figure the answers do not
    give is unknown, never a pass."""
    from app.rag import business_figures as bf
    from app.rag import business_intake as bi
    if not bi.applies(case) or not _business_rules(p):
        return []
    checks: List[tuple] = []
    x = bf.rule_inputs(case)
    if p.min_dscr is not None:
        if x["dscr"] is None:
            checks.append(("DSCR", UNKNOWN, f"DSCR not worked out: cash for repayment, the loan or existing EMIs not "
                                            f"given (minimum {p.min_dscr:g})"))
        else:
            ok = x["dscr"] >= p.min_dscr
            checks.append(("DSCR", PASS if ok else FAIL, f"{x['dscr']:.2f} {'meets' if ok else 'is below'} the minimum "
                                                         f"{p.min_dscr:g} (instalment at an illustrative rate)"))
    if p.min_promoter_share is not None:
        if x["own_share"] is None:
            checks.append(("Promoter contribution", UNKNOWN, f"Contribution or cost not given (minimum "
                                                             f"{_pct(p.min_promoter_share, True)})"))
        else:
            ok = x["own_share"] >= p.min_promoter_share - 1e-9
            checks.append(("Promoter contribution", PASS if ok else FAIL,
                           f"{_pct(x['own_share'], True)} of the cost {'meets' if ok else 'is below'} the minimum "
                           f"{_pct(p.min_promoter_share, True)}"))
    if p.max_ltv_by_condition:
        cond = x["condition"]
        limit = p.max_ltv_by_condition.get(cond) if cond else None
        if cond is None:
            checks.append(("LTV for the asset's condition", UNKNOWN, "Whether the asset is new, used or refurbished "
                                                                     "is not known"))
        elif limit is None:
            checks.append(("LTV for the asset's condition", UNKNOWN, f"The lender's LTV for {cond.lower()} assets is "
                                                                     f"not loaded"))
        elif x["ltv"] is None:
            checks.append(("LTV for the asset's condition", UNKNOWN, f"Asset value not given (maximum "
                                                                     f"{_pct(limit, True)} for {cond.lower()})"))
        else:
            ok = x["ltv"] <= limit + 1e-9
            checks.append(("LTV for the asset's condition", PASS if ok else FAIL,
                           f"{_pct(x['ltv'], True)} {'within' if ok else 'above'} the maximum {_pct(limit, True)} for "
                           f"{cond.lower()} assets"))
    if p.max_asset_age_at_maturity is not None and case.get("loan_type") == bi.MACHINERY:
        a = x["asset_age_at_end"]
        if a is None:
            checks.append(("Machine age at loan end", UNKNOWN, f"Manufacture year not given (maximum "
                                                               f"{p.max_asset_age_at_maturity:g} years)"))
        else:
            ok = a <= p.max_asset_age_at_maturity
            checks.append(("Machine age at loan end", PASS if ok else FAIL,
                           f"{a:g} years {'within' if ok else 'above'} the maximum {p.max_asset_age_at_maturity:g}"))
    if case.get("loan_type") == bi.MSME:
        if p.udyam_classes:
            _list_check(checks, "Udyam class", case.get("udyam_class"), list(p.udyam_classes), "Udyam class")
        if p.cgtmse_accepted is not None and case.get("collateral_free") == "Yes, without collateral":
            checks.append(("CGTMSE", PASS if p.cgtmse_accepted else DEV,
                           "The lender lends under CGTMSE cover; it applies for the cover" if p.cgtmse_accepted else
                           "The lender does not lend under CGTMSE cover: funding without collateral needs another "
                           "route with this lender"))
    return checks


PROJECT_APPRAISAL = ("Project appraisal: repayment is judged on the project's cash flows (DSCR), not on FOIR; the "
                     "lender appraises it")


def _project_appraisal(case: dict) -> bool:
    """A loan type eligibility has no income formula for (eligibility.NOT_COMPUTED), with the new questionnaire on."""
    from app.rag import category_flow
    from app.rag.eligibility import NOT_COMPUTED
    from app.services import question_templates
    return (category_flow.is_on() or question_templates.is_on()) and case.get("loan_type") in NOT_COMPUTED


def _self_construction_base(case: dict):
    """(value, how) for a self-construction Home Loan with the new questionnaire on: the plot's value plus the
    construction estimate, the usual base for a construction home loan. None when either is missing (never
    assumed) or for any other case."""
    from app.rag import category_flow
    from app.services import question_templates
    if not ((category_flow.is_on() or question_templates.is_on()) and case.get("loan_type") == "Home Loan"
            and case.get("hl_purpose") == "Self Construction"):
        return None
    plot, build = num(case.get("plot_value")), num(case.get("constr_cost"))
    if not plot or not build:
        return None
    return plot + build, f"plot value {rupees(plot)} + construction estimate {rupees(build)}"


def _ltv_limit(p: Program, req: float) -> Optional[float]:
    if p.ltv_slabs:
        for upto, ltv in p.ltv_slabs:
            if upto is None or req <= upto:
                return ltv
    return p.max_ltv


def evaluate(p: Program, case: dict, today: Optional[date] = None, checkpoint_rules: Optional[bool] = None) -> dict:
    """checkpoint_rules: also check the 21-point checklist rules (checkpoint_checks), the lender's FOIR income basis
    and counted obligations, and its LTV valuation basis. Default: LOAN_CHECKLIST=on. The checklist's shadow mode
    passes True to see what would change, without changing any result anyone sees."""
    today = today or date.today()
    checks: List[tuple] = []
    req = num(case.get("loan_amount"), 0) or 0
    on = context.mode() == context.ON           # the corrections below change results, so they wait for the flag
    cl_on = checkpoint_rules_on() if checkpoint_rules is None else checkpoint_rules

    if p.profiles:
        prof = case.get("profile")
        checks.append(("Profile", PASS if prof in p.profiles else FAIL,
                       f"{prof} accepted" if prof in p.profiles else f"Program is for {', '.join(p.profiles)} only"))

    if p.age_min is not None or p.age_max is not None:
        age, lo, hi = num(case.get("age")), p.age_min or 0, p.age_max or 200
        if age is None:
            checks.append(("Age", UNKNOWN, "Age not captured"))
        else:
            ok = lo <= age <= hi
            checks.append(("Age", PASS if ok else FAIL, f"Age {age:g} {'within' if ok else 'outside'} {lo:g}-{hi:g}"))

    if p.amount_min or p.amount_max:
        if on and not req:                      # no amount given is not a request for nothing
            checks.append(("Loan amount", UNKNOWN, "Loan amount not captured"))
        elif p.amount_min and req < p.amount_min:
            checks.append(("Loan amount", FAIL, f"{rupees(req)} is below the program minimum {rupees(p.amount_min)}"))
        elif p.amount_max and req > p.amount_max:
            checks.append(("Loan amount", FAIL, f"{rupees(req)} is above the program maximum {rupees(p.amount_max)}"))
        else:
            checks.append(("Loan amount", PASS, f"{rupees(req)} is within the program range"))

    if p.min_cibil:
        from app.rag.eligibility import NTC, cibil_reading
        score, kind = cibil_reading(case.get("cibil"))
        if kind == NTC:
            checks.append(("CIBIL", UNKNOWN, f"New to credit (no CIBIL score): assessed separately; program needs "
                                             f"{p.min_cibil}+ for a scored profile"))
        elif score is None:
            checks.append(("CIBIL", UNKNOWN, f"CIBIL not checked; program needs {p.min_cibil}+. Pull the report first"))
        elif score >= p.min_cibil:
            checks.append(("CIBIL", PASS, f"{score:g} meets {p.min_cibil}+"))
        elif p.cibil_deviation_floor and score >= p.cibil_deviation_floor:
            checks.append(("CIBIL", DEV, f"{score:g} is below {p.min_cibil}; allowed as a deviation down to {p.cibil_deviation_floor}"))
        else:
            checks.append(("CIBIL", FAIL, f"{score:g} is below the minimum {p.cibil_deviation_floor or p.min_cibil}"))

    _yes_no_check(checks, "Current overdue / DPD", case.get("overdue"), p.no_overdue, "Customer reports a current overdue")
    _yes_no_check(checks, "Settled / written-off", case.get("settled"), p.no_settled, "Customer reports a settled or written-off account")

    if p.min_monthly_income:
        inc, _ = monthly_income(case)
        if inc is None:
            checks.append(("Monthly income", UNKNOWN, f"Income not captured (minimum {rupees(p.min_monthly_income)})"))
        else:
            ok = inc >= p.min_monthly_income
            checks.append(("Monthly income", PASS if ok else FAIL,
                           f"{rupees(inc)} {'meets' if ok else 'is below'} the minimum {rupees(p.min_monthly_income)}"))

    if p.min_job_years:
        _min_check(checks, "Years in current job", num(case.get("current_job_years")), p.min_job_years, " yrs")
    if p.min_total_exp_years:
        _min_check(checks, "Total experience", num(case.get("total_exp_years")), p.min_total_exp_years, " yrs")
    if p.min_business_years:
        yrs = num(case.get("business_years"))
        _min_check(checks, "Business vintage", yrs if yrs is not None else num(case.get("practice_years")),
                   p.min_business_years, " yrs")
    if p.min_turnover:
        t = num(case.get("turnover")) or _latest(case.get("turnover_3y")) or num(case.get("gst_turnover_12m"))
        if t is None:
            checks.append(("Turnover", UNKNOWN, f"Turnover not captured (minimum {rupees(p.min_turnover)})"))
        else:
            ok = t >= p.min_turnover
            checks.append(("Turnover", PASS if ok else FAIL,
                           f"{rupees(t)} {'meets' if ok else 'is below'} the minimum {rupees(p.min_turnover)}"))

    if p.salary_modes:
        mode = case.get("salary_mode")
        if not mode:
            checks.append(("Salary mode", UNKNOWN, f"Not captured; program needs {', '.join(p.salary_modes)}"))
        else:
            ok = mode in p.salary_modes
            checks.append(("Salary mode", PASS if ok else FAIL,
                           f"{mode} {'accepted' if ok else 'not accepted'}; program needs {', '.join(p.salary_modes)}"))

    if p.max_unsecured_loans is not None:
        n = num(case.get("unsecured_running"))
        if n is None:
            checks.append(("Unsecured loans running", UNKNOWN, f"Not captured (maximum {p.max_unsecured_loans})"))
        else:
            checks.append(("Unsecured loans running", PASS if n <= p.max_unsecured_loans else FAIL,
                           f"{n:g} running; maximum {p.max_unsecured_loans}"))
    if p.max_enquiries_3m is not None:
        n = num(case.get("enquiries_3m"))
        six = None if unknown_answer(case.get("enquiries_6m")) else num(case.get("enquiries_6m"))
        if n is None and six is not None:       # the checklist asks 6 months: within the limit there, within it in 3
            checks.append(("Enquiries in 3 months", PASS if six <= p.max_enquiries_3m else UNKNOWN,
                           f"{six:g} enquiries in 6 months, so no more than that in 3; maximum {p.max_enquiries_3m}"
                           if six <= p.max_enquiries_3m else
                           f"{six:g} enquiries in 6 months: check how many were in the last 3 (maximum "
                           f"{p.max_enquiries_3m})"))
        elif n is None:
            checks.append(("Enquiries in 3 months", UNKNOWN, f"Not captured (maximum {p.max_enquiries_3m})"))
        else:
            checks.append(("Enquiries in 3 months", PASS if n <= p.max_enquiries_3m else FAIL,
                           f"{n:g} enquiries; maximum {p.max_enquiries_3m}"))
    if p.no_bounces:
        _yes_no_check(checks, "Bounces", case.get("bounce_overdue") or case.get("bounces_6m"), True,
                      "Customer reports EMI/cheque bounces")

    limit = _ltv_limit(p, req)
    if limit:
        if _self_construction_base(case):        # NEW_QUESTIONNAIRE: plot value + construction estimate
            base, how = _self_construction_base(case)
        elif cl_on and p.valuation_basis:        # the value the lender works LTV on (purchase, valuation, lower of)
            base, how = ltv_base(case, p.valuation_basis)
        else:
            base_key = next((k for k in LTV_BASE_KEYS if num(case.get(k))), None)
            base, how = (num(case.get(base_key)), "") if base_key else (None, "Property/asset value not captured")
        if base is None or not req:
            checks.append(("LTV", UNKNOWN, f"{how or 'Property/asset value not captured'} (maximum LTV {limit:.0%})"))
        else:
            ltv = req / base
            on_what = f" ({how})" if how else ""
            if ltv <= limit:
                checks.append(("LTV", PASS, f"{_pct(ltv, on)} of {rupees(base)}{on_what} is within the maximum "
                                            f"{_pct(limit, on)}"))
            else:
                checks.append(("LTV", FAIL, f"{_pct(ltv, on)} of {rupees(base)}{on_what} is above the maximum "
                                            f"{_pct(limit, on)}; loan up to {rupees(base * limit)} fits"))

    if p.legal_allowed:
        cat = LEGAL_ALIASES.get(case.get("legal_cat"), case.get("legal_cat"))
        if not cat or cat == "Do Not Know":
            checks.append(("Legal category", UNKNOWN, "Legal category not known; get the title documents checked"))
        elif cat in p.legal_allowed:
            checks.append(("Legal category", PASS, f"{cat} accepted"))
        elif cat in p.legal_case_to_case:
            checks.append(("Legal category", DEV, f"{cat} accepted case-to-case with a legal opinion"))
        else:
            checks.append(("Legal category", FAIL, f"{cat} not accepted (accepted: {', '.join(p.legal_allowed)})"))

    if p.rera_required_under_construction and case.get("possession") == "Under Construction":
        r = case.get("rera")
        checks.append(("RERA", PASS if r == "Yes" else FAIL if r == "No" else UNKNOWN,
                       {"Yes": "RERA registered", "No": "Under-construction property must be RERA registered"}
                       .get(r, "RERA status not known; mandatory for under-construction property")))

    _property_check(checks, p, case)
    _location_check(checks, p, case)
    if cl_on:
        checks += checkpoint_checks(p, case)
    checks += business_checks(p, case)

    if on and (monthly_income(case)[0] or 0) > MAX_PLAUSIBLE_MONTHLY_INCOME:
        checks.append(("Income check", UNKNOWN, f"{rupees(monthly_income(case)[0])} a month is unusually high; "
                                                "confirm it is monthly, not yearly"))

    fcase, basis = case, []                      # FOIR on the lender's income basis and counted obligations
    if cl_on:
        if p.foir_income_basis == "gross" and case.get("profile") == "Salaried" and num(case.get("gross_salary")):
            fcase = {**fcase, "net_salary": case["gross_salary"]}
            basis.append("on gross salary, as the lender works FOIR")
        if p.foir_obligations_counted and "card_dues" in [_norm(x) for x in p.foir_obligations_counted]:
            cd = case.get("card_dues")
            if unknown_answer(cd) or num(cd) is None:
                checks.append(("Credit card payments", UNKNOWN, "Credit card payments not known; the lender counts "
                                                                "them in FOIR, so they are not included here"))
            elif num(cd):
                fcase = {**fcase, "existing_emi": (num(fcase.get("existing_emi"), 0) or 0) + num(cd)}
                basis.append(f"including credit card payments of {rupees(num(cd))} a month")
    elig = indicative_eligibility(fcase, p.foir, p.roi, p.tenure_years)
    mx = elig["indicative_max_loan"]
    how = f" ({'; '.join(basis)})" if basis else ""
    if mx is None and _project_appraisal(case):
        checks.append(("Repayment capacity (FOIR)", UNKNOWN, PROJECT_APPRAISAL))
    elif mx is None:
        checks.append(("Repayment capacity (FOIR)", UNKNOWN, "Income not captured, so eligibility was not computed"))
    elif not req or mx >= req:
        checks.append(("Repayment capacity (FOIR)", PASS, f"Indicative maximum {rupees(mx)}{how} covers the request"))
    elif mx >= 0.8 * req:
        checks.append(("Repayment capacity (FOIR)", DEV, f"Indicative maximum {rupees(mx)}{how} is slightly below "
                                                         f"{rupees(req)}; reduce the amount or add a co-applicant"))
    else:
        checks.append(("Repayment capacity (FOIR)", FAIL, f"Indicative maximum {rupees(mx)}{how} is well below {rupees(req)}"))

    stale = get_settings().policy_stale_days
    if p.policy_last_verified is None:
        checks.append(("Policy freshness", WARN, "Policy verification date unknown; confirm with the RM"))
    elif (today - p.policy_last_verified).days > stale:
        checks.append(("Policy freshness", WARN, f"Policy last verified {p.policy_last_verified} "
                                                 f"(over {stale} days ago); confirm with the RM"))
    if p.sample:
        checks.append(("Sample data", WARN, "This is a fictitious sample lender; replace with a verified policy"))

    results = {r for _, r, _ in checks}
    status = ("Not Suitable" if FAIL in results else
              "Possible - Credit Check Required" if results & {DEV, UNKNOWN} else "Strong Match")
    out = {
        "program_id": p.id, "lender": p.lender, "program": p.name, "status": status,
        "checks": [{"criterion": c, "result": r, "detail": d} for c, r, d in checks],
        "max_loan": mx, "eligibility": elig, "sample": p.sample,
        "banker_rm": p.banker_rm, "mobile": p.mobile, "urban_money_code": p.urban_money_code,
        "policy_last_verified": str(p.policy_last_verified) if p.policy_last_verified else "Unknown",
        "source": p.source,
    }
    from app.intelligence import lender_status       # the status code beside "status" (KNOWLEDGE_GAPS_AUDIT.md)
    prop = property_text(case)                       # a property the rules never checked: their silence is no "yes"
    silent = [f"This lender's rules do not cover {prop} property; confirm it is accepted"] \
        if prop and PROPERTY_CHECK not in {c for c, _, _ in checks} else []
    out.update(lender_status.for_program(out, p.loan_type, today, silent))
    return out


def _rank_key(r):
    open_items = sum(c["result"] in (DEV, UNKNOWN) for c in r["checks"])
    fails = sum(c["result"] == FAIL for c in r["checks"])
    return STATUS_ORDER[r["status"]], fails, open_items, -(r["max_loan"] or 0)


def match(case: dict, today: Optional[date] = None) -> List[dict]:
    """Evaluate every structured program for the case's loan type, best first."""
    return sorted((evaluate(p, case, today) for p in programs_for(case.get("loan_type"))), key=_rank_key)
