"""The 21-point loan assessment checklist (LOAN_CHECKLIST_PROMPT.md, section 8): one result per checkpoint for a loan
case and one lender program, worked out by code, never by the model.

    met              the lender's rule is loaded and the customer's detail meets it
    deviation        outside the rule, inside a loaded deviation range: needs credit approval
    not_met          the lender's rule is loaded and the detail fails it
    needs_detail     a check is open because the customer's detail is missing (or answered "Do Not Know")
    rule_not_loaded  the app has no rule from this lender for it
    info             a lender term with nothing to compare (rate of interest, tenure)
    not_applicable   does not apply to this loan type or profile

The checklist reuses the rules engine (app/rag/rules.py evaluate): every check it makes is filed under one
checkpoint, so the checklist always agrees with the lender's status (a not_met checkpoint means Not Suitable, a
deviation or needs_detail means Conditional Match). Some checks run without a lender rule (a current overdue the
customer reports, FOIR on the app's assumed limit): their pass is never shown as "met" for the lender, but their
fail, deviation or open item is shown, because it changes the status. Checkpoints the rules engine does not check yet
(ownership proof, facility type, insurance, constitution ...) are rule_not_loaded until their lender rules exist
(Stage 2).
"""
import re
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, List, Optional

from app.rag import rules
from app.rag.policies import Program
from app.rag.rules import DEV, FAIL, PASS, UNKNOWN, WARN

MET, DEVIATION, NOT_MET, NEEDS_DETAIL, RULE_NOT_LOADED, INFO, NOT_APPLICABLE = (
    "met", "deviation", "not_met", "needs_detail", "rule_not_loaded", "info", "not_applicable")
RESULTS = (MET, DEVIATION, NOT_MET, NEEDS_DETAIL, RULE_NOT_LOADED, INFO, NOT_APPLICABLE)
LABELS = {MET: "Met", DEVIATION: "Needs credit approval", NOT_MET: "Not met", NEEDS_DETAIL: "Detail needed",
          RULE_NOT_LOADED: "Lender rule not loaded", INFO: "Lender term", NOT_APPLICABLE: "Not applicable"}
COMMON, SALARIED, SELF_EMPLOYED, SECURED, PERSONAL = "Common", "Salaried", "Self-employed", "Secured loans", "Personal loans"
SELF = ("Self-Employed Professional", "Self-Employed Business")
CAR = ("Car Loan", "New Car", "Used Car")
# secured by property (checkpoint 18 and 19), and secured by the financed asset (19 only)
PROPERTY_LOANS = ("Home Loan", "LAP", "LRD", "Construction Finance", "Other")
ASSET_LOANS = ("Machinery Loan", "Commercial Vehicle", "Construction Equipment") + CAR + \
    ("Medical Equipment Loan", "Project Finance")            # the business intakes (NEW_LOAN_TYPES=on)
FACILITY_LOANS = ("Business Loan", "Working Capital", "LAP", "Machinery Loan", "MSME Loan", "Project Finance")


def _profile(case) -> str:
    return case.get("profile") or ""


def _property_secured(case) -> bool:
    lt = case.get("loan_type")
    return (lt in PROPERTY_LOANS or (lt == "Working Capital" and case.get("collateral") == "Yes")
            or (lt == "Education Loan" and case.get("edu_secured") == "Secured"))


@dataclass(frozen=True)
class Checkpoint:
    id: int
    name: str
    group: str
    applies: Callable[[dict], bool]
    customer_keys: tuple          # case keys that hold the customer's side (existing and planned keys)
    lender_fields: tuple          # Program fields that hold the lender's side
    ask: str                      # what to ask the customer when a detail is needed


