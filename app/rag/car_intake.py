"""Car Loan customer intake, from Car_Loan_Flowchart_Questions.pdf and Car_Loan_Profile_Intake_Flowchart.pdf.

The partner picks "Car Loan" in the case questionnaire; from then on the questions follow the flowchart, in its
order:

  basic customer questions
  -> requirement: new car / used car / refinance or top-up            (car_txn)
  -> salaried / self-employed                                        (profile)
       self-employed: files ITR? yes -> ITR evidence, no -> NIP profile (files_itr)
  -> residence: owned or family-owned / rented / resi-cum-office      (residence_type)
  -> vehicle use: personal (white plate) / commercial (yellow plate)  (vehicle_use)
  -> credit history and obligations
  -> documents and consistency check
  -> complete? no / gaps -> NOT COMPLETE (what is missing, who provides it, by when)
               yes       -> READY FOR LENDER MATCHING

Matching stays a separate step ("Find suitable banks"), run by the existing rules engine and policy search on
verified, dated lender policies. The answers use the field names that engine already reads (loan_amount, age,
cibil, overdue, settled, existing_emi, onroad, valuation, net_salary, income_amt, ...), and the requirement sets
the product the lender policies are filed under: a new car is "New Car"; a used car, and the refinance or
top-up of a car the customer already owns, are "Used Car".

A question that is skipped is an open item, not an answer: once who provides it and by when is recorded, lenders
can be matched ("Ready to match, with open items"), and the case is complete when it is answered (the case
sheet's Change asks it again). A conflict with the documents, or exceptions not reviewed, stop matching. Every document question records the evidence status: available, will be
provided later (then who provides it and by when is asked), or not available (an exception to review).
"""
import re
from datetime import date, datetime
from typing import List, Optional

from app.rag.eligibility import ASSUMPTIONS, emi, num, num_list
from app.rag.question_spec import Q, YND

CAR_TYPES = ("Car Loan", "New Car", "Used Car")      # "Car Loan" until the requirement is known
NEW, USED, REFI = "New car purchase", "Used car purchase", "Refinance / top-up"
CAR_PRODUCT = {NEW: "New Car", USED: "Used Car", REFI: "Used Car"}
PERSONAL, COMMERCIAL = "Personal / private (white plate)", "Commercial (yellow plate)"
OWNED, RENTED, RESI_OFFICE = "Owned / family-owned", "Rented", "Resi-cum-office / separate premises"
DOC = ["Available", "Will provide later", "Not available"]
SELF_EMPLOYED = ("Self-Employed Professional", "Self-Employed Business")
YN = ["Yes", "No"]

BASIC, NEED, INCOME, EVIDENCE = "Basic details", "Car requirement", "Income", "Income evidence"
RESIDENCE, USE, CREDIT, DOCS = "Residence and premises", "Vehicle use", "Credit history", "Documents and consistency"


def is_car(case) -> bool:
    return case.get("loan_type") in CAR_TYPES


def _is(key, *values):
    return lambda c: c.get(key) in values


def _all(*conds):
    return lambda c: all(f(c) for f in conds)


_new, _used, _refi = _is("car_txn", NEW), _is("car_txn", USED), _is("car_txn", REFI)
_any_txn = _is("car_txn", NEW, USED, REFI)
_salaried, _self = _is("profile", "Salaried"), _is("profile", *SELF_EMPLOYED)
_owned, _rented, _office = _is("residence_type", OWNED), _is("residence_type", RENTED), _is("residence_type", RESI_OFFICE)
_personal, _commercial = _is("vehicle_use", PERSONAL), _is("vehicle_use", COMMERCIAL)


def _q(section, key, text, options=None, when=None, label=None, kind=None):
    return Q(key, text, options, when, section, label, kind)


