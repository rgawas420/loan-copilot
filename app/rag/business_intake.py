"""Four business loan intakes in New Chat (NEW_LOAN_TYPES=on; NEW_LOAN_TYPES_PROMPT.md, split approved in
NEW_LOAN_TYPES_AUDIT.md section 2): Project Finance, Machinery Loan (new / used / refinance / takeover), Medical
Equipment Loan and MSME Loan (term loan, CC/OD, CGTMSE).

Each is the partner's 15 questions, in order, under a heading per question ("5 of 15 · Project cost"). A question
whose parts are of different kinds is asked as several answers; a fixed list of amounts is one answer ("land / civil
works / equipment / contingency / IDC"). The questions every loan asks (name, mobile, home PIN, age, overdue,
settled, urgency) come first; the loan amount, CIBIL and existing EMIs are asked where the partner's question asks
them. The customer profile is set from the loan type, not asked.

Keys shared with the rest of the app keep their meaning (loan_amount, cibil, existing_emi, business_years,
constitution, install_pin, invoice_amt, margin, stock, debtors ...), so the rules engine, case memory and the case
sheet read these cases as they read any other. Nothing is worked out here but sums of the partner's own figures.
"""
import re
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings
from app.rag.question_spec import Q, YND

PROJECT, MACHINERY, MEDICAL, MSME = "Project Finance", "Machinery Loan", "Medical Equipment Loan", "MSME Loan"
TYPES = (PROJECT, MACHINERY, MEDICAL, MSME)
NEW_TYPES = (PROJECT, MEDICAL, MSME)                # Machinery Loan is an existing type with new questions
DO_NOT_KNOW = "Do Not Know"
BUSINESS, PROFESSIONAL = "Self-Employed Business", "Self-Employed Professional"
CONSTITUTIONS = ["Proprietorship", "Partnership", "LLP", "Private Limited", "Public Limited"]
PREMISES = ["Owned", "Leased", "Rented"]
NONE_WORDS = {"none", "no", "nil", "na", "n/a", "-", "0", "not applicable", "nothing", "nahi", "koi nahi"}

# The parts of an amount-list answer, in the order the partner types them.
LIST_PARTS: Dict[str, Tuple[str, ...]] = {
    "cost_heads": ("land", "civil works", "equipment", "contingency", "interest during construction"),
    "cost_items": ("equipment", "taxes", "accessories", "installation", "site preparation"),
    "turnover_2y": ("previous year", "latest year"), "profit_2y": ("previous year", "latest year"),
    "receipts_2y": ("previous year", "latest year"), "income_2y": ("previous year", "latest year"),
}
LIST_PLACEHOLDER = {
    "cost_heads": "e.g. 1 cr / 2.5 cr / 3 cr / 20 lakh / 30 lakh (0 for none)",
    "cost_items": "e.g. 80 lakh / 14 lakh / 3 lakh / 2 lakh / 5 lakh (0 for none)",
}


def is_on() -> bool:
    return get_settings().new_loan_types == "on"


def applies(case: dict) -> bool:
    """A case these intakes ask (only with the switch on: with it off a Machinery Loan asks its old questions)."""
    return is_on() and case.get("loan_type") in TYPES


def _num(v):
    from app.rag.eligibility import num
    return num(v)


def _none(v) -> bool:
    return str(v or "").strip().lower() in NONE_WORDS


def _is(key, *values):
    return lambda c: c.get(key) in values


def _pos(key):
    """The answer is an amount above zero."""
    return lambda c: (_num(c.get(key)) or 0) > 0


def _given(key):
    """The answer names something (not "None")."""
    return lambda c: c.get(key) not in (None, "") and not _none(c.get(key))


def _all(*conds):
    return lambda c: all(f(c) for f in conds)


# ---------------------------------------------------------------------------------------------- the four intakes
# (step, heading, questions). A question's `when` is its branch inside the intake; the loan type is added below.

_leased = _is("site_tenure", "Leased", "Allotted (MIDC or other industrial body)")
_offtake = _is("offtake_evidence", "Purchase orders or agreements", "Letters of intent")

PROJECT_STEPS = [
    (1, "What the project delivers", [
        Q("pf_output", "What will the project produce or deliver?", kind="text"),
        Q("pf_stage", "Is it a new venture, an expansion or a modernisation?",
          ["New venture", "Expansion", "Modernisation"])]),
    (2, "Borrower and promoters", [
        Q("constitution", "Which kind of entity will borrow?", CONSTITUTIONS),
        Q("promoters", "Who are the promoters? (names and roles)", kind="text"),
        Q("similar_projects", "How many similar projects have the promoters completed? (0 if none)", kind="count")]),
    (3, "Location and site", [
        Q("project_location", "In which town or city is the project?", kind="text"),
        Q("project_pin", "What is the project site's PIN code?"),
        Q("site_tenure", "Is the site owned or leased?",
          ["Owned", "Leased", "Allotted (MIDC or other industrial body)"])]),
    (4, "Lease of the site", [
        Q("lease_years_left", "How many years of the lease remain?", when=_leased, kind="years"),
        Q("lease_renewal", "Does the borrower have a right to renew the lease?",
          ["Renewal right in the lease", "No renewal right", DO_NOT_KNOW], when=_leased)]),
    (5, "Project cost", [
        Q("cost_heads", "What is the project cost under each head: land / civil works / equipment / contingency / "
                        "interest during construction (IDC)?", kind="money_list")]),
    (6, "Funding needed", [
        Q("loan_amount", "How much term loan is needed?"),
        Q("wc_needed", "How much initial working capital is needed? (0 if none)", kind="money"),
        Q("first_disbursement", "When is the first disbursement due?", kind="date")]),
    (7, "Promoter contribution", [
        Q("promoter_land", "What is the value of the land the promoters have contributed? (0 if none)", kind="money"),
        Q("promoter_cash", "How much cash have the promoters already put in?", kind="money"),
        Q("promoter_balance", "How much more will the promoters bring in? (0 if none)", kind="money"),
        Q("promoter_balance_by", "By when will the promoters bring in the balance?", when=_pos("promoter_balance"),
          kind="date")]),
    (8, "Subsidies and other funding", [
        Q("subsidy_expected", "How much subsidy or grant is expected? (0 if none)", kind="money"),
        Q("subsidy_source", "Which subsidy or grant scheme is it?", when=_pos("subsidy_expected"), kind="text"),
        Q("subsidy_received", "How much of the subsidy or grant has actually been received?",
          when=_pos("subsidy_expected"), kind="money_dk"),
        Q("other_funding", "How much will come from other sources, such as unsecured loans from promoters? "
                           "(0 if none)", kind="money")]),
    (9, "Approvals", [
        Q("approvals_in_place", "Which approvals are already in place?", kind="text"),
        Q("approvals_pending", "Which approvals are still pending? (None if none)", kind="text"),
        Q("approvals_delay", "Could the pending approvals delay construction or the start of operations?", YND,
          when=_given("approvals_pending"))]),
    (10, "Progress and start of revenue", [
        Q("pct_complete", "What percentage of the project work is complete?"),
        Q("cost_to_complete", "How much remains to be spent to complete the project?", kind="money"),
        Q("cod_date", "When will the project start earning revenue?", kind="date")]),
    (11, "Buyers and sales evidence", [
        Q("offtake_evidence", "What supports the projected sales?",
          ["Purchase orders or agreements", "Letters of intent", "Existing customers of the promoters", "None yet"]),
        Q("order_value", "What is the total value of those orders or letters of intent?", when=_offtake,
          kind="money"),
        Q("buyers", "Which customers will buy the output?", kind="text")]),
    (12, "Break-even", [
        Q("breakeven_util", "At what capacity utilisation will the project break even? (%)", kind="percent"),
        Q("breakeven_by", "By when does the promoter expect to reach it?", kind="date")]),
    (13, "Cash for repayment", [
        Q("cfads", "How much cash a year will remain for loan repayments after operating costs?", kind="money"),
        Q("late_start_cover", "If sales start late, how will the repayments be met?",
          ["Promoter funds or a reserve", "The moratorium covers it", "Not covered", DO_NOT_KNOW])]),
    (14, "Existing loans and security", [
        Q("existing_emi", "What is the total monthly EMI of the borrower's and promoters' existing loans? (0 if none)"),
        Q("cibil", "What are the promoters' CIBIL scores? (the main promoter's, or 'Not Checked')"),
        Q("guarantees", "What is the total of guarantees given by the borrower or promoters? (0 if none)",
          kind="money"),
        Q("security_pledged", "What security is already pledged to lenders? (None if none)", kind="text")]),
    (15, "Documents", [
        Q("pf_docs", "Which of these documents are available?",
          ["Detailed project report", "Cost estimates", "Projected cash flows", "Financial statements",
           "Promoter contribution proofs", "None of these"], kind="multi")]),
]