CHECKPOINTS: List[Checkpoint] = [
    Checkpoint(1, "Customer profile", COMMON, lambda c: True, ("profile",), ("profiles",),
               "Ask whether the customer is salaried, a self-employed professional or a self-employed business owner"),
    Checkpoint(2, "Age", COMMON, lambda c: True, ("age", "tenure_months"), ("age_min", "age_max", "age_max_at_maturity"),
               "Ask the customer's age and the loan tenure wanted (for the age at maturity)"),
    Checkpoint(3, "Loan type", COMMON, lambda c: True,
               ("loan_type", "loan_amount", "hl_purpose", "other_kind", "end_use", "wc_limit"),
               ("loan_type", "amount_min", "amount_max"), "Ask the loan type and the amount needed"),
    Checkpoint(4, "Location and PIN code", COMMON, lambda c: True,
               ("pin", "prop_pin", "biz_pin", "office_pin", "install_pin", "project_pin", "property_location"),
               ("locations_allowed", "locations_excluded", "pins_allowed", "pins_excluded", "location_applies_to"),
               "Ask the PIN codes of the residence, the workplace or business, and the property"),
    Checkpoint(5, "Ownership proof", COMMON, lambda c: True,
               ("ownership_proof", "prop_owner", "owns_premises", "property_owner", "land_owned"),
               ("ownership_proof_required", "ownership_docs_accepted", "ownership_proof_waivable"),
               "Ask which ownership proofs the customer has: residence, business premises, the financed asset"),
    Checkpoint(6, "CIBIL criteria", COMMON, lambda c: True,
               ("cibil", "overdue", "settled", "overdue_6m", "max_dpd_6m", "enquiries_6m", "enquiries_3m",
                "bounces_6m", "bounce_overdue", "cmr"),
               ("min_cibil", "cibil_deviation_floor", "no_overdue", "no_settled", "max_enquiries_3m", "no_bounces",
                "overdue_6m_max_count", "overdue_max_dpd", "enquiries_6m_max"),
               "Ask for the latest credit report: score, overdues and highest DPD in 6 months, enquiries, settled accounts"),
    Checkpoint(7, "EMIs and obligations (FOIR)", COMMON, lambda c: True,
               ("existing_emi", "card_dues", "net_salary", "gross_salary", "unsecured_running", "bl_running",
                "itr_income", "biz_income", "income_amt", "coapp_income", "monthly_rent"),
               ("foir", "max_unsecured_loans", "min_monthly_income", "foir_income_basis", "foir_obligations_counted",
                "min_dscr"),
               "Ask the monthly income and every EMI and credit card payment the customer pays"),
    Checkpoint(8, "Financial eligibility (assessment method)", COMMON, lambda c: True,
               ("income_method", "itr_income", "turnover", "turnover_3y", "gst_turnover_12m", "abb", "credits_12m"),
               ("min_turnover", "assessment_methods", "min_promoter_share"), "Ask how the income will be shown: ITR, bank statements or GST returns"),
    Checkpoint(9, "Facility type", COMMON, lambda c: c.get("loan_type") in FACILITY_LOANS,
               ("facility", "existing_ccod", "msme_facility"), ("facility_types", "cgtmse_accepted"), "Ask whether a term loan, cash credit or overdraft is needed"),
    Checkpoint(10, "Interest rate", COMMON, lambda c: True, (), ("roi", "roi_min", "roi_max"), ""),
    Checkpoint(11, "Tenure", COMMON, lambda c: True, ("tenure_months",), ("tenure_years", "tenure_min_months", "tenure_max_months", "renewal_months"),
               "Ask the loan tenure the customer wants"),
    Checkpoint(12, "Insurance", COMMON, lambda c: True, (),
               ("insurance", "insurance_premium", "insurance_collection"), ""),
    Checkpoint(13, "Employment history", SALARIED, lambda c: _profile(c) == "Salaried",
               ("current_job_years", "total_exp_years", "salary_credits"), ("min_job_years", "min_total_exp_years", "min_salary_credits"),
               "Ask the years with the current employer, the total experience and the months of salary credits"),
    Checkpoint(14, "Salary payment mode", SALARIED, lambda c: _profile(c) == "Salaried", ("salary_mode",),
               ("salary_modes", "salary_mode_proof"), "Ask how the salary is paid: cash, IMPS, RTGS, NEFT or cheque"),
    Checkpoint(15, "Business history", SELF_EMPLOYED, lambda c: _profile(c) in SELF,
               ("business_years", "practice_years", "udyam_class"), ("min_business_years", "udyam_classes"),
               "Ask how many years the business or practice has been running"),
    Checkpoint(16, "Business constitution", SELF_EMPLOYED, lambda c: _profile(c) in SELF, ("constitution",), ("constitutions_allowed",),
               "Ask the business structure: proprietorship, partnership, LLP or private limited"),
    Checkpoint(17, "Professional qualifications and receipts", SELF_EMPLOYED,
               lambda c: _profile(c) == "Self-Employed Professional",
               ("profession", "qualification", "registration", "gross_receipts"),
               ("qualifications_accepted", "registration_required", "min_gross_receipts"),
               "Ask the degree, the professional registration and the yearly gross receipts"),
    Checkpoint(18, "Property type", SECURED, _property_secured,
               ("prop_type", "prop_use", "occupancy", "legal_cat", "possession", "rera"),
               ("property_types_allowed", "property_types_excluded", "legal_allowed", "legal_case_to_case",
                "rera_required_under_construction", "occupancy_allowed"),
               "Ask the property type, whether it is self-occupied, rented or vacant, and its legal category"),
    Checkpoint(19, "Loan-to-value (LTV)", SECURED,
               lambda c: _property_secured(c) or c.get("loan_type") in ASSET_LOANS,
               ("agreement_value", "market_value", "collateral_value", "onroad", "veh_cost", "equip_cost",
                "invoice_amt", "own_contribution", "valuation", "quotation_total", "project_cost"),
               ("max_ltv", "ltv_slabs", "valuation_basis", "max_ltv_by_condition", "max_asset_age_at_maturity"),
               "Ask the purchase price or the market value of the property or asset"),
    Checkpoint(20, "Employer category and salary", PERSONAL, lambda c: c.get("loan_type") == "Personal Loan",
               ("employer_category", "employer", "net_salary"),
               ("min_monthly_income", "employer_categories", "approved_companies", "min_salary_by_category"),
               "Ask the employer's category (listed, unlisted, MNC, government) and the take-home salary"),
    Checkpoint(21, "Balance transfer (BT)", PERSONAL, lambda c: c.get("loan_type") == "Personal Loan",
               ("bt_app_loan", "bt_credit_card", "existing_pl", "pl_outstanding"),
               ("bt_app_loans", "bt_credit_card", "bt_conditions"),
               "Ask whether a lending-app loan or a credit card balance is to be transferred"),
]
BY_ID: Dict[int, Checkpoint] = {c.id: c for c in CHECKPOINTS}

