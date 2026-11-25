"""The loan categories of the new New Chat questionnaire (NEW_QUESTIONNAIRE=on), registered in
app/rag/category_flow.py. Each follows NEW_QUESTIONNAIRE_AUDIT.md section 3 (the PDF question split) and its
decisions (section 7):
  - every category starts with the customer's details the PDF does not ask (decision 5);
  - then the PDF's sections in order, each PDF question split into checked answers (decision 7);
  - then "Checking points": only the page-1 points the category's own list leaves out (decision 10).

Built in stages (NEW_QUESTIONNAIRE_PROMPT.md section 5):
  stage 2: Personal Loan, Business Loan, Professional Loan (term loan / OD / equipment: decision 2), Home Loan, LAP;
  stage 3: Working Capital, Car Loan, Commercial Vehicle, Construction Equipment;
  stage 4: Education Loan, LRD, Construction Finance, and the four business loans under the registry.
A category not registered yet keeps the old flow, even with the switch on.

Keys shared with the rest of the app keep their meaning and stored values (hl_purpose "New Purchase", facility
"Term loan (TL)", salary_mode "Bank Transfer" ...), so the rules engine, figures, documents list and saved chats
read these cases as they read any other. Figures the readers want in another shape (the latest turnover, the ITR
income, Residential / Commercial / Industrial) are derived here from the partner's own answers, never assumed.
"""
from typing import Callable, List, Optional

from app.rag.category_flow import Category, Section, Step, register
from app.rag.question_spec import Q, YND

DK = "Do Not Know"
SALARIED, PROFESSIONAL, BUSINESS = "Salaried", "Self-Employed Professional", "Self-Employed Business"
CONSTITUTIONS = ["Proprietorship", "Partnership", "LLP", "Private Limited", "Public Limited"]
NONE = "None of these"


# ---------------------------------------------------------------------------------------------- conditions
def _is(key, *values) -> Callable[[dict], bool]:
    return lambda c: c.get(key) in values


def _num(v):
    from app.rag.eligibility import num
    return num(v)


def _pos(key) -> Callable[[dict], bool]:
    """The answer is a number above zero ("Do Not Know" is not)."""
    return lambda c: (_num(c.get(key)) or 0) > 0 if c.get(key) != DK else False


def _all(*conds) -> Callable[[dict], bool]:
    return lambda c: all(f(c) for f in conds)


def _not(cond) -> Callable[[dict], bool]:
    return lambda c: not cond(c)


sal = _is("profile", SALARIED)
prof = _is("profile", PROFESSIONAL)
biz = _is("profile", BUSINESS)
self_emp = _is("profile", PROFESSIONAL, BUSINESS)
with_coapp = _is("applicants", "With a co-applicant")


def money(key, text, when=None, dk=False):
    return Q(key, text, when=when, kind="money_dk" if dk else "money")


def count(key, text, when=None, dk=False):
    return Q(key, text, when=when, kind="count_dk" if dk else "count")


def text(key, prompt, when=None):
    return Q(key, prompt, when=when, kind="text")


def date(key, prompt, when=None):
    return Q(key, prompt, when=when, kind="date")


def ticks(key, prompt, options, when=None):
    return Q(key, prompt, options + [NONE], when=when, kind="multi")


def two_years(key, prompt, when=None):
    """An amount list: previous year / latest year (business_intake.LIST_PARTS knows these keys)."""
    return Q(key, prompt + " (previous year / latest year)", when=when, kind="money_list")


# ---------------------------------------------------------------------------------------------- shared pieces
def customer(name_text="What is the customer's name?") -> Section:
    """Decision 5: the details every case keeps, which the PDF does not ask."""
    return Section("customer", "Customer", [
        Step(1, "Name and mobile", [Q("name", name_text), Q("mobile", "What is the customer's mobile number?")]),
        Step(2, "Credit record", [
            Q("overdue", "Is there any current overdue or DPD in any loan or credit card?", YND),
            Q("settled", "Has any loan or credit card ever been settled or written off?", YND)]),
        Step(3, "Urgency", [Q("urgency", "How urgent is the case?",
                              ["Immediate", "Within 7 Days", "Within 30 Days", "Normal"])]),
    ])


def credit(n, heading="Credit record", one_month=True, six_month=False, bounces=False, coapp=False) -> Step:
    """CIBIL, enquiries, overdues (and DPD when there were any), as the PDF asks them in each category."""
    qs = [Q("cibil", "What is the customer's CIBIL score? (number, or 'Not Checked')")]
    if coapp:
        qs.append(Q("coapp_cibil", "What is the co-applicant's CIBIL score? (number, or 'Not Checked')", when=with_coapp))
    if one_month:
        qs.append(count("enquiries_1m", "How many loan or credit card enquiries were made in the past month?", dk=True))
    if six_month:
        qs.append(count("enquiries_6m", "How many loan or credit card enquiries are on the credit report in the last "
                                        "6 months?", dk=True))
    qs += [count("overdue_6m", "In the last 6 months, how many times was an EMI, card payment, NACH or cheque overdue "
                               "or bounced?", dk=True),
           count("max_dpd_6m", "What was the most days past due (DPD) in those 6 months?", when=_pos("overdue_6m"),
                 dk=True)]
    if bounces:
        qs.append(Q("bounces_6m", "Did any EMI or cheque bounce in the last 6 months?", YND))
    return Step(n, heading, qs)


# The page-1 checking points, worded as the 21-point checklist asks them (app/rag/checklist_flow.py)
CHECK_Q = {
    "tenure_months": Q("tenure_months", "For how many months does the customer want the loan?", kind="months_long"),
    "ownership_proof": Q("ownership_proof", "Which ownership proof does the customer have?",
                         ["Residence", "Business premises", "Residence and business premises",
                          "The property or asset being financed", "None", DK]),
    "enquiries_6m": count("enquiries_6m", "How many loan or credit card enquiries are on the credit report in the last "
                                          "6 months?", dk=True),
    "income_method": Q("income_method", "How will the customer's income be shown to the lender?",
                       ["ITR", "Bank statement (banking surrogate)", "GST returns (GST surrogate)", "Other program"]),
    "facility": Q("facility", "Which facility does the customer need?",
                  ["Term loan (TL)", "Cash credit (CC)", "Overdraft (OD)"]),
    "salary_credits": count("salary_credits", "How many months of salary credits are in the customer's bank account?",
                            dk=True),
    "employer_category": Q("employer_category", "What kind of company does the customer work for?",
                           ["Listed company", "Unlisted company", "MNC", "Government / PSU", "Other", DK]),
    "constitution": Q("constitution", "What is the business constitution?", CONSTITUTIONS),
    "pin": Q("pin", "What is the PIN code of the customer's current residence?"),
}


def checks(*items) -> Section:
    """Decision 10: the page-1 points the category's list leaves out, each with its own condition. An item is a
    CHECK_Q key, (key, condition), or (heading, [questions]) for a category's own extra point. Numbered by the steps
    a case is asked ("2 of 3"), not by the list's length."""
    steps = []
    for n, item in enumerate(items, 1):
        if isinstance(item, tuple) and isinstance(item[1], list):
            steps.append(Step(n, item[0], item[1]))
            continue
        key, when = item if isinstance(item, tuple) else (item, None)
        q = CHECK_Q[key]
        steps.append(Step(n, CHECK_LABELS[key], [Q(q.key, q.text, q.options, when, kind=q.kind)]))
    return Section("checks", "Checking points", steps, pdf=False)


CHECK_LABELS = {"tenure_months": "Tenure", "ownership_proof": "Ownership proof", "enquiries_6m": "Enquiries in 6 months",
                "income_method": "Assessment program", "facility": "Facility (TL / CC / OD)",
                "salary_credits": "Salary credits", "employer_category": "Company category",
                "constitution": "Business constitution", "pin": "Residence PIN"}


# ---------------------------------------------------------------------------------------------- derived answers
def _latest(v) -> Optional[float]:
    from app.rag.eligibility import num_list
    vals = num_list(v)
    return vals[-1] if vals else None


def _fmt(x: float) -> str:
    return str(int(x)) if x == int(x) else f"{x:.2f}"


def _set_latest(c: dict, source: str, target: str):
    """target = the latest year of a two-year answer; dropped when the source is gone (never left stale)."""
    v = _latest(c.get(source))
    if v is not None:
        c[target] = _fmt(v)
    elif c.get(source) in (None, ""):
        c.pop(target, None)


def _owns_premises(c: dict):
    if c.get("premises_owned") in ("Owned", "Rented"):
        c["owns_premises"] = "Yes" if c["premises_owned"] == "Owned" else "No"
    else:
        c.pop("owns_premises", None)


TWO_YEAR = {"turnover_2y": "turnover", "profit_2y": "net_profit", "receipts_2y": "gross_receipts",
            "income_2y": "itr_income"}


def _two_year_readers(c: dict, *sources: str):
    """The readers' single-year figures (rules min turnover, eligibility's ITR income, checklist receipts), from the
    two-year answers the category asks. Only those: a category that asks a target itself (Business Loan's ITR income)
    must not have it overwritten or dropped."""
    for src in sources:
        _set_latest(c, src, TWO_YEAR[src])


def derived(*sources: str) -> set:
    return {TWO_YEAR[s] for s in sources}

LABELS = {
    "perm_pin": "Permanent address PIN", "enquiries_1m": "Enquiries in the past month",
    "app_loans_count": "App loans running", "cards_count": "Credit cards", "premises_owned": "Premises",
    "biz_itr_gst": "Business ITR / GST returns", "credits_monthly": "Bank credits a month",
    "bl_outstanding": "Business loans outstanding", "app_loan_outstanding": "App loans outstanding",
    "bt_needed": "Balance transfer", "prof_facility": "Facility", "prof_exp_years": "Professional experience (years)",
    "practice_mode": "Practises", "practice_share": "Share of practice income (%)",
    "prof_credits_monthly": "Receipts a month", "prof_loan_outstanding": "Professional loans outstanding",
    "equip_loan_outstanding": "Equipment loans outstanding", "income_docs": "Income documents",
    "od_purpose": "OD will fund", "itr_available": "ITRs available", "od_use_normal": "OD use, normal month",
    "od_use_peak": "OD use, peak month", "collection_cycle": "Collections come in", "od_request": "Request",
    "od_type": "OD type", "purchaser": "Purchased by", "equip_cond": "New / used", "equip_use": "For",
    "revenue_start": "Earning from", "affordable_emi": "EMI comfortable", "applicants": "Applicants",
    "coapp_count": "Co-applicants", "coapp_age": "Co-applicant's age", "income_considered": "Income considered",
    "project_wing": "Phase / wing", "carpet_area": "Carpet area", "floor": "Floor",
    "possession_date": "Possession expected", "extra_charges": "Extra charges", "own_paid": "Paid from own funds",
    "rera_no": "RERA number", "approved_banks": "Banks that approved the wing", "builder_docs": "Builder documents",
    "demand_now": "Builder demand now", "demand_due": "Demand due", "oc_available": "Occupancy certificate",
    "owners_count": "Registered owners", "all_owners_sign": "All owners will sign", "inheritance_poa":
    "Inheritance / power of attorney", "resale_docs": "Seller's documents", "seller_loan": "Seller has a loan",
    "seller_foreclosure": "Seller's foreclosure amount", "token_paid": "Token paid", "registration_date":
    "Registration date", "final_payment_date": "Final payment date", "bt_reason": "Reason for transfer",
    "bt_emis_paid": "EMIs paid", "bt_docs": "Loan documents", "fully_disbursed": "Loan fully disbursed",
    "undisbursed": "Undisbursed", "builder_payable": "Still payable to builder", "title_registered":
    "Title registered", "plot_charge": "Loan or charge on the plot", "plan_authority": "Plan approved by",
    "construction_permission": "Construction permission", "builtup_area": "Built-up area", "floors": "Floors",
    "building_use": "Building use", "spent_so_far": "Spent so far", "more_contribution": "Customer can add",
    "next_stage_funding": "Next stage needs", "completion_date": "Completion expected", "needed_by": "Needed by",
    "prop_occupancy": "Occupancy", "special_use": "Special-use property", "all_owners_mortgage":
    "All owners will mortgage", "approving_authority": "Approved by", "prop_docs": "Property documents",
    "title_issues": "Title issues", "mortgage_outstanding": "Mortgage outstanding", "lease_left_months":
    "Lease left (months)", "lockin_left_months": "Lock-in left (months)", "lap_bt": "Fresh or transfer",
    "disbursal": "Disbursal", "stage_dates": "Stage dates", "income_source": "EMI paid from", "income_regular":
    "Income pattern", "monthly_repay_capacity": "Can repay a month", "ccod_avg_util": "CC/OD average use",
    "ccod_peak_util": "CC/OD peak use", "ccod_renewal": "CC/OD renewal", "ccod_excess": "Exceeded the limit",
    "bt_facility": "Existing facility", "bt_closure": "Closure amount", "bt_limit": "Existing OD limit",
    "bt_renewal": "OD renewal", "bt_transfer_amount": "Amount to transfer", "bt_switch": "Facility after transfer",
    "bt_priority": "Priority", "ccod_util": "CC/OD used",
}
NAME_KEYS = {"employer", "main_bank", "bt_lender", "builder", "project_name", "mortgage_lender", "plot_owner",
             "prop_owner", "tenant", "supplier", "salary_bank"}
PERSONAL = {"name", "mobile", "employer", "main_bank", "bt_lender", "builder", "project_name", "mortgage_lender",
            "plot_owner", "prop_owner", "tenant", "supplier", "salary_bank", "owner_relation"}


# ---------------------------------------------------------------------------------------------- 3.1 Personal Loan
def _pl_derive(c: dict) -> dict:
    return c


PERSONAL_LOAN = Category(
    loan_type="Personal Loan", profile=SALARIED,
    sections=[
        customer(),
        Section("common", "Personal Loan", [
            Step(1, "Loan amount", [Q("loan_amount", "What loan amount does the customer need?")]),
            Step(2, "Salary", [Q("net_salary", "What is the customer's net monthly salary?")]),
            Step(3, "Current address", [Q("pin", "What is the PIN code of the customer's current address?")]),
            Step(4, "Permanent address", [Q("perm_pin", "What is the PIN code of the customer's permanent address?")]),
            Step(5, "Age", [Q("age", "How old is the customer?")]),
            Step(6, "Current employer", [Q("current_job_years", "How long has the customer been with their current "
                                                                "employer? (years)")]),
            Step(7, "CIBIL", [Q("cibil", "What is the customer's CIBIL score? (number, or 'Not Checked')")]),
            Step(8, "Overdues and bounces", [
                count("overdue_6m", "In the last 6 months, how many loan payments were past due (DPD) or EMIs "
                                    "bounced?", dk=True),
                count("max_dpd_6m", "What was the most days past due (DPD) in those 6 months?", when=_pos("overdue_6m"),
                      dk=True)]),
            Step(9, "Enquiries", [count("enquiries_1m", "How many loan enquiries has the customer made in the past "
                                                        "month?", dk=True)]),
            Step(10, "EMIs", [Q("existing_emi", "How much does the customer currently pay in total monthly EMIs? "
                                                "(0 if none)")]),
            Step(11, "Salary mode", [Q("salary_mode", "How is the customer's salary credited? (NEFT, IMPS and RTGS are "
                                                      "Bank Transfer)", ["Bank Transfer", "Cheque", "Cash"])]),
            Step(12, "App loans and credit cards", [
                count("app_loans_count", "How many active app-based loans does the customer have? (0 if none)"),
                count("cards_count", "How many active credit cards does the customer have? (0 if none)"),
                Q("bt_app_loan", "Does the customer want to transfer an app loan's balance?", YND,
                  when=_pos("app_loans_count")),
                money("bt_app_amount", "How much is outstanding on the app loans to transfer?",
                      when=_is("bt_app_loan", "Yes")),
                Q("bt_credit_card", "Does the customer want to transfer a credit card balance?", YND,
                  when=_pos("cards_count")),
                money("bt_card_amount", "How much of the credit card balance is to be transferred?",
                      when=_is("bt_credit_card", "Yes"))]),
        ]),
        checks("employer_category", "salary_credits", "ownership_proof", "tenure_months", "enquiries_6m"),
    ],
    min_keys=["net_salary", "current_job_years", "salary_mode"],
    labels=LABELS, personal_keys=PERSONAL, name_keys=NAME_KEYS, derive=_pl_derive,
)