_purchase = _is("mach_request", "New machine", "Used machine")
_owned_or_used = _is("mach_request", "Used machine", "Refinance of owned machine", "Takeover of machinery loan")
_refinance = _is("mach_request", "Refinance of owned machine")
_takeover = _is("mach_request", "Takeover of machinery loan")

MACHINERY_STEPS = [
    (1, "Request", [
        Q("mach_request", "Is the request for a new machine, a used machine, refinance of an owned machine, or takeover "
                          "of an existing machinery loan?",
          ["New machine", "Used machine", "Refinance of owned machine", "Takeover of machinery loan"])]),
    (2, "Amount, purpose and tenure", [
        Q("loan_amount", "How much funding is required?"),
        Q("mach_purpose", "What is the funding for?", ["Expansion", "Replacement", "New unit or line", "Other"]),
        Q("tenure_months", "Over how many months should it be repaid?", kind="months")]),
    (3, "The business", [
        Q("biz_does", "What does the business manufacture?", kind="text"),
        Q("constitution", "What is the business constitution?", CONSTITUTIONS),
        Q("business_years", "How many years has the business been operating?")]),
    (4, "Factory and premises", [
        Q("install_pin", "What is the factory PIN code where the machine is or will be installed?"),
        Q("premises", "Are the installation premises owned, leased or rented?", PREMISES)]),
    (5, "The machine", [
        Q("machine", "What are the machine's make and model?", kind="text"),
        Q("capacity", "What is its capacity? (e.g. 250 tonnes, 5-axis, 1,200 pieces an hour)", kind="text"),
        Q("mfg_year", "In which year was it manufactured?"),
        Q("origin", "Where was it made?", ["India", "Imported"])]),
    (6, "Supplier and quoted cost", [
        Q("supplier", "Who is the supplier?", when=_purchase, kind="text"),
        Q("basic_cost", "What is the machine's cost before GST?", when=_purchase),
        Q("invoice_amt", "What is the total quoted cost including taxes, freight, duty and installation?",
          when=_purchase)]),
    (7, "Advance and own contribution", [
        Q("advance_paid", "How much advance has been paid to the supplier? (0 if none)", when=_purchase, kind="money"),
        Q("margin", "How much more will the customer contribute? (0 if none)", when=_purchase),
        Q("supplier_due", "When is the supplier payment due?", when=_purchase, kind="date")]),
    (8, "Extra output or savings", [
        Q("extra_output", "What extra output or savings will the machine bring?",
          when=_is("mach_purpose", "Expansion", "Replacement"), kind="text"),
        Q("monthly_gain", "How much extra cash a month will that bring?",
          when=_is("mach_purpose", "Expansion", "Replacement"), kind="money"),
        Q("gain_basis", "What supports that estimate?",
          ["Orders in hand", "Past sales", "Supplier or consultant estimate", "Promoter's estimate"],
          when=_is("mach_purpose", "Expansion", "Replacement"))]),
    (9, "Condition and valuation", [
        Q("machine_condition", "What is the machine's condition?", ["Good", "Average", "Poor"], when=_owned_or_used),
        Q("operating_hours", "How many hours has it operated?", when=_owned_or_used, kind="count_dk"),
        Q("residual_life", "How many years of useful life remain?", when=_owned_or_used, kind="years_dk"),
        Q("valuation", "What is the independent valuation?", when=_owned_or_used, kind="money_dk")]),
    (10, "Proof of ownership", [
        Q("ownership_docs", "Which of these establish the customer's ownership of the machine?",
          ["Purchase invoice", "Payment proof", "Fixed asset register entry", "Serial number on the invoice",
           "None of these"], when=_refinance, kind="multi")]),
    (11, "Existing charge", [
        Q("machine_charged", "Is the machine covered by an existing loan or a lender's charge?",
          ["No", "An existing machinery loan", "A bank's charge over the fixed assets", DO_NOT_KNOW],
          when=_owned_or_used)]),
    (12, "Takeover", [
        Q("bt_lender", "Who is the current lender?", when=_takeover, kind="text"),
        Q("bt_outstanding", "What is the foreclosure amount?", when=_takeover),
        Q("bt_topup", "How much additional cash is required on top? (0 if none)", when=_takeover)]),
    (13, "Turnover, profit and receipts", [
        Q("turnover_2y", "What was the turnover in the last two financial years? (previous / latest)",
          kind="money_list"),
        Q("profit_2y", "What was the net profit in the last two financial years? (previous / latest)",
          kind="money_list"),
        Q("credits_monthly", "What are the average monthly receipts in the business bank accounts?", kind="money")]),
    (14, "Existing EMIs and capacity", [
        Q("existing_emi", "What is the total monthly EMI of existing loans? (0 if none)"),
        Q("ccod_util_pct", "How much of the CC/OD limit is used, on average? (%, 0 if no CC/OD)", kind="percent"),
        Q("emi_capacity", "How much additional EMI a month can the business pay?", kind="money")]),
    (15, "Credit record", [
        Q("cibil", "What are the promoters' CIBIL scores? (the main promoter's, or 'Not Checked')"),
        Q("overdue_6m", "In the last 6 months, how many payments were overdue?", kind="count_dk"),
        Q("bounces_6m", "Were there any EMI bounces in the last 6 months?", YND),
        Q("enquiries_6m", "How many credit enquiries were there in the last 6 months?", kind="count_dk")]),
]