# Where each rules-engine check belongs. "Monthly income" is checkpoint 20 for a personal loan, else 7.
CRITERION_CHECKPOINT = {
    "Profile": 1, "Age": 2, "Loan amount": 3, rules.LOCATION_CHECK: 4,
    "CIBIL": 6, "Current overdue / DPD": 6, "Settled / written-off": 6, "Enquiries in 3 months": 6, "Bounces": 6,
    "Monthly income": 7, "Repayment capacity (FOIR)": 7, "Unsecured loans running": 7, "Income check": 7,
    "Turnover": 8, "Years in current job": 13, "Total experience": 13, "Salary mode": 14, "Business vintage": 15,
    rules.PROPERTY_CHECK: 18, "Legal category": 18, "RERA": 18, "LTV": 19,
    # rules.checkpoint_checks (LOAN_CHECKLIST=on)
    "Age at maturity": 2, "PIN code": 4, "Ownership proof": 5, "Overdues in 6 months": 6,
    "Highest DPD in 6 months": 6, "Enquiries in 6 months": 6, "Credit card payments": 7, "Assessment method": 8,
    "Facility type": 9, "Tenure": 11, "Salary credits": 13, "Constitution": 16, "Qualification": 17,
    "Professional registration": 17, "Gross receipts": 17, "Occupancy": 18, "Employer category": 20,
    "Approved company": 20, "Company list": 20, "Salary for employer category": 20, "Lending-app loan transfer": 21,
    "Credit card transfer": 21,
    # rules.business_checks (NEW_LOAN_TYPES=on)
    "DSCR": 7, "Promoter contribution": 8, "CGTMSE": 9, "Udyam class": 15, "LTV for the asset's condition": 19,
    "Machine age at loan end": 19,
}
NOTES = ("Policy freshness", "Sample data")          # about the program as a whole, not a checkpoint