# The flowchart, in order. A key that appears twice (the flowchart repeats a question in two branches) is asked
# once, where it first applies.
FLOW: List[Q] = [
    # ---------------- basic customer questions
    _q(BASIC, "name", "What is the customer's full name?", label="Name"),
    _q(BASIC, "mobile", "What is the customer's mobile number?", label="Mobile"),
    _q(BASIC, "city", "What is the customer's current city?", label="City"),
    _q(BASIC, "pin", "What is the customer's current residential PIN code?", label="PIN code"),
    _q(BASIC, "res_address", "What is the customer's current residential address?", label="Residential address"),
    _q(BASIC, "perm_address_diff", "Is the permanent address different from the current address?", YN,
       label="Permanent address different"),
    _q(BASIC, "perm_address", "What is the permanent address?", when=_is("perm_address_diff", "Yes"),
       label="Permanent address"),
    _q(BASIC, "years_at_address", "How long has the customer lived at the current address (years)?",
       label="Years at current address", kind="years"),
    _q(BASIC, "age", "What is the customer's age?", label="Age"),
    _q(BASIC, "applicant_type", "What is the applicant type?",
       ["Individual", "Proprietorship", "Partnership / LLP", "Private / Public Limited Company"], label="Applicant type"),
    _q(BASIC, "loan_amount", "How much loan does the customer need?", label="Loan amount"),
    _q(BASIC, "tenure_months", "For what tenure (months)?", label="Tenure (months)", kind="months"),
    _q(BASIC, "affordable_emi", "What EMI can the customer afford each month?", label="Affordable EMI"),
    _q(BASIC, "down_payment", "How much down payment can the customer contribute? (0 for a refinance)",
       label="Down payment"),
    _q(BASIC, "down_payment_source", "What is the source of the down payment?",
       ["Savings", "Sale / exchange of the old car", "Family support", "Business funds", "Borrowed",
        "Not applicable (refinance)", "Other"], label="Down payment source"),
    _q(BASIC, "existing_emi", "What is the total monthly EMI / obligation on existing loans and credit cards? "
                              "(0 if none)", label="Existing monthly obligations"),

    # ---------------- which type of car-loan requirement
    _q(NEED, "car_txn", "Which type of car-loan requirement does the customer have?", [NEW, USED, REFI],
       label="Requirement"),
    _q(NEED, "car_make", "What is the car's make?", when=_any_txn, label="Make"),
    _q(NEED, "car_model", "What are the model and variant?", when=_any_txn, label="Model / variant"),
    # new car purchase
    _q(NEED, "fuel_type", "What is the fuel type?", ["Petrol", "Diesel", "CNG", "Electric", "Hybrid"], when=_new,
       label="Fuel type"),
    _q(NEED, "exshowroom", "What is the ex-showroom price?", when=_new, label="Ex-showroom price"),
    _q(NEED, "onroad", "What is the on-road price?", when=_new, label="On-road price"),
    _q(NEED, "dealer", "Which dealer is selling the car (name and location)?", when=_new, label="Dealer"),
    _q(NEED, "quotation", "Is there a dated quotation / proforma invoice?", YN, when=_new, label="Dated quotation"),
    _q(NEED, "quotation_expiry", "When does the quotation expire?", when=_all(_new, _is("quotation", "Yes")),
       label="Quotation valid until", kind="date"),
    _q(NEED, "vehicle_use", "Is the car for personal or commercial use?", [PERSONAL, COMMERCIAL], when=_new,
       label="Vehicle use"),
    # used car purchase
    _q(NEED, "mfg_year", "What is the manufacturing year?", when=_used, label="Manufacturing year"),
    _q(NEED, "reg_date", "What is the registration date?", when=_is("car_txn", USED, REFI), label="Registration date",
       kind="date"),
    _q(NEED, "car_price", "What is the purchase price?", when=_used, label="Purchase price"),
    _q(NEED, "valuation", "What is the estimated valuation / IDV?", when=_used, label="Valuation / IDV", kind="money"),
    _q(NEED, "seller_type", "Is the seller a dealer or an individual?", ["Dealer", "Individual"], when=_used,
       label="Seller"),
    _q(NEED, "owner_no", "How many owners has the car had?", when=_used, label="Number of owners", kind="count"),
    _q(NEED, "km_run", "What is the odometer reading (km)?", when=_used, label="Odometer (km)"),
    _q(NEED, "car_condition", "What condition is the car in?", ["Excellent", "Good", "Average", "Poor"], when=_used,
       label="Condition"),
    _q(NEED, "existing_hypo", "Is the car free, or financed (hypothecation on the RC)?", ["Free", "Financed"],
       when=_used, label="Free or financed"),
    _q(NEED, "hypo_outstanding", "What is the outstanding on the seller's car loan?",
       when=_all(_used, _is("existing_hypo", "Financed")), label="Seller's loan outstanding"),
    _q(NEED, "car_issues", "Any known accident, insurance claim, challan or registration issue?", YND, when=_used,
       label="Accident / claim / challan / RC issue"),
    _q(NEED, "car_issue_detail", "What are the details?", when=_all(_used, _is("car_issues", "Yes")),
       label="Issue details"),
    # refinance / top-up
    _q(NEED, "valuation", "What is the car's current valuation / IDV?", when=_refi, label="Valuation / IDV", kind="money"),
    _q(NEED, "refi_lender", "Which lender finances the car now?", when=_refi, label="Current lender"),
    _q(NEED, "refi_outstanding", "What is the outstanding on that loan?", when=_refi, label="Outstanding"),
    _q(NEED, "refi_outstanding_date", "As of what date is that outstanding?", when=_refi, label="Outstanding as of",
       kind="date"),
    _q(NEED, "refi_orig_amount", "What was the original loan amount?", when=_refi, label="Original loan amount"),
    _q(NEED, "refi_orig_tenure", "What was the original tenure (months)?", when=_refi, label="Original tenure (months)",
       kind="months"),
    _q(NEED, "refi_emi", "What is the current EMI?", when=_refi, label="Current EMI"),
    _q(NEED, "refi_disb_date", "When was the loan disbursed?", when=_refi, label="Disbursement date", kind="date"),
    _q(NEED, "refi_emis_paid", "How many EMIs have been paid?", when=_refi, label="EMIs paid", kind="count"),
    _q(NEED, "refi_delays", "Any delays or bounces on this loan?", YND, when=_refi, label="Delays / bounces"),
    _q(NEED, "refi_delay_detail", "When, and have they been regularised?", when=_all(_refi, _is("refi_delays", "Yes")),
       label="Delay details"),
    _q(NEED, "doc_refi", "Can the customer provide the latest loan statement and foreclosure letter?", DOC,
       when=_refi, label="Loan statement & foreclosure letter"),
    _q(NEED, "topup_amount", "How much top-up is required? (0 if none)", when=_refi, label="Top-up"),
    _q(NEED, "topup_purpose", "What is the top-up for?",
       when=lambda c: _refi(c) and (num(c.get("topup_amount")) or 0) > 0, label="Top-up purpose"),

    # ---------------- salaried or self-employed
    _q(INCOME, "profile", "Is the customer salaried or self-employed?",
       ["Salaried", "Self-Employed Professional", "Self-Employed Business"], label="Profile"),
    _q(INCOME, "employer", "Which company does the customer work for?", when=_salaried, label="Employer"),
    _q(INCOME, "designation", "What is the designation?", when=_salaried, label="Designation"),
    _q(INCOME, "joining_date", "When did the customer join this employer?", when=_salaried, label="Joining date",
       kind="date"),
    _q(INCOME, "employment_type", "Is the job permanent, contractual or on probation?",
       ["Permanent", "Contractual", "Probation"], when=_salaried, label="Employment type"),
    _q(INCOME, "gross_salary", "What is the monthly gross salary?", when=_salaried, label="Gross salary (monthly)"),
    _q(INCOME, "net_salary", "What is the monthly in-hand salary?", when=_salaried, label="In-hand salary (monthly)"),
    _q(INCOME, "salary_fixed_variable", "How much of the salary is fixed, and how much variable?", when=_salaried,
       label="Fixed / variable", kind="text"),
    _q(INCOME, "salary_bank", "Which bank receives the salary?", when=_salaried, label="Salary bank", kind="text"),
    _q(INCOME, "salary_regular", "Are the salary credits regular?", YND, when=_salaried, label="Regular salary credits"),
    _q(INCOME, "salary_docs", "Can the customer provide recent salary slips and bank statements?", DOC,
       when=_salaried, label="Salary slips & bank statements"),
    _q(INCOME, "job_change", "Any recent job change, employment gap or notice period?", YND, when=_salaried,
       label="Job change / gap / notice"),
    _q(INCOME, "job_change_detail", "What are the details?", when=_all(_salaried, _is("job_change", "Yes")),
       label="Job change details"),
    _q(INCOME, "business_nature", "What business does the customer run?", when=_self, label="Business"),
    _q(INCOME, "business_city", "Where is the business located?", when=_self, label="Business location"),
    _q(INCOME, "constitution", "What is the constitution?", ["Proprietorship", "Partnership", "LLP", "Pvt Ltd", "Ltd"],
       when=_self, label="Constitution"),
    _q(INCOME, "business_years", "What is the business vintage (years since start or incorporation)?", when=_self,
       label="Business vintage (years)"),
    _q(INCOME, "ownership_share", "What is the customer's ownership share in the business (%)?", when=_self,
       label="Ownership share (%)", kind="percent"),
    _q(INCOME, "income_amt", "What is the customer's monthly net income after business expenses?", when=_self,
       label="Monthly net income"),
    _q(INCOME, "turnover_3y", "What was the turnover in the last 2-3 financial years? (oldest to latest, separated by /)",
       when=_self, label="Turnover (last FYs)"),
    _q(INCOME, "profit_3y", "What was the net profit in those years? (oldest to latest, separated by /)", when=_self,
       label="Net profit (last FYs)"),
    _q(INCOME, "turnover_ytd", "What is the turnover in the current financial year to date?", when=_self,
       label="Turnover this FY to date"),
    _q(INCOME, "has_current_account", "Does the business have a current account?", YN, when=_self,
       label="Business current account"),
    _q(INCOME, "main_bank", "Which bank holds the current account?",
       when=_all(_self, _is("has_current_account", "Yes")), label="Current account bank"),
    _q(INCOME, "registrations", "Which registrations does the business have (ITR, GST, Udyam, Shop Act, other)?",
       when=_self, label="Registrations"),

    # ---------------- ITR / income evidence (self-employed)
    _q(EVIDENCE, "files_itr", "Does the customer file ITR?", YN, when=_self, label="Files ITR"),
    _q(EVIDENCE, "itr_years", "For which financial years has ITR been filed?", when=_all(_self, _is("files_itr", "Yes")),
       label="ITR years"),
    _q(EVIDENCE, "itr_income", "What income is shown in the latest return?", when=_all(_self, _is("files_itr", "Yes")),
       label="ITR income (latest)"),
    _q(EVIDENCE, "net_profit", "What net profit is shown in the latest return?",
       when=_all(_self, _is("files_itr", "Yes")), label="Net profit (latest ITR)"),
    _q(EVIDENCE, "itr_docs", "Can the customer provide ITR acknowledgements, computation and financials?", DOC,
       when=_all(_self, _is("files_itr", "Yes")), label="ITR, computation & financials"),
    _q(EVIDENCE, "nip_evidence", "No ITR: what alternative evidence is available (bank statements, invoices, GST "
                                 "records, books, registrations)?",
       when=_all(_self, _is("files_itr", "No")), label="Alternative income evidence"),
    _q(EVIDENCE, "receipts_mix", "What share of receipts comes in cash, UPI and bank transfer?",
       when=_all(_self, _is("files_itr", "No")), label="Cash / UPI / bank receipts", kind="text"),
    _q(EVIDENCE, "income_basis", "How is the stated monthly income calculated?",
       when=_all(_self, _is("files_itr", "No")), label="How income is calculated", kind="text"),
    _q(EVIDENCE, "activity_evidence", "What evidence can verify the business activity and cash flow?",
       when=_all(_self, _is("files_itr", "No")), label="Business activity evidence"),

    # ---------------- residence / business-premises profile
    _q(RESIDENCE, "residence_type", "Which residence / business-premises profile applies?",
       [OWNED, RENTED, RESI_OFFICE], label="Residence profile"),
    _q(RESIDENCE, "property_owner", "Is the property owned by the customer, jointly, or by a family member?",
       ["Customer", "Joint", "Family member"], when=_owned, label="Owned by"),
    _q(RESIDENCE, "owner_name", "Whose name is on the ownership proof?", when=_owned, label="Name on ownership proof"),
    _q(RESIDENCE, "owner_relation", "What is that person's relationship to the customer?",
       when=_all(_owned, _is("property_owner", "Joint", "Family member")), label="Relationship"),
    _q(RESIDENCE, "prop_in_city", "Is the property in the customer's current city?", YN, when=_owned,
       label="Property in current city"),
    _q(RESIDENCE, "address_docs", "What current-address and property documents can the customer provide?",
       when=_owned, label="Address & property documents"),
    _q(RESIDENCE, "rent_agreement", "Is there a rent agreement?", YN, when=_rented, label="Rent agreement"),
    _q(RESIDENCE, "rent_agreement_dates", "What are the agreement's start and end dates?",
       when=_all(_rented, _is("rent_agreement", "Yes")), label="Rent agreement dates"),
    _q(RESIDENCE, "years_at_address", "How long has the customer lived at this address (years)?", when=_rented,
       label="Years at current address", kind="years"),
    _q(RESIDENCE, "rent_proof", "Can the customer provide rent-payment evidence and address proof / utility bill?",
       DOC, when=_rented, label="Rent proof & utility bill"),
    _q(RESIDENCE, "perm_address_diff", "Is the permanent address different from the current address?", YN,
       when=_rented, label="Permanent address different"),
    _q(RESIDENCE, "guarantor", "Is a guarantor or co-applicant proposed?", YN, when=_rented,
       label="Guarantor / co-applicant"),
    _q(RESIDENCE, "guarantor_detail", "Who is the guarantor / co-applicant, and what proof can they provide?",
       when=_all(_rented, _is("guarantor", "Yes")), label="Guarantor / co-applicant details"),
    _q(RESIDENCE, "work_place", "Does the customer work from home, or from a separate office / shop / workshop?",
       ["From home", "Separate office / shop / workshop"], when=_office, label="Works from"),
    _q(RESIDENCE, "premises_owned", "Is the premises owned or rented?", ["Owned", "Rented"], when=_office,
       label="Premises"),
    _q(RESIDENCE, "premises_proof_name", "Whose name is on the premises proof?", when=_office,
       label="Name on premises proof", kind="text"),
    _q(RESIDENCE, "premises_proof", "Which proofs are available: rent agreement, utility bill, signboard, business "
                                    "registration?", when=_office, label="Premises proofs", kind="text"),
    _q(RESIDENCE, "biz_address_match", "Does the business address match the documents?", YND, when=_office,
       label="Business address matches documents"),

    # ---------------- personal or commercial use
    _q(USE, "vehicle_use", "Will the car be used for personal / private or commercial purposes?",
       [PERSONAL, COMMERCIAL], label="Vehicle use"),
    _q(USE, "private_only", "Is the car strictly for private use?", YN, when=_personal, label="Strictly private use"),
    _q(USE, "attached_operation", "Will it be attached to a company, aggregator, rental service or paid operation?",
       YN, when=_personal, label="Attached to a paid operation"),
    _q(USE, "operation_model", "Will it be self-driven, chauffeur-driven, rented or attached to a company / aggregator?",
       ["Self-driven", "Chauffeur-driven", "Rented out", "Attached to a company / aggregator"], when=_commercial,
       label="Operation"),
    _q(USE, "fleet_total", "How many commercial cars does the customer own?", when=_commercial,
       label="Commercial cars owned"),
    _q(USE, "fleet_financed", "How many of them are financed?", when=_commercial, label="Of which financed"),
    _q(USE, "attachment_agreement", "Is there an attachment agreement, contract or work order?", YND,
       when=_commercial, label="Attachment agreement / contract"),
    _q(USE, "permit_status", "What is the status of the permit, fitness, insurance and licence?", when=_commercial,
       label="Permit / fitness / insurance / licence"),
    _q(USE, "expected_revenue", "What monthly revenue does the customer expect from the car?", when=_commercial,
       label="Expected monthly revenue", kind="money"),
    _q(USE, "revenue_basis", "What supports that estimate?", when=_commercial, label="Revenue basis"),

    # ---------------- credit history and obligations
    _q(CREDIT, "cibil", "What is the latest bureau (CIBIL) score? (number, or 'Not Checked')", label="Bureau score"),
    _q(CREDIT, "bureau_report", "Which bureau's report is it, and of what date?",
       when=lambda c: bool(c.get("cibil")) and c.get("cibil") != "Not Checked", label="Bureau / report date"),
    _q(CREDIT, "active_loans", "Which loans and cards are active, with EMI, outstanding and repayment status?",
       label="Active loans and cards"),
    _q(CREDIT, "overdue", "Is there any current overdue or DPD on any loan or card?", YND, label="Current overdue / DPD"),
    _q(CREDIT, "settled", "Has any loan or card ever been settled or written off?", YND, label="Settled / written off"),
    _q(CREDIT, "restructured", "Any restructuring, or a default on a loan the customer guaranteed?", YND,
       label="Restructuring / guarantor default"),
    _q(CREDIT, "bounces_6m", "Any EMI / NACH / cheque bounces in the last six months?", YND, label="Bounces (6 months)"),
    _q(CREDIT, "bounce_detail", "When, and have they been regularised?", when=_is("bounces_6m", "Yes"),
       label="Bounce details"),
    _q(CREDIT, "rejections_enquiries", "Any recent loan rejections or multiple enquiries?", YND,
       label="Recent rejections / enquiries"),
    _q(CREDIT, "rejection_detail", "What are the details (lenders, when, how many enquiries)?",
       when=_is("rejections_enquiries", "Yes"), label="Rejection / enquiry details"),
    _q(CREDIT, "bureau_consent", "Does the customer authorise a bureau check and agree to clarify any discrepancies?",
       YN, label="Bureau check authorised"),

    # ---------------- documents and consistency check
    _q(DOCS, "doc_kyc", "Can the customer provide PAN and a valid ID / address proof?", DOC, label="PAN, ID & address proof"),
    _q(DOCS, "kyc_match", "Do the names and addresses match across the documents?", YND, label="Names / addresses match"),
    _q(DOCS, "doc_income", "Which income proofs and bank statements are available?", label="Income proofs available", kind="text"),
    _q(DOCS, "doc_quote", "Is the dealer quotation available?", DOC, when=_new, label="Dealer quotation"),
    _q(DOCS, "doc_used_car", "Are the RC, insurance, valuation and seller details available?", DOC, when=_used,
       label="RC, insurance, valuation & seller details"),
    _q(DOCS, "doc_refi", "Can the customer provide the loan statement, repayment track and foreclosure letter?", DOC,
       when=_refi, label="Loan statement & foreclosure letter"),
    _q(DOCS, "doc_commercial", "Are the permits, insurance and contract documents available?", DOC, when=_commercial,
       label="Permits, insurance & contracts"),
    _q(DOCS, "answers_conflict", "Do any answers conflict with the documents?", ["No", "Yes"],
       label="Answers conflict with documents"),
    _q(DOCS, "conflict_detail", "Which answers conflict, and how?", when=_is("answers_conflict", "Yes"),
       label="Conflict details"),
]