# ---------------------------------------------------------------------------------------------- 3.2 Business Loan A
def _bl_derive(c: dict) -> dict:
    _two_year_readers(c, "turnover_2y", "profit_2y")
    _owns_premises(c)
    return c


END_USE = ["Business", "Working Capital", "Purchase", "Education", "Medical", "Personal", "Other"]

BUSINESS_LOAN = Category(
    loan_type="Business Loan", profile=BUSINESS,
    sections=[
        customer(),
        Section("common", "Business Loan", [
            Step(1, "Requirement", [Q("loan_amount", "How much does the customer need?"),
                                    Q("end_use", "For what purpose?", END_USE),
                                    Q("tenure_months", "For how long? (months, or years)", kind="months_long")]),
            Step(2, "Age", [Q("age", "What is the customer's age?")]),
            Step(3, "PIN codes", [Q("pin", "What is the PIN code of the customer's current residence?"),
                                  Q("perm_pin", "What is the PIN code of the permanent residence?"),
                                  Q("biz_pin", "What is the PIN code of the business premises?")]),
            Step(4, "Business", [text("biz_does", "What does the business do?"),
                                 Q("constitution", "Is it a proprietorship, partnership, LLP or private limited "
                                                   "company?", CONSTITUTIONS)]),
            Step(5, "Vintage and premises", [Q("business_years", "How long has the business been operating? (years)"),
                                             Q("premises_owned", "Are the business premises owned or rented?",
                                               ["Owned", "Rented"])]),
            Step(6, "Turnover and profit", [two_years("turnover_2y", "What was the annual turnover in each of the last "
                                                                     "two financial years?"),
                                            two_years("profit_2y", "What was the net profit in each of the last two "
                                                                   "financial years?")]),
            Step(7, "ITR and GST", [money("itr_income", "What income did the customer declare in the latest personal "
                                                        "ITR?"),
                                    ticks("biz_itr_gst", "Which are available?", ["Business ITR", "GST returns"])]),
            Step(8, "Business bank account", [
                text("main_bank", "Which bank handles the business account?"),
                money("credits_monthly", "What were its average monthly credits over the last six months?"),
                money("abb", "What was its average balance over the last six months?")]),
            credit(9),
            Step(10, "Obligations", [
                Q("existing_emi", "What are the customer's total monthly EMIs? (0 if none)"),
                money("bl_outstanding", "How much is outstanding on business loans? (0 if none)"),
                money("app_loan_outstanding", "How much is outstanding on app loans? (0 if none)", dk=True),
                Q("card_dues", "How much does the customer pay towards credit cards each month? (0 if none)",
                  kind="money_dk")]),
            Step(11, "Cash credit or overdraft", [
                Q("existing_ccod", "Does the business have a cash credit or overdraft facility?", ["Yes", "No"]),
                money("ccod_limit", "What is the sanctioned limit?", when=_is("existing_ccod", "Yes")),
                money("ccod_util", "How much of it is used now?", when=_is("existing_ccod", "Yes"))]),
            Step(12, "Balance transfer", [
                Q("bt_needed", "Is a balance transfer required?", ["Yes", "No"]),
                text("bt_lender", "Which lenders' loans should be taken over?", when=_is("bt_needed", "Yes")),
                money("bt_outstanding", "What are the balances to take over?", when=_is("bt_needed", "Yes")),
                money("bt_topup", "How much top-up is needed? (0 if none)", when=_is("bt_needed", "Yes"))]),
        ]),
        checks("income_method", "facility", "ownership_proof", "enquiries_6m"),
    ],
    min_keys=["business_years", "turnover_2y", "profit_2y", "itr_income", "constitution"],
    labels=LABELS, personal_keys=PERSONAL, name_keys=NAME_KEYS,
    derived_keys=derived("turnover_2y", "profit_2y") | {"owns_premises"}, derive=_bl_derive,
)


# ---------------------------------------------------------------------------------------------- 3.3 Professional Loan
TL, OD, EQ = "Term loan", "Overdraft", "Equipment"
on_tl, on_od, on_eq = _is("prof_facility", TL), _is("prof_facility", OD), _is("prof_facility", EQ)
PROFESSIONS = ["Doctor", "CA", "CS", "Architect", "Consultant", "Other"]


def _prof_derive(c: dict) -> dict:
    _two_year_readers(c, "receipts_2y", "income_2y")
    _owns_premises(c)
    fac = {TL: "Term loan (TL)", OD: "Overdraft (OD)", EQ: "Term loan (TL)"}.get(c.get("prof_facility"))
    if fac:
        c["facility"] = fac
    return c


def _prof_identity(n, with_profession=True) -> Step:
    qs = [Q("age", "What is the customer's age?")]
    if with_profession:
        qs.append(Q("profession", "What is the customer's profession?", PROFESSIONS))
    qs += [text("qualification", "What is the customer's professional qualification?"),
           Q("registration", "Does the customer hold an active professional registration?", YND)]
    return Step(n, "Profession and registration", qs)


PROFESSIONAL_LOAN = Category(
    loan_type="Professional Loan", profile=PROFESSIONAL,
    sections=[
        customer(),
        Section("facility", "Facility", [Step(1, "Facility", [
            Q("prof_facility", "Does the customer need a term loan, an overdraft, or equipment finance?", [TL, OD, EQ])])]),
        # Business Loan B: self-employed professional (PDF p3-4)
        Section("tl", "Professional term loan", [
            Step(1, "Requirement", [Q("loan_amount", "How much does the customer need?"),
                                    Q("end_use", "For what purpose?", END_USE),
                                    Q("tenure_months", "For how long? (months, or years)", kind="months_long")]),
            Step(2, "Age", [Q("age", "What is the customer's age?")]),
            Step(3, "PIN codes", [Q("pin", "What is the PIN code of the customer's current residence?"),
                                  Q("perm_pin", "What is the PIN code of the permanent residence?"),
                                  Q("office_pin", "What is the PIN code of the place of practice?")]),
            Step(4, "Profession and registration", [
                Q("profession", "What is the customer's profession?", PROFESSIONS),
                text("qualification", "What is the customer's qualification?"),
                Q("registration", "Does the customer hold an active professional registration, if applicable?", YND)]),
            Step(5, "Experience", [Q("prof_exp_years", "How many years of professional experience does the customer "
                                                       "have?", kind="years"),
                                   Q("practice_years", "How long have they run their own practice? (years)")]),
            Step(6, "Practice", [Q("practice_mode", "Does the customer practise independently or through a firm?",
                                   ["Independently", "Through a firm"]),
                                 Q("practice_share", "What is their share of the practice income? (%)",
                                   when=_is("practice_mode", "Through a firm"), kind="percent")]),
            Step(7, "Receipts and income", [
                two_years("receipts_2y", "What were the gross professional receipts in each of the last two financial "
                                         "years?"),
                two_years("income_2y", "What was the customer's net income as per ITR in each of those years?")]),
            Step(8, "Monthly receipts", [
                money("prof_credits_monthly", "How much does the customer receive monthly from consultations, "
                                              "retainers or salary?"),
                text("main_bank", "Which bank receives these payments?")]),
            credit(9),
            Step(10, "Obligations", [
                Q("existing_emi", "What are the customer's total monthly EMIs? (0 if none)"),
                money("prof_loan_outstanding", "How much is outstanding on professional loans? (0 if none)"),
                money("equip_loan_outstanding", "How much is outstanding on equipment loans? (0 if none)"),
                money("app_loan_outstanding", "How much is outstanding on app loans? (0 if none)", dk=True),
                Q("card_dues", "How much does the customer pay towards credit cards each month? (0 if none)",
                  kind="money_dk")]),
            Step(11, "Income documents", [ticks("income_docs", "Which documents are available to verify income?",
                                                ["ITRs", "6 months' bank statements", "Fee receipts",
                                                 "Retainer agreements"])]),
            Step(12, "Balance transfer", [
                Q("bt_needed", "Is a balance transfer required?", ["Yes", "No"]),
                text("bt_lender", "Which lenders' loans should be taken over?", when=_is("bt_needed", "Yes")),
                money("bt_outstanding", "What are the balances to take over?", when=_is("bt_needed", "Yes")),
                money("bt_topup", "How much top-up is needed? (0 if none)", when=_is("bt_needed", "Yes"))]),
        ], when=on_tl),
        # Working capital A: professional overdraft (PDF p11-12)
        Section("od", "Professional overdraft", [
            Step(1, "OD limit", [Q("loan_amount", "What OD limit does the customer need?"),
                                 text("od_purpose", "What practice expenses will it cover?")]),
            _prof_identity(2),
            Step(3, "Practice", [Q("practice_years", "How long has the customer been practising? (years)"),
                                 Q("constitution", "Is the practice a proprietorship, partnership, LLP or company?",
                                   CONSTITUTIONS)]),
            Step(4, "PIN codes and premises", [
                Q("pin", "What is the residential PIN code?"),
                Q("office_pin", "What is the practice PIN code?"),
                Q("premises_owned", "Are the practice premises owned or rented?", ["Owned", "Rented"])]),
            Step(5, "Receipts and income", [
                two_years("receipts_2y", "What were the gross professional receipts in each of the last two financial "
                                         "years?"),
                two_years("income_2y", "What was the net income in each of those years?"),
                Q("itr_available", "Are the ITRs available?", YND)]),
            Step(6, "Fees account", [text("main_bank", "Which bank receives the professional fees?"),
                                     money("credits_monthly", "What were the average monthly credits over the last six "
                                                              "months?"),
                                     money("abb", "What was the average bank balance over the last six months?")]),
            Step(7, "OD use", [money("od_use_normal", "How much of the OD will the customer use in a typical month?"),
                               money("od_use_peak", "And in a peak month?"),
                               text("collection_cycle", "When are client payments usually received?")]),
            Step(8, "Existing facility", [
                Q("od_request", "Is this a fresh OD, an enhancement or a takeover?", ["Fresh", "Enhancement", "Takeover"]),
                text("bt_lender", "Who is the existing lender?", when=_is("od_request", "Enhancement", "Takeover")),
                money("ccod_limit", "What is the sanctioned limit?", when=_is("od_request", "Enhancement", "Takeover")),
                money("ccod_util", "How much of it is used?", when=_is("od_request", "Enhancement", "Takeover")),
                Q("existing_emi", "What are the total monthly EMIs? (0 if none)")]),
            credit(9, one_month=False, six_month=True),
            Step(10, "OD type and security", [
                Q("od_type", "Does the customer prefer a regular or a dropline OD?", ["Regular", "Dropline"]),
                Q("collateral", "Does the customer have property to offer as security? (No = a collateral-free limit)",
                  ["Yes", "No"]),
                Q("collateral_value", "What is the property's approximate value?", when=_is("collateral", "Yes"))]),
        ], when=on_od),
        # Working capital B: professional equipment finance (PDF p12)
        Section("eq", "Professional equipment finance", [
            Step(1, "Equipment", [text("equipment_name", "What equipment does the customer need?"),
                                  text("model", "What are its make and model?"),
                                  Q("equip_cond", "Is it new or used?", ["New", "Used"])]),
            _prof_identity(2, with_profession=False),
            Step(3, "Purchaser and installation", [
                Q("purchaser", "Who will purchase the equipment?", ["The customer", "A firm or company"]),
                Q("install_pin", "What is the PIN code of the clinic, office or centre where it will be installed?")]),
            Step(4, "Supplier and quotation", [
                text("supplier", "Who is the supplier?"),
                Q("quotation", "Is an itemised quotation available (price, GST, installation, payment terms)?", YND)]),
            Step(5, "Cost and loan", [money("invoice_amt", "What is the total equipment cost?"),
                                      money("margin", "How much will the customer contribute?"),
                                      Q("loan_amount", "What loan amount is required?"),
                                      Q("tenure_months", "Over what tenure? (months, or years)", kind="months_long")]),
            Step(6, "Used equipment", [
                Q("mfg_year", "What is its year of manufacture?", when=_is("equip_cond", "Used")),
                Q("machine_condition", "What is its condition?", ["Good", "Average", "Poor"],
                  when=_is("equip_cond", "Used")),
                money("valuation", "What is its independent valuation?", when=_is("equip_cond", "Used"), dk=True),
                Q("residual_life", "What is its remaining useful life? (years)", when=_is("equip_cond", "Used"),
                  kind="years_dk")]),
            Step(7, "Use and start", [Q("equip_use", "Is it for a new practice, expansion or replacement?",
                                        ["New practice", "Expansion", "Replacement"]),
                                      date("revenue_start", "When will it start earning revenue?")]),
            Step(8, "Receipts and income", [
                two_years("receipts_2y", "What were the professional receipts in each of the last two years?"),
                two_years("income_2y", "What was the net income in each of those years?"),
                money("monthly_gain", "How much monthly income should the equipment generate after operating costs?")]),
            Step(9, "EMIs", [Q("existing_emi", "What are the customer's existing monthly EMIs, including equipment "
                                               "loans? (0 if none)"),
                             money("emi_capacity", "What additional EMI can the practice afford?")]),
            credit(10, one_month=False, six_month=True),
        ], when=on_eq),
        checks(("constitution", _not(on_od)), "ownership_proof", "income_method", ("enquiries_6m", on_tl),
               ("pin", on_eq)),
    ],
    min_keys=["prof_facility", "profession", "practice_years", "receipts_2y", "income_2y", "invoice_amt"],
    labels=LABELS, personal_keys=PERSONAL, name_keys=NAME_KEYS,
    derived_keys=derived("receipts_2y", "income_2y") | {"owns_premises", "facility"}, derive=_prof_derive,
)


# ---------------------------------------------------------------------------------------------- 3.4 Home Loan
# Stored purpose values stay as before (the documents list and saved chats use them).
NEW_PURCHASE, RESALE, HL_BT, SELF_CONSTRUCTION = "New Purchase", "Resale", "Balance Transfer", "Self Construction"
_OLD_PURPOSE = {"BT + Top-up": HL_BT, "Plot + Construction": SELF_CONSTRUCTION}
LEGAL = ["NA", "NA-TP", "Municipal", "Gram Panchayat", "Gaothan", "Gunthewari", "R-Zone", "Sheti Na Vikas",
         "City Survey", "8A", "Patra", "Common Agreement", "MHADA", DK, "Other"]