@dataclass
class CheckResult:
    id: int
    name: str
    group: str
    result: str
    reason: str = ""
    customer: Dict[str, object] = field(default_factory=dict)
    lender: Dict[str, object] = field(default_factory=dict)
    ask: str = ""
    checks: List[dict] = field(default_factory=list)      # the rules-engine checks behind it

    @property
    def label(self) -> str:
        return LABELS[self.result]

    def to_dict(self) -> dict:
        return {**asdict(self), "label": self.label}


def _backed(criterion: str, p: Program) -> bool:
    """Whether a check's pass reflects a rule this lender has (some checks run without one)."""
    if criterion == "Current overdue / DPD":
        return p.no_overdue
    if criterion == "Settled / written-off":
        return p.no_settled
    if criterion == "Repayment capacity (FOIR)":
        return p.foir is not None
    if criterion == "Income check":
        return False
    return True


def _lender_side(cp: Checkpoint, p: Program) -> Dict[str, object]:
    """The lender's loaded values for this checkpoint. A field left at its default says nothing; a value set on
    purpose is shown, even False ("does not take over lending-app loans")."""
    out = {}
    for f in cp.lender_fields:
        if f == "loan_type":
            out[f] = p.loan_type
            continue
        v = getattr(p, f, None)
        if v is None or v == Program.model_fields[f].get_default(call_default_factory=True):
            continue
        out[f] = v
    return out


def _terms(cp_id: int, p: Program) -> str:
    """A lender term with nothing to compare (checkpoints 10-12), as a sentence; "" when none is loaded."""
    if cp_id == 10:
        if p.roi_min is not None and p.roi_max is not None:
            return f"Rate of interest {p.roi_min:g}% to {p.roi_max:g}% a year"
        if p.roi is not None:
            return f"Rate of interest {p.roi:g}% a year"
    if cp_id == 11:
        bits = []
        if p.tenure_min_months is not None or p.tenure_max_months is not None:
            bits.append(f"tenure {p.tenure_min_months or 0}-{p.tenure_max_months or '?'} months")
        elif p.tenure_years is not None:
            bits.append(f"tenure up to {p.tenure_years:g} years")
        if p.renewal_months is not None:
            bits.append(f"CC / OD renewal every {p.renewal_months} months")
        s = "; ".join(bits)
        return s[:1].upper() + s[1:]
    if cp_id == 12 and p.insurance:
        s = {"compulsory": "Insurance is compulsory", "optional": "Insurance is optional",
             "none": "No insurance required"}[p.insurance]
        extra = "; ".join(x for x in (p.insurance_premium and f"premium {p.insurance_premium}",
                                      p.insurance_collection and f"collected {p.insurance_collection}") if x)
        return s + (f" ({extra})" if extra else "")
    return ""


def _customer_side(cp: Checkpoint, case: dict) -> Dict[str, object]:
    return {k: case[k] for k in cp.customer_keys if case.get(k) not in (None, "")}


def _combine(checks: List[dict]) -> Optional[str]:
    results = {c["result"] for c in checks}
    if FAIL in results:
        return NOT_MET
    if DEV in results:
        return DEVIATION
    if UNKNOWN in results:
        return NEEDS_DETAIL
    if any(c["result"] == PASS and c["backed"] for c in checks):
        return MET
    return None