# The completeness step: asked only when there is something to record (see _open_items / exceptions).
META = [
    _q(DOCS, "missing_owner", "Who will provide the missing answers and documents?", label="Missing items: provided by"),
    _q(DOCS, "missing_due", "By what date will they be provided?", label="Missing items: due by", kind="date"),
    _q(DOCS, "exceptions_reviewed", "Have these points been reviewed with the customer?", YN,
       label="Exceptions reviewed"),
]
META_KEYS = {q.key for q in META}
DOC_KEYS = {q.key for q in FLOW if q.options == DOC}
ALL_FLOW = FLOW + META
KEYS = {q.key for q in ALL_FLOW}
DERIVED_KEYS = {"current_job_years"}           # computed from the joining date, read by the rules engine
PERSONAL_KEYS = {"name", "mobile", "res_address", "perm_address", "dealer", "employer", "owner_name",
                 "owner_relation", "guarantor_detail", "premises_proof_name", "conflict_detail", "missing_owner"}

# Cannot be skipped: the branch decisions, what the rules engine needs to match lenders, and what identifies the car,
# its use and the bureau consent. Everything else can be skipped for now, and is then an open item.
_REQUIRED = ["loan_type", "loan_amount", "pin", "age", "existing_emi", "car_txn", "profile", "residence_type",
             "vehicle_use", "cibil", "overdue", "settled", "bureau_consent", "answers_conflict"]