def _hl_derive(c: dict) -> dict:
    if c.get("hl_purpose") in _OLD_PURPOSE:                    # a saved case's old option
        c["hl_purpose"] = _OLD_PURPOSE[c["hl_purpose"]]
    _two_year_readers(c, "turnover_2y", "receipts_2y", "income_2y")
    if c.get("hl_purpose") == SELF_CONSTRUCTION and not c.get("prop_type"):
        c["prop_type"] = "Independent House"                   # what is being built (for property rules)
    return c


def _applicants(n, borrower="apply") -> Step:
    return Step(n, "Applicants", [
        Q("profile", "What is the customer's profile?", [SALARIED, PROFESSIONAL, BUSINESS]),
        Q("age", "What is the customer's age?"),
        Q("applicants", f"Who will {borrower}: the customer alone, or with a co-applicant?",
          ["Alone", "With a co-applicant"]),
        count("coapp_count", "How many co-applicants?", when=with_coapp),
        Q("coapp_age", "What is the main co-applicant's age?", when=with_coapp, kind="age"),
        Q("income_considered", "Whose income should be considered?", ["The customer's only",
                                                                     "The customer's and the co-applicant's"],
          when=with_coapp)])


HOME_LOAN = Category(
    loan_type="Home Loan",
    sections=[
        customer(),
        Section("common", "Common questions", [
            Step(1, "Requirement", [Q("loan_amount", "How much loan does the customer need?"),
                                    Q("tenure_months", "For what tenure? (months, or years)", kind="months_long"),
                                    money("affordable_emi", "What EMI is the customer comfortable paying?")]),
            _applicants(2),
            Step(3, "PIN codes", [Q("pin", "What is the PIN code of the current residence?"),
                                  Q("perm_pin", "What is the PIN code of the permanent residence?"),
                                  Q("office_pin", "What is the PIN code of the workplace?"),
                                  Q("prop_pin", "What is the PIN code of the property?")]),
            Step(4, "Salaried income", [
                text("employer", "What is the employer's name?", when=sal),
                Q("current_job_years", "How long has the customer been in the current job? (years)", when=sal),
                Q("net_salary", "What is the net monthly salary?", when=sal),
                Q("salary_mode", "How is the salary paid? (NEFT, IMPS and RTGS are Bank Transfer)",
                  ["Bank Transfer", "Cheque", "Cash"], when=sal),
                text("salary_bank", "Which bank receives the salary?", when=sal)]),
            Step(5, "Self-employed business or profession", [
                text("business_nature", "What is the business or profession?", when=self_emp),
                Q("constitution", "What is its legal structure?", CONSTITUTIONS, when=self_emp),
                Q("business_years", "How long has the business been operating? (years)", when=biz),
                Q("practice_years", "How long has the customer been practising? (years)", when=prof)]),
            Step(6, "Turnover or receipts and income", [
                two_years("turnover_2y", "What was the annual turnover in each of the last two financial years?",
                          when=biz),
                two_years("receipts_2y", "What were the professional receipts in each of the last two financial years?",
                          when=prof),
                two_years("income_2y", "What was the net income as per ITR in each of those years?", when=self_emp)]),
            credit(7, six_month=True, coapp=True),
            Step(8, "Late payments", [Q("bounces_6m", "Did any EMI bounce in the last six months?", YND)]),
            Step(9, "Obligations", [
                Q("existing_emi", "How much do the applicants pay in total monthly EMIs? (0 if none)"),
                Q("card_dues", "How much is paid towards credit cards each month? (0 if none)", kind="money_dk"),
                money("app_loan_outstanding", "How much is outstanding on app loans? (0 if none)", dk=True)]),
            Step(10, "Income documents", [ticks("income_docs", "Which income documents are available?",
                                                ["Salary slips", "Form 16", "ITRs", "GST returns", "Bank statements"])]),
        ]),
        Section("purpose", "Loan type", [Step(1, "Loan type", [
            Q("hl_purpose", "Is it a purchase from a builder (New Purchase), a resale purchase, a balance transfer of "
                            "an existing home loan, or self-construction?",
              [NEW_PURCHASE, RESALE, HL_BT, SELF_CONSTRUCTION])])]),
        Section("A", "A. Builder purchase", [
            Step(1, "Project", [text("builder", "What is the builder's name?"),
                                text("project_name", "What is the project's name?"),
                                text("project_wing", "Which phase and wing, and where exactly?")]),
            Step(2, "Unit", [Q("prop_type", "What type of unit is being purchased?",
                               ["Flat", "Independent House", "Row House", "Other"]),
                             text("carpet_area", "What is its carpet area?"),
                             text("floor", "Which floor is it on?")]),
            Step(3, "Possession", [Q("possession", "Is the unit under construction or ready for possession?",
                                     ["Ready Possession", "Under Construction"]),
                                   date("possession_date", "What is the expected possession date?",
                                        when=_is("possession", "Under Construction"))]),
            Step(4, "Agreement value", [Q("agreement_value", "What is the agreement value?"),
                                        money("extra_charges", "What extra charges apply? (0 if none)"),
                                        money("own_paid", "How much has the customer already paid from own funds?")]),
            Step(5, "RERA and approvals", [Q("rera", "Is the project RERA registered?", YND),
                                           text("rera_no", "What is the RERA registration number?",
                                                when=_is("rera", "Yes")),
                                           text("approved_banks", "Which banks have approved this phase or wing?")]),
            Step(6, "Documents", [ticks("builder_docs", "Which documents are available?",
                                        ["Allotment letter", "Agreement for sale", "Sanctioned plan",
                                         "Commencement certificate", "Latest demand letter"])]),
            Step(7, "Builder's demand", [
                money("demand_now", "How much is the builder demanding now?"),
                date("demand_due", "When is it due?"),
                Q("oc_available", "Is the occupancy certificate available?", YND,
                  when=_is("possession", "Ready Possession"))]),
        ], when=_is("hl_purpose", NEW_PURCHASE)),
        Section("B", "B. Resale purchase", [
            Step(1, "Property", [Q("prop_type", "What is the property type?",
                                   ["Flat", "Independent House", "Row House", "Other"]),
                                 Q("prop_age", "How old is the building? (years)"),
                                 text("floor", "Which floor is it on?"),
                                 Q("occupancy", "Is it self-occupied, rented or vacant now?",
                                   ["Self-occupied", "Rented", "Vacant"])]),
            Step(2, "Authority or category", [Q("legal_cat", "Under which authority or category does the property "
                                                             "fall?", LEGAL)]),
            Step(3, "Price and value", [Q("agreement_value", "What is the agreed purchase price?"),
                                        Q("market_value", "What is the estimated market value?", kind="money_dk"),
                                        money("own_contribution", "How much will the customer contribute?")]),
            Step(4, "Owners", [count("owners_count", "How many registered owners are there?"),
                               Q("all_owners_sign", "Will all owners sign?", YND),
                               Q("inheritance_poa", "Is an inheritance or power of attorney involved?", YND)]),
            Step(5, "Seller's documents", [ticks("resale_docs", "Which are available?",
                                                 ["Registered deed", "Previous title documents", "Sanctioned plan",
                                                  "Occupancy certificate"])]),
            Step(6, "Seller's loan", [
                Q("seller_loan", "Does the seller have a loan on the property?", ["Yes", "No"]),
                text("mortgage_lender", "Which lender holds the originals?", when=_is("seller_loan", "Yes")),
                money("seller_foreclosure", "What is the foreclosure amount?", when=_is("seller_loan", "Yes"))]),
            Step(7, "Payments and dates", [money("token_paid", "How much token money has been paid?"),
                                           date("registration_date", "What is the agreed registration date?"),
                                           date("final_payment_date", "What is the final payment date?")]),
        ], when=_is("hl_purpose", RESALE)),
        Section("C", "C. Balance transfer", [
            Step(1, "Current loan", [text("bt_lender", "Which lender holds the home loan?"),
                                     date("bt_sanction_date", "When was it disbursed?"),
                                     money("bt_orig_amount", "What was the original loan amount?")]),
            Step(2, "Today", [money("bt_outstanding", "What is the principal outstanding?"),
                              Q("bt_roi", "What is the interest rate? (%)"),
                              money("bt_emi", "What is the EMI?"),
                              count("bt_tenure_left", "How many months of tenure remain?")]),
            Step(3, "Reason", [Q("bt_reason", "Why does the customer want to transfer?",
                                 ["Lower rate", "Lower EMI", "Top-up"])]),
            Step(4, "Repayment record", [count("bt_emis_paid", "How many EMIs have been paid?"),
                                         Q("bt_bounce_12m", "Were any late, missed or returned in the last 12 months?",
                                           YND)]),
            Step(5, "Top-up and value", [money("bt_topup", "How much top-up is required? (0 if none)"),
                                         text("bt_topup_purpose", "For what purpose?", when=_pos("bt_topup")),
                                         Q("market_value", "What is the property's estimated current value?",
                                           kind="money_dk")]),
            Step(6, "Documents", [ticks("bt_docs", "Which are available?",
                                        ["Latest loan statement", "Foreclosure letter",
                                         "Lender's list of original documents"])]),
            Step(7, "Disbursement", [
                Q("fully_disbursed", "Was the original purchase loan fully disbursed?", ["Yes", "No"]),
                money("undisbursed", "How much is still undisbursed?", when=_is("fully_disbursed", "No")),
                money("builder_payable", "How much remains payable to the builder?", when=_is("fully_disbursed", "No"))]),
        ], when=_is("hl_purpose", HL_BT)),
        Section("D", "D. Self-construction", [
            Step(1, "Plot ownership", [text("plot_owner", "Who owns the plot?"),
                                       Q("title_registered", "Is the title registered?", YND),
                                       Q("plot_charge", "Is there any loan or charge on the land?", YND)]),
            Step(2, "Plot", [text("plot_area", "What is the plot area?"),
                             text("plot_legal", "What is its land-use classification?"),
                             Q("plot_value", "What is the plot's estimated current value?")]),
            Step(3, "Plan approval", [text("plan_authority", "Which authority approved the building plan?"),
                                      Q("approved_plan", "Is the sanctioned plan available?", YND),
                                      Q("construction_permission", "Is construction permission available?", YND)]),
            Step(4, "Building", [text("builtup_area", "What built-up area is planned?"),
                                 count("floors", "How many floors?"),
                                 Q("building_use", "Will it be residential or mixed-use?", ["Residential", "Mixed-use"])]),
            Step(5, "Construction cost", [Q("constr_cost", "What is the estimated construction cost, excluding land?",
                                            kind="money"),
                                          Q("architect_est", "Is an architect's or engineer's estimate available?", YND)]),
            Step(6, "Progress", [text("constr_stage", "What stage has construction reached?"),
                                 money("spent_so_far", "How much has been spent?"),
                                 money("more_contribution", "How much more can the customer contribute?")]),
            Step(7, "Next stage", [money("next_stage_funding", "How much funding is needed for the next stage?"),
                                   date("completion_date", "When does the customer expect to complete the work?")]),
        ], when=_is("hl_purpose", SELF_CONSTRUCTION)),
        checks(("salary_credits", sal), "ownership_proof", ("income_method", self_emp),
               ("Legal category", [Q("legal_cat", "What is the property's legal category?", LEGAL,
                                     when=_is("hl_purpose", NEW_PURCHASE, HL_BT, SELF_CONSTRUCTION))]),
               ("Property type", [Q("prop_type", "What type of property is it?",
                                    ["Flat", "Independent House", "Row House", "Other"],
                                    when=_is("hl_purpose", HL_BT))])),
    ],
    min_keys=["hl_purpose", "prop_pin", "agreement_value", "possession", "legal_cat", "market_value", "constr_cost",
              "bt_outstanding", "net_salary", "income_2y"],
    labels=LABELS, personal_keys=PERSONAL, name_keys=NAME_KEYS,
    derived_keys=derived("turnover_2y", "receipts_2y", "income_2y") | {"prop_type"}, derive=_hl_derive,
)


# ---------------------------------------------------------------------------------------------- 3.5 LAP
LAP_TYPES = ["Flat", "House", "Shop", "Office", "Mixed-use building", "Factory", "Warehouse", "Open plot", "Special-use"]
_PROP_USE = {"Flat": "Residential", "House": "Residential", "Shop": "Commercial", "Office": "Commercial",
             "Mixed-use building": "Commercial", "Special-use": "Commercial", "Factory": "Industrial",
             "Warehouse": "Industrial"}
LAP_LEGAL = ["NA", "GP", "Gaothan", "Gunthewari", "Industrial", "R-Zone", "Other", DK]
TERM, OVERDRAFT = "Term loan (TL)", "Overdraft (OD)"
on_bt = _is("lap_bt", "Balance transfer / top-up")
rented = _is("prop_occupancy", "Rented", "Partly rented")


def _lap_derive(c: dict) -> dict:
    _two_year_readers(c, "turnover_2y", "receipts_2y", "profit_2y")
    occ = c.get("prop_occupancy")
    if occ:
        c["occupancy"] = "Rented" if occ == "Partly rented" else occ      # the checklist's three values
    else:
        c.pop("occupancy", None)
    use = _PROP_USE.get(c.get("prop_type"))
    if use:
        c["prop_use"] = use
    else:
        c.pop("prop_use", None)                                             # an open plot: the type says it
    return c