_refurb = _is("med_cond", "Refurbished", "Imported refurbished")

MEDICAL_STEPS = [
    (1, "Borrower", [
        Q("med_borrower", "Who will borrow and own the equipment?",
          ["Individual practitioner", "Clinic", "Diagnostic centre", "Hospital"])]),
    (2, "Lead practitioner", [
        Q("qualification", "What is the lead practitioner's qualification? (e.g. MBBS, MD Radiology)", kind="text"),
        Q("registration", "Is the practitioner's medical council registration current?", YND),
        Q("specialization", "What is the practitioner's specialty?", kind="text"),
        Q("practice_years", "How many years has the practitioner been in practice?")]),
    (3, "Installation site", [
        Q("install_pin", "What is the PIN code where the equipment will be installed?"),
        Q("premises", "Are the premises owned, leased or rented?", PREMISES)]),
    (4, "The equipment", [
        Q("equipment_name", "Which equipment is required? (e.g. 1.5T MRI, 128-slice CT, dialysis machines)",
          kind="text"),
        Q("machine", "What are its make and model?", kind="text"),
        Q("med_cond", "Is it new, refurbished or imported?",
          ["New", "Refurbished", "Imported new", "Imported refurbished"])]),
    (5, "Use and start", [
        Q("med_use", "Is it for a new facility, a replacement or an additional service?",
          ["New facility", "Replacement", "Additional service"]),
        Q("operational_by", "When will it become operational?", kind="date")]),
    (6, "Supplier and itemised cost", [
        Q("supplier", "Who is the supplier?", kind="text"),
        Q("cost_items", "What is the cost under each item: equipment / taxes / accessories / installation / site "
                        "preparation?", kind="money_list")]),
    (7, "Contribution, loan and tenure", [
        Q("margin", "How much will the borrower contribute? (0 if none)"),
        Q("loan_amount", "What loan amount is required?"),
        Q("tenure_months", "Over how many months should it be repaid?", kind="months"),
        Q("supplier_due", "When is the payment to the supplier due?", kind="date")]),
    (8, "Refurbished equipment", [
        Q("equip_age", "How old is the equipment (years)?", when=_refurb, kind="years"),
        Q("service_history", "What service history does it have?",
          ["Serviced by the manufacturer, with records", "Partial records", "No records"], when=_refurb),
        Q("warranty_months", "How many months of warranty come with it? (0 if none)", when=_refurb, kind="count"),
        Q("residual_life", "How many years of useful life remain?", when=_refurb, kind="years_dk"),
        Q("valuation", "What is the independent valuation?", when=_refurb, kind="money_dk")]),
    (9, "Site, operators and approvals", [
        Q("site_prep", "What site preparation is needed? (None if none)", kind="text"),
        Q("approvals_pending", "Which equipment approvals or licences are still pending? (e.g. AERB, PCPNDT; None if "
                               "none)", kind="text"),
        Q("operator_available", "Are qualified operators or technicians in place?", YND)]),
    (10, "Expected volumes", [
        Q("procedures_month", "How many patients, tests or procedures are expected each month?", kind="count"),
        Q("volume_basis", "What supports that estimate?", ["Current volumes", "Referral tie-ups", "Estimate only"])]),
    (11, "Fees and running costs", [
        Q("fee_per_procedure", "What fee will be collected per procedure?", kind="money"),
        Q("cost_per_procedure", "What are the consumables per procedure?", kind="money"),
        Q("fixed_costs_month", "What are the staff and maintenance costs a month?", kind="money")]),
    (12, "Who pays, and how fast", [
        Q("payers", "Who mostly pays for the service?",
          ["Patients", "Hospitals", "Insurers or TPAs", "Government schemes", "A mix of these"]),
        Q("collection_days", "How many days do collections usually take?", kind="count")]),
    (13, "Receipts and income", [
        Q("receipts_2y", "What were the gross professional receipts in the last two years? (previous / latest)",
          kind="money_list"),
        Q("income_2y", "What was the net income in the last two years? (previous / latest)", kind="money_list"),
        Q("itr_bank_available", "Are ITRs and bank statements available?",
          ["Both", "ITRs only", "Bank statements only", "Neither"])]),
    (14, "Existing loans and capacity", [
        Q("existing_emi", "What is the total monthly EMI of existing loans? (0 if none)"),
        Q("lease_rentals", "What are the monthly rentals of existing equipment leases? (0 if none)", kind="money"),
        Q("emi_capacity", "How much a month is available for the new instalment?", kind="money")]),
    (15, "Credit record", [
        Q("cibil", "What are the applicants' CIBIL scores? (the main applicant's, or 'Not Checked')"),
        Q("overdue_6m", "In the last 6 months, how many payments were overdue?", kind="count_dk"),
        Q("bounces_6m", "Were there any EMI bounces in the last 6 months?", YND),
        Q("enquiries_6m", "How many credit enquiries were there in the last 6 months?", kind="count_dk")]),
]

_term = _is("msme_facility", "Term loan", "Both")
_wc = _is("msme_facility", "CC or OD", "Both")
_lenders = _given("existing_lenders")