_REQUIRED_WHEN = [(_any_txn, ["car_make", "car_model"]), (_new, ["onroad"]), (_used, ["car_price", "valuation"]),
                  (_refi, ["valuation", "refi_outstanding"]), (_salaried, ["net_salary"]),
                  (_self, ["income_amt", "files_itr"]), (_personal, ["attached_operation"])]


# ---------------------------------------------------------------- answers
_DAY_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y")
_MONTH_FORMATS = ("%m-%Y", "%m/%Y", "%Y-%m", "%b %Y", "%B %Y")


def _parse(v):
    s = re.sub(r"\s+", " ", str(v or "").strip().replace(",", " "))
    for formats, has_day in ((_DAY_FORMATS, True), (_MONTH_FORMATS, False)):
        for fmt in formats:
            try:
                d = datetime.strptime(s, fmt).date()
            except ValueError:
                continue
            return (d, has_day) if 1980 <= d.year <= 2100 else (None, False)
    return None, False


def parse_date(v) -> Optional[date]:
    """'15-03-2025', '15/03/2025', '2025-03-15', '15 Mar 2025', 'March 2025', '03/2025' -> date (day 1 when only
    the month is given)."""
    return _parse(v)[0]


def normalise_date(v) -> Optional[str]:
    """The stored form: dd-mm-yyyy, or mm-yyyy when only the month was given."""
    d, has_day = _parse(v)
    return d.strftime("%d-%m-%Y" if has_day else "%m-%Y") if d else None