def evaluate_checklist(case: dict, program: Program, rules_result: Optional[dict] = None, today=None,
                       checkpoint_rules: Optional[bool] = None) -> List[CheckResult]:
    """All 21 checkpoints for one case and one lender program, in order. rules_result: the program's
    rules.evaluate() result when the caller already has it (it is computed here otherwise, with checkpoint_rules as
    rules.evaluate takes it)."""
    r = rules_result if rules_result is not None else rules.evaluate(program, case, today, checkpoint_rules)
    by_cp: Dict[int, List[dict]] = {}
    for c in r["checks"]:
        name = c["criterion"]
        if name in NOTES:
            continue
        cp_id = CRITERION_CHECKPOINT.get(name)
        if cp_id is None:
            raise KeyError(f"rules check {name!r} is not filed under a checkpoint (app/rag/checklist.py)")
        if name == "Monthly income" and case.get("loan_type") == "Personal Loan":
            cp_id = 20
        by_cp.setdefault(cp_id, []).append({**c, "backed": _backed(name, program)})

    out: List[CheckResult] = []
    for cp in CHECKPOINTS:
        checks = by_cp.get(cp.id, [])
        blocking = any(c["result"] in (FAIL, DEV, UNKNOWN) for c in checks)
        res = CheckResult(cp.id, cp.name, cp.group, NOT_APPLICABLE, customer=_customer_side(cp, case),
                          lender=_lender_side(cp, program),
                          checks=[{k: v for k, v in c.items()} for c in checks])
        # a check that changes the lender's status is always shown, even on a checkpoint that would not apply
        if not cp.applies(case) and not blocking:
            out.append(res)
            continue
        combined = _combine(checks)
        if cp.id == 7 and any(c["detail"] == rules.PROJECT_APPRAISAL for c in checks) and \
                all(c["detail"] == rules.PROJECT_APPRAISAL for c in checks if c["result"] != PASS):
            combined, res.reason = INFO, rules.PROJECT_APPRAISAL      # not a detail to ask: a different method
        elif cp.id == 3:                              # the program is for this loan type by construction
            combined = combined or MET
            res.reason = "; ".join([f"Lender offers {program.loan_type}"] + [c["detail"] for c in checks])
        elif combined is not None:
            res.reason = "; ".join(c["detail"] for c in checks if c["result"] != PASS or c["backed"])
            if cp.id == 11 and _terms(11, program):
                res.reason += f"; {_terms(11, program)} (lender's loaded rule)"
        elif _terms(cp.id, program):
            combined, res.reason = INFO, f"{_terms(cp.id, program)} (lender's loaded rule)"
        else:
            combined = RULE_NOT_LOADED
            res.reason = "No rule from this lender for this checkpoint is loaded in the app"
        res.result = combined
        if combined == NEEDS_DETAIL:
            res.ask = cp.ask
        out.append(res)
    return out


def summary(results: List[CheckResult]) -> Dict[str, int]:
    counts = {k: 0 for k in RESULTS}
    for r in results:
        counts[r.result] += 1
    counts["applicable"] = len(results) - counts[NOT_APPLICABLE]
    return counts


def agrees(status: str, results: List[CheckResult]) -> bool:
    """The checklist and the rules engine's status say the same thing."""
    kinds = {r.result for r in results}
    if status == "Not Suitable":
        return NOT_MET in kinds
    if status == "Possible - Credit Check Required":
        return NOT_MET not in kinds and bool(kinds & {DEVIATION, NEEDS_DETAIL})
    if status == "Strong Match":
        return not kinds & {NOT_MET, DEVIATION, NEEDS_DETAIL}
    return True