MSME_STEPS = [
    (1, "Activity and Udyam class", [
        Q("biz_does", "What activity does the enterprise carry out?", kind="text"),
        Q("udyam_class", "What classification is on its latest Udyam certificate?",
          ["Micro", "Small", "Medium", "Not registered", DO_NOT_KNOW])]),
    (2, "Constitution, promoters and vintage", [
        Q("constitution", "What is the business constitution?", CONSTITUTIONS),
        Q("promoters", "Who are the owners or promoters? (names and roles)", kind="text"),
        Q("business_years", "How many years has the enterprise operated?")]),
    (3, "Office and unit", [
        Q("regd_pin", "What is the registered office's PIN code?"),
        Q("biz_pin", "What is the operating unit's PIN code?"),
        Q("premises", "Are the premises owned, rented or leased?", ["Owned", "Rented", "Leased"])]),
    (4, "Amount, purpose and timing", [
        Q("loan_amount", "How much funding is required?"),
        Q("msme_purpose", "What is the funding for, specifically?", kind="text"),
        Q("needed_by", "By when is it needed?", kind="date")]),
    (5, "Facility and request", [
        Q("msme_facility", "Does the business need a term loan, CC/OD, or both?", ["Term loan", "CC or OD", "Both"]),
        Q("request_kind", "Is it fresh funding, an enhancement or a takeover?", ["Fresh", "Enhancement", "Takeover"])]),
    (6, "Term loan assets", [
        Q("assets_to_buy", "Which assets will be purchased?", when=_term, kind="text"),
        Q("quotation_total", "What do the quotations total?", when=_term, kind="money"),
        Q("margin", "How much will the promoter contribute? (0 if none)", when=_term)]),
    (7, "Working capital cycle", [
        Q("stock_days", "How many days does the business hold stock?", when=_wc, kind="count"),
        Q("debtor_days", "How many days do customers take to pay?", when=_wc, kind="count"),
        Q("creditor_days", "How many days of credit do suppliers give?", when=_wc, kind="count")]),
    (8, "Stock, receivables and dues", [
        Q("stock", "What is the current stock?"),
        Q("debtors", "What are the current receivables?"),
        Q("creditors", "What are the current supplier dues?"),
        Q("debtors_overdue", "How much of the receivables is overdue? (0 if none)", kind="money")]),
    (9, "Turnover, profit and GST", [
        Q("turnover_2y", "What was the turnover in the last two financial years? (previous / latest)",
          kind="money_list"),
        Q("profit_2y", "What was the net profit in the last two financial years? (previous / latest)",
          kind="money_list"),
        Q("gst_registered", "Is the business GST registered?", ["Yes", "No"]),
        Q("gst_sales_cy", "What are the current year's sales as per GST returns?",
          when=_is("gst_registered", "Yes"), kind="money")]),
    (10, "Banking", [
        Q("credits_monthly", "What are the average monthly business credits in the last 6 months' bank statements?",
          kind="money"),
        Q("abb", "What is the average bank balance in those 6 months?")]),
    (11, "Existing lenders", [
        Q("existing_lenders", "Which lenders currently fund the business? (None if none)", kind="text"),
        Q("existing_limits", "What is the total of their sanctioned limits?", when=_lenders, kind="money"),
        Q("existing_outstanding", "What is the total outstanding?", when=_lenders, kind="money"),
        Q("existing_emi", "What is the total monthly EMI of existing loans? (0 if none)"),
        Q("ccod_util_pct", "How much of the CC/OD limit is used, on average? (%, 0 if no CC/OD)", when=_lenders,
          kind="percent")]),
    (12, "CGTMSE cover today", [
        Q("cgtmse_existing", "Does any existing sanction letter mention CGTMSE cover?", YND),
        Q("cgtmse_detail", "For which lender and facility?", when=_is("cgtmse_existing", "Yes"), kind="text"),
        Q("cgtmse_amount", "For what amount?", when=_is("cgtmse_existing", "Yes"), kind="money")]),
    (13, "Charged assets and collateral", [
        Q("assets_charged", "Which business assets are already charged to lenders? (None if none)", kind="text"),
        Q("collateral_free", "Is the customer seeking funding without additional collateral?",
          ["Yes, without collateral", "No, collateral is available"]),
        Q("collateral_value", "What is the approximate market value of the collateral?",
          when=_is("collateral_free", "No, collateral is available"))]),
    (14, "Credit record", [
        Q("cibil", "What are the promoters' CIBIL scores? (the main promoter's, or 'Not Checked')"),
        Q("overdue_6m", "In the last 6 months, how many payments were overdue?", kind="count_dk"),
        Q("bounces_6m", "Were there any cheque returns in the last 6 months?", YND),
        Q("excess_drawings", "Were there excess drawings over the CC/OD limit in the last 6 months?", YND)]),
    (15, "Documents", [
        Q("msme_docs", "Which of these documents are available for lender review?",
          ["Udyam certificate", "Financials", "ITRs", "GST returns", "Bank statements", "Existing sanction letters",
           "None of these"], kind="multi")]),
]

STEPS = {PROJECT: PROJECT_STEPS, MACHINERY: MACHINERY_STEPS, MEDICAL: MEDICAL_STEPS, MSME: MSME_STEPS}

# The questions every loan asks, before the intake (questionnaire.COMMON keys): the rest of COMMON is asked inside
# the intake (loan_amount, cibil, existing_emi) or set from the loan type (profile).
COMMON_KEYS = ("loan_type", "name", "mobile", "pin", "age", "overdue", "settled", "urgency")
COMMON_TEXT = {"name": "What is the borrower's name? (the business or the person)",
               "pin": "What is the main promoter's home PIN code?", "age": "What is the main promoter's age?"}

# Needed to match lenders (questionnaire.MIN_BY_LOAN), on top of MIN_COMMON
MIN_KEYS = {
    PROJECT: ["project_pin", "site_tenure", "cost_heads", "promoter_cash", "cod_date", "cfads"],
    MACHINERY: ["mach_request", "business_years", "install_pin", "turnover_2y", "profit_2y"],
    MEDICAL: ["med_borrower", "practice_years", "install_pin", "med_cond", "cost_items", "receipts_2y", "income_2y"],
    MSME: ["udyam_class", "business_years", "biz_pin", "msme_facility", "request_kind", "turnover_2y", "profit_2y"],
}
MIN_KEYS[MACHINERY] += ["invoice_amt"]          # asked for a purchase only: required where it applies (critical_keys)


def critical(case: dict) -> List[str]:
    """The keys this case is matched on, of those that apply to it (a refinance has no quoted cost to ask)."""
    asked = {q.key for q in questions(case)} | {"profile"}
    return [k for k in MIN_KEYS.get(case.get("loan_type"), []) if k in asked]

# Names of people, businesses and lenders: never sent to a model or a web search (questionnaire.PERSONAL_KEYS).
PERSONAL_KEYS = {"promoters", "buyers", "supplier", "existing_lenders", "cgtmse_detail", "security_pledged",
                 "bt_lender", "project_location"}