LAP_CATEGORY = Category(
    loan_type="LAP",
    sections=[
        customer(),
        Section("A", "A. Customer profile", [
            Step(1, "Requirement", [Q("loan_amount", "How much does the customer need?"),
                                    Q("end_use", "For what purpose?", END_USE),
                                    date("needed_by", "By when?")]),
            _applicants(2, borrower="borrow"),
            Step(3, "PIN codes", [Q("pin", "What is the PIN code of the current residence?"),
                                  Q("perm_pin", "What is the PIN code of the permanent residence?"),
                                  Q("office_pin", "What is the PIN code of the workplace?", when=_not(biz)),
                                  Q("biz_pin", "What is the PIN code of the business?", when=biz)]),
            Step(4, "Salaried", [text("employer", "Who is the employer?", when=sal),
                                 Q("current_job_years", "How long has the customer worked there? (years)", when=sal),
                                 Q("net_salary", "What net monthly salary is received?", when=sal),
                                 Q("salary_mode", "Is it received by bank transfer or cash?",
                                   ["Bank Transfer", "Cheque", "Cash"], when=sal)]),
            Step(5, "Business", [text("biz_does", "What does the business do?", when=biz),
                                 Q("constitution", "How is it registered?", CONSTITUTIONS, when=biz),
                                 Q("business_years", "How long has it been operating? (years)", when=biz)]),
            Step(6, "Professional", [text("qualification", "What qualification does the customer hold?", when=prof),
                                     Q("practice_years", "How long have they been in practice? (years)", when=prof)]),
            Step(7, "Turnover or receipts and profit", [
                two_years("turnover_2y", "What was the annual turnover in each of the last two financial years?",
                          when=biz),
                two_years("receipts_2y", "What were the professional receipts in each of the last two financial years?",
                          when=prof),
                two_years("profit_2y", "What was the net profit in each of those years?", when=self_emp)]),
            Step(8, "Income documents", [ticks("income_docs", "Which income documents are available?",
                                               ["Salary slips", "ITRs", "GST returns", "Rent agreements",
                                                "Bank statements"])]),
            Step(9, "Obligations", [
                Q("existing_emi", "What are the total monthly EMIs? (0 if none)"),
                Q("card_dues", "How much is paid towards credit cards each month? (0 if none)", kind="money_dk"),
                Q("existing_ccod", "Is there an existing cash credit or overdraft limit?", ["Yes", "No"]),
                money("ccod_limit", "What is the limit?", when=_is("existing_ccod", "Yes")),
                money("ccod_util", "How much is outstanding on it?", when=_is("existing_ccod", "Yes"))]),
            credit(10, coapp=True),
        ]),
        Section("B", "B. Property offered as security", [
            Step(1, "Location and value", [Q("prop_pin", "What is the property's PIN code?"),
                                           Q("market_value", "What is its estimated market value?", kind="money_dk")]),
            Step(2, "Property type", [Q("prop_type", "What kind of property is it?", LAP_TYPES),
                                      text("special_use", "What is the special use (school, hospital, hotel, hostel "
                                                          "...)?", when=_is("prop_type", "Special-use"))]),
            Step(3, "Occupancy", [Q("prop_occupancy", "Is it self-occupied, rented, partly rented or vacant?",
                                    ["Self-occupied", "Rented", "Partly rented", "Vacant"])]),
            Step(4, "Owners", [text("prop_owner", "Who are the registered owners?"),
                               text("owner_relation", "How are they related to the borrower?"),
                               Q("all_owners_mortgage", "Are all owners willing to mortgage it?", YND)]),
            Step(5, "Areas and age", [text("plot_area", "What is the plot area?"),
                                      text("builtup_area", "What is the built-up area?"),
                                      Q("prop_age", "How old is the building? (years)"),
                                      text("constr_stage", "What is its current construction stage? (e.g. complete)")]),
            Step(6, "Approval and classification", [
                text("approving_authority", "Which authority approved the property?"),
                Q("legal_cat", "What land use or local classification appears in the records?", LAP_LEGAL)]),
            Step(7, "Documents", [ticks("prop_docs", "Which documents are available?",
                                        ["Registered deed", "Title chain", "Property card or 7/12 extract",
                                         "Sanctioned plan", "Occupancy certificate"])]),
            Step(8, "Title issues", [ticks("title_issues", "Are there any of these issues?",
                                           ["Title dispute", "Inheritance", "Power of attorney",
                                            "Leasehold restriction", "Differs from the sanctioned plan"])]),
            Step(9, "Existing mortgage", [
                Q("existing_mortgage", "Is the property already mortgaged?", ["Yes", "No"]),
                text("mortgage_lender", "Which lender holds the originals?", when=_is("existing_mortgage", "Yes")),
                money("mortgage_outstanding", "What amount is outstanding?", when=_is("existing_mortgage", "Yes"))]),
            Step(10, "Rent", [money("monthly_rent", "What monthly rent is credited?", when=rented),
                              text("tenant", "Who is the tenant?", when=rented),
                              count("lease_left_months", "How many months of the lease remain?", when=rented),
                              count("lockin_left_months", "How many months of the lock-in remain?", when=rented)]),
        ]),
        Section("facility", "Facility", [Step(1, "Facility", [
            Q("facility", "Does the customer want a term loan (TL) or an overdraft (OD)?", [TERM, OVERDRAFT]),
            Q("lap_bt", "Is it fresh, or a balance transfer or top-up of an existing LAP?",
              ["Fresh", "Balance transfer / top-up"])])]),
        Section("C", "C. LAP term loan", [
            Step(1, "Tenure", [Q("tenure_months", "What repayment tenure does the customer want? (months, or years)",
                                 kind="months_long")]),
            Step(2, "EMI", [money("affordable_emi", "What monthly EMI can the customer comfortably pay after existing "
                                                    "obligations?")]),
            Step(3, "Disbursal", [Q("disbursal", "Is the full amount needed at once or in stages?",
                                    ["At once", "In stages"]),
                                  text("stage_dates", "When is each payment due?", when=_is("disbursal", "In stages"))]),
            Step(4, "Repayment source", [text("income_source", "Which income source will cover the EMI?"),
                                         Q("income_regular", "Is that income regular or seasonal?",
                                           ["Regular", "Seasonal"])]),
        ], when=_is("facility", TERM)),
        Section("D", "D. LAP overdraft", [
            Step(1, "OD use", [money("od_use_normal", "How much does the customer expect to use in a normal month?"),
                               money("od_use_peak", "And at peak times?")]),
            Step(2, "Purpose and collections", [text("od_purpose", "What will the OD fund?"),
                                                text("collection_cycle", "When do collections come in to reduce it?")]),
            Step(3, "Bank credits", [money("credits_monthly", "What were the monthly business credits over the last "
                                                              "6-12 months?"),
                                     money("abb", "What was the average bank balance?")]),
            Step(4, "OD type", [Q("od_type", "Does the customer prefer a regular, dropline (reducing limit) or hybrid "
                                             "OD?", ["Regular", "Dropline", "Hybrid"])]),
            Step(5, "Repayment", [money("monthly_repay_capacity", "How much can the customer repay each month from cash "
                                                                  "flow?", when=_is("od_type", "Dropline", "Hybrid"))]),
            Step(6, "Existing CC/OD", [
                money("ccod_avg_util", "What is the average utilisation of the existing CC/OD?",
                      when=_is("existing_ccod", "Yes")),
                money("ccod_peak_util", "And the peak utilisation?", when=_is("existing_ccod", "Yes")),
                date("ccod_renewal", "When is its renewal date?", when=_is("existing_ccod", "Yes")),
                Q("ccod_excess", "Has the limit ever been exceeded?", YND, when=_is("existing_ccod", "Yes"))]),
        ], when=_is("facility", OVERDRAFT)),
        Section("E", "E. Balance transfer or top-up", [
            Step(1, "Existing LAP", [text("bt_lender", "Which lender holds the existing LAP?"),
                                     Q("bt_facility", "Is it a TL or an OD?", ["TL", "OD"]),
                                     date("bt_sanction_date", "When was it disbursed?")]),
            Step(2, "Amounts", [money("bt_orig_amount", "What was the original loan amount or limit?"),
                                money("bt_outstanding", "What is outstanding now?"),
                                money("bt_closure", "What amount is required to close it?")]),
            Step(3, "Rate and terms", [
                Q("bt_roi", "What is the current interest rate? (%)"),
                money("bt_emi", "What EMI is paid?", when=_is("bt_facility", "TL")),
                count("bt_tenure_left", "How many months of tenure remain?", when=_is("bt_facility", "TL")),
                money("bt_limit", "What limit applies?", when=_is("bt_facility", "OD")),
                date("bt_renewal", "When is the renewal date?", when=_is("bt_facility", "OD"))]),
            Step(4, "Transfer and top-up", [money("bt_transfer_amount", "How much should be transferred?"),
                                            money("bt_topup", "How much additional top-up is needed? (0 if none)"),
                                            text("bt_topup_purpose", "What will the top-up fund?",
                                                 when=_pos("bt_topup"))]),
            Step(5, "Facility after transfer", [Q("bt_switch", "Continue with the same facility, or switch?",
                                                  ["Same facility", "Switch TL to OD", "Switch OD to TL"])]),
            Step(6, "Priority", [Q("bt_priority", "What matters most to the customer?",
                                   ["Lower total cost", "Lower EMI", "Higher limit", "Flexibility to withdraw and repay"])]),
            Step(7, "Documents", [ticks("bt_docs", "Which are available?",
                                        ["Sanction letter", "Last 12 months' statements", "Foreclosure letter",
                                         "Lender's list of original property documents"])]),
        ], when=on_bt),
        checks(("salary_credits", sal), "ownership_proof", ("income_method", self_emp), "enquiries_6m"),
    ],
    min_keys=["market_value", "prop_type", "prop_pin", "legal_cat", "facility", "net_salary", "profit_2y"],
    labels=LABELS, personal_keys=PERSONAL, name_keys=NAME_KEYS,
    derived_keys=derived("turnover_2y", "receipts_2y", "profit_2y") | {"occupancy", "prop_use"}, derive=_lap_derive,
)


# ================================================================================================ stage 3
CHECK_Q.update({
    "age": Q("age", "What is the main promoter's or proprietor's age?"),
    "business_years": Q("business_years", "How many years has the business been operating?"),
    "salary_mode": Q("salary_mode", "How is the salary paid? (NEFT, IMPS and RTGS are Bank Transfer)",
                     ["Bank Transfer", "Cheque", "Cash"]),
})
CHECK_LABELS.update({"age": "Age", "business_years": "Business vintage", "salary_mode": "Salary mode"})


def _wc_facility(c: dict):
    fac = {"Cash credit (CC)": "Cash credit (CC)", "Overdraft (OD)": "Overdraft (OD)",
           "Working capital term loan": "Term loan (TL)"}.get(c.get("wc_facility"))
    if fac:
        c["facility"] = fac
    else:
        c.pop("facility", None)                     # LC / BG: no TL / CC / OD to match on


# ---------------------------------------------------------------------------------------------- 3.6 Working Capital
def _wc_derive(c: dict) -> dict:
    _two_year_readers(c, "turnover_2y", "profit_2y")
    _wc_facility(c)
    if c.get("loan_amount"):
        c["wc_limit"] = c["loan_amount"]            # the readers' name for the limit asked
    return c


WORKING_CAPITAL = Category(
    loan_type="Working Capital", profile=BUSINESS,
    sections=[
        customer("What is the borrower's name? (the business or the person)"),
        Section("common", "Working capital", [
            Step(1, "Facility", [
                Q("wc_facility", "Which facility does the customer need?",
                  ["Cash credit (CC)", "Overdraft (OD)", "Working capital term loan", "Letter of credit (LC)",
                   "Bank guarantee (BG)"]),
                text("end_use", "For what purpose?"),
                Q("loan_amount", "For what amount?")]),
            Step(2, "Business", [text("biz_does", "What does the business do?"),
                                 Q("constitution", "How is it registered?", CONSTITUTIONS),
                                 Q("business_years", "How long has it been operating? (years)")]),
            Step(3, "PIN codes", [Q("biz_pin", "What is the PIN code of the business premises?"),
                                  Q("collateral", "Is there property to offer as collateral? (No = collateral-free)",
                                    ["Yes", "No"]),
                                  Q("collateral_pin", "What is the collateral property's PIN code?",
                                    when=_is("collateral", "Yes"))]),
            Step(4, "Turnover and profit", [
                two_years("turnover_2y", "What was the turnover in each of the last two financial years?"),
                two_years("profit_2y", "What was the net profit in each of those years?"),
                money("gst_sales_ytd", "What are the current year's sales as per GST returns? (0 if not registered)")]),
            Step(5, "Working capital cycle", [
                count("stock_days", "For how many days does the business hold stock?"),
                count("debtor_days", "How many days do customers take to pay?"),
                count("creditor_days", "How many days of credit do suppliers give?")]),
            Step(6, "Current position", [money("stock", "What is the current value of stock?"),
                                         money("debtors", "What are the current receivables?"),
                                         money("creditors", "What are the current payables?"),
                                         money("peak_need", "How much extra funding is needed in peak months? (0 if "
                                                            "none)")]),
            Step(7, "Banking", [text("main_bank", "Which banks serve the business?"),
                                money("credits_monthly", "What were the average monthly business credits over the last "
                                                         "six months?"),
                                money("abb", "What was the average balance?"),
                                Q("existing_emi", "What are the total monthly EMIs? (0 if none)")]),
            Step(8, "Existing limits", [
                money("existing_limits", "What limits are already sanctioned? (0 if none)"),
                money("existing_outstanding", "How much of them is used?", when=_pos("existing_limits")),
                Q("wc_request", "Does the customer want a fresh limit, an enhancement or a takeover?",
                  ["Fresh", "Enhancement", "Takeover"])]),
            Step(9, "Credit record", [
                Q("cibil", "What are the promoters' CIBIL scores? (the main promoter's, or 'Not Checked')"),
                count("overdue_6m", "In the last 6 months, how many payments were overdue?", dk=True),
                Q("bounces_6m", "Were there any EMI or cheque bounces in the last 6 months?", YND),
                Q("excess_drawings", "Were there any excess drawings over the limit in the last 6 months?", YND),
                count("enquiries_6m", "How many credit enquiries were there in the last 6 months?", dk=True)]),
            Step(10, "Collateral", [
                text("collateral_owner", "Who owns the collateral?", when=_is("collateral", "Yes")),
                Q("collateral_value", "What is its estimated value?", when=_is("collateral", "Yes")),
                Q("collateral_mortgaged", "Is it already mortgaged?", YND, when=_is("collateral", "Yes"))]),
        ]),
        checks("age", "pin", "ownership_proof", "income_method"),
    ],
    min_keys=["wc_facility", "business_years", "turnover_2y", "profit_2y", "constitution"],
    labels=LABELS, personal_keys=PERSONAL | {"collateral_owner"}, name_keys=NAME_KEYS,
    derived_keys=derived("turnover_2y", "profit_2y") | {"facility", "wc_limit"}, derive=_wc_derive,
)


# ---------------------------------------------------------------------------------------------- 3.8 Car Loan
CAR_NEW, CAR_USED, CAR_REFI, CAR_BT = ("New car purchase", "Used car purchase", "Refinance of owned car",
                                       "Balance transfer / top-up")
_OLD_CAR_TXN = {"Refinance / top-up": CAR_REFI}        # the flowchart intake's option, in saved cases
PLATE = ["Personal / private (white plate)", "Commercial (yellow plate)"]
car_new, car_used, car_refi, car_bt = (_is("car_txn", CAR_NEW), _is("car_txn", CAR_USED), _is("car_txn", CAR_REFI),
                                       _is("car_txn", CAR_BT))
financed = _is("existing_hypo", "Financed")
closed_loan = _all(_is("existing_hypo", "Free"), _is("prior_loan", "Yes"))


def _car_derive(c: dict) -> dict:
    if c.get("car_txn") in _OLD_CAR_TXN:
        c["car_txn"] = _OLD_CAR_TXN[c["car_txn"]]
    txn = c.get("car_txn")
    c["loan_type"] = "New Car" if txn == CAR_NEW else "Used Car" if txn else "Car Loan"   # the lender products
    itr = _num(c.get("itr_income"))
    if c.get("profile") in (PROFESSIONAL, BUSINESS) and itr is not None:
        c["income_amt"] = _fmt(round(itr / 12))     # the yearly ITR income, a month at a time (eligibility reads it)
    else:
        c.pop("income_amt", None)
    if txn == CAR_BT:                               # the new loan: the closure amount plus any top-up asked
        closure, top = _num(c.get("bt_closure")), _num(c.get("topup_amount"))
        if closure is not None and top is not None:
            c["loan_amount"], c["loan_amount_from_bt"] = _fmt(closure + top), "Yes"
        else:
            c.pop("loan_amount", None), c.pop("loan_amount_from_bt", None)
    elif c.pop("loan_amount_from_bt", None):        # the request changed: that amount is not an answer to keep
        c.pop("loan_amount", None)
    return c


def _car_person(n, heading="Applicant") -> Step:
    return Step(n, heading, [
        Q("profile", "Is the applicant salaried or self-employed?", [SALARIED, PROFESSIONAL, BUSINESS]),
        Q("age", "What is the applicant's age?"),
        Q("pin", "What is the PIN code of the current residence?"),
        Q("office_pin", "What is the PIN code of the workplace or business?")])