# ------------------------------------------------------------------ what the Checklist tab and chat show (Stage 4)
LENDER_LABELS = {
    "profiles": "Profiles", "age_min": "Minimum age", "age_max": "Maximum age",
    "age_max_at_maturity": "Maximum age at maturity", "loan_type": "Loan type", "amount_min": "Minimum loan",
    "amount_max": "Maximum loan", "locations_allowed": "Locations", "locations_excluded": "Locations excluded",
    "pins_allowed": "PIN codes", "pins_excluded": "PIN codes excluded", "location_applies_to": "PIN rule applies to",
    "ownership_proof_required": "Ownership proof required", "ownership_docs_accepted": "Ownership documents",
    "ownership_proof_waivable": "Without proof: case to case", "min_cibil": "Minimum CIBIL",
    "cibil_deviation_floor": "CIBIL deviation down to", "no_overdue": "No current overdue",
    "no_settled": "No settled accounts", "max_enquiries_3m": "Enquiries in 3 months (max)", "no_bounces": "No bounces",
    "overdue_6m_max_count": "Overdues in 6 months (max)", "overdue_max_dpd": "DPD per overdue (max days)",
    "enquiries_6m_max": "Enquiries in 6 months (max)", "foir": "Maximum FOIR", "max_unsecured_loans": "Unsecured loans (max)",
    "min_monthly_income": "Minimum monthly income", "foir_income_basis": "FOIR on income",
    "foir_obligations_counted": "Obligations counted in FOIR", "min_turnover": "Minimum turnover",
    "assessment_methods": "Assessment methods", "facility_types": "Facilities", "roi": "Rate of interest",
    "roi_min": "Rate from", "roi_max": "Rate up to", "tenure_years": "Tenure (years)",
    "tenure_min_months": "Minimum tenure (months)", "tenure_max_months": "Maximum tenure (months)",
    "renewal_months": "CC / OD renewal (months)", "insurance": "Insurance", "insurance_premium": "Premium",
    "insurance_collection": "Collected", "min_job_years": "Years in job (min)", "min_total_exp_years": "Experience (min years)",
    "min_salary_credits": "Salary credits (min months)", "salary_modes": "Salary modes", "salary_mode_proof": "Proof per mode",
    "min_business_years": "Business vintage (min years)", "constitutions_allowed": "Constitutions",
    "qualifications_accepted": "Qualifications", "registration_required": "Registration required",
    "min_gross_receipts": "Gross receipts (min, yearly)", "property_types_allowed": "Property types",
    "property_types_excluded": "Property types excluded", "legal_allowed": "Legal categories",
    "legal_case_to_case": "Legal: case to case", "rera_required_under_construction": "RERA if under construction",
    "occupancy_allowed": "Occupancy", "max_ltv": "Maximum LTV", "ltv_slabs": "LTV slabs", "valuation_basis": "LTV on",
    "employer_categories": "Employer categories", "approved_companies": "Approved companies",
    "min_salary_by_category": "Minimum salary by category", "bt_app_loans": "Takes over lending-app loans",
    "bt_credit_card": "Takes over card balances", "bt_conditions": "BT conditions",
}
_MONEY_FIELDS = {"amount_min", "amount_max", "min_monthly_income", "min_turnover", "min_gross_receipts"}


def _fmt(field: str, v) -> str:
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, dict):
        return ", ".join(f"{k}: {rules.rupees(x) if isinstance(x, (int, float)) else x}" for k, x in v.items())
    if isinstance(v, list):
        if field == "ltv_slabs":
            return ", ".join(f"{'above' if up is None else 'up to ' + rules.rupees(up)}: {ltv:.0%}" for up, ltv in v)
        return ", ".join(str(x) for x in v)
    if field in _MONEY_FIELDS:
        return rules.rupees(v)
    if field in ("foir", "max_ltv"):
        return f"{v:.0%}"
    if field in ("roi", "roi_min", "roi_max"):
        return f"{v:g}%"
    if field == "valuation_basis":
        return {"purchase": "purchase price", "valuation": "valuation", "lower_of": "lower of price and valuation"}[v]
    return f"{v:g}" if isinstance(v, float) else str(v)


def _shown(r: CheckResult) -> dict:
    from app.rag.questionnaire import label_of
    d = r.to_dict()
    d["customer"] = {label_of(k): str(v) for k, v in r.customer.items()}
    d["lender"] = {LENDER_LABELS.get(k, k.replace("_", " ").capitalize()): _fmt(k, v) for k, v in r.lender.items()}
    d.pop("checks", None)
    return d


def view(case: dict) -> dict:
    """Everything the Checklist tab shows for a case sheet: the checkpoints that apply with the customer's answers,
    each matched lender's 21 results (in the recommendation's order), and the details still to ask, most lenders
    first. Worked out by code, never by the model."""
    from app.intelligence import preference
    from app.rag import questionnaire as qn
    from app.rag.policies import programs_for
    from app.rag.state import status_label
    case = qn.prune_case(case or {})
    ready = bool(case.get("loan_type")) and qn.enough_info(case)[0]
    programs = programs_for(case.get("loan_type")) if case.get("loan_type") else []
    matches = preference.for_programs(rules.match(case), case)[0] if programs else []
    lenders, asks = [], {}
    for row in for_matches(case, matches, programs):
        for r in row["checkpoints"]:
            # a lender already ruled out is not a reason to ask the customer anything more
            if r.result == NEEDS_DETAIL and row["status"] != "Not Suitable":
                a = asks.setdefault(r.id, {"id": r.id, "name": r.name, "ask": r.ask, "lenders": []})
                a["lenders"].append(row["lender"])
        lenders.append({"program_id": row["program_id"], "lender": row["lender"], "program": row["program"],
                        "status": row["status"], "status_label": status_label(row["status"]),
                        "summary": row["summary"], "checkpoints": [_shown(r) for r in row["checkpoints"]]})
    from app.rag.questionnaire import label_of
    applicable = [{"id": cp.id, "name": cp.name, "group": cp.group,
                   "customer": {label_of(k): str(case[k]) for k in cp.customer_keys if case.get(k) not in (None, "")}}
                  for cp in CHECKPOINTS if cp.applies(case)]
    return {"enabled": True, "ready": ready, "loan_type": case.get("loan_type") or "", "checkpoints": applicable,
            "lenders": lenders, "asks": sorted(asks.values(), key=lambda a: (-len(a["lenders"]), a["id"])),
            "note": "Indicative only. Not a sanction. The lender makes the final decision."}


