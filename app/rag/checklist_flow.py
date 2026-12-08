"""The New Chat question flow built on the 21 loan checkpoints (LOAN_CHECKLIST=on; LOAN_CHECKLIST_PROMPT.md section
3a, wording approved in LOAN_CHECKLIST_AUDIT.md section 6b).

Not a second questionnaire: today's applicable questions (app/rag/questionnaire.py) are the base. This module drops
the ones no checkpoint uses, adds the checkpoint questions a loan type lacks, gives each question its checkpoint
heading ("6 of 21 · CIBIL criteria") and orders them by checkpoint. Keys stay the same, so the rules engine, case
memory, the case sheet and saved chats keep working whichever way the switch is set. Car loans keep their
flowchart-ordered intake (decision 2); only the missing checkpoint questions are added at its end.

Numbers that partners often do not know (overdues and DPD in 6 months, enquiries, card payments, salary credits)
take "Do Not Know" as an answer: it is stored as "Do Not Know", never as 0, and a lender rule on it stays open.
"""
from typing import Dict, List

from app.core.config import get_settings
from app.rag import car_intake
from app.rag import checklist as cl
from app.rag.question_spec import Q, YND

DO_NOT_KNOW = "Do Not Know"
SELF = ("Self-Employed Professional", "Self-Employed Business")

# Questions no checkpoint uses (decision 1), the customer's name and mobile (decision 4), and two questions the
# checkpoint questions replace: bounces in 6 months (asked with overdues, reduction 5) and enquiries in 3 months
# (asked for 6 months, reduction 4).
DROPPED = {
    "urgency", "builder", "designation", "salary_bank", "business_nature", "mortgage_prop", "biz_name", "biz_does",
    "main_bank", "ccod_bank", "specialization", "brand", "model", "supplier", "supplier_loc", "machine_use",
    "veh_model", "dealer_loc", "veh_use", "manufacturer", "course_duration", "prev_qualification", "coapplicant",
    "tenant", "rent_bank", "developer", "project_name", "cip_property",
    "name", "mobile", "bounces_6m", "enquiries_3m",
}

# The checkpoint each kept question is asked under (LOAN_CHECKLIST_AUDIT.md section 7). Loan type is asked first.
KEY_CHECKPOINT: Dict[str, int] = {
    "profile": 1,
    "age": 2, "student_age": 2, "tenure_months": 2,
    "loan_type": 3, "loan_amount": 3, "hl_purpose": 3, "other_kind": 3, "end_use": 3, "wc_limit": 3, "machine": 3,
    "course": 3, "country": 3, "admission": 3, "institute": 3, "academic_score": 3,
    "pin": 4, "prop_pin": 4, "biz_pin": 4, "office_pin": 4, "install_pin": 4, "project_pin": 4, "rto": 4,
    "ownership_proof": 5, "prop_owner": 5, "owner_relation": 5, "owns_premises": 5, "land_owned": 5,
    "cibil": 6, "overdue": 6, "settled": 6, "overdue_6m": 6, "max_dpd_6m": 6, "enquiries_6m": 6, "cmr": 6,
    "bounce_overdue": 6, "coapp_cibil": 6,
    "existing_emi": 7, "card_dues": 7, "net_salary": 7, "gross_salary": 7, "unsecured_running": 7, "bl_running": 7,
    "existing_mortgage": 7, "mortgage_lender": 7, "existing_loan": 7, "existing_proj_loan": 7,
    "proj_loan_detail": 7, "biz_income": 7, "coapp_income": 7,
    "income_method": 8, "itr_income": 8, "itr_turnover": 8, "turnover": 8, "turnover_3y": 8, "net_profit": 8,
    "profit_3y": 8, "gst_registered": 8, "gst_turnover_12m": 8, "gst_sales_latest": 8, "credits_12m": 8,
    "credits_annual": 8, "abb": 8, "net_worth": 8, "debtors": 8, "creditors": 8, "stock": 8, "work_orders": 8,
    "tenant_cat": 8, "monthly_rent": 8, "lease_start": 8, "lockin_expiry": 8, "rent_escalation": 8,
    "units_total": 8, "units_sold": 8, "collection": 8, "receivables": 8,
    "facility": 9, "existing_ccod": 9, "ccod_limit": 9,
    "ccod_util": 9,                       # a follow-up of the existing CC/OD facility: asked right after it
    "lease_expiry": 11,
    "salary_credits": 13, "current_job_years": 13, "total_exp_years": 13,
    "salary_mode": 14,
    "business_years": 15, "buyer_type": 15, "units_owned": 15, "dev_years": 15, "proj_completed": 15,
    "proj_ongoing": 15,
    "constitution": 16, "industry": 16,
    "profession": 17, "practice_years": 17, "qualification": 17, "registration": 17, "gross_receipts": 17,
    "prop_type": 18, "prop_use": 18, "occupancy": 18, "legal_cat": 18, "possession": 18, "rera": 18, "prop_age": 18,
    "collateral": 18, "machine_cond": 18, "veh_cond": 18, "veh_type": 18, "equipment": 18, "equip_cond": 18,
    "edu_secured": 18, "pct_complete": 18, "midc": 18, "land_building": 18, "own_business": 18,
    "agreement_value": 19, "market_value": 19, "collateral_value": 19, "own_contribution": 19, "invoice_amt": 19,
    "basic_cost": 19, "margin": 19, "veh_cost": 19, "equip_cost": 19, "customer_contribution": 19, "course_cost": 19,
    "tuition": 19, "living_exp": 19, "edu_collateral_value": 19, "project_cost": 19, "promoter_contribution": 19,
    "purchase_price": 19,
    "employer": 20, "employer_category": 20,
    "existing_pl": 21, "pl_outstanding": 21, "bt_app_loan": 21, "bt_app_amount": 21, "bt_credit_card": 21,
    "bt_card_amount": 21,
    "dpd_older": 6, "pl_od": 3, "hl_od": 3,   # LENDER_RULES screening questions (app/rag/screening_questions.py)
}