def months(v) -> Optional[int]:
    """'60', '60 months', '5 years' -> 60."""
    n = num(v)
    if n is None:
        return None
    if re.search(r"(?i)\by(ea)?rs?\b", str(v)):
        n *= 12
    return int(round(n))


# Asked only by this intake, before the requirement: a case with none of them was saved by the old car questions
# (or described in free text as "new car" / "used car"), so its product tells the requirement.
_INTAKE_ONLY = {"city", "res_address", "perm_address_diff", "years_at_address", "applicant_type", "tenure_months",
                "affordable_emi", "down_payment_source"}
_REQUIREMENT_OF = {"New Car": NEW, "Used Car": USED}


def sync(case: dict) -> dict:
    """The product follows the requirement (a car case is "Car Loan" until it is known); years in the current job
    follow the joining date."""
    if not is_car(case):
        return case
    c = dict(case)
    if not c.get("car_txn") and c["loan_type"] in _REQUIREMENT_OF and not _INTAKE_ONLY & c.keys():
        c["car_txn"] = _REQUIREMENT_OF[c["loan_type"]]
    c["loan_type"] = CAR_PRODUCT.get(c.get("car_txn"), "Car Loan")
    joined = parse_date(c.get("joining_date")) if c.get("profile") == "Salaried" else None
    if joined and joined <= date.today():
        c["current_job_years"] = f"{(date.today() - joined).days / 365.25:.1f}"
    else:
        c.pop("current_job_years", None)
    return c