# Answers that must be names in words (questionnaire.NAME_KEYS)
NAME_KEYS = {"supplier", "bt_lender"}
# Worked out from the partner's figures, kept with the case (questionnaire.prune_case)
DERIVED_KEYS = {"profile", "project_cost", "invoice_amt", "basic_cost"}
# A Machinery Loan begun on the old questions keeps its answers when it is continued on the new ones.
LEGACY_KEYS = {MACHINERY: {"machine_cond", "brand", "model", "supplier_loc", "machine_use", "turnover", "net_profit",
                           "cmr"}}

LABELS = {
    "pf_output": "Project output", "pf_stage": "Project stage", "promoters": "Promoters",
    "similar_projects": "Similar projects completed", "project_location": "Project location",
    "project_pin": "Project PIN", "site_tenure": "Site", "lease_years_left": "Lease years left",
    "lease_renewal": "Lease renewal", "cost_heads": "Cost: land / civil / equipment / contingency / IDC",
    "project_cost": "Total project cost", "wc_needed": "Initial working capital", "first_disbursement":
    "First disbursement", "promoter_land": "Promoter land (value)", "promoter_cash": "Promoter cash in",
    "promoter_balance": "Promoter balance to come", "promoter_balance_by": "Promoter balance by",
    "subsidy_expected": "Subsidy expected", "subsidy_source": "Subsidy scheme", "subsidy_received": "Subsidy received",
    "other_funding": "Other funding", "approvals_in_place": "Approvals in place", "approvals_pending":
    "Approvals pending", "approvals_delay": "Pending approvals could delay", "pct_complete": "Work complete (%)",
    "cost_to_complete": "Cost to complete", "cod_date": "Revenue starts", "offtake_evidence": "Sales evidence",
    "order_value": "Orders / LOIs value", "buyers": "Buyers", "breakeven_util": "Break-even utilisation (%)",
    "breakeven_by": "Break-even by", "cfads": "Cash for repayment (yearly)", "late_start_cover": "If sales start late",
    "guarantees": "Guarantees given", "security_pledged": "Security pledged", "pf_docs": "Documents available",
    "mach_request": "Request", "mach_purpose": "Purpose", "tenure_months": "Tenure (months)",
    "biz_does": "Business activity", "install_pin": "Installation PIN", "premises": "Premises",
    "machine": "Make and model", "capacity": "Capacity", "mfg_year": "Manufacture year", "origin": "Made in",
    "supplier": "Supplier", "basic_cost": "Cost before GST", "invoice_amt": "Total cost (incl. taxes etc.)",
    "advance_paid": "Advance paid", "margin": "Own contribution", "supplier_due": "Supplier payment due",
    "extra_output": "Extra output / savings", "monthly_gain": "Extra cash a month", "gain_basis": "Estimate based on",
    "machine_condition": "Condition", "operating_hours": "Operating hours", "residual_life": "Useful life left (years)",
    "valuation": "Valuation", "ownership_docs": "Ownership proof", "machine_charged": "Existing charge",
    "bt_lender": "Current lender", "bt_outstanding": "Foreclosure amount", "bt_topup": "Additional cash",
    "turnover_2y": "Turnover (previous / latest)", "profit_2y": "Net profit (previous / latest)",
    "credits_monthly": "Bank credits a month", "ccod_util_pct": "CC/OD used (%)", "emi_capacity":
    "Extra EMI it can pay", "overdue_6m": "Overdues in 6 months", "bounces_6m": "Bounces in 6 months",
    "enquiries_6m": "Enquiries in 6 months", "med_borrower": "Borrower", "qualification": "Qualification",
    "registration": "Registration current", "specialization": "Specialty", "practice_years": "Years of practice",
    "equipment_name": "Equipment", "med_cond": "New / refurbished", "med_use": "Use", "operational_by":
    "Operational by", "cost_items": "Cost: equipment / taxes / accessories / installation / site",
    "equip_age": "Equipment age (years)", "service_history": "Service history", "warranty_months": "Warranty (months)",
    "site_prep": "Site preparation", "operator_available": "Operators in place", "procedures_month":
    "Procedures a month", "volume_basis": "Volumes based on", "fee_per_procedure": "Fee per procedure",
    "cost_per_procedure": "Consumables per procedure", "fixed_costs_month": "Staff and maintenance a month",
    "payers": "Paid by", "collection_days": "Collection days", "receipts_2y": "Gross receipts (previous / latest)",
    "income_2y": "Net income (previous / latest)", "itr_bank_available": "ITRs / bank statements",
    "lease_rentals": "Lease rentals a month", "udyam_class": "Udyam class", "regd_pin": "Registered office PIN",
    "biz_pin": "Operating unit PIN", "msme_purpose": "Purpose", "needed_by": "Needed by", "msme_facility": "Facility",
    "request_kind": "Request", "assets_to_buy": "Assets to buy", "quotation_total": "Quotations total",
    "stock_days": "Stock days", "debtor_days": "Debtor days", "creditor_days": "Creditor days",
    "debtors_overdue": "Receivables overdue", "gst_sales_cy": "GST sales this year", "existing_lenders":
    "Existing lenders", "existing_limits": "Sanctioned limits", "existing_outstanding": "Outstanding",
    "cgtmse_existing": "CGTMSE cover now", "cgtmse_detail": "CGTMSE lender / facility", "cgtmse_amount":
    "CGTMSE amount", "assets_charged": "Assets charged", "collateral_free": "Without collateral",
    "excess_drawings": "Excess drawings in 6 months", "msme_docs": "Documents available",
}

_BY_KEY: Dict[str, Dict[str, Tuple[int, str]]] = {
    t: {q.key: (n, title) for n, title, qs in steps for q in qs} for t, steps in STEPS.items()}
ALL_QUESTIONS: List[Q] = [q for steps in STEPS.values() for _, _, qs in steps for q in qs]
KEYS = {q.key for q in ALL_QUESTIONS}


# ---------------------------------------------------------------------------------------------- the flow
def questions(case: dict) -> List[Q]:
    """The intake questions that apply to this case, in order (the loan type's own; COMMON comes from the caller)."""
    out = []
    for _, _, qs in STEPS.get(case.get("loan_type"), []):
        out += [q for q in qs if q.when is None or q.when(case)]
    return out


def heading(case: dict, key: str) -> str:
    """'5 of 15 · Project cost' for an intake question; '' for the common questions."""
    hit = _BY_KEY.get(case.get("loan_type"), {}).get(key)
    return f"{hit[0]} of 15 · {hit[1]}" if hit else ""