def _lt(*names):
    return lambda c: c.get("loan_type") in names


def _not_car(c):
    return not car_intake.is_car(c)


def _salaried(c):
    return c.get("profile") == "Salaried"


def _overdue_seen(c) -> bool:
    v = str(c.get("overdue_6m") or "").strip()
    if not v:
        return False
    if v == DO_NOT_KNOW:
        return True
    try:
        return float(v) > 0
    except ValueError:
        return False


# The checkpoint questions (wording: LOAN_CHECKLIST_AUDIT.md section 6b). kind "*_dk" takes "Do Not Know" too.
NEW: List[Q] = [
    Q("tenure_months", "For how many months does the customer want the loan?", when=_not_car, kind="months_long"),
    Q("biz_pin", "What is the PIN code of the business or office?", when=lambda c: c.get("profile") in SELF and _not_car(c)),
    Q("ownership_proof", "Which ownership proof does the customer have?",
      ["Residence", "Business premises", "Residence and business premises", "The property or asset being financed",
       "None", DO_NOT_KNOW], when=_not_car),
    Q("overdue_6m", "In the last 6 months, how many times was an EMI, card payment, NACH or cheque overdue or bounced?",
      kind="count_dk"),
    Q("max_dpd_6m", "What was the most days past due (DPD) in those 6 months?", when=_overdue_seen, kind="count_dk"),
    Q("enquiries_6m", "How many loan or credit card enquiries are on the credit report in the last 6 months?",
      kind="count_dk"),
    Q("card_dues", "How much does the customer pay towards credit cards each month?", kind="money_dk"),
    Q("income_method", "How will the customer's income be shown to the lender?",
      ["ITR", "Bank statement (banking surrogate)", "GST returns (GST surrogate)", "Other program"],
      when=lambda c: c.get("profile") in SELF and _not_car(c)),
    Q("facility", "Which facility does the customer need?", ["Term loan (TL)", "Cash credit (CC)", "Overdraft (OD)"],
      when=_lt("Business Loan", "Working Capital", "LAP", "Machinery Loan")),
    Q("salary_credits", "How many months of salary credits are in the customer's bank account?", when=_salaried,
      kind="count_dk"),
    Q("salary_mode", "How is the salary paid? (Bank Transfer covers NEFT, IMPS and RTGS)", ["Bank Transfer", "Cheque", "Cash"],
      when=lambda c: _salaried(c) and _not_car(c)),
    Q("constitution", "What is the business constitution?",
      ["Proprietorship", "Partnership", "LLP", "Private Limited", "Public Limited"],
      when=lambda c: c.get("profile") == "Self-Employed Business" and _not_car(c)),
    Q("qualification", "What is the customer's professional qualification?",
      when=lambda c: c.get("profile") == "Self-Employed Professional" and _not_car(c)),
    Q("registration", "Is the professional registration (e.g. medical council, ICAI) available?", YND,
      when=lambda c: c.get("profile") == "Self-Employed Professional" and _not_car(c)),
    Q("gross_receipts", "What are the customer's yearly gross professional receipts?",
      when=lambda c: c.get("profile") == "Self-Employed Professional" and _not_car(c)),
    Q("occupancy", "Is the property self-occupied, rented or vacant?", ["Self-occupied", "Rented", "Vacant"],
      when=_lt("Home Loan", "LAP", "LRD", "Other")),
    # a lender may work LTV on its valuation or the lower of price and valuation; LAP and LRD already ask it
    Q("market_value", "What is the property's market value, if a valuation has been done?", when=_lt("Home Loan"),
      kind="money_dk"),
    Q("employer_category", "What kind of company does the customer work for?",
      ["Listed company", "Unlisted company", "MNC", "Government / PSU", "Other", DO_NOT_KNOW],
      when=_lt("Personal Loan")),
    Q("bt_app_loan", "Is there a loan from a lending app (an instant digital loan) to be transferred?", YND,
      when=_lt("Personal Loan")),
    Q("bt_app_amount", "How much is outstanding on the lending-app loan?",
      when=lambda c: c.get("loan_type") == "Personal Loan" and c.get("bt_app_loan") == "Yes"),
    Q("bt_credit_card", "Is a credit card balance or credit card EMI to be transferred?", YND,
      when=_lt("Personal Loan")),
    Q("bt_card_amount", "How much of the credit card balance or EMIs is to be transferred?",
      when=lambda c: c.get("loan_type") == "Personal Loan" and c.get("bt_credit_card") == "Yes"),
]
NEW_BY_KEY = {q.key: q for q in NEW}
# How the case sheet names these answers (questionnaire.label_of); the key in words read badly ("Max dpd 6m")
LABELS = {"tenure_months": "Tenure (months)", "biz_pin": "Business / office PIN", "ownership_proof": "Ownership proof",
          "overdue_6m": "Overdues / bounces in 6 months", "max_dpd_6m": "Highest DPD in 6 months",
          "enquiries_6m": "Enquiries in 6 months", "card_dues": "Credit card payments (monthly)",
          "income_method": "Income shown by", "facility": "Facility", "salary_credits": "Months of salary credits",
          "salary_mode": "Salary mode", "constitution": "Constitution", "qualification": "Qualification",
          "registration": "Professional registration", "gross_receipts": "Gross receipts (yearly)",
          "occupancy": "Occupancy", "employer_category": "Employer category", "market_value": "Market value / valuation",
          "bt_app_loan": "Lending-app loan to transfer", "bt_app_amount": "Lending-app loan outstanding",
          "bt_credit_card": "Card balance / EMI to transfer", "bt_card_amount": "Card amount to transfer"}