def _answered(case, key) -> bool:
    return case.get(key) not in (None, "")


def _skipped(case) -> set:
    return set(case.get("_skipped") or [])


def _flow(case, questions) -> List[Q]:
    seen, out = set(), []
    for q in questions:
        if q.key not in seen and (q.when is None or q.when(case)):
            seen.add(q.key)
            out.append(q)
    return out


def _open_items(case):
    """(skipped questions, documents to be provided later) of the flow, before the completeness step."""
    qs = _flow(case, FLOW)
    sk = _skipped(case)
    return ([q for q in qs if q.key in sk and not _answered(case, q.key)],
            [q for q in qs if q.key in DOC_KEYS and case.get(q.key) == "Will provide later"])


def applicable(case) -> List[Q]:
    """The car questions that apply to this case, in flowchart order (loan_type comes from the questionnaire)."""
    qs = _flow(case, FLOW)
    skipped, later = _open_items(case)
    if skipped or later:
        qs += META[:2]
    if exceptions(case):
        qs.append(META[2])
    return qs


def required_keys(case) -> List[str]:
    need = list(_REQUIRED)
    for cond, keys in _REQUIRED_WHEN:
        if cond(case):
            need += keys
    keys = {q.key for q in applicable(case)}
    return [k for k in need if k == "loan_type" or k in keys] + [k for k in ("missing_owner", "missing_due",
                                                                                "exceptions_reviewed") if k in keys]


# ---------------------------------------------------------------- consistency checks
def _rupees(v):
    from app.rag.rules import rupees
    return rupees(v)