def step_of(case: dict, key: str) -> Optional[int]:
    hit = _BY_KEY.get(case.get("loan_type"), {}).get(key)
    return hit[0] if hit else None


def kept_keys(case: dict) -> set:
    """Keys a case of these types keeps beyond its applicable questions."""
    return DERIVED_KEYS | LEGACY_KEYS.get(case.get("loan_type"), set())


def _sum(v) -> Optional[float]:
    from app.rag.eligibility import num_list
    parts = num_list(v)
    return sum(parts) if parts else None


def _fmt(x: float) -> str:
    return str(int(x)) if x == int(x) else f"{x:.2f}"


def sync(case: dict) -> dict:
    """Answers set from others: the profile from the loan type (Medical: from the borrower), the project's total
    cost from its heads, the medical equipment's total and pre-tax cost from its items, and a Machinery Loan begun on
    the old questions carries its "new or used" answer over."""
    if not applies(case):
        return case
    c, lt = dict(case), case.get("loan_type")
    if lt == MEDICAL:
        who = c.get("med_borrower")
        if who:
            c["profile"] = PROFESSIONAL if who in ("Individual practitioner", "Clinic") else BUSINESS
    elif not c.get("profile"):
        c["profile"] = BUSINESS
    if lt == PROJECT:
        total = _sum(c.get("cost_heads"))
        c.pop("project_cost", None)
        if total:
            c["project_cost"] = _fmt(total)
    if lt == MEDICAL:
        from app.rag.eligibility import num_list
        parts = num_list(c.get("cost_items"))
        c.pop("invoice_amt", None), c.pop("basic_cost", None)
        if len(parts) == len(LIST_PARTS["cost_items"]):
            c["invoice_amt"] = _fmt(sum(parts))
            c["basic_cost"] = _fmt(sum(parts) - parts[1])          # everything but the taxes
    if lt == MACHINERY and not c.get("mach_request") and c.get("machine_cond") in ("New", "Used"):
        c["mach_request"] = f"{c['machine_cond']} machine"
    return c


# ---------------------------------------------------------------------------------------------- the app's data
# The RM lists' products (as banker_directory.canonical_product files them) to try for each type, closest first.
# Measured 2026-11-24 on the local lists: "MSME" 109 rows, "SME Loan" and "OD-BL" filed as Business Loan, "Term Loan"
# 958, "Machinery loan" 440, "Medical Equipment Loans" 1 ("New - Medical Equipment Loan" is filed as Machinery Loan).
RM_PRODUCTS = {
    MSME: ("MSME", "Business Loan", "Working Capital", "Term Loan"),
    MACHINERY: ("Machinery Loan", "Machinery", "Term Loan"),
    MEDICAL: ("Medical Equipment Loans", "Medical Equipment Loan", "Machinery Loan", "Professional Loan"),
    PROJECT: ("Project Finance", "Term Loan", "Machinery Loan"),
}
# The knowledge base files lender policies under the older loan types: a search for a business type also reads
# these (retrieval.vector_hits). Closest first.
KB_RELATED = {
    MSME: ("Business Loan", "Working Capital", "Machinery Loan"),
    MEDICAL: ("Machinery Loan", "Professional Loan"),
    PROJECT: ("Machinery Loan", "Working Capital", "Business Loan"),
    MACHINERY: (),
}


def rm_products(loan_type: str) -> Tuple[str, ...]:
    """The RM-list products to try for a business type (switch on); () for any other loan type. Machinery keeps
    its own search unless the switch is on."""
    return RM_PRODUCTS.get(loan_type, ()) if is_on() else ()


def kb_related(loan_type: str) -> Tuple[str, ...]:
    return KB_RELATED.get(loan_type, ()) if is_on() else ()


# ---------------------------------------------------------------------------------------------- typed in chat
# The loan type a message names (case memory, the free-text intake), in English and Hinglish. Read with the switch
# on only: with it off, "msme loan" stays a Business Loan as before (entities.PRODUCTS).
_LAP_WORDS = re.compile(r"(?i)\b(lap|loan against (?:the )?property|msme[- ]lap|mortgage)\b")
_ROUTES = [
    (MEDICAL, re.compile(r"(?i)\b(medical equipment|hospital equipment|diagnostic equipment|healthcare equipment|"
                         r"mri|ct[- ]?scan(?:ner)?|cath ?lab|dialysis (?:machines?|unit)|ultrasound|sonography|"
                         r"x[- ]?ray machine|digital x[- ]?ray|mammography|pet[- ]?ct|linac|c[- ]?arm|"
                         r"ventilators?|icu equipment|dental chair|lasik|endoscopy)\b")),
    (MSME, re.compile(r"(?i)\b(msme|sme|udyam|udyog aadhaar|cgtmse|collateral[- ]free (?:loan|cc|od|limit)|"
                      r"micro enterprise|small enterprise)\b")),
    (PROJECT, re.compile(r"(?i)\b(project finance|project loan|term loan for (?:the |a )?(?:new )?(?:plant|project|unit)|"
                         r"greenfield|brownfield|dpr|detailed project report|new plant|plant setup|"
                         r"(?:industrial|manufacturing|factory) project)\b")),
    (MACHINERY, re.compile(r"(?i)\b(machinery|machine loan|machine finance|cnc|vmc|lathe|injection moulding|"
                           r"plant and machinery|machine (?:refinance|takeover|purchase)|"
                           r"(?:new|used|second[- ]hand|old|purani|nayi|naya) machine|machine (?:kharid\w*|lena))\b")),
]
# A product another word already names that the business type replaces: "msme loan" is read by entities as a
# Business Loan, "equipment loan" as Machinery, "doctor loan" as Professional.
_REPLACES = {MSME: {"Business Loan", "Working Capital", "CGTMSE"}, MEDICAL: {"Machinery Loan", "Professional Loan"},
             PROJECT: {"Project Finance"}, MACHINERY: {"Machinery Loan"}}


def route_products(text: str, products: List[str]) -> List[str]:
    """The products a message names, with the business types read (switch on). Several left means the message is
    ambiguous and no loan type is taken (case_memory._loan_type)."""
    if not is_on():
        return products
    found = [t for t, rx in _ROUTES if rx.search(text or "")]
    if MSME in found and _LAP_WORDS.search(text or ""):
        found.remove(MSME)                       # "MSME LAP" is a loan against property
    if MEDICAL in found and MACHINERY in found:
        found.remove(MACHINERY)                  # "MRI machine" is medical equipment
    if not found:
        return products
    drop = set().union(*(_REPLACES[t] for t in found))
    out = found + [p for p in products if p not in drop and p not in found]
    return list(dict.fromkeys(out))