def _car_income(n, heading="Income") -> Step:
    return Step(n, heading, [
        text("employer", "Who is the employer?", when=sal),
        Q("current_job_years", "How long has the applicant worked there? (years)", when=sal),
        Q("net_salary", "What is the net monthly salary?", when=sal),
        Q("business_years", "How long has the business operated? (years)", when=self_emp),
        Q("turnover", "What turnover appears in the latest financials?", when=self_emp, kind="money"),
        money("itr_income", "What net income appears in the latest financials (yearly, as per ITR)?", when=self_emp)])


def _car_credit(n) -> Step:
    return Step(n, "Credit record", [
        Q("cibil", "What is the CIBIL score? (number, or 'Not Checked')"),
        count("enquiries_1m", "How many loan enquiries were made in the past month?", dk=True),
        count("overdue_6m", "In the last six months, how many EMIs were late or returned?", dk=True),
        count("max_dpd_6m", "What was the most days past due in those 6 months?", when=_pos("overdue_6m"), dk=True)])


def _car_issues(n) -> Step:
    return Step(n, "Accidents and repairs", [
        Q("car_issues", "Has the car had any major accidents, flood damage, insurance claims or major repairs?", YND),
        text("car_issue_detail", "What are the details?", when=_is("car_issues", "Yes"))])


CAR_DOCS = ticks("income_docs", "Which income proofs are available?",
                 ["Recent bank statements", "Salary slips", "ITRs", "Other income proof"])

CAR = Category(
    loan_type="Car Loan", aliases=("New Car", "Used Car"),
    sections=[
        customer(),
        Section("request", "Requirement", [Step(1, "Requirement", [
            Q("car_txn", "Is it a new car purchase, a used car purchase, refinance of a car the customer owns, or a "
                         "balance transfer / top-up of an existing car loan?", [CAR_NEW, CAR_USED, CAR_REFI, CAR_BT])])]),
        Section("A", "A. New car", [
            Step(1, "Car", [text("car_make", "Which car make has the customer selected?"),
                            text("car_model", "Which model and variant?"),
                            Q("fuel_type", "Which fuel type?", ["Petrol", "Diesel", "CNG", "Electric", "Hybrid"])]),
            Step(2, "Registration and use", [
                Q("applicant_type", "Will the car be registered in an individual's or a business's name?",
                  ["Individual", "Proprietorship", "Partnership / LLP", "Private / Public Limited Company"]),
                Q("vehicle_use", "Will it be used privately or commercially?", PLATE)]),
            _car_person(3),
            _car_income(4, "Income"),                       # PDF questions 4 (salaried) and 5 (self-employed)
            Step(6, "Bank and income proof", [text("main_bank", "Which bank receives the customer's income?"), CAR_DOCS]),
            Step(7, "Obligations", [Q("existing_emi", "What are the total monthly EMIs? (0 if none)"),
                                    Q("card_dues", "What are the outstanding credit card dues? (0 if none)",
                                      kind="money_dk")]),
            _car_credit(8),
            Step(9, "Dealer", [text("dealer", "Which dealer is supplying the car?"),
                               text("reg_city", "In which city and state will it be registered?")]),
            Step(10, "Quotation", [money("exshowroom", "What ex-showroom price is on the dealer's quotation?"),
                                   money("reg_cost", "What registration cost?"),
                                   money("insurance_premium", "What insurance premium?"),
                                   money("accessories", "What accessory charges? (0 if none)")]),
            Step(11, "On-road price", [money("onroad", "What is the final on-road price after discounts and any "
                                                       "exchange?")]),
            Step(12, "Own contribution", [money("booking_advance", "How much has been paid as a booking advance?"),
                                          money("down_payment", "How much more can the customer contribute?")]),
            Step(13, "Loan", [Q("loan_amount", "What loan amount does the customer need?"),
                              ticks("loan_covers", "Which on-road costs should the loan cover?",
                                    ["Ex-showroom price", "Registration", "Insurance", "Accessories"])]),
            Step(14, "Tenure and EMI", [Q("tenure_months", "What tenure does the customer prefer? (months, or years)",
                                          kind="months_long"),
                                        money("affordable_emi", "What monthly EMI can they afford?")]),
            Step(15, "Delivery", [date("delivery_date", "When is delivery expected?"),
                                  date("payment_due", "By what date must the dealer receive payment?")]),
        ], when=car_new),
        Section("B", "B. Used car", [
            Step(1, "Car", [text("car_make", "What is the car's make?"), text("car_model", "Model and variant?"),
                            Q("mfg_year", "Manufacture year?"), date("reg_date", "First registration date?")]),
            Step(2, "Seller", [text("rc_owner", "Who is the registered owner?"),
                               Q("seller_type", "Is the customer buying from the owner or through a dealer?",
                                 ["Individual", "Dealer"])]),
            Step(3, "Price and valuation", [money("car_price", "What is the seller's asking price?"),
                                            money("valuation", "What is the car's independent valuation?", dk=True)]),
            Step(4, "Loan", [Q("loan_amount", "What loan amount does the customer want?"),
                             money("down_payment", "What down payment?"),
                             Q("tenure_months", "What repayment tenure? (months, or years)", kind="months_long")]),
            _car_person(5, "Buyer"),
            _car_income(6, "Occupation and income"),
            Step(7, "EMIs", [Q("existing_emi", "What are the buyer's total monthly EMIs? (0 if none)"),
                             money("affordable_emi", "How much additional EMI can they afford?")]),
            _car_credit(8),
            Step(9, "Owners and odometer", [count("owner_no", "How many registered owners has the car had?"),
                                            count("km_run", "What is its odometer reading (km)?")]),
            _car_issues(10),
            Step(11, "Documents", [ticks("used_docs", "Which are available?",
                                         ["Registration certificate (RC)", "Insurance policy", "Service records"])]),
            Step(12, "Registration state", [
                text("reg_city", "Where is the car registered?"),
                Q("state_move", "Will it move to another state?", ["Yes", "No"]),
                text("noc_status", "What is the status of the RTO no-objection certificate (NOC)?",
                     when=_is("state_move", "Yes"))]),
            Step(13, "Seller's car loan", [
                Q("existing_hypo", "Is the car free, or does the seller have a car loan on it?", ["Free", "Financed"]),
                text("hypo_lender", "Who is the lender?", when=financed),
                money("hypo_outstanding", "What amount will close it?", when=financed),
                Q("foreclosure_letter", "Is a foreclosure letter available?", YND, when=financed)]),
            Step(14, "Closed loan", [
                Q("prior_loan", "Was there a car loan earlier that has been closed?", ["Yes", "No"],
                  when=_is("existing_hypo", "Free")),
                Q("lender_noc", "Is the lender's NOC available?", YND, when=closed_loan),
                Q("rc_shows_lender", "Does the RC still show the lender's name?", YND, when=closed_loan)]),
            Step(15, "Use", [Q("current_reg_use", "Is the car registered for private or commercial use now?",
                               ["Private", "Commercial"]),
                             Q("vehicle_use", "How does the buyer intend to use it?", PLATE)]),
        ], when=car_used),
        Section("C", "C. Refinance of an owned car", [
            Step(1, "Requirement", [Q("loan_amount", "How much cash does the customer need?"),
                                    text("topup_purpose", "For what purpose?"),
                                    date("needed_by", "By when?")]),
            Step(2, "Ownership", [text("rc_owner", "Whose name appears on the RC?"),
                                  Q("applicant_is_owner", "Is the RC owner the one applying for the loan?",
                                    ["Yes", "No"])]),
            _car_person(3),
            _car_income(4, "Occupation and income"),
            Step(5, "Income proof", [CAR_DOCS]),
            Step(6, "EMIs and tenure", [Q("existing_emi", "What are the existing monthly EMIs? (0 if none)"),
                                        money("affordable_emi", "What new EMI would be comfortable?"),
                                        Q("tenure_months", "And what tenure? (months, or years)", kind="months_long")]),
            _car_credit(7),
            Step(8, "Car", [text("car_make", "What is the car's make?"), text("car_model", "Model and variant?"),
                            Q("mfg_year", "Manufacture year?"), date("reg_date", "First registration date?")]),
            Step(9, "History", [date("purchase_date", "When did the customer buy the car?"),
                                count("owner_no", "How many owners has it had?"),
                                count("km_run", "What is its odometer reading (km)?")]),
            Step(10, "Registration and use", [text("reg_city", "Where is it registered and kept?"),
                                              Q("vehicle_use", "Is it used privately or commercially?", PLATE)]),
            Step(11, "Value", [money("valuation", "What is the car's estimated market value?", dk=True),
                               Q("recent_valuation", "Is a recent independent valuation available?", YND)]),
            _car_issues(12),
            Step(13, "Loan on the car", [
                Q("existing_hypo", "Is any loan still outstanding against the car?", ["Free", "Financed"]),
                text("refi_lender", "Who is the lender?", when=financed),
                money("refi_outstanding", "What is the closure amount?", when=financed)]),
            Step(14, "Repaid loan", [
                Q("prior_loan", "Was an earlier loan on the car repaid?", ["Yes", "No"],
                  when=_is("existing_hypo", "Free")),
                Q("lender_noc", "Is the lender's NOC available?", YND, when=closed_loan),
                Q("rc_shows_lender", "Does the RC still show the lender's name?", YND, when=closed_loan)]),
            Step(15, "Documents and inspection", [
                ticks("refi_docs", "Which are available?", ["Registration certificate (RC)", "Current insurance policy"]),
                text("inspection_place", "Where can the lender inspect the car?")]),
        ], when=car_refi),
        Section("D", "D. Balance transfer or top-up", [
            Step(1, "Request", [Q("bt_kind", "Does the customer want a balance transfer only, a top-up from the "
                                             "current lender, or a transfer with a top-up?",
                                  ["Balance transfer only", "Top-up from the current lender",
                                   "Transfer with a top-up"])]),
            Step(2, "Current loan", [text("refi_lender", "Who is the current lender?"),
                                     text("borrowers", "Who are the borrowers?"),
                                     date("refi_disb_date", "When was the car loan disbursed?")]),
            Step(3, "Amounts", [money("refi_orig_amount", "What was the original loan amount?"),
                                Q("refi_orig_tenure", "And the original tenure? (months)", kind="months"),
                                money("refi_outstanding", "How much principal is outstanding today?")]),
            Step(4, "Rate and EMI", [Q("bt_roi", "What is the current interest rate? (%)"),
                                     money("refi_emi", "What is the monthly EMI?"),
                                     count("bt_tenure_left", "How many months of tenure remain?")]),
            Step(5, "Repayment record", [count("refi_emis_paid", "How many EMIs have been paid?"),
                                         Q("refi_delays", "Were any late or returned in the last 12 months?", YND)]),
            Step(6, "Foreclosure", [money("bt_closure", "What is the foreclosure amount, including charges?"),
                                    date("quote_valid_till", "Until what date is the quote valid?")]),
            Step(7, "Top-up", [money("topup_amount", "How much additional cash does the customer need after settling "
                                                     "the old loan? (0 if none)"),
                               text("topup_purpose", "For what purpose?", when=_pos("topup_amount"))]),
            Step(8, "Priority", [Q("bt_priority", "What matters most to the customer?",
                                   ["Lower total cost", "Lower EMI", "Shorter tenure", "Higher top-up"])]),
            _car_person(9),
            _car_income(10, "Occupation and income"),
            Step(11, "Other EMIs", [Q("existing_emi", "How much does the applicant pay in other monthly EMIs, excluding "
                                                      "this car's EMI? (0 if none)")]),
            Step(12, "Credit", [Q("cibil", "What is the applicant's latest CIBIL score? (number, or 'Not Checked')"),
                                count("enquiries_1m", "How many loan enquiries were made in the past month?", dk=True)]),
            Step(13, "Car", [text("car_make", "What is the car's make?"), text("car_model", "Model?"),
                             date("reg_date", "First registration date?"),
                             count("km_run", "Odometer reading (km)?"),
                             money("valuation", "Current estimated value?", dk=True)]),
            Step(14, "RC and use", [text("rc_owner", "Whose name appears on the RC?"),
                                    text("reg_city", "Where is the car registered?"),
                                    Q("vehicle_use", "Is it used privately or commercially?", PLATE)]),
            Step(15, "Documents", [ticks("bt_docs", "Which documents are available?",
                                         ["Sanction letter", "Repayment schedule", "Latest loan statement",
                                          "Foreclosure letter", "RC", "Insurance policy"])]),
        ], when=car_bt),
        checks(("salary_mode", sal), ("constitution", self_emp), "ownership_proof", "enquiries_6m",
               ("Missing items", [
                   text("missing_owner", "Who will provide any missing answers or documents? (None if nothing is "
                                         "missing)"),
                   date("missing_due", "By what date?", when=lambda c: str(c.get("missing_owner") or "").strip().lower()
                        not in ("", "none", "nil", "no", "nothing", "na", "n/a"))])),
    ],
    min_keys=["car_txn", "onroad", "car_price", "valuation", "refi_outstanding", "net_salary", "itr_income"],
    labels=LABELS, personal_keys=PERSONAL | {"dealer", "rc_owner", "hypo_lender", "refi_lender", "borrowers",
                                            "inspection_place"},
    name_keys=NAME_KEYS | {"dealer", "hypo_lender", "refi_lender"},
    derived_keys={"income_amt", "loan_amount", "loan_amount_from_bt"}, derive=_car_derive,
)


# ---------------------------------------------------------------------------------------------- 3.9 Commercial Vehicle
CV_TYPES = ["Pickup / mini-truck / light goods", "Medium or heavy truck / trailer", "Tipper / dumper / transit mixer",
            "Refrigerated truck / insulated van", "Tanker", "Bus", "Taxi / cab / auto / passenger van"]
CV_REQ = ["New vehicle", "Used vehicle", "Refinance of an owned vehicle", "Balance transfer / top-up"]
cv_type = lambda t: _is("veh_type", t)          # noqa: E731
cv_req = lambda r: _is("cv_request", r)         # noqa: E731


def _cv_derive(c: dict) -> dict:
    req = c.get("cv_request")
    c["veh_cond"] = "New" if req == CV_REQ[0] else "Used" if req else c.get("veh_cond")
    if not c["veh_cond"]:
        c.pop("veh_cond")
    cost = {CV_REQ[0]: "onroad", CV_REQ[1]: "seller_price", CV_REQ[2]: "valuation"}.get(req)
    v = _num(c.get(cost)) if cost else None
    if v:
        c["veh_cost"] = _fmt(v)                     # the LTV base the readers use
    else:
        c.pop("veh_cost", None)
    return c


def _three(section_key, title, when, *steps) -> Section:
    return Section(section_key, title, [Step(i, h, qs) for i, (h, qs) in enumerate(steps, 1)], when=when)