# ------------------------------------------------------------------ Admin: what the loaded rules cover (Stage 6)
COVERED, MISSING = "covered", "missing"
# Fields that only qualify another rule of the same checkpoint: on their own the partner's checklist shows "rule not
# loaded", so coverage does not count them either.
MODIFIER_FIELDS = {"salary_mode_proof", "ownership_docs_accepted", "ownership_proof_waivable", "location_applies_to",
                   "cibil_deviation_floor", "valuation_basis", "insurance_premium", "insurance_collection"}
_PROFILES = ("Salaried", "Self-Employed Professional", "Self-Employed Business")


def _has(v) -> bool:
    return v not in (None, False, "", [], {}, ())


def _age_days(verified, today) -> Optional[int]:
    from datetime import date
    if not verified:
        return None
    try:
        d = verified if isinstance(verified, date) else date.fromisoformat(str(verified)[:10])
    except ValueError:
        return None
    return (today - d).days


def coverage(today=None) -> dict:
    """Lender x loan type x checkpoint: which of the 21 checkpoints each loaded program's rules cover, with the
    program's source and when it was last verified. The data team's to-do list: a "missing" cell is a checkpoint
    that applies to the loan type and that the lender has no rule for (shown to partners as "rule not loaded")."""
    from datetime import date
    from app.rag.policies import load_programs
    today = today or date.today()
    programs = []
    for p in load_programs():
        cells, fields = {}, {}
        for cp in CHECKPOINTS:
            if not any(cp.applies({"loan_type": p.loan_type, "profile": prof}) for prof in _PROFILES):
                continue
            set_fields = [f for f in cp.lender_fields if f != "loan_type" and _has(getattr(p, f, None))]
            covered = any(f not in MODIFIER_FIELDS for f in set_fields) or cp.id == 3   # 3: the program's loan type
            cells[cp.id] = COVERED if covered else MISSING
            if set_fields:
                fields[cp.id] = [LENDER_LABELS.get(f, f) for f in set_fields]
        verified = getattr(p, "policy_last_verified", None)
        programs.append({"program_id": p.id, "lender": p.lender, "loan_type": p.loan_type, "program": p.name,
                         "source": str(getattr(p, "source", "") or ""), "verified": str(verified or ""),
                         "age_days": _age_days(verified, today), "cells": cells, "fields": fields,
                         "covered": sum(v == COVERED for v in cells.values()), "applicable": len(cells)})
    programs.sort(key=lambda x: (x["loan_type"], x["lender"], x["program"]))
    totals = {cp.id: {"covered": sum(x["cells"].get(cp.id) == COVERED for x in programs),
                      "missing": sum(x["cells"].get(cp.id) == MISSING for x in programs)} for cp in CHECKPOINTS}
    return {"checkpoints": [{"id": cp.id, "name": cp.name, "group": cp.group} for cp in CHECKPOINTS],
            "programs": programs, "totals": totals}


def coverage_csv(data: dict) -> str:
    """The coverage matrix as CSV: one line per program, one column per checkpoint (covered / missing / blank)."""
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Loan type", "Lender", "Program", "Source", "Last verified", "Covered", "Applicable",
                *[f"{c['id']}. {c['name']}" for c in data["checkpoints"]]])
    for x in data["programs"]:
        w.writerow([x["loan_type"], x["lender"], x["program"], x["source"], x["verified"], x["covered"], x["applicable"],
                    *[x["cells"].get(c["id"], "") for c in data["checkpoints"]]])
    return buf.getvalue()