# Details a partner types, under the questionnaire's keys and option values (deterministic, no model call). Only
# what the words say: a total project cost is not split into heads, a turnover is not a two-year list.
_DETAILS = [
    ("mach_request", re.compile(r"(?i)\b(?:machine|machinery|cnc|vmc)\b[^.?!\n]{0,25}\b(refinanc\w*|refi|take ?over|"
                                r"bt|balance transfer)\b|\b(refinanc\w*|take ?over)\b[^.?!\n]{0,25}\b(?:machine|machinery)"
                                r"|\b(used|second[- ]hand|old|purani|pre[- ]owned|new|nayi|naya|brand[- ]new)\s+"
                                r"(?:cnc |vmc )?(?:machine|machinery)\b"),
     lambda w: ("Refinance of owned machine" if w.lower().startswith("refi") else
                "Takeover of machinery loan" if w.lower().startswith(("take", "bt", "bal")) else
                "New machine" if w.lower() in ("new", "nayi", "naya", "brand new", "brand-new") else "Used machine")),
    ("med_cond", re.compile(r"(?i)\b(refurbished|refurb|pre[- ]owned|imported refurbished|imported)\b[^.?!\n]{0,30}"
                            r"\b(?:mri|ct|machine|equipment|scanner|unit|x[- ]?ray|ultrasound|cath ?lab)\b"),
     lambda w: "Imported refurbished" if "imported refurb" in w.lower() else "Imported new" if w.lower() == "imported"
     else "Refurbished"),
    ("med_borrower", re.compile(r"(?i)\b(hospital|nursing home|diagnostic cent(?:re|er)|diagnostics|imaging cent(?:re|er)|"
                                r"path(?:ology)? lab|clinic|dispensary)\b"),
     lambda w: ("Hospital" if w.lower() in ("hospital", "nursing home") else "Clinic"
                if w.lower() in ("clinic", "dispensary") else "Diagnostic centre")),
    ("msme_facility", re.compile(r"(?i)\b((?:term loan|tl)\s*(?:and|aur|\+|&|plus)\s*(?:a |an )?(?:cc|od|cash credit|"
                                 r"overdraft)|(?:cc|od|cash credit|overdraft)(?: limit)?\s*(?:and|aur|\+|&|plus)\s*"
                                 r"(?:a )?(?:term loan|tl)|(?:both|dono)\s+(?:tl|cc|limits?|facilities))\b|"
                                 r"\b(cash credit|overdraft|cc limit|od limit|cc|od)\b|\b(term loan)\b"),
     lambda w: ("Both" if re.search(r"(?i)\b(and|aur|plus|both|dono)\b|[+&]", w) else
                "Term loan" if w.lower() == "term loan" else "CC or OD")),
    ("request_kind", re.compile(r"(?i)\b(enhancement|enhance|increase (?:the |in )?limit|limit badha\w*|take ?over|"
                                r"takeover|fresh|new limit|naya limit)\b"),
     lambda w: ("Enhancement" if w.lower().startswith(("enhanc", "increase", "limit")) else
                "Takeover" if w.lower().startswith("take") else "Fresh")),
    ("udyam_class", re.compile(r"(?i)\b(micro|small|medium)\b[^.?!\n]{0,20}\b(?:enterprise|unit|udyam|msme|category|"
                               r"class)\b|\budyam\b[^.?!\n]{0,20}\b(micro|small|medium)\b"),
     lambda w: w.capitalize()),
    ("site_tenure", re.compile(r"(?i)\b(leased|on lease|lease pe|lease par|midc plot|allotted|own(?:ed)?|apni)\s+"
                               r"(?:land|site|plot|zameen|jagah)\b|\b(?:land|site|plot)\s+(?:is\s+)?(leased|on lease|owned|"
                               r"allotted)\b"),
     lambda w: ("Owned" if w.lower() in ("own", "owned", "apni") else
                "Allotted (MIDC or other industrial body)" if w.lower() in ("midc plot", "allotted") else "Leased")),
    ("pf_stage", re.compile(r"(?i)\b(greenfield|new venture|new unit|brownfield|expansion|modernis\w*|moderniz\w*|"
                            r"upgrad\w*)\b"),
     lambda w: ("New venture" if w.lower() in ("greenfield", "new venture", "new unit") else
                "Modernisation" if w.lower().startswith(("modern", "upgrad")) else "Expansion")),
    # "CGTMSE" alone is not read here: it may name an existing cover, not the request
    ("collateral_free", re.compile(r"(?i)\b(without collateral|collateral[- ]free|no collateral|bina collateral)\b"),
     lambda w: "Yes, without collateral"),
]
# which loan type each detail belongs to (a "clinic" in an MSME message is not a medical borrower)
_DETAIL_TYPES = {"mach_request": {MACHINERY}, "med_cond": {MEDICAL}, "med_borrower": {MEDICAL},
                 "msme_facility": {MSME}, "request_kind": {MSME}, "udyam_class": {MSME}, "collateral_free": {MSME},
                 "site_tenure": {PROJECT}, "pf_stage": {PROJECT}}
DETAIL_FIELDS = tuple(k for k, _, _ in _DETAILS)


def read_details(text: str, loan_type: str = "") -> Dict[str, str]:
    """The intake details a message states, for its loan type (given, or read from the message). A detail named two
    ways ("CC or term loan?") is left out."""
    if not is_on():
        return {}
    lt = loan_type or next((t for t in route_products(text, []) if t in TYPES), "")
    out: Dict[str, str] = {}
    for key, rx, value in _DETAILS:
        if lt not in _DETAIL_TYPES[key]:
            continue
        found = {value(next(g for g in m.groups() if g)) for m in rx.finditer(text or "")}
        if key == "msme_facility" and "Both" in found:
            found = {"Both"}                      # "term loan and CC": both, not each alone
        if len(found) == 1:
            out[key] = found.pop()
    return out


# ---------------------------------------------------------------------------------------------- answers
def kind(q: Q) -> Optional[str]:
    """The answer type for an intake question (questionnaire.kind_of asks here first)."""
    if q.key not in KEYS:
        return None
    if q.kind == "multi":
        return "multi"
    if q.options:
        return "choice"
    return q.kind