def exceptions(case) -> List[str]:
    """Points to review before matching: answers that do not add up, and answers lenders look at closely. Built
    only from the answers given (nothing assumed); the lender's policy decides what is acceptable."""
    out = []
    loan, n = num(case.get("loan_amount")), lambda k: num(case.get(k))
    txn = case.get("car_txn")
    if txn == NEW:
        onroad, exs, dp = n("onroad"), n("exshowroom"), n("down_payment")
        if loan and onroad and loan > onroad:
            out.append(f"Loan amount {_rupees(loan)} is more than the on-road price {_rupees(onroad)}.")
        if exs and onroad and exs > onroad:
            out.append(f"Ex-showroom price {_rupees(exs)} is higher than the on-road price {_rupees(onroad)}.")
        if loan and onroad and dp is not None and abs(loan + dp - onroad) > 0.05 * onroad:
            out.append(f"Loan {_rupees(loan)} + down payment {_rupees(dp)} = {_rupees(loan + dp)}, which does not match "
                       f"the on-road price {_rupees(onroad)}.")
        exp = parse_date(case.get("quotation_expiry"))
        if exp and exp < date.today():
            out.append(f"The quotation expired on {case.get('quotation_expiry')}; get a fresh one.")
    if txn == USED:
        price, val = n("car_price"), n("valuation")
        if loan and price and loan > price:
            out.append(f"Loan amount {_rupees(loan)} is more than the purchase price {_rupees(price)}.")
        if loan and val and loan > val:
            out.append(f"Loan amount {_rupees(loan)} is more than the valuation / IDV {_rupees(val)}.")
        reg, mfg = parse_date(case.get("reg_date")), n("mfg_year")
        if reg and mfg and reg.year < mfg:
            out.append(f"Registration date {case.get('reg_date')} is before the manufacturing year {mfg:g}.")
        if case.get("existing_hypo") == "Financed":
            out.append("The car is financed: the seller's loan must be closed and the hypothecation removed.")
        if case.get("car_issues") == "Yes":
            out.append("Accident, claim, challan or registration issue reported on the car.")
    if txn == REFI:
        val, outst, top = n("valuation"), n("refi_outstanding"), n("topup_amount") or 0
        if val and outst and outst > val:
            out.append(f"Outstanding {_rupees(outst)} is more than the car's valuation {_rupees(val)}.")
        if loan and outst and loan < outst:
            out.append(f"Loan amount {_rupees(loan)} does not cover the outstanding {_rupees(outst)}.")
        elif loan and outst and loan > outst + top + 0.05 * (outst + top):
            out.append(f"Loan amount {_rupees(loan)} is more than outstanding + top-up ({_rupees(outst + top)}).")
        asof = parse_date(case.get("refi_outstanding_date"))
        if asof and (date.today() - asof).days > 30:
            out.append(f"Outstanding is as of {case.get('refi_outstanding_date')}; get a current foreclosure letter.")
        if case.get("refi_delays") == "Yes":
            out.append("Delays or bounces on the existing car loan.")
    if loan and txn in CAR_PRODUCT:
        a = ASSUMPTIONS[CAR_PRODUCT[txn]]
        tenure = months(case.get("tenure_months")) or a["years"] * 12
        need, afford = emi(loan, a["roi"], tenure / 12), n("affordable_emi")
        if afford is not None and need > afford:
            out.append(f"EMI on {_rupees(loan)} for {tenure} months at an assumed {a['roi']:g}% is about "
                       f"{_rupees(need)}, above the EMI the customer can afford ({_rupees(afford)}).")
    gross, net = n("gross_salary"), n("net_salary")
    if case.get("profile") == "Salaried":
        if gross and net and net > gross:
            out.append(f"In-hand salary {_rupees(net)} is more than the gross salary {_rupees(gross)}.")
        if case.get("employment_type") in ("Contractual", "Probation"):
            out.append(f"Employment is {case['employment_type'].lower()}.")
        joined = parse_date(case.get("joining_date"))
        if joined and joined > date.today():
            out.append(f"Joining date {case.get('joining_date')} is in the future.")
        if case.get("job_change") == "Yes":
            out.append("Recent job change, employment gap or notice period.")
        if case.get("salary_regular") == "No":
            out.append("Salary credits are not regular.")
    if case.get("profile") in SELF_EMPLOYED:
        profits = num_list(case.get("profit_3y"))
        if len(profits) >= 2 and profits[-1] < profits[-2]:
            out.append("Net profit fell in the latest year.")
        if case.get("files_itr") == "No":
            out.append("No ITR (NIP profile): income has to be assessed from the alternative evidence.")
    if case.get("residence_type") == RENTED and case.get("rent_agreement") == "No":
        out.append("Rented residence without a rent agreement.")
    if case.get("residence_type") == RESI_OFFICE and case.get("biz_address_match") == "No":
        out.append("The business address does not match the documents.")
    if case.get("vehicle_use") == PERSONAL and (case.get("private_only") == "No" or case.get("attached_operation") == "Yes"):
        out.append("Personal (white-plate) use was stated, but the car will be used commercially or attached to a "
                   "paid operation.")
    if case.get("vehicle_use") == COMMERCIAL:
        total, fin = n("fleet_total"), n("fleet_financed")
        if total is not None and fin is not None and fin > total:
            out.append(f"{fin:g} financed commercial cars, but only {total:g} owned.")
        if case.get("attachment_agreement") == "No":
            out.append("Commercial use without an attachment agreement, contract or work order.")
    if str(case.get("cibil") or "").startswith("Not"):
        out.append("Bureau report not checked yet.")
    for key, text in (("overdue", "Current overdue / DPD reported."), ("settled", "Settled or written-off account reported."),
                      ("restructured", "Restructuring or guarantor default reported."),
                      ("bounces_6m", "EMI / NACH / cheque bounces in the last six months."),
                      ("rejections_enquiries", "Recent loan rejections or multiple enquiries.")):
        if case.get(key) == "Yes":
            out.append(text)
    if case.get("bureau_consent") == "No":
        out.append("The customer has not authorised a bureau check.")
    if case.get("kyc_match") == "No":
        out.append("Names or addresses do not match across the documents.")
    labels = {q.key: q.label for q in FLOW}
    out += [f"{labels[q.key]}: not available." for q in _flow(case, FLOW)
            if q.key in DOC_KEYS and case.get(q.key) == "Not available"]
    return out