def sheet_of(loan_case) -> dict:
    """A loan case typed in the chat (app/services/loan_cases.LoanCase) as a case sheet, through the questionnaire's
    checks, as "Copy to case sheet" reads it (nothing is stored)."""
    from app.rag import case_sheet
    from app.rag.intake import merge_fields
    fields, _ = case_sheet.to_sheet(loan_case, {})
    return merge_fields({}, fields)[0]


def chat_case(case: Optional[dict], memory=None) -> dict:
    """The case a chat answer is about: the case sheet when it has a loan type, else the chat's active loan case."""
    if case and case.get("loan_type"):
        return case
    lc = getattr(memory, "case", None) if memory is not None else None
    return sheet_of(lc) if lc is not None else {}


_PENDING = re.compile(r"\b(?:what(?:'s| is| are)?\s+(?:still\s+)?(?:pending|left|missing|remaining)|still\s+(?:pending|"
                      r"needed|missing|required|to (?:ask|confirm))|details?\s+(?:to ask|needed|missing|pending)|"
                      r"pending\s+(?:details?|items?|points?|checkpoints?)|(?:kya|kaun sa)\s+(?:baaki|baki)|"
                      r"(?:baaki|baki)\s+kya)\b", re.I)


def pending_reply(question: str, case: Optional[dict]) -> Optional[str]:
    """"What is still pending?" about the chat's case, answered from the checklist (LOAN_CHECKLIST=on; no model, no
    search). None when it is not that question or there is no case."""
    from app.core.config import get_settings
    if get_settings().loan_checklist != "on" or not case or not case.get("loan_type") or not _PENDING.search(question or ""):
        return None
    v = view(case)
    if not v["lenders"]:
        return None
    from app.intelligence import instructions
    fmt = instructions.checklist_format(case.get("loan_type") or "", case.get("profile") or "")
    asks = sorted(v["asks"], key=lambda a: a["id"]) if fmt["order"] == "checkpoint" else v["asks"]
    lines = ["**Still to confirm for this case** (from the 21-point checklist):", ""]
    for a in asks:
        who = ", ".join(a["lenders"][:3]) + (f" and {len(a['lenders']) - 3} more" if len(a["lenders"]) > 3 else "")
        lines.append(f"- {a['ask']}" if fmt["detail"] == "compact"
                     else f"- **{a['id']}. {a['name']}**: {a['ask']} (needed by {who})")
    if not v["asks"]:
        lines.append("- Nothing: every checkpoint the matched lenders' loaded rules check is answered.")
    top = v["lenders"][0]
    s = top["summary"]
    lines += ["", f"For **{top['lender']}** ({top['status_label']}): {s['met']} of {s['applicable']} checkpoints met"
                  + (f", {s['not_met']} not met" if s["not_met"] else "")
                  + (f", {s['deviation']} need credit approval" if s["deviation"] else "")
                  + (f", {s['rule_not_loaded']} with no rule loaded" if s["rule_not_loaded"] else "") + ".",
              "Open the **Checklist** tab beside the chat to see every checkpoint for each lender.", "",
              f"_{v['note']}_"]
    return "\n".join(lines)


def for_matches(case: dict, matches: List[dict], programs: List[Program], checkpoint_rules: Optional[bool] = None) -> List[dict]:
    """The checklist of every matched program (rules.match results). checkpoint_rules=True with LOAN_CHECKLIST not
    "on" (shadow mode): each program is checked again with the checklist rules, and "status_if_on" says what its
    status would be, without changing the match the partner sees."""
    by_id = {p.id: p for p in programs}
    recheck = checkpoint_rules is True and not rules.checkpoint_rules_on()
    out = []
    for m in matches:
        p = by_id.get(m["program_id"])
        if p is None:
            continue
        r = rules.evaluate(p, case, checkpoint_rules=True) if recheck else m
        res = evaluate_checklist(case, p, r)
        out.append({"program_id": p.id, "lender": p.lender, "program": p.name, "status": m["status"],
                    "status_if_on": r["status"], "summary": summary(res), "agrees": agrees(r["status"], res),
                    "checkpoints": res})
    return out