def validate_multi(q: Q, v: str):
    """Tick-several: 'DPR, cost estimates' or 'all' or 'none' -> the options in their order, joined by ', '."""
    from app.rag.questionnaire import match_option
    real = [o for o in q.options if o != "None of these"]
    raw = v.strip().lower()
    if raw in ("all", "all of these", "sab", "sabhi", "everything"):
        return ", ".join(real), None
    if raw in NONE_WORDS | {"none of these", "none of them"}:
        return "None of these", None
    picked = set()
    for part in re.split(r"\s*(?:,|;|/|\+|&|\band\b|\n)\s*", v):
        if not part.strip():
            continue
        o = match_option(q.options, part)
        if o is None:
            return None, f"\"{part.strip()}\" is not one of: {', '.join(q.options)}. Tick the ones that apply."
        picked.add(o)
    if "None of these" in picked and len(picked) > 1:
        return None, "\"None of these\" cannot go with other documents. Tick the ones that apply, or None of these."
    if not picked:
        return None, "Tick the ones that apply, or None of these."
    return ", ".join(o for o in q.options if o in picked), None


def validate_list(q: Q, v: str):
    """An amount list with a fixed number of parts ('1 cr / 2 cr / 3 cr / 20 lakh / 0')."""
    from app.rag.eligibility import num_list
    parts = LIST_PARTS.get(q.key)
    vals = num_list(v)
    if not parts:
        return (v, None) if vals else (None, "Enter amounts separated by /, e.g. 40 lakh / 45 lakh.")
    if len(vals) != len(parts) or any(x < 0 for x in vals):
        return None, (f"Enter {len(parts)} amounts separated by /, in this order: {' / '.join(parts)}"
                      + (" (0 for none)." if len(parts) > 2 else "."))
    return v, None


def placeholder(q: Q) -> Optional[str]:
    if q.key in LIST_PLACEHOLDER:
        return LIST_PLACEHOLDER[q.key]
    if q.key in LIST_PARTS:
        return "e.g. 1.8 cr / 2.1 cr"
    if q.kind == "multi":
        return "Tick the ones that apply"
    return None


def check(q: Q, n: Optional[float], norm: str, case: dict) -> Tuple[Optional[str], Optional[str]]:
    """(hard error, unusual answer to confirm) for an intake answer, from the answers already given."""
    from app.rag.questionnaire import amount_words as aw
    key, get = q.key, (lambda k: _num(case.get(k)))
    c = sync({**case, key: norm})
    cost = _num(c.get("project_cost"))
    if key == "promoter_balance" and n is not None and cost:
        brought = (get("promoter_land") or 0) + (get("promoter_cash") or 0) + n
        if brought < 0.15 * cost:
            return None, (f"The promoters' contribution, {aw(brought)}, is {brought / cost:.0%} of the "
                          f"{aw(cost)} project cost; lenders usually want 20-25% or more. Check the three amounts; "
                          f"if they are correct, send this answer again.")
    if key == "subsidy_received" and n is not None and get("subsidy_expected") is not None and n > get("subsidy_expected"):
        return (f"The subsidy received ({aw(n)}) cannot be more than the subsidy expected "
                f"({aw(get('subsidy_expected'))}). Enter the amount received, or Do Not Know."), None
    if key == "cost_to_complete" and n is not None and cost and n > cost:
        return (f"The cost to complete ({aw(n)}) cannot be more than the whole project cost ({aw(cost)}). Enter the "
                f"amount still to be spent."), None
    if key == "loan_amount" and n and case.get("loan_type") == PROJECT and cost and n > cost:
        return None, (f"A term loan of {aw(n)} is more than the {aw(cost)} project cost. Check it; if it is correct, "
                      f"send it again.")
    if key == "cost_heads" and cost and get("loan_amount") and get("loan_amount") > cost:
        return None, (f"The project cost, {aw(cost)}, is less than the {aw(get('loan_amount'))} term loan asked. "
                      f"Check the heads; if they are correct, send them again.")
    if key == "invoice_amt" and n and get("basic_cost") and n < get("basic_cost"):
        return (f"The total cost ({aw(n)}) cannot be less than the cost before GST ({aw(get('basic_cost'))}). "
                f"Enter the total including taxes, freight, duty and installation."), None
    if key == "invoice_amt" and n and get("loan_amount") and get("loan_amount") > n:
        return None, (f"The loan asked, {aw(get('loan_amount'))}, is more than the machine's total cost, {aw(n)}. "
                      f"Check it; if it is correct, send it again.")
    if key == "margin" and n is not None:
        total = _num(c.get("invoice_amt"))
        if total and n + (get("advance_paid") or 0) > total:
            return None, (f"The advance and the customer's contribution together ({aw(n + (get('advance_paid') or 0))}) "
                          f"are more than the total cost ({aw(total)}). Check them; if they are correct, send this "
                          f"answer again.")
    if key == "mfg_year" and n is not None:
        from datetime import date
        if n > date.today().year:
            return f"{n:g} is in the future. Enter the year the machine was made, e.g. 2021.", None
        if n < date.today().year - 40:
            return None, f"A machine made in {n:g} is over 40 years old. Check the year; if it is correct, send it again."
    if key == "residual_life" and n is not None and get("tenure_months") and n < get("tenure_months") / 12:
        return None, (f"{n:g} years of useful life is shorter than the {get('tenure_months') / 12:g}-year repayment "
                      f"asked; lenders keep the loan within the machine's life. Check it; if it is correct, send it "
                      f"again.")
    if key == "lease_years_left" and n is not None and n < 5:
        return None, (f"Only {n:g} years of lease remain; project lenders usually want the lease to run beyond the "
                      f"loan. Check it; if it is correct, send it again.")
    if key == "debtors_overdue" and n and get("debtors") is not None and n > get("debtors"):
        return (f"Overdue receivables ({aw(n)}) cannot be more than all receivables ({aw(get('debtors'))}). Enter the "
                f"overdue part."), None
    if key in ("credits_monthly", "monthly_gain", "fixed_costs_month", "emi_capacity", "lease_rentals") and n and n > 50e5:
        return None, (f"{aw(n)} a month is unusually high. This question asks for the MONTHLY figure; if it is "
                      f"correct, send it again.")
    if key == "cost_per_procedure" and n and get("fee_per_procedure") and n >= get("fee_per_procedure"):
        return None, (f"Consumables of {aw(n)} are as much as the fee of {aw(get('fee_per_procedure'))}, so each "
                      f"procedure earns nothing. Check both; if they are correct, send this answer again.")
    if key in ("collection_days", "stock_days", "debtor_days", "creditor_days") and n is not None and n > 365:
        return None, f"{n:g} days is more than a year. Check it; if it is correct, send it again."
    return None, None        # no CGTMSE ceiling here: it is a scheme figure for an approved fact, not code