COMMERCIAL_VEHICLE = Category(
    loan_type="Commercial Vehicle", profile=BUSINESS,
    sections=[
        customer("What is the borrower's name? (the business or the person)"),
        Section("common", "Common questions", [
            Step(1, "Requirement", [Q("loan_amount", "What loan amount does the customer need?"),
                                    text("veh_use", "For what purpose?"),
                                    Q("tenure_months", "For how many years? (months, or years)", kind="months_long")]),
            Step(2, "Borrower", [Q("applicant_type", "Who will borrow?",
                                   ["Individual", "Proprietorship", "Partnership / LLP",
                                    "Private / Public Limited Company"]),
                                 Q("age", "What is the applicant's age?")]),
            Step(3, "PIN codes and registration", [
                Q("pin", "What is the residential PIN code?"),
                Q("biz_pin", "What is the business PIN code?"),
                Q("op_base_pin", "What is the vehicle's operating-base PIN code?"),
                text("rto", "Where will the vehicle be registered?")]),
            Step(4, "Experience", [Q("buyer_type", "Is this the customer's first commercial vehicle?",
                                     ["First-Time Buyer", "Fleet Owner"]),
                                   Q("cv_experience_years", "How many years of experience do they have?", kind="years"),
                                   Q("cv_experience_role", "As a driver, an owner or a fleet operator?",
                                     ["Driver", "Owner", "Fleet operator"])]),
            Step(5, "Fleet", [count("fleet_total", "How many vehicles does the customer own? (0 if none)"),
                              count("fleet_financed", "How many are financed?", when=_pos("fleet_total")),
                              Q("existing_emi", "What is the fleet's total monthly EMI? (0 if none)")]),
            Step(6, "Proposed vehicle", [text("veh_model", "What are the vehicle's make, model and variant?"),
                                         Q("mfg_year", "What is its manufacture year?"),
                                         Q("fuel_type", "Which fuel type?",
                                           ["Diesel", "Petrol", "CNG", "Electric", "Other"])]),
            Step(7, "Income", [Q("turnover", "What turnover did the customer report last year?", kind="money"),
                               Q("net_profit", "And net profit?", kind="money"),
                               Q("biz_income", "How much business income is credited to the bank each month?")]),
            Step(8, "Cash for the EMI", [money("emi_capacity", "After operating expenses and all existing EMIs, how "
                                                               "much cash is available each month for the new EMI?")]),
            _car_credit(9),
            Step(10, "Records", [ticks("cv_records", "Which records are available to verify the case?",
                                       ["Bank statements", "ITRs", "Freight bills", "Trip records",
                                        "Customer contracts"])]),
        ]),
        Section("type", "Vehicle type", [Step(1, "Vehicle type", [
            Q("veh_type", "Which type of vehicle is it?", CV_TYPES)])]),
        _three("t1", "Light goods vehicle", cv_type(CV_TYPES[0]),
               ("Goods and routes", [text("cv_goods", "What goods will it carry, what payload, on which routes?")]),
               ("Trips", [Q("trip_source", "Who will provide the trips?",
                            ["Delivery contract", "Aggregator", "Daily market work"])]),
               ("Earnings", [count("trips_month", "How many paid trips are expected per month?"),
                             money("rate_per_trip", "What is the rate per trip?"),
                             text("cost_payer", "Who pays for fuel and loading?")])),
        _three("t2", "Truck or trailer", cv_type(CV_TYPES[1]),
               ("Cargo and trips", [text("cv_goods", "What cargo, payload and routes?"),
                                    count("trips_month", "How many loaded trips a month?")]),
               ("Freight and payment", [money("rate_per_trip", "What freight rate will the customer earn per trip?"),
                                        Q("empty_return_pct", "How often will it return empty? (% of trips)",
                                          kind="percent"),
                                        count("payment_days", "How many days do customers take to pay?")]),
               ("Quotation", [Q("quote_complete", "Does the quotation cover the complete vehicle?",
                                ["Complete vehicle", "Chassis, body, tractor and trailer priced separately"])])),
        _three("t3", "Tipper, dumper or transit mixer", cv_type(CV_TYPES[2]),
               ("Work order", [text("hirer", "Which contractor or project will hire the vehicle?"),
                               count("contract_months_left", "How many months remain on the work order?")]),
               ("Payment basis", [Q("pay_basis", "Is the customer paid per trip, tonne, cubic metre or day?",
                                    ["Per trip", "Per tonne", "Per cubic metre", "Per day"]),
                                  Q("min_work", "Is any minimum work guaranteed?", YND)]),
               ("Working days", [count("working_days", "How many working days a month, including the monsoon?"),
                                 text("cost_payer", "Who pays for fuel and maintenance?")])),
        _three("t4", "Refrigerated vehicle", cv_type(CV_TYPES[3]),
               ("Goods and contract", [text("cv_goods", "What goods, at what temperature?"),
                                       text("hirer", "Who is the customer under the transport contract?")]),
               ("Costs", [money("chassis_cost", "What does the chassis cost?"),
                          money("body_cost", "And the insulated body?"),
                          money("reefer_cost", "And the refrigeration unit?")]),
               ("Contract income", [money("contract_revenue", "What monthly revenue does the contract provide?"),
                                    count("contract_months_left", "For how many more months?"),
                                    money("net_monthly", "What remains after fuel, refrigeration, driver and "
                                                         "maintenance?")])),
        _three("t5", "Tanker", cv_type(CV_TYPES[4]),
               ("Liquid and routes", [text("cv_goods", "What liquid, what capacity, on which routes?")]),
               ("Hire", [text("hirer", "Who will hire the tanker?"),
                         money("rate_per_trip", "What is the rate per trip (or per litre)?"),
                         count("contract_months_left", "How many months of contract remain?")]),
               ("Tank", [text("tank_builder", "Who will build the tank?"),
                         money("body_cost", "What does the tank cost, separately from the chassis?"),
                         text("cargo_approvals", "Which cargo-specific approvals are available?")])),
        _three("t6", "Bus", cv_type(CV_TYPES[5]),
               ("Use and seats", [Q("bus_use", "Will it serve a school, an employer or a public route?",
                                    ["School", "Employer", "Public route"]),
                                  count("seats", "What seating capacity is required?")]),
               ("Permit", [text("permit", "What contract or route permit is available?"),
                           date("permit_expiry", "When does it expire?"),
                           count("trips_day", "How many trips a day?")]),
               ("Collections", [money("net_monthly", "What monthly collections remain after fuel and staff, including "
                                                     "holiday months?")])),
        _three("t7", "Taxi, cab or auto", cv_type(CV_TYPES[6]),
               ("Bookings", [Q("operation_model", "Will it run through an aggregator, a corporate contract, a fixed "
                                                  "route or direct bookings?",
                               ["Aggregator", "Corporate contract", "Fixed route", "Direct bookings"])]),
               ("Driver and use", [Q("driver", "Will the owner drive or hire a driver?",
                                     ["Owner drives", "Hired driver"]),
                                   count("trips_day", "How many paid trips a day?")]),
               ("Net income", [money("net_monthly", "What monthly income remains after commission, fuel, driver and "
                                                    "maintenance?")])),
        Section("request", "Loan type", [Step(1, "Loan type", [
            Q("cv_request", "Is it a new vehicle, a used vehicle, refinance of a vehicle the customer owns, or a "
                            "balance transfer / top-up?", CV_REQ)])]),
        _three("A", "A. New vehicle", cv_req(CV_REQ[0]),
               ("On-road cost", [money("onroad", "What is the total on-road cost (chassis, body, registration, "
                                                 "insurance, accessories)?")]),
               ("Contribution", [money("paid_so_far", "How much has the customer paid?"),
                                 money("down_payment", "How much more can they contribute?"),
                                 date("dealer_due", "When are the dealer and body builder due to be paid?")])),
        _three("B", "B. Used vehicle", cv_req(CV_REQ[1]),
               ("Vehicle", [money("seller_price", "What is the seller's price?"),
                            money("valuation", "What is its independent valuation?", dk=True),
                            date("reg_date", "First registration date?"),
                            count("km_run", "Kilometres run?"),
                            Q("car_issues", "Any major accident or repair history?", YND)]),
               ("Papers", [text("rc_owner", "Who owns the vehicle?"),
                           ticks("veh_docs_current", "Which are current?", ["RC", "Fitness certificate", "Permit",
                                                                           "Insurance"]),
                           Q("seller_noc_pending", "Is any seller loan or transfer NOC pending?", YND)])),
        _three("C", "C. Refinance", cv_req(CV_REQ[2]),
               ("RC and value", [text("rc_owner", "Whose name appears on the RC?"),
                                 money("valuation", "What is the vehicle's current valuation?", dk=True)]),
               ("Earlier loan", [Q("existing_hypo", "Is the vehicle loan-free, or does an earlier lender still appear on "
                                                    "the RC?", ["Free", "Financed"]),
                                 text("closure_proof", "What closure proof or NOC is available?")])),
        _three("D", "D. Balance transfer or top-up", cv_req(CV_REQ[3]),
               ("Current loan", [text("refi_lender", "Who is the current lender?"),
                                 money("bt_closure", "What is the foreclosure amount?"),
                                 Q("bt_roi", "Interest rate? (%)"),
                                 money("refi_emi", "EMI?"),
                                 count("bt_tenure_left", "Months of tenure remaining?")]),
               ("Transfer or top-up", [Q("bt_kind", "A transfer, a top-up, or both?",
                                         ["Transfer", "Top-up", "Both"]),
                                       money("topup_amount", "How much additional cash is needed after closing the old "
                                                             "loan? (0 if none)")])),
        checks("business_years", "ownership_proof", "enquiries_6m", "income_method"),
    ],
    min_keys=["veh_type", "cv_request", "buyer_type", "biz_income", "onroad", "seller_price", "valuation"],
    labels=LABELS, personal_keys=PERSONAL | {"rc_owner", "refi_lender", "hirer"},
    name_keys=NAME_KEYS | {"refi_lender"},
    derived_keys={"veh_cond", "veh_cost"}, derive=_cv_derive,
)


# ---------------------------------------------------------------------------------------------- 3.10 Construction Equipment
CE_TYPES = ["Excavator / backhoe loader", "Wheel loader / skid-steer / bulldozer", "Crane",
            "Concrete batching plant / pump", "Road roller / paver / grader", "Crusher / screening plant",
            "Piling rig / drilling"]
CE_REQ = ["New equipment", "Used equipment", "Refinance of owned equipment", "Balance transfer / top-up"]
ce_type = lambda t: _is("equipment", t)         # noqa: E731
ce_req = lambda r: _is("ce_request", r)         # noqa: E731


def _ce_derive(c: dict) -> dict:
    _two_year_readers(c, "turnover_2y", "profit_2y")
    req = c.get("ce_request")
    if req:
        c["equip_cond"] = "New" if req == CE_REQ[0] else "Used"
    cost = {CE_REQ[0]: "invoice_amt", CE_REQ[1]: "seller_price", CE_REQ[2]: "valuation"}.get(req)
    v = _num(c.get(cost)) if cost else None
    if v:
        c["equip_cost"] = _fmt(v)
    else:
        c.pop("equip_cost", None)
    return c


CONSTRUCTION_EQUIPMENT = Category(
    loan_type="Construction Equipment", profile=BUSINESS,
    sections=[
        customer("What is the borrower's name? (the business or the person)"),
        Section("common", "Common questions", [
            Step(1, "Requirement", [Q("loan_amount", "What loan amount does the customer need?"),
                                    text("end_use", "For what purpose?"),
                                    Q("tenure_months", "Over what tenure? (months, or years)", kind="months_long")]),
            Step(2, "Borrower", [Q("applicant_type", "Who will borrow?",
                                   ["Individual", "Proprietorship", "Partnership / LLP",
                                    "Private / Public Limited Company"]),
                                 Q("age", "What is the proprietor's or main promoter's age?")]),
            Step(3, "PIN codes and site", [Q("biz_pin", "What is the business PIN code?"),
                                           Q("site_pin", "What is the project site's PIN code?"),
                                           date("site_by_date", "When must the equipment reach the site?")]),
            Step(4, "Experience", [Q("first_machine", "Is this the customer's first machine?", ["Yes", "No"]),
                                   Q("business_years", "How many years have they worked as a contractor, operator or "
                                                       "equipment owner?")]),
            Step(5, "Machines owned", [count("units_owned", "How many machines does the customer already own? (0 if "
                                                            "none)"),
                                       count("ce_financed", "How many are financed?", when=_pos("units_owned")),
                                       Q("existing_emi", "What are the total monthly EMIs? (0 if none)")]),
            Step(6, "Proposed machine", [text("manufacturer", "What is the machine's make?"),
                                         text("model", "Model?"), text("capacity", "Capacity?"),
                                         Q("mfg_year", "Year of manufacture?")]),
            Step(7, "Use and work orders", [Q("ce_use", "Will the machine serve the customer's own project or be hired "
                                                        "out?", ["Own project", "Hired out"]),
                                            Q("work_orders", "Are work orders or hire agreements available?", YND)]),
            Step(8, "Turnover and receipts", [
                two_years("turnover_2y", "What was the turnover in each of the last two financial years?"),
                two_years("profit_2y", "And the net profit?"),
                money("credits_monthly", "What do recent bank statements show as monthly business receipts?")]),
            Step(9, "Cash for the EMI", [money("emi_capacity", "After fuel, operator wages, repairs and existing EMIs, "
                                                               "how much can the customer pay monthly toward the new "
                                                               "loan?")]),
            _car_credit(10),
        ]),
        Section("type", "Equipment type", [Step(1, "Equipment type", [
            Q("equipment", "Which type of equipment is it?", CE_TYPES)])]),
        _three("e1", "Excavator or backhoe loader", ce_type(CE_TYPES[0]),
               ("Work", [text("ce_work", "What work will it do, and what bucket capacity or attachments are needed?")]),
               ("Billable hours", [count("billable_month", "How many billable hours a month?"),
                                   money("rate_unit", "At what hourly rate?"),
                                   Q("min_work", "Are any minimum hours guaranteed?", YND)]),
               ("Running costs", [text("cost_payer", "Who pays for diesel, the operator and transport between sites?")])),
        _three("e2", "Loader or bulldozer", ce_type(CE_TYPES[1]),
               ("Work", [text("ce_work", "What material or terrain, and what bucket or blade capacity?")]),
               ("Earnings", [Q("pay_basis", "Will the customer earn per hour, shift or tonne?",
                               ["Per hour", "Per shift", "Per tonne"]),
                             text("workload", "What monthly workload is confirmed?")]),
               ("Shifts and wear", [count("shifts", "How many shifts will it run?"),
                                    text("cost_payer", "Who bears tyres, tracks and maintenance?")])),
        _three("e3", "Crane", ce_type(CE_TYPES[2]),
               ("Lift", [text("ce_work", "What loads, at what height and radius, and what crane capacity?")]),
               ("Hire", [text("hirer", "Who is hiring the crane?"),
                         count("contract_months_left", "How many months of hire are confirmed?"),
                         money("rate_unit", "What monthly hire charge is agreed?")]),
               ("Other costs", [text("cost_payer", "Who pays for transport, assembly, dismantling and idle days?")])),
        _three("e4", "Concrete batching plant or pump", ce_type(CE_TYPES[3]),
               ("Output", [text("ce_work", "What output (m³ an hour), and for a pump what height or reach?")]),
               ("Volume and rate", [text("workload", "What monthly concrete volume is confirmed?"),
                                    money("rate_unit", "What rate per cubic metre or shift?")]),
               ("Supply and setup", [text("cost_payer", "Own plant or another supplier, and who pays for site setup and "
                                                        "shifting?")])),
        _three("e5", "Road roller, paver or grader", ce_type(CE_TYPES[4]),
               ("Project", [text("hirer", "Which road project, and who issued the work order?"),
                            count("contract_months_left", "How many months of project time remain?")]),
               ("Specification", [text("ce_work", "What paving width, roller capacity or grader specification?")]),
               ("Billable days", [count("billable_month", "How many billable days a month after monsoon downtime?"),
                                  money("rate_unit", "What rate per day or shift?")])),
        _three("e6", "Crusher or screening plant", ce_type(CE_TYPES[5]),
               ("Material and capacity", [text("ce_work", "What material, and what capacity in tonnes an hour?")]),
               ("Raw material and permits", [text("raw_material", "Where will the raw material come from?"),
                                             text("site_permissions", "Which site permissions or operating approvals "
                                                                      "are available?")]),
               ("Orders and margin", [text("workload", "How many tonnes a month are covered by orders?"),
                                      money("rate_unit", "What margin per tonne remains after power, diesel and wear "
                                                         "parts?")])),
        _three("e7", "Piling rig or drilling", ce_type(CE_TYPES[6]),
               ("Ground", [text("ce_work", "What pile diameter, drilling depth and ground conditions?")]),
               ("Work order", [text("workload", "How many piles or drilling metres are confirmed?"),
                               money("rate_unit", "At what rate?"),
                               text("payment_terms", "What payment schedule does the work order give?")]),
               ("Delays", [text("cost_payer", "Who pays for mobilisation, tooling and downtime if the ground delays the "
                                              "work?")])),
        Section("request", "Loan type", [Step(1, "Loan type", [
            Q("ce_request", "Is it new equipment, used equipment, refinance of equipment the customer owns, or a "
                            "balance transfer / top-up?", CE_REQ)])]),
        _three("A", "A. New equipment", ce_req(CE_REQ[0]),
               ("Delivered cost", [money("invoice_amt", "What is the total delivered cost (GST, attachments, freight, "
                                                        "installation) as per the quotation?")]),
               ("Contribution", [money("advance_paid", "How much advance has been paid?"),
                                 money("margin", "What further amount will the customer contribute?"),
                                 date("supplier_due", "When is the supplier payment due?")])),
        _three("B", "B. Used equipment", ce_req(CE_REQ[1]),
               ("Machine", [money("seller_price", "What is the seller's price?"),
                            money("valuation", "Independent valuation?", dk=True),
                            count("operating_hours", "Operating hours?"),
                            text("repair_history", "Major repair history? (None if none)")]),
               ("Ownership", [text("rc_owner", "Who owns the machine?"),
                              Q("serial_match", "Do the invoice and serial number match?", YND),
                              Q("seller_noc_pending", "Is any existing lender's loan or NOC pending?", YND)])),
        _three("C", "C. Refinance", ce_req(CE_REQ[2]),
               ("Cash and machine", [money("valuation", "What is the machine's current valuation?", dk=True),
                                     Q("machine_condition", "Its condition?", ["Good", "Average", "Poor"]),
                                     count("operating_hours", "Operating hours?")]),
               ("Ownership proof", [text("closure_proof", "What invoice or ownership proof is available?"),
                                    Q("charge_released", "Has any earlier lender released its charge?", YND)])),
        _three("D", "D. Balance transfer or top-up", ce_req(CE_REQ[3]),
               ("Current loan", [text("refi_lender", "Who is the existing lender?"),
                                 money("bt_closure", "Foreclosure amount?"),
                                 Q("bt_roi", "Interest rate? (%)"),
                                 money("refi_emi", "EMI?"),
                                 count("bt_tenure_left", "Months of tenure remaining?")]),
               ("Transfer or top-up", [Q("bt_kind", "A transfer, a top-up, or both?", ["Transfer", "Top-up", "Both"]),
                                       money("topup_amount", "How much additional cash, and for what? (0 if none)")])),
        checks("pin", "ownership_proof", "enquiries_6m", "income_method"),
    ],
    min_keys=["equipment", "ce_request", "business_years", "invoice_amt", "seller_price", "valuation", "turnover_2y"],
    labels=LABELS, personal_keys=PERSONAL | {"rc_owner", "refi_lender", "hirer"},
    name_keys=NAME_KEYS | {"refi_lender", "manufacturer"},
    derived_keys=derived("turnover_2y", "profit_2y") | {"equip_cond", "equip_cost"}, derive=_ce_derive,
)