# A question that exists today for some loan types, asked in the approved wording wherever it appears
REWORDED = ("salary_mode", "constitution", "qualification", "registration", "gross_receipts", "biz_pin")
# What the car intake lacks (decision 2): added at the end of its flowchart, in this order
CAR_ADDS = ("overdue_6m", "max_dpd_6m", "enquiries_6m", "card_dues", "salary_credits")
NEW_KEYS = {q.key for q in NEW}
DERIVED = {"bounces_6m"}               # kept for the rules engine's "no bounces" rule (sync below)


def is_on() -> bool:
    return get_settings().loan_checklist == "on"


def checkpoint_of(key: str):
    return KEY_CHECKPOINT.get(key)


def heading(key: str) -> str:
    n = checkpoint_of(key)
    return f"{n} of 21 · {cl.BY_ID[n].name}" if n else ""


def flow(case: dict, base: List[Q]) -> List[Q]:
    """The checkpoint flow for this case, from today's applicable questions (base). The car intake is kept exactly as
    it is (decision 2: its own checks use its questions, the name and mobile included); it only gains CAR_ADDS.
    The four business intakes (app/rag/business_intake.py) keep their own 15-step order; their filing under the
    checkpoints is NEW_LOAN_TYPES_PROMPT.md stage 4."""
    from app.rag import business_intake
    if business_intake.applies(case):
        return base
    out = []
    car = car_intake.is_car(case)
    for q in base:
        if q.key in DROPPED and not car:
            continue
        if q.key in REWORDED and not car:           # the approved wording; the old question's own condition stays
            new = NEW_BY_KEY[q.key]
            q = Q(q.key, new.text, new.options, q.when, q.section, q.label, new.kind)
        out.append(q)
    keys = {q.key for q in out}
    for q in NEW:
        if q.key in keys or (car and q.key not in CAR_ADDS):
            continue
        if q.when is None or q.when(case):
            out.append(q)
            keys.add(q.key)
    if car:
        return out                                 # the car intake keeps its flowchart order
    first = [q for q in out if q.key == "loan_type"]
    rest = [q for q in out if q.key != "loan_type"]
    return first + sorted(rest, key=lambda q: KEY_CHECKPOINT.get(q.key, 3))   # stable: module order within a checkpoint


def sync(case: dict) -> dict:
    """Answers worked out from others: bounces in 6 months for the rules engine, from the overdue question (asked
    together: 0 means none; any other count, or Do Not Know, cannot tell a bounce from an overdue, so it stays open)."""
    from app.rag import business_intake
    v = case.get("overdue_6m")
    if v in (None, "") or car_intake.is_car(case) or business_intake.applies(case):   # these ask bounces themselves
        return case
    return {**case, "bounces_6m": "No" if str(v).strip() == "0" else DO_NOT_KNOW}


def quick_answers(q: Q) -> List[str]:
    """One-tap answers for a typed question (the chips under it): Do Not Know where it is allowed."""
    return [DO_NOT_KNOW] if (q.kind or "").endswith("_dk") else []