# ---------------------------------------------------------------- complete?
def check(case) -> dict:
    """The flowchart's last step: is the case complete, internally consistent and supported by evidence?

    status: in_progress (questions still to ask), not_complete (a conflict with the documents, or exceptions not
    reviewed), gaps (skipped answers, with who provides them and by when: lenders can be matched, the result is
    indicative until they are answered), ready (every applicable question answered, evidence status recorded,
    exceptions reviewed). Lender matching is open for gaps and ready."""
    qs = applicable(case)
    sk = _skipped(case)
    skipped, later = _open_items(case)
    to_ask = [q for q in qs if not _answered(case, q.key) and q.key not in sk]
    exc = exceptions(case)
    conflict = case.get("answers_conflict") == "Yes"
    not_reviewed = bool(exc) and case.get("exceptions_reviewed") == "No"
    label = lambda q: q.label or q.key
    if to_ask:
        status = "in_progress"
    elif conflict or not_reviewed:
        status = "not_complete"
    else:
        status = "gaps" if skipped else "ready"
    out = {"status": status,
           "title": {"in_progress": "Intake in progress", "not_complete": "Not complete",
                     "gaps": "Ready to match, with open items", "ready": "Ready for lender matching"}[status],
           "to_ask": len(to_ask), "skipped": [label(q) for q in skipped],
           "pending_documents": [label(q) for q in later], "exceptions": exc,
           "conflict": case.get("conflict_detail") if conflict else None,
           "owner": case.get("missing_owner"), "due": case.get("missing_due"),
           "exceptions_reviewed": case.get("exceptions_reviewed")}
    out["note"] = _note(out, conflict, not_reviewed)
    return out


def _note(c, conflict, not_reviewed) -> str:
    lines = []
    if c["status"] == "ready":
        lines.append("**Ready for lender matching.** All applicable questions are answered, the evidence status is "
                     "recorded" + (" and the exceptions were reviewed." if c["exceptions"] else "."))
    elif c["status"] == "gaps":
        lines.append("**Ready to match, with open items.** You can search for lenders now; the match is indicative "
                     "until the missing answers are filled in (Change in the case sheet asks them again).")
    elif c["status"] == "not_complete":
        lines.append("**Not complete.** Resolve the points below, then search for lenders.")
    if c["skipped"]:
        lines.append("Missing answers: " + ", ".join(c["skipped"]) + ".")
    if conflict:
        lines.append("Answers conflict with the documents" + (f": {c['conflict']}" if c["conflict"] else "") +
                     ". Correct the answers, then set the conflict question to No.")
    if not_reviewed:
        lines.append("Exceptions not reviewed with the customer yet.")
    if c["pending_documents"]:
        lines.append("Documents to follow: " + ", ".join(c["pending_documents"]) + ".")
    if (c["skipped"] or c["pending_documents"]) and (c["owner"] or c["due"]):
        lines.append(f"Provided by: {c['owner'] or 'not recorded'}, by {c['due'] or 'no date recorded'}.")
    if c["exceptions"] and c["status"] != "in_progress":
        lines.append("Points to review:\n" + "\n".join(f"- {e}" for e in c["exceptions"]))
    return "\n\n".join(lines)


def ready(case) -> bool:
    """Lender matching is open: the case is complete, or its gaps are recorded with an owner and date."""
    return check(case)["status"] in ("ready", "gaps")


def required_note(key) -> str:
    return "Needed to complete the case" if key in META_KEYS else "Needed to match lenders"


def status_message(case) -> str:
    c = check(case)
    if c["status"] == "ready":
        return "The car-loan intake is complete and ready for lender matching."
    if c["status"] == "gaps":
        return f"Ready to match, with {len(c['skipped'])} open item{'' if len(c['skipped']) == 1 else 's'}."
    if c["status"] == "in_progress":
        return f"Car-loan intake: {c['to_ask']} more question{'' if c['to_ask'] == 1 else 's'} to answer."
    why = (["answers conflict with the documents"] if case.get("answers_conflict") == "Yes" else []) + \
          (["exceptions not reviewed"] if c["exceptions_reviewed"] == "No" else [])
    return "Not complete: " + "; ".join(why) + "."


def detail(key, case) -> List[str]:
    """What a completeness question is about, shown under it: the open items, or the points to review."""
    if key == "exceptions_reviewed":
        return exceptions(case)
    if key == "missing_owner":
        skipped, later = _open_items(case)
        return [f"Missing answer: {q.label}" for q in skipped] + [f"Document to follow: {q.label}" for q in later]
    return []


def open_keys(case) -> List[str]:
    """Keys that stop lender matching: not answered yet (skipped ones are open items, not blockers)."""
    sk = _skipped(case)
    return [q.key for q in applicable(case) if not _answered(case, q.key) and q.key not in sk]