# ================================================================================================ stage 4
CHECK_Q.update({
    "cibil": Q("cibil", "What is the main promoter's CIBIL score? (number, or 'Not Checked')"),
    "existing_emi": Q("existing_emi", "What is the total monthly EMI of the borrower's and promoters' existing loans? "
                                      "(0 if none)"),
    "owner_profile": Q("profile", "What is the owner's profile?", [SALARIED, PROFESSIONAL, BUSINESS]),
})
CHECK_LABELS.update({"cibil": "CIBIL", "existing_emi": "Existing EMIs", "owner_profile": "Owner's profile"})


# ---------------------------------------------------------------------------------------------- 3.11 Education Loan
EDU_INDIA, EDU_ABROAD, EDU_BT = "Study in India", "Study abroad", "Balance transfer / additional funding"
edu_in, edu_ab, edu_bt = _is("edu_path", EDU_INDIA), _is("edu_path", EDU_ABROAD), _is("edu_path", EDU_BT)
CURRENCIES = ["INR", "USD", "GBP", "EUR", "CAD", "AUD", "Other"]
RELATIONS = ["Parent", "Spouse", "Sibling", "Other relative", "Other"]


def _edu_derive(c: dict) -> dict:
    path = c.get("edu_path")
    if path == EDU_INDIA:
        c["country"] = "India"
    # the full course cost: tuition with hostel, equipment and other fees (India), or with living, travel and
    # insurance (abroad)
    parts = [_num(c.get(k)) for k in ("tuition", "hostel_fees", "equipment_fees", "living_exp", "other_fees")]
    in_rupees = path == EDU_INDIA or c.get("cost_currency") == "INR"
    if in_rupees and all(p is not None for p in parts[:1]) and any(p is not None for p in parts):
        c["course_cost"] = _fmt(sum(p for p in parts if p is not None))    # never converted from another currency
    else:
        c.pop("course_cost", None)
    sec = {"Collateral-free": "Unsecured", "Can offer security": "Secured"}.get(c.get("edu_security"))
    if sec:
        c["edu_secured"] = sec
    else:
        c.pop("edu_secured", None)
    return c


def _edu_family(n_coapp, n_job, n_income, n_emi, n_credit, n_security, abroad=False) -> List[Step]:
    """The co-applicant's questions (PDF A9-A14 / B10-B14): the co-applicant is the borrower the lender assesses, so
    `age`, `profile`, `cibil` and `existing_emi` are theirs. n_income None: the work and income are one PDF question
    (abroad's B11), asked under one heading."""
    steps = [
        Step(n_coapp, "Co-applicant", [
            text("coapplicant", "Who will be the co-applicant?"),
            Q("age", "What is the co-applicant's age?"),
            Q("coapp_relation", "How are they related to the student?", RELATIONS)]
            + ([Q("coapp_pin", "What is the co-applicant's residential PIN code?")] if abroad else [])),
        Step(n_job, "Co-applicant's work", [
            Q("profile", "What is the co-applicant's occupation?", [SALARIED, PROFESSIONAL, BUSINESS]),
            Q("coapp_years", "How long in the current job or business? (years)", kind="years")]),
        Step(n_income, "Co-applicant's income", [
            Q("coapp_income", "What is the co-applicant's yearly income (net salary × 12, or ITR income)?"),
            ticks("income_docs", "What income proof is available?",
                  ["Salary slips", "ITRs", "Bank statements", "Form 16"])]),
        Step(n_emi, "Co-applicant's obligations", [
            Q("existing_emi", "How much does the co-applicant pay in monthly EMIs? (0 if none)"),
            money("other_dues", "What other outstanding dues do they have? (0 if none)")]
            + ([money("edu_loan_existing", "Any existing education loan obligations? (0 if none)")] if abroad else [])),
        Step(n_credit, "Credit scores", [
            Q("cibil", "What is the co-applicant's CIBIL score? (number, or 'Not Checked')"),
            text("student_cibil", "What is the student's CIBIL score, if available? (or Not available)"),
            count("overdue_6m", "In the last six months, how many payments were overdue?", dk=True)]),
        Step(n_security, "Security", [
            Q("edu_security", "Does the family need a collateral-free loan, or can it offer security?",
              ["Collateral-free", "Can offer security"]),
            text("collateral_owner", "Who owns the security?", when=_is("edu_security", "Can offer security")),
            text("collateral_location", "Where is it located?",
                 when=_all(_is("edu_security", "Can offer security"), lambda c: abroad)),
            Q("edu_collateral_value", "What is its estimated value?", when=_is("edu_security", "Can offer security"))]),
    ]
    if n_income is None:
        job, income = steps[1], steps[2]
        steps[1:3] = [Step(n_job, "Co-applicant's work and income", job.questions + income.questions)]
    return steps


EDUCATION = Category(
    loan_type="Education Loan",
    sections=[
        customer("What is the student's name?"),
        Section("path", "Requirement", [Step(1, "Requirement", [
            Q("edu_path", "Is it for study in India, study abroad, or a balance transfer / additional funding of an "
                          "existing education loan?", [EDU_INDIA, EDU_ABROAD, EDU_BT])])]),
        Section("A", "A. Study in India", [
            Step(1, "Student", [Q("student_age", "What is the student's age?"),
                                Q("pin", "What is the student's current residential PIN code?"),
                                Q("perm_pin", "And the permanent residential PIN code?")]),
            Step(2, "Course", [text("course", "Which course?"), text("specialization", "Which specialisation?"),
                               text("institute", "Which institution?"), text("campus", "Which campus?")]),
            Step(3, "Admission", [Q("admission", "Is admission confirmed or provisional?",
                                    ["Confirmed", "Provisional", "Not yet"]),
                                  Q("admission_letter", "Is the admission letter available?", YND)]),
            Step(4, "Academics", [Q("academic_score", "What were the student's latest marks? (% or CGPA)",
                                    kind="text"),
                                  text("entrance_rank", "What entrance exam rank? (None if none)"),
                                  Q("backlogs_gaps", "Are there any backlogs or study gaps?", YND)]),
            Step(5, "Dates and mode", [date("course_start", "When does the course start?"),
                                       date("course_end", "When does it finish?"),
                                       Q("course_mode", "Is it full-time, part-time or online?",
                                         ["Full-time", "Part-time", "Online"])]),
            Step(6, "Costs", [Q("tuition", "What is the total tuition as per the fee schedule?"),
                              money("hostel_fees", "Hostel? (0 if none)"),
                              money("equipment_fees", "Equipment? (0 if none)"),
                              money("other_fees", "Other compulsory expenses? (0 if none)")]),
            Step(7, "Funding", [money("edu_paid", "How much has already been paid?"),
                                money("family_contribution", "How much more can the family contribute?"),
                                money("scholarship", "What scholarship or stipend is confirmed? (0 if none)")]),
            Step(8, "Loan", [Q("loan_amount", "What loan amount is required?"),
                             money("first_due", "How much is due by the first payment deadline?")]),
            *_edu_family(9, 10, 11, 12, 13, 14),
            Step(15, "Repayment", [Q("interest_during_course", "Can the family pay interest during the course?", YND),
                                   text("emi_start_pref", "When would it prefer to start full EMIs?")]),
        ], when=edu_in),
        Section("B", "B. Study abroad", [
            Step(1, "Student", [Q("student_age", "What is the student's age?"),
                                text("citizenship", "What is the student's citizenship?"),
                                Q("pin", "What is the student's current residential PIN code?"),
                                Q("perm_pin", "And the permanent residential PIN code?")]),
            Step(2, "University and course", [text("country", "Which country?"), text("institute", "Which university?"),
                                              text("campus", "Which campus?"), text("course", "Which course?"),
                                              text("intake", "Which intake?")]),
            Step(3, "Offer", [Q("offer_type", "Is the offer conditional or unconditional?",
                                ["Unconditional", "Conditional"]),
                              text("pending_conditions", "Which admission conditions are still pending?",
                                   when=_is("offer_type", "Conditional"))]),
            Step(4, "Academics and tests", [Q("academic_score", "What are the student's academic marks? (% or CGPA)",
                                              kind="text"),
                                            text("test_scores", "Entrance or language test scores (GRE, IELTS ...)?"),
                                            Q("backlogs_gaps", "Any backlogs or study gaps?", YND)]),
            Step(5, "Dates and qualification", [date("course_start", "When does the course start?"),
                                                date("course_end", "When does it finish?"),
                                                text("qualification_awarded", "What qualification will the student "
                                                                              "receive?")]),
            Step(6, "Costs in the destination currency", [
                Q("cost_currency", "In which currency are the costs?", CURRENCIES),
                Q("tuition", "What is the full-course tuition, in that currency?"),
                money("living_exp", "Estimated living costs, in that currency?"),
                money("other_fees", "Travel and insurance, in that currency?")]),
            Step(7, "Funding", [money("edu_paid", "How much has already been paid?"),
                                money("scholarship", "What scholarship is confirmed? (0 if none)"),
                                money("family_contribution", "How much more will the family contribute?")]),
            Step(8, "Loan and first payment", [Q("loan_amount", "What loan amount is needed, in rupees?"),
                                               text("first_payment", "What must be paid first, in which currency, and "
                                                                     "by when?")]),
            Step(9, "Visa", [text("visa_status", "What is the visa status?"),
                             ticks("visa_needs", "Does the student need any of these before the visa appointment?",
                                   ["Sanction letter", "Proof of funds", "Deposit"])]),
            *_edu_family(10, 11, None, 12, 13, 14, abroad=True),
            Step(15, "Repayment", [text("interest_payer", "Who will pay any interest during the course?"),
                                   Q("tenure_months", "What repayment tenure does the family prefer? (months, or "
                                                      "years)", kind="months_long")]),
        ], when=edu_ab),
        Section("C", "C. Balance transfer or additional funding", [
            Step(1, "Current loan", [text("bt_lender", "Which lender holds the education loan?"),
                                     text("coapplicant", "Who are the borrower and co-applicant?")]),
            Step(2, "Goal", [Q("edu_bt_goal", "What does the customer want?",
                               ["Lower borrowing cost", "Different EMI or tenure", "Additional funding",
                                "Release of collateral"])]),
            Step(3, "Course", [text("course", "What course?"), text("institute", "At which institution?"),
                               text("country", "In which country?"),
                               Q("course_status", "Is the course ongoing or completed?", ["Ongoing", "Completed"])]),
            Step(4, "Where they live", [text("student_location", "Where does the student live now?"),
                                        Q("pin", "What is the co-applicant's residential PIN code in India?")]),
            Step(5, "Sanction and disbursal", [money("bt_orig_amount", "What amount was originally sanctioned?"),
                                               money("bt_disbursed", "How much was disbursed?"),
                                               money("bt_undrawn", "How much is still available to draw? (0 if none)")]),
            Step(6, "Closure", [money("bt_outstanding", "What is the principal outstanding?"),
                                money("unpaid_interest", "Unpaid interest?"),
                                money("bt_closure", "Total closure amount, as per the latest statement?")]),
            Step(7, "Rate and stage", [Q("bt_roi", "What interest rate applies? (%)"),
                                       Q("edu_stage", "Is the loan in the study period, the moratorium or EMI "
                                                      "repayment?", ["Study period", "Moratorium", "EMI repayment"])]),
            Step(8, "Payments", [money("bt_emi", "What interest or EMI is due each month?"),
                                 count("bt_tenure_left", "How many months of repayment remain?")]),
            Step(9, "Record", [Q("bt_bounce_12m", "Was any payment late or missed in the last 12 months?", YND),
                               Q("overdue", "Is anything overdue today?", YND)]),
            Step(10, "Additional funding", [
                text("topup_purpose", "What expense will additional funding cover?",
                     when=_is("edu_bt_goal", "Additional funding")),
                Q("loan_amount", "How much is required in all (closure plus any additional funding)?"),
                date("needed_by", "When is it due?", when=_is("edu_bt_goal", "Additional funding"))]),
            Step(11, "Student's job", [
                Q("student_employed", "Is the student employed?", ["Yes", "No"]),
                text("student_employer", "Who is the employer?", when=_is("student_employed", "Yes")),
                text("student_job_country", "In which country?", when=_is("student_employed", "Yes")),
                money("student_salary", "What is the net monthly salary?", when=_is("student_employed", "Yes")),
                Q("salary_currency", "In which currency?", CURRENCIES, when=_is("student_employed", "Yes"))]),
            Step(12, "Co-applicant's income and EMIs", [
                Q("age", "What is the co-applicant's age?"),
                Q("profile", "What is the co-applicant's occupation?", [SALARIED, PROFESSIONAL, BUSINESS]),
                Q("coapp_income", "What is the co-applicant's documented yearly income?"),
                Q("existing_emi", "What other monthly EMIs do the student and co-applicant pay? (0 if none)")]),
            Step(13, "Credit scores", [Q("cibil", "What is the co-applicant's latest credit score? (or 'Not Checked')"),
                                       text("student_cibil", "And the student's, if available? (or Not available)")]),
            Step(14, "Collateral", [text("collateral_owner", "What collateral is pledged, and who owns it? (None if "
                                                             "none)"),
                                    Q("edu_collateral_value", "What is its current estimated value? (0 if none)",
                                      kind="money"),
                                    text("originals_held", "Which originals does the lender hold?")]),
            Step(15, "Documents", [ticks("bt_docs", "Which are available?",
                                         ["Sanction letter", "Disbursement history", "Loan statement",
                                          "Repayment schedule", "Foreclosure letter"])]),
        ], when=edu_bt),
        checks(("salary_mode", sal), "ownership_proof"),
    ],
    min_keys=["edu_path", "course", "country", "coapp_income", "tuition", "bt_outstanding"],
    labels=LABELS, personal_keys=PERSONAL | {"coapplicant", "institute", "collateral_owner", "student_employer"},
    name_keys=NAME_KEYS | {"institute"},
    derived_keys={"country", "course_cost", "edu_secured"}, derive=_edu_derive,
)


# ---------------------------------------------------------------------------------------------- 3.12 LRD
TENANT_CATS = ["Bank", "MNC", "Corporate", "Retail Brand", "Government", "Other"]


def _lrd_derive(c: dict) -> dict:
    net = _num(c.get("net_rent_credited"))
    if net is not None:
        c["monthly_rent"] = _fmt(net)               # LRD eligibility reads the rent that actually reaches the owner
    else:
        c.pop("monthly_rent", None)
    if c.get("constitution") in CONSTITUTIONS and not c.get("profile"):
        c["profile"] = BUSINESS                     # an entity owner
    return c


LRD_CATEGORY = Category(
    loan_type="LRD",
    sections=[
        customer("What is the owner's name? (the person or the entity)"),
        Section("common", "Lease rental discounting", [
            Step(1, "Requirement", [Q("lrd_kind", "Is it a fresh LRD, a balance transfer or a top-up?",
                                      ["Fresh", "Balance transfer", "Top-up"]),
                                    Q("loan_amount", "What amount?"),
                                    text("end_use", "For what purpose?"),
                                    Q("tenure_months", "Over what tenure? (months, or years)", kind="months_long")]),
            Step(2, "Owner", [text("prop_owner", "Who owns the property?"),
                              Q("constitution", "What is the borrower's legal structure?", ["Individual"] + CONSTITUTIONS),
                              Q("coowners_consent", "Will all co-owners consent to the mortgage and the assignment of "
                                                    "rent?", YND)]),
            Step(3, "Property", [Q("prop_type", "What type of property is it?",
                                   ["Office", "Shop / showroom", "Warehouse", "Industrial", "Mixed-use", "Other"]),
                                 Q("prop_pin", "What is its PIN code?"),
                                 Q("market_value", "What is its estimated market value?")]),
            Step(4, "Tenants", [Q("leased_share", "How much of the property is leased? (%)", kind="percent"),
                                text("tenant", "Who are the tenants?"),
                                Q("tenant_cat", "What kind of tenant is the main one?", TENANT_CATS),
                                count("tenants_count", "How many tenants?"),
                                money("gross_rent", "How much monthly rent do they pay in all?")]),
            Step(5, "Leases", [Q("lease_registered", "Is each lease registered?", YND),
                               date("lease_start", "When did the main lease start?"),
                               date("lease_expiry", "When does it expire?"),
                               date("lockin_expiry", "When does the lock-in end?")]),
            Step(6, "Exit and renewal", [Q("early_exit", "Can either party end the lease early?", YND),
                                         count("notice_months", "How many months' notice?",
                                               when=_is("early_exit", "Yes")),
                                         Q("renewal_option", "Are there renewal options?", YND)]),
            Step(7, "Rent received", [money("base_rent", "What is the monthly base rent, excluding GST and "
                                                         "maintenance?"),
                                      money("net_rent_credited", "How much reaches the owner's bank account after TDS "
                                                                 "and other deductions?")]),
            Step(8, "Escalation", [date("next_escalation", "When is the next rent increase?"),
                                   Q("rent_escalation", "By how much will rent rise? (%)"),
                                   Q("rent_free_due", "Are any rent-free periods still due?", YND)]),
            Step(9, "Deposit", [money("security_deposit", "What security deposit or advance rent does the owner hold?"),
                                Q("deposit_adjustable", "Can the tenant adjust it against future rent?", YND)]),
            Step(10, "Rent account", [text("rent_bank", "Which bank receives the rent?"),
                                      Q("rent_delays_12m", "Do the last 12 months' statements show any delayed, missed "
                                                           "or partial payments?", YND)]),
            Step(11, "Escrow", [Q("escrow_ok", "Can the rent be assigned to the lender and paid into an escrow "
                                               "account?", YND),
                                Q("tenant_ack", "Will the tenant acknowledge the arrangement?", YND)]),
            Step(12, "Owner's expenses", [money("owner_expenses_year", "What does the owner pay from the rent each "
                                                                       "year (property tax, insurance, maintenance)?")]),
            Step(13, "Existing loan", [
                Q("existing_loan", "Is the property already mortgaged or the rent already assigned?", ["Yes", "No"]),
                text("mortgage_lender", "Which lender?", when=_is("existing_loan", "Yes")),
                money("mortgage_outstanding", "What is outstanding?", when=_is("existing_loan", "Yes")),
                money("bt_emi", "What is the EMI?", when=_is("existing_loan", "Yes")),
                money("bt_closure", "What is the closure amount?", when=_is("existing_loan", "Yes"))]),
            Step(14, "Other EMIs and credit", [
                Q("existing_emi", "What other monthly EMIs does the borrower pay? (0 if none)"),
                count("overdue_6m", "How many recent overdues or missed payments do the credit reports show?", dk=True)]),
            Step(15, "Documents", [ticks("lrd_docs", "Which are available for review?",
                                         ["Lease deeds and amendments", "Rent statements", "Title documents",
                                          "Sanctioned plan", "Occupancy certificate", "Property tax receipts"])]),
        ]),
        checks(("owner_profile", lambda c: c.get("constitution") == "Individual"), "age", "pin", "cibil"),
    ],
    min_keys=["market_value", "net_rent_credited", "tenant_cat", "prop_pin"],
    labels=LABELS, personal_keys=PERSONAL | {"tenant"}, name_keys=NAME_KEYS,
    derived_keys={"monthly_rent", "profile"}, derive=_lrd_derive,
)


# ---------------------------------------------------------------------------------------------- 3.13 Construction Finance
def _cf_derive(c: dict) -> dict:
    land, cash = _num(c.get("promoter_land")), _num(c.get("promoter_cash"))
    if land is not None and cash is not None:
        c["promoter_contribution"] = _fmt(land + cash)
    else:
        c.pop("promoter_contribution", None)
    sold, got = _num(c.get("sold_value")), _num(c.get("collection"))
    if sold is not None and got is not None:
        c["receivables"] = _fmt(max(sold - got, 0))
    else:
        c.pop("receivables", None)
    appr = c.get("approvals")
    if appr:
        c["rera"] = "Yes" if "RERA registration" in appr else "No"
    else:
        c.pop("rera", None)
    return c


CONSTRUCTION_FINANCE = Category(
    loan_type="Construction Finance", profile=BUSINESS,
    sections=[
        customer("What is the developer's name? (the borrowing entity)"),
        Section("common", "Construction finance", [
            Step(1, "Requirement", [Q("loan_amount", "How much construction finance is needed?"),
                                    text("project_phase", "For which project phase?"),
                                    date("first_disbursement", "When is the first disbursement required?")]),
            Step(2, "Borrower and track record", [
                text("developer", "Which entity will borrow?"), text("promoters", "Who are its promoters?"),
                count("proj_completed", "How many similar projects have they completed?"),
                count("on_time_completed", "How many of them on time?")]),
            Step(3, "Location and use", [Q("project_pin", "What is the project's PIN code?"),
                                         Q("project_use", "Is it residential, commercial or mixed-use?",
                                           ["Residential", "Commercial", "Mixed-use"])]),
            Step(4, "Land", [Q("land_owned", "Who owns the land?",
                               ["The developer", "A landowner, under a development agreement", "A landowner, with consent"]),
                             ticks("land_docs", "Which are available?",
                                   ["Title deed", "Development agreement", "Landowner consent"])]),
            Step(5, "Approvals", [ticks("approvals", "Which approvals are in place for this phase?",
                                        ["RERA registration", "Sanctioned plans", "Commencement permission",
                                         "Other applicable approvals"])]),
            Step(6, "Units", [count("units_total", "How many units are planned?"),
                              text("saleable_area", "What is the total saleable area?"),
                              Q("developer_share", "What share belongs to the developer under any landowner agreement? "
                                                   "(%)", kind="percent")]),
            Step(7, "Project cost", [Q("project_cost", "What is the total project cost, including land, construction, "
                                                       "approvals and interest?"),
                                     money("cost_to_complete", "How much remains to be spent?")]),
            Step(8, "Promoter contribution", [money("promoter_land", "How much have the promoters put in as land?"),
                                              money("promoter_cash", "And in cash?"),
                                              date("promoter_balance_by", "When will they bring in the remaining "
                                                                          "funds?")]),
            Step(9, "Progress", [Q("pct_complete", "What percentage of construction is complete?"),
                                 text("remaining_work", "What work remains?"),
                                 date("committed_completion", "What completion date has been committed to buyers?")]),
            Step(10, "Sales", [count("units_sold", "How many units are booked or sold?"),
                               money("sold_value", "What is their agreement value?"),
                               Q("collection", "How much has been collected?"),
                               money("collections_overdue", "How much is overdue?")]),
            Step(11, "Unsold stock", [count("unsold_units", "How many developer-owned units remain unsold?"),
                                      money("recent_rate", "What price per sq ft have recent sales achieved?"),
                                      count("sold_6m", "How many units sold in the last six months?")]),
            Step(12, "Cash plan", [text("cash_plan", "Quarter by quarter, how much cash is needed for construction and "
                                                     "how much is expected from buyers?"),
                                   date("repay_start", "When can loan repayment begin?")]),
            Step(13, "Existing project lenders", [
                Q("existing_proj_loan", "Do other lenders already fund the project?", ["Yes", "No"]),
                Q("proj_loan_detail", "Which lenders, and what is outstanding?", when=_is("existing_proj_loan", "Yes")),
                text("charge_holder", "Who holds a charge over the land, unsold units or collections?",
                     when=_is("existing_proj_loan", "Yes"))]),
            Step(14, "Other commitments", [text("other_commitments", "What other loans, guarantees or project "
                                                                     "commitments do the developer and promoters have? "
                                                                     "(None if none)"),
                                           Q("group_overdue", "Any overdues or repayment delays?", YND)]),
            Step(15, "Documents", [ticks("cf_docs", "Which are available?",
                                         ["Project report", "Engineer-certified cost-to-complete",
                                          "Unit-wise sales and collection records", "Project bank statements"])]),
        ]),
        checks("age", "pin", "cibil", "existing_emi"),
    ],
    min_keys=["project_cost", "pct_complete", "approvals", "project_pin"],
    labels=LABELS, personal_keys=PERSONAL | {"developer", "promoters", "charge_holder", "proj_loan_detail"},
    name_keys=NAME_KEYS | {"developer"},
    derived_keys={"promoter_contribution", "receivables", "rera"}, derive=_cf_derive,
)


# ---------------------------------------------------------------------------------------------- 3.14 the business loans
def _business(loan_type: str) -> Category:
    """A business intake (app/rag/business_intake.py, NEW_LOAN_TYPES_PROMPT.md) served from the registry unchanged:
    the same questions in the same order, its own figures, checks and derived answers. It needs NEW_LOAN_TYPES=on,
    as its figures, red flags and lender checks do."""
    from app.rag import business_intake as bi
    from app.rag.questionnaire import COMMON                 # by then defined: categories loads at its end
    common = [Q(q.key, bi.COMMON_TEXT.get(q.key, q.text), q.options, q.when) for q in COMMON
              if q.key in bi.COMMON_KEYS and q.key != "loan_type"]
    heads = {"name": "Name", "mobile": "Mobile", "pin": "Home PIN", "age": "Age", "overdue": "Current overdue",
             "settled": "Settled / written off", "urgency": "Urgency"}
    sections = [Section("customer", "Customer", [Step(i, heads.get(c.key, c.key), [c])
                                                 for i, c in enumerate(common, 1)])]
    sections.append(Section("intake", loan_type, [Step(n, title, list(qs)) for n, title, qs in bi.STEPS[loan_type]]))
    return Category(
        loan_type=loan_type, sections=sections, min_keys=list(bi.MIN_KEYS[loan_type]), labels=dict(bi.LABELS),
        personal_keys=set(bi.PERSONAL_KEYS), name_keys=set(bi.NAME_KEYS),
        derived_keys=set(bi.kept_keys({"loan_type": loan_type})), derive=bi.sync, enabled=bi.is_on)


for _cat in (PERSONAL_LOAN, BUSINESS_LOAN, PROFESSIONAL_LOAN, HOME_LOAN, LAP_CATEGORY,
             WORKING_CAPITAL, CAR, COMMERCIAL_VEHICLE, CONSTRUCTION_EQUIPMENT,
             EDUCATION, LRD_CATEGORY, CONSTRUCTION_FINANCE):
    register(_cat)
# The business loans need questionnaire.COMMON: questionnaire imports this module at its end, so they register when
# it does (register_business below).


def register_business():
    from app.rag import business_intake as bi
    for lt in bi.TYPES:
        register(_business(lt))
