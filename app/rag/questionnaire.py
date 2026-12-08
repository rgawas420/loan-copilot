"""Question-based input specification (from the Urban Money PDF). Car loans have their own intake, in flowchart
order: app/rag/car_intake.py."""
import re
from typing import List

from app.rag import business_intake as bi
from app.rag import car_intake
from app.rag import category_flow as cflow
from app.rag.qtemplates import flow as tflow          # QUESTION_TEMPLATES=on: the stored 9PAISA templates
from app.rag.question_spec import Q, Qs, YND

LOAN_TYPES = ["Home Loan", "LAP", "Working Capital", "Business Loan", "Personal Loan",
              "Professional Loan", "Machinery Loan", "New Car", "Used Car", "Commercial Vehicle",
              "Construction Equipment", "Education Loan", "LRD", "Construction Finance", "Other"]
# What the case questionnaire offers: one "Car Loan", whose intake asks new / used / refinance and then files the
# case under New Car or Used Car (the products the lender policies use). LOAN_TYPES stays the product list.
CASE_LOAN_TYPES = [t for t in LOAN_TYPES if t not in ("New Car", "Used Car")]
CASE_LOAN_TYPES.insert(LOAN_TYPES.index("New Car"), "Car Loan")


def product_types() -> List[str]:
    """The products lender data can be filed under (facts, policy uploads, document-list lines): LOAN_TYPES, and
    with NEW_LOAN_TYPES=on the three new business types too."""
    return LOAN_TYPES + [t for t in bi.NEW_TYPES if t not in LOAN_TYPES] if bi.is_on() else LOAN_TYPES


def case_loan_types() -> List[str]:
    """The loan-type chips: with NEW_LOAN_TYPES=on, MSME Loan, Medical Equipment Loan and Project Finance join them,
    each next to its nearest relative."""
    if not bi.is_on():
        return CASE_LOAN_TYPES
    out = list(CASE_LOAN_TYPES)
    for new, after in ((bi.MSME, "Business Loan"), (bi.MEDICAL, "Machinery Loan"), (bi.PROJECT, "Construction Finance")):
        out.insert(out.index(after) + 1, new)
    return out

is_sal  = lambda c: c.get("profile") == "Salaried"
is_self = lambda c: c.get("profile") in ("Self-Employed Professional", "Self-Employed Business")
lt      = lambda *names: (lambda c: c.get("loan_type") in names)

# ---------- STEP 1: common to all loans ----------
COMMON = [
    Q("loan_type", "What type of loan does the customer require?", CASE_LOAN_TYPES),
    Q("loan_amount", "How much loan does the customer require?"),
    Q("name", "What is the customer's name?"),
    Q("mobile", "What is the customer's mobile number?"),
    Q("pin", "What is the customer's current residential PIN code?"),
    Q("age", "What is the customer's age?"),
    Q("profile", "What is the customer profile?", ["Salaried", "Self-Employed Professional", "Self-Employed Business"]),
    Q("cibil", "What is the customer's CIBIL score? (number, or 'Not Checked')"),
    Q("overdue", "Is there any current overdue or DPD in any loan or credit card?", YND),
    Q("settled", "Has any loan or credit card ever been settled or written off?", YND),
    Q("existing_emi", "What is the total monthly EMI of all existing loans?"),
    Q("urgency", "How urgent is the case?", ["Immediate", "Within 7 Days", "Within 30 Days", "Normal"]),
]

# ---------- Reusable income blocks ----------
SALARIED_BLOCK = Qs([
    ("employer", "Which company/employer does the customer work for?"),
    ("designation", "What is the designation?"),
    ("gross_salary", "What is the monthly gross salary?"),
    ("net_salary", "What is the monthly net/in-hand salary?"),
    ("salary_bank", "Which bank receives the salary?"),
    ("current_job_years", "How long has the customer worked in the current company (years)?"),
    ("total_exp_years", "What is the total work experience (years)?"),
], when=is_sal)

SELF_BLOCK = Qs([
    ("business_nature", "What business does the customer operate?"),
    ("business_years", "How many years has the business been operating?"),
    ("turnover", "What is the latest annual turnover?"),
    ("itr_income", "What is the latest ITR income?"),
    ("net_profit", "What is the latest net profit?"),
    ("gst_registered", "Is the business GST registered?", ["Yes", "No"]),
], when=is_self) + [
    Q("gst_turnover_12m", "What is the last 12-month GST turnover?",
      when=lambda c: is_self(c) and c.get("gst_registered") == "Yes")]

INCOME_BLOCK = SALARIED_BLOCK + SELF_BLOCK

# ---------- Loan-specific modules ----------
HL = [
    Q("hl_purpose", "What is the purpose of the Home Loan?",
      ["New Purchase", "Resale", "Self Construction", "Plot + Construction", "Balance Transfer", "BT + Top-up"]),
    Q("prop_pin", "What is the property PIN code?"),
    Q("prop_type", "What type of property is it?", ["Flat", "Independent House", "Row House", "Plot + Construction", "Other"]),
    Q("agreement_value", "What is the agreement/purchase value of the property?"),
    Q("own_contribution", "How much own contribution will the customer bring?"),
    Q("possession", "Is the property Ready Possession or Under Construction?", ["Ready Possession", "Under Construction"]),
    Q("builder", "What is the builder/project name?"),
    Q("rera", "Is the project RERA registered?", YND),
    Q("legal_cat", "What is the property legal category?",
      ["NA", "NA-TP", "Municipal", "Gram Panchayat", "Gaothan", "Gunthewari", "R-Zone", "Sheti Na Vikas",
       "City Survey", "8A", "Patra", "Common Agreement", "Do Not Know", "Other"]),
]
HL = [Q(q.key, q.text, q.options, (lambda c: c.get("loan_type") == "Home Loan")) for q in HL] + \
     [Q(q.key, q.text, q.options, (lambda c, w=q.when: c.get("loan_type") == "Home Loan" and w(c))) for q in INCOME_BLOCK]

BT_BLOCK = lambda cond: Qs([
    ("bt_lender", "Which bank/HFC currently has the loan?"),
    ("bt_outstanding", "What is the current outstanding?"),
    ("bt_roi", "What is the current ROI (%)?"),
    ("bt_emi", "What is the current EMI?"),
    ("bt_age", "How old is the loan?"),
    ("bt_topup", "How much top-up is required (0 if none)?"),
], when=cond)
HL_BT = BT_BLOCK(lambda c: c.get("loan_type") == "Home Loan" and c.get("hl_purpose") in ("Balance Transfer", "BT + Top-up"))

PLOT = lambda cond: Qs([
    ("plot_owner", "Who owns the plot?"),
    ("plot_pin", "What is the plot PIN code?"),
    ("plot_area", "What is the plot area?"),
    ("plot_legal", "What is the property/legal category?"),
    ("plot_value", "What is the current plot value?"),
    ("constr_cost", "What is the estimated construction cost?"),
    ("approved_plan", "Is an approved building plan available?", YND),
    ("architect_est", "Is an architect estimate available?", YND),
    ("constr_stage", "What is the current construction stage?"),
], when=cond)
HL_PLOT = PLOT(lambda c: c.get("loan_type") == "Home Loan" and c.get("hl_purpose") in ("Self Construction", "Plot + Construction"))

LAP = Qs([
    ("mortgage_prop", "Which property will be mortgaged?"),
    ("prop_pin", "What is the property PIN code?"),
    ("prop_use", "Is the property Residential, Commercial or Industrial?", ["Residential", "Commercial", "Industrial"]),
    ("prop_owner", "In whose name is the property?"),
    ("owner_relation", "What is the relationship between property owner and applicant?"),
    ("market_value", "What is the approximate market value?"),
    ("prop_age", "How old is the property (years)?"),
    ("legal_cat", "What is the legal category?", ["NA", "GP", "Gaothan", "Gunthewari", "Industrial", "R-Zone", "Other", "Do Not Know"]),
    ("existing_mortgage", "Is there any existing loan/mortgage on the property?", ["Yes", "No"]),
], when=lt("LAP")) + [
    Q("mortgage_lender", "Which lender and what is the outstanding?", when=lambda c: c.get("loan_type") == "LAP" and c.get("existing_mortgage") == "Yes"),
] + Qs([("end_use", "What is the end-use of the loan?", ["Business", "Working Capital", "Purchase", "Education", "Medical", "Personal", "Other"])],
       when=lt("LAP")) + [Q(q.key, q.text, q.options, (lambda c, w=q.when: c.get("loan_type") == "LAP" and w(c))) for q in INCOME_BLOCK]

WC = Qs([
    ("biz_name", "What is the business name?"),
    ("biz_does", "What exactly does the business do?"),
    ("industry", "Which industry does the business belong to?"),
    ("constitution", "What is the constitution?", ["Proprietorship", "Partnership", "LLP", "Pvt Ltd", "Ltd"]),
    ("business_years", "How many years has the business been operating?"),
    ("biz_pin", "What is the business/factory PIN code?"),
    ("gst_registered", "Is the business GST registered?", ["Yes", "No"]),
    ("wc_limit", "How much Working Capital limit is required?"),
    ("turnover_3y", "What was the turnover in each of the last 3 financial years? (oldest to latest, separated by /)"),
    ("profit_3y", "What was the net profit in each of the last 3 financial years? (oldest to latest, separated by /)"),
    ("net_worth", "What is the latest Net Worth/Capital?"),
    ("debtors", "What are the current Debtors?"),
    ("creditors", "What are the current Creditors?"),
    ("stock", "What is the current Stock/Inventory?"),
    ("gst_turnover_12m", "What is the last 12-month GST turnover?"),
    ("gst_sales_latest", "What are the latest month GST sales?"),
    ("main_bank", "Which bank holds the main current account?"),
    ("credits_12m", "What are the total banking credits for the last 12 months?"),
    ("abb", "What is the approximate Average Bank Balance (ABB)?"),
    ("bounces_6m", "Were there cheque/EMI bounces in the last 6 months?", YND),
    ("existing_ccod", "Is there an existing CC/OD facility?", ["Yes", "No"]),
], when=lt("Working Capital")) + Qs([
    ("ccod_bank", "Which bank?"),
    ("ccod_limit", "What is the sanctioned CC/OD limit?"),
    ("ccod_util", "What is the current utilization/outstanding?"),
], when=lambda c: c.get("loan_type") == "Working Capital" and c.get("existing_ccod") == "Yes") + Qs([
    ("collateral", "Is collateral property available?", ["Yes", "No"]),
], when=lt("Working Capital")) + [
    Q("collateral_value", "What is the approximate market value of the collateral?",
      when=lambda c: c.get("loan_type") == "Working Capital" and c.get("collateral") == "Yes")]

BL = Qs([
    ("biz_does", "What does the business do?"),
    ("biz_pin", "What is the business PIN code?"),
    ("business_years", "How old is the business (years)?"),
    ("constitution", "What is the constitution?", ["Proprietorship", "Partnership", "LLP", "Pvt Ltd", "Ltd"]),
    ("turnover", "What is the latest annual turnover?"),
    ("gst_turnover_12m", "What is the last 12-month GST turnover?"),
    ("itr_turnover", "What is the latest ITR turnover?"),
    ("net_profit", "What is the latest net profit?"),
    ("main_bank", "Which bank holds the main current account?"),
    ("abb", "What is the approximate ABB?"),
    ("credits_12m", "What are the last 12-month banking credits?"),
    ("cmr", "What is the CMR? (score, or 'Do Not Know')"),
    ("bl_running", "How many existing Business Loans are running?"),
    ("unsecured_running", "How many unsecured loans are currently running?"),
    ("enquiries_3m", "How many loan enquiries were made in the last 3 months?"),
    ("bounce_overdue", "Is there any EMI/cheque bounce or overdue?", YND),
], when=lt("Business Loan"))

PL = Qs([
    ("employer", "Which company does the customer work for?"),
    ("office_pin", "What is the office PIN code?"),
    ("designation", "What is the designation?"),
    ("gross_salary", "What is the monthly gross salary?"),
    ("net_salary", "What is the monthly in-hand salary?"),
    ("salary_bank", "Which bank receives the salary?"),
    ("salary_mode", "Is salary received by Bank Transfer, Cheque or Cash?", ["Bank Transfer", "Cheque", "Cash"]),
    ("current_job_years", "How long has the customer worked in the current company (years)?"),
    ("total_exp_years", "What is the total work experience (years)?"),
    ("existing_pl", "Is there an existing Personal Loan?", ["Yes", "No"]),
], when=lt("Personal Loan")) + [
    Q("pl_outstanding", "What is the outstanding on the existing Personal Loan?",
      when=lambda c: c.get("loan_type") == "Personal Loan" and c.get("existing_pl") == "Yes")]

PROF = Qs([
    ("profession", "What is the profession?", ["Doctor", "CA", "CS", "Architect", "Consultant", "Other"]),
    ("qualification", "What is the qualification?"),
    ("specialization", "What is the specialization?"),
    ("registration", "Is professional registration available?", YND),
    ("practice_years", "How many years has the customer been practicing?"),
    ("owns_premises", "Does the customer own the clinic/office?", YND),
    ("gross_receipts", "What are the annual gross receipts?"),
    ("itr_income", "What is the ITR income?"),
    ("credits_annual", "What are the annual banking credits?"),
], when=lt("Professional Loan"))

MACH = Qs([
    ("machine", "Which machine is being purchased?"),
    ("machine_cond", "Is the machine New or Used?", ["New", "Used"]),
    ("brand", "Who is the manufacturer/brand?"),
    ("model", "What is the machine model?"),
    ("supplier", "Who is the supplier?"),
    ("supplier_loc", "Where is the supplier located?"),
    ("basic_cost", "What is the basic machine cost?"),
    ("invoice_amt", "What is the invoice amount including GST?"),
    ("margin", "How much margin will the customer contribute?"),
    ("install_pin", "Where will the machine be installed? (PIN code)"),
    ("machine_use", "What will the machine be used for?"),
    ("business_years", "How old is the business (years)?"),
    ("turnover", "What is the annual turnover?"),
    ("net_profit", "What is the net profit?"),
    ("cmr", "What is the CMR? (score, or 'Do Not Know')"),
], when=lt("Machinery Loan"))

CV = Qs([
    ("veh_cond", "Is the vehicle New or Used?", ["New", "Used"]),
    ("veh_type", "What is the vehicle type?", ["LCV", "HCV", "Truck", "Bus", "Tipper", "Other"]),
    ("veh_model", "What are the make and model?"),
    ("veh_cost", "What is the vehicle cost?"),
    ("dealer_loc", "Where is the dealer located?"),
    ("rto", "What is the RTO location?"),
    ("buyer_type", "Is the customer a First-Time Buyer or Fleet Owner?", ["First-Time Buyer", "Fleet Owner"]),
], when=lt("Commercial Vehicle")) + Qs([
    ("fleet_total", "How many total vehicles are owned?"),
    ("fleet_financed", "How many vehicles are financed?"),
    ("fleet_debtfree", "How many vehicles are debt-free?"),
    ("fleet_financiers", "Which financiers fund the existing vehicles?"),
    ("repay_track", "What is the repayment track?"),
], when=lambda c: c.get("loan_type") == "Commercial Vehicle" and c.get("buyer_type") == "Fleet Owner") + Qs([
    ("veh_use", "What will the vehicle be used for?"),
    ("biz_income", "What is the monthly business income?"),
], when=lt("Commercial Vehicle"))

CE = Qs([
    ("equipment", "Which equipment is required?", ["Excavator", "JCB", "Crane", "Loader", "Other"]),
    ("equip_cond", "Is it New or Used?", ["New", "Used"]),
    ("manufacturer", "Who is the manufacturer?"),
    ("model", "What is the model?"),
    ("supplier", "Who is the supplier?"),
    ("equip_cost", "What is the equipment cost?"),
    ("customer_contribution", "What is the customer contribution?"),
    ("units_owned", "How many equipment units does the customer currently own?"),
    ("work_orders", "Are Work Orders/Contracts available?", YND),
    ("business_years", "What is the business vintage (years)?"),
    ("turnover", "What is the turnover?"),
    ("cmr", "What is the CMR? (score, or 'Do Not Know')"),
], when=lt("Construction Equipment"))

EDU = Qs([
    ("student_age", "What is the student age?"),
    ("course", "Which course will the student pursue?"),
    ("institute", "Which university/institute?"),
    ("country", "In which country?"),
    ("admission", "Is admission confirmed?", YND),
    ("course_duration", "What is the course duration?"),
    ("prev_qualification", "What is the previous qualification?"),
    ("academic_score", "What is the academic percentage/CGPA?"),
    ("course_cost", "What is the total course cost?"),
    ("tuition", "What are the tuition fees?"),
    ("living_exp", "What are the estimated living expenses?"),
    ("edu_secured", "Is a Secured or Unsecured loan required?", ["Secured", "Unsecured"]),
    ("coapplicant", "Who is the co-applicant?"),
    ("coapp_income", "What is the co-applicant's annual income?"),
    ("coapp_cibil", "What is the co-applicant CIBIL score?"),
], when=lt("Education Loan")) + [
    Q("edu_collateral_value", "What is the collateral property value?",
      when=lambda c: c.get("loan_type") == "Education Loan" and c.get("edu_secured") == "Secured")]

LRD = Qs([
    ("prop_pin", "Where is the property? (PIN code)"),
    ("prop_use", "Is the property Commercial or Residential?", ["Commercial", "Residential"]),
    ("market_value", "What is the property market value?"),
    ("prop_owner", "In whose name is the property?"),
    ("tenant", "Who is the tenant?"),
    ("tenant_cat", "What is the tenant category?", ["Bank", "MNC", "Corporate", "Retail Brand", "Government", "Other"]),
    ("monthly_rent", "What is the monthly rent?"),
    ("lease_start", "When did the lease start?"),
    ("lease_expiry", "What is the lease expiry date?"),
    ("lockin_expiry", "When does the lock-in period expire?"),
    ("rent_escalation", "What is the rent escalation percentage?"),
    ("rent_bank", "Which bank receives the rent?"),
    ("existing_loan", "Is there an existing loan on the property?", ["Yes", "No"]),
], when=lt("LRD"))

CIP = Qs([
    ("cip_property", "Which property is being purchased?"),
    ("prop_use", "Is it Commercial or Industrial?", ["Commercial", "Industrial"]),
    ("prop_pin", "What is the property PIN code?"),
    ("midc", "Is it located in MIDC/Industrial Zone?", YND),
    ("land_building", "Is it Land Only or Land + Building?", ["Land Only", "Land + Building"]),
    ("purchase_price", "What is the purchase price?"),
    ("market_value", "What is the market value?"),
    ("own_business", "Will the property be used for the customer's own business?", ["Yes", "No"]),
    ("business_years", "What is the business vintage (years)?"),
    ("turnover", "What is the annual turnover?"),
    ("net_profit", "What is the net profit?"),
    ("gst_turnover_12m", "What is the GST turnover?"),
    ("cmr", "What is the CMR? (score, or 'Do Not Know')"),
], when=lambda c: c.get("loan_type") == "Other" and c.get("other_kind") == "Commercial/Industrial Purchase")

CF = Qs([
    ("developer", "What is the developer/builder name?"),
    ("dev_years", "How many years has the developer been in business?"),
    ("proj_completed", "How many projects have been completed?"),
    ("proj_ongoing", "How many projects are ongoing?"),
    ("project_name", "What is the project name?"),
    ("project_pin", "What is the project PIN code?"),
    ("rera", "Is the project RERA registered?", YND),
    ("land_owned", "Is the land owned by the developer?", YND),
    ("project_cost", "What is the total project cost?"),
    ("promoter_contribution", "How much promoter contribution has been invested?"),
    ("pct_complete", "What percentage of construction is complete?"),
    ("units_total", "How many total units are there?"),
    ("units_sold", "How many units are sold?"),
    ("collection", "How much collection has been received?"),
    ("receivables", "What are the pending receivables?"),
    ("existing_proj_loan", "Is there an existing project loan?", ["Yes", "No"]),
], when=lt("Construction Finance")) + [
    Q("proj_loan_detail", "Who is the lender and what is the outstanding?",
      when=lambda c: c.get("loan_type") == "Construction Finance" and c.get("existing_proj_loan") == "Yes")]

# Standalone "Balance Transfer + Top-up" module (used when loan_type == 'Other' & other_kind == BT)
BT_STANDALONE = Qs([
    ("bt_loan_kind", "Which loan is to be transferred?", ["HL", "LAP", "PL", "BL", "WC"]),
    ("bt_lender", "Who is the current lender?"),
    ("bt_orig_amount", "What was the original sanctioned amount?"),
    ("bt_sanction_date", "When was the loan sanctioned?"),
    ("bt_outstanding", "What is the current outstanding?"),
    ("bt_emi", "What is the current EMI?"),
    ("bt_roi", "What is the current ROI (%)?"),
    ("bt_tenure_left", "What is the remaining tenure (months)?"),
    ("bt_bounce_12m", "Was there any EMI bounce in the last 12 months?", YND),
    ("bt_topup", "How much top-up is required (0 if none)?"),
    ("bt_topup_purpose", "What is the purpose of the top-up?"),
], when=lambda c: c.get("loan_type") == "Other" and c.get("other_kind") == "Balance Transfer + Top-up")

OTHER_KIND = [Q("other_kind", "What kind of 'Other' loan is this?",
                ["Commercial/Industrial Purchase", "Balance Transfer + Top-up", "Something else"],
                when=lt("Other"))]

# Where two modules share a key, the first applicable one wins (see applicable())
ALL_QUESTIONS = (COMMON + OTHER_KIND + HL + HL_BT + HL_PLOT + LAP + WC + BL + PL + PROF + MACH + CV + CE + EDU +
                 LRD + CIP + CF + BT_STANDALONE)
# Salaried/self-employed income questions for Professional / Education etc. are covered by their own modules.

# ---------------------------------------------------------------------------
# Personal data: these answers identify a person or business. They are kept in the saved case
# but NEVER sent to the LLM, web search or audit log (see llm_safe_case).
# ---------------------------------------------------------------------------
PERSONAL_KEYS = {"name", "mobile", "prop_owner", "plot_owner", "rc_name", "coapplicant", "tenant", "employer",
                 "biz_name", "builder", "developer", "project_name", "dealer", "supplier", "supplier_loc",
                 "mortgage_prop", "cip_property", "owner_relation"} | car_intake.PERSONAL_KEYS | bi.PERSONAL_KEYS
# The checklist's keys (app/rag/checklist_flow.py) are listed by name: that module imports this one's helpers.
CHECKLIST_KEYS = {"tenure_months", "biz_pin", "ownership_proof", "overdue_6m", "max_dpd_6m", "enquiries_6m",
                  "card_dues", "income_method", "facility", "salary_credits", "salary_mode", "constitution",
                  "qualification", "registration", "gross_receipts", "occupancy", "employer_category", "bt_app_loan",
                  "bt_app_amount", "bt_credit_card", "bt_card_amount", "bounces_6m"}
KNOWN_KEYS = ({q.key for q in ALL_QUESTIONS} | car_intake.KEYS | car_intake.DERIVED_KEYS | CHECKLIST_KEYS | bi.KEYS |
              bi.DERIVED_KEYS)


def llm_safe_case(case):
    """Allowlist: only known questionnaire keys that are not personal data, and only answered ones."""
    return {k: v for k, v in case.items()
            if k in KNOWN_KEYS and k not in PERSONAL_KEYS and v not in (None, "")}


# ---------------------------------------------------------------------------
# Answer types and validation
# ---------------------------------------------------------------------------
_MONEY = re.compile(r"amount|emi|salary|income|cost|value|price|turnover|profit|outstanding|limit|worth|debtors|"
                    r"creditors|stock|credits|abb|receipts|rent$|contribution|margin|tuition|living_exp|collection|"
                    r"receivables|topup$|onroad|exshowroom|down_payment|invoice|sales")
_YEARS = {"business_years", "practice_years", "dev_years", "prop_age", "current_job_years", "total_exp_years"}
_COUNT = {"bl_running", "unsecured_running", "enquiries_3m", "fleet_total", "fleet_financed", "fleet_debtfree",
          "units_owned", "units_total", "units_sold", "proj_completed", "proj_ongoing", "bt_tenure_left", "km_run"}
_PERCENT = {"bt_roi", "pct_complete", "rent_escalation"}
_TEXT = {"salary_bank"}                         # names that look like amounts to _MONEY
_NOT_CHECKED = re.compile(r"(?i)not\s*checked|na|n/?a|nh|no\s*history|-1")


def kind_of(q: Q) -> str:
    k = q.key
    if q.kind == "multi": return "multi"         # tick-several (the business intakes' document questions)
    if q.options: return "choice"
    if q.kind: return q.kind
    if k in _TEXT: return "text"
    if k == "mobile": return "mobile"
    if k.endswith("pin"): return "pin"
    if k in ("cibil", "coapp_cibil"): return "cibil"
    if k in ("age", "student_age"): return "age"
    if k in ("mfg_year", "reg_year"): return "year"
    if k in _YEARS: return "years"
    if k in _COUNT: return "count"
    if k in _PERCENT: return "percent"
    if k in ("turnover_3y", "profit_3y"): return "money_list"
    if _MONEY.search(k): return "money"
    return "text"


PLACEHOLDER = {"count_dk": "A whole number, or Do Not Know", "money_dk": "e.g. 8,000, 0 if none, or Do Not Know",
               "months_long": "e.g. 240, or 20 years",
               "money": "e.g. 12.5 lakh or 45,000", "money_list": "e.g. 40 lakh / 45 lakh / 52 lakh",
               "pin": "6-digit PIN code", "mobile": "10-digit mobile number", "cibil": "300-900, or Not Checked",
               "age": "Age in years", "years": "e.g. 3 or 2.5", "count": "A whole number", "percent": "e.g. 8.5",
               "year": "e.g. 2021", "date": "e.g. 15-03-2026", "months": "e.g. 60, or 5 years", "text": ""}
PLACEHOLDER_BY_KEY = {"market_value": "e.g. 70 lakh, or Do Not Know"}

# Answers that name a company, bank or place: a typed "0" or "-" is not a name. (Codes, dates and durations such as
# rto, lease_start or course_duration may be all digits and are not checked.)
NAME_KEYS = {"name", "employer", "biz_name", "bt_lender", "ccod_bank", "main_bank", "mortgage_lender", "salary_bank",
             "rent_bank", "institute", "developer", "builder", "manufacturer", "supplier", "tenant", "brand", "country",
             "course", "fleet_financiers", "project_name", "prop_owner", "plot_owner"}
# Property and collateral values: below MIN a value is refused (it cannot be a property's value); below USUAL it is
# asked back once, as a figure typed without "lakh" usually is.
PROPERTY_VALUE_KEYS = ("market_value", "agreement_value", "collateral_value", "purchase_price", "plot_value",
                       "edu_collateral_value")
PROPERTY_VALUE_MIN, PROPERTY_VALUE_USUAL = 10_000, 2e5
MAX_SALARY_CREDIT_MONTHS = 480                   # 40 years of salary


# Typed answers to option questions: words partners use for an option ("neft" -> Bank Transfer, "haan" -> Yes).
# An alias is used only when its option is offered by the question.
_YES = {"y", "yes", "yeah", "yep", "haan", "ha", "han", "ho", "true", "available"}
_NO = {"n", "no", "nope", "nahi", "nai", "na", "false", "none", "nil"}
_DK = {"dk", "dont know", "do not know", "not sure", "unknown", "pata nahi", "maybe", "not known"}
_ALIASES = {"neft": "Bank Transfer", "imps": "Bank Transfer", "rtgs": "Bank Transfer", "bank": "Bank Transfer",
            "account transfer": "Bank Transfer", "online": "Bank Transfer", "transfer": "Bank Transfer",
            "chq": "Cheque", "check": "Cheque", "hl": "Home Loan", "pl": "Personal Loan", "bl": "Business Loan",
            "wc": "Working Capital", "cc": "Working Capital", "od": "Working Capital", "lap": "LAP",
            "car": "Car Loan", "car loan": "Car Loan", "salary": "Salaried", "job": "Salaried", "service": "Salaried",
            "ready": "Ready Possession", "uc": "Under Construction", "rp": "Ready Possession"}


def match_option(options: List[str], value: str, _again: bool = False):
    """The option a typed answer means: the option itself (any case), a known alias, or the one option the words
    start or appear in. None when no option, or more than one, fits."""
    raw = re.sub(r"\s+", " ", value.lower()).strip()
    exact = next((o for o in options if o.lower() == raw), None)
    if exact:
        return exact
    v = re.sub(r"\s+", " ", re.sub(r"[^\w%+/ -]", "", raw)).strip()
    lowered = {o.lower(): o for o in options}
    for words, target in ((_YES, "yes"), (_NO, "no"), (_DK, "do not know")):
        if v in words and target in lowered:
            return lowered[target]
    from app.rag.indic_words import answer_kind           # "हो", "नाही", "माहित नाही", "nako", "malum nahi"
    kind = answer_kind(value)
    target = {"yes": "yes", "no": "no", "dont_know": "do not know", "not_checked": "not checked"}.get(kind or "")
    if target and target in lowered:
        return lowered[target]
    if kind == "not_checked" and "do not know" in lowered:
        return lowered["do not know"]
    if v in _ALIASES and _ALIASES[v].lower() in lowered:
        return lowered[_ALIASES[v].lower()]
    if len(v) >= 3:
        starts = [o for o in options if o.lower().startswith(v)]
        if len(starts) == 1:
            return starts[0]
        within = [o for o in options if re.search(rf"\b{re.escape(v)}\b", o.lower())]
        if len(within) == 1:
            return within[0]
    return _option_in_any_language(options, value) if not _again else None


_COPULA = re.compile(r"\s+(?:aahe|ahe|aahet|ahet|hai|hain|aahe na|hai na|आहे|आहेत|है|हैं)\s*[.!।]?\s*$", re.I)


def _option_in_any_language(options: List[str], value: str):
    """An answer in Hindi or Marathi, either script ("नोकरी", "स्वयंरोजगार व्यवसाय", "ready aahe", "dhanda"): the
    option's own translated label (app/assets/language/questions.json), then the loan glossary's term, matched once
    more in English. None when nothing fits: the question is asked again, never guessed."""
    from app.rag import indic_words, localise
    plain = _COPULA.sub("", value.strip())
    flat = {o.lower().replace("-", " "): o for o in options}
    for candidate in (value.strip(), plain):
        en = localise.option_english(candidate, options)
        if en and en.lower().replace("-", " ") in flat:
            return flat[en.lower().replace("-", " ")]
        t = indic_words.term(candidate)
        if t:
            for word in (t.get("value"), t["english"]):
                if word:
                    got = match_option(options, word, _again=True) or flat.get(word.lower().replace("-", " "))
                    if got:
                        return got
    if plain != value.strip():
        return match_option(options, plain, _again=True)
    return None


def validate(q: Q, value):
    """Return (normalised value, error message or None)."""
    from app.rag.eligibility import num, num_list
    from app.rag.indic_numbers import normalise
    # Devanagari digits and unit words stored as the app reads them: "२५ लाख" -> "25 lakh", "४११००१" -> "411001"
    v = normalise(str(value if value is not None else "")).strip()
    kind = kind_of(q)
    if not v:
        return None, "This question is required. Enter an answer."
    if len(v) > 300:
        return None, "Keep the answer under 300 characters."
    if kind == "multi":
        return bi.validate_multi(q, v)
    if kind == "money_list" and q.key in bi.LIST_PARTS:
        return bi.validate_list(q, v)
    if kind == "choice":
        options = q.options + LOAN_TYPES if q.key == "loan_type" else q.options   # saved cases: New Car, Used Car
        match = match_option(options, v)
        return (match, None) if match else (None, "Choose one of: " + ", ".join(q.options) + ".")
    if kind == "mobile":
        d = re.sub(r"\D", "", v)
        d = d[2:] if len(d) == 12 and d.startswith("91") else d[1:] if len(d) == 11 and d.startswith("0") else d
        return (d, None) if re.fullmatch(r"[6-9]\d{9}", d) else (
            None, "Enter a valid 10-digit Indian mobile number starting with 6-9, e.g. 98765 43210.")
    if kind == "pin":
        p = re.sub(r"\s", "", v)
        return (p, None) if re.fullmatch(r"[1-9]\d{5}", p) else (
            None, "PIN code must be 6 digits and cannot start with 0, e.g. 411001.")
    if kind == "cibil":
        from app.rag.indic_words import answer_kind
        if _NOT_CHECKED.fullmatch(v) or answer_kind(v) == "not_checked":     # "check nahi kela", "चेक नाही केला"
            return "Not Checked", None
        n = num(v)
        if n is not None and 300 <= n <= 900:
            return str(int(n)), None
        return None, "CIBIL must be between 300 and 900, or 'Not Checked', e.g. 750."
    if kind.endswith("_dk"):                    # a number, or "Do Not Know" (21-point checklist questions)
        from app.rag.eligibility import unknown_answer
        if unknown_answer(v) or match_option(["Do Not Know"], v):
            return "Do Not Know", None
        kind = kind[:-3]
    n = num(v)
    if kind == "age":
        lo, hi = (15, 60) if q.key == "student_age" else (18, 80)
        return (str(int(n)), None) if n is not None and lo <= n <= hi else (
            None, f"Age must be between {lo} and {hi} years, e.g. 35.")
    if kind == "year":
        return (str(int(n)), None) if n is not None and 1980 <= n <= 2100 else (None, "Enter a 4-digit year.")
    if kind == "years":
        return (v, None) if n is not None and 0 <= n <= 80 else (None, "Enter the number of years, e.g. 3 or 2.5.")
    if kind == "count":
        return (str(int(n)), None) if n is not None and n >= 0 and n == int(n) else (None, "Enter a whole number.")
    if kind == "percent":
        return (v, None) if n is not None and 0 <= n <= 100 else (None, "Enter a percentage between 0 and 100.")
    if kind == "money":
        if n is None or n < 0 or n > 1e11:
            return None, "Enter an amount, e.g. 12.5 lakh, 1.2 cr or 45,000."
        if q.key == "loan_amount" and n <= 0:
            return None, "Loan amount must be more than zero."
        return v, None
    if kind == "date":
        d = car_intake.normalise_date(v)
        return (d, None) if d else (None, "Enter a date, e.g. 15-03-2026 (or 03-2026 for a month).")
    if kind in ("months", "months_long"):
        m, hi = car_intake.months(v), 480 if kind == "months_long" else 120
        return (str(m), None) if m and 1 <= m <= hi else (
            None, f"Enter the tenure in months (1-{hi}), e.g. {240 if hi > 120 else 60}, or in years, e.g. 20 years.")
    if kind == "money_list":
        return (v, None) if num_list(v) else (None, "Enter amounts separated by /, e.g. 40 lakh / 45 lakh.")
    if q.key in NAME_KEYS and len(re.findall(r"[^\W\d_]", v)) < 2:
        return None, "Enter the name in words, e.g. " + ("Acme Pvt Ltd." if q.key in ("employer", "biz_name") else
                                                         "HDFC Bank." if "bank" in q.key or "lender" in q.key else
                                                         "the full name.")
    return v, None


# ---------------------------------------------------------------------------
# Checks against the rest of the case. A hard error is refused; an unusual answer is asked back once and stored
# when the partner sends the same answer again (apply_answer confirm=True).
# ---------------------------------------------------------------------------
class NeedsConfirm(str):
    """An answer that is valid but unusual: the message asks the partner to check it."""


# The usual loan amount per product (rupees). Outside it the amount is asked back, never refused: lenders differ.
AMOUNT_RANGE = {
    "Home Loan": (3e5, 15e7), "LAP": (5e5, 25e7), "Working Capital": (5e5, 100e7), "Business Loan": (1e5, 1e7),
    "Personal Loan": (5e4, 5e6), "Professional Loan": (1e5, 2e7), "Machinery Loan": (1e5, 25e7),
    "Car Loan": (1e5, 2e7), "New Car": (1e5, 2e7), "Used Car": (5e4, 1e7), "Commercial Vehicle": (2e5, 5e7),
    "Construction Equipment": (5e5, 1e8), "Education Loan": (5e4, 2e7), "LRD": (25e5, 500e7),
    "Construction Finance": (1e7, 1000e7),
    bi.PROJECT: (50e5, 1000e7), bi.MEDICAL: (2e5, 50e7), bi.MSME: (1e5, 50e7),
}
MONTHLY_INCOME_KEYS = ("net_salary", "gross_salary", "income_amt", "biz_income")
_WORK_YEARS = ("current_job_years", "total_exp_years", "business_years", "practice_years")
MIN_WORKING_AGE = 18


def amount_words(n: float) -> str:
    """₹5,55,55,500 (5.56 crore): the figure in Indian grouping, and in lakh / crore."""
    from app.rag.rules import rupees
    if n >= 1e7:
        return f"{rupees(n)} ({n / 1e7:.2f} crore)"
    if n >= 1e5:
        return f"{rupees(n)} ({n / 1e5:.2f} lakh)"
    return rupees(n)


def _check(q: Q, norm: str, case: dict):
    """(hard error, warning) for an answer, from the answers already given."""
    from app.rag.eligibility import num
    n, key, get = num(norm), q.key, lambda k: num(case.get(k))
    kind = kind_of(q)
    if bi.applies(case) and kind not in ("multi", "choice", "text", "date"):
        hard, warn = bi.check(q, n, norm, case)
        if hard or warn:
            return hard, warn
    if key == "loan_amount" and n:
        lt = case.get("loan_type")
        lo, hi = AMOUNT_RANGE.get(lt, (None, None))
        if lo and not lo <= n <= hi:
            side = "high" if n > hi else "low"
            return None, (f"{amount_words(n)} looks {side} for a {lt} (usual range {amount_words(lo)} to "
                          f"{amount_words(hi)}). Check the amount; if it is correct, send it again.")
    if key in MONTHLY_INCOME_KEYS and n is not None:
        if n > 20e5:
            return None, (f"{amount_words(n)} a month is unusually high. This question asks for the MONTHLY figure; "
                          f"if it is correct, send it again.")
        if n == 0:
            return None, "₹0 a month means no income at all. Check it; if it is correct, send it again."
        if 0 < n < 5000:
            return None, f"{amount_words(n)} a month is unusually low. Check it; if it is correct, send it again."
    if key in PROPERTY_VALUE_KEYS and n is not None and n < PROPERTY_VALUE_MIN:
        return ("A property value cannot be " + ("zero" if n == 0 else amount_words(n)) + ". Enter the value in "
                "rupees or lakh, e.g. 70 lakh" + (", or Do Not Know." if key == "market_value" else "."), None)
    if key in PROPERTY_VALUE_KEYS and n is not None and n < PROPERTY_VALUE_USUAL:
        return None, (f"{amount_words(n)} is very low for a property. Did you mean {n:g} lakh? Enter it as "
                      f"\"{n:g} lakh\"; if {amount_words(n)} is correct, send it again.")
    if key == "salary_credits" and n is not None:
        exp = get("total_exp_years") if get("total_exp_years") is not None else get("current_job_years")
        if n > MAX_SALARY_CREDIT_MONTHS or (exp is not None and n > (exp + 1) * 12):
            return (f"{n:g} months of salary credits is not possible" + (f" with {exp:g} years of work" if exp is not
                    None else "") + ". Enter the months of salary credits in the bank statement, e.g. 6, or Do Not "
                    "Know.", None)
    if key == "net_salary" and n and get("gross_salary") and n > get("gross_salary"):
        return None, (f"In-hand salary {amount_words(n)} is more than the gross salary "
                      f"{amount_words(get('gross_salary'))}. Check it; if it is correct, send it again.")
    if key == "gross_salary" and n and get("net_salary") and get("net_salary") > n:
        return None, (f"Gross salary {amount_words(n)} is less than the in-hand salary "
                      f"{amount_words(get('net_salary'))}. Check it; if it is correct, send it again.")
    income = next((get(k) for k in ("net_salary", "income_amt", "biz_income") if get(k)), None)
    emi_now = n if key == "existing_emi" else get("existing_emi")
    if key in ("existing_emi", "net_salary", "income_amt", "biz_income") and emi_now and income is not None:
        income_now = n if key in ("net_salary", "income_amt", "biz_income") else income
        if income_now and emi_now >= income_now:
            return None, (f"Existing EMIs {amount_words(emi_now)} are equal to or more than the monthly income "
                          f"{amount_words(income_now)}. Check both; if they are correct, send this answer again.")
    if kind == "years" and n is not None:
        age = get("age")
        if key in _WORK_YEARS and age and n > age - MIN_WORKING_AGE + 4:
            return (f"{n:g} years is not possible for a customer aged {age:g}. Enter the number of years, "
                    f"e.g. 3 or 2.5."), None
        if key == "current_job_years" and get("total_exp_years") is not None and n > get("total_exp_years"):
            return (f"Years in the current company ({n:g}) cannot be more than the total experience "
                    f"({get('total_exp_years'):g}). Enter the years in the current company, e.g. 2."), None
        if key == "total_exp_years" and get("current_job_years") is not None and n < get("current_job_years"):
            return (f"Total experience ({n:g}) cannot be less than the years in the current company "
                    f"({get('current_job_years'):g}). Enter the total experience, e.g. 6."), None
    unusual = {"overdue_6m": (12, "overdue or bounced payments in 6 months"), "max_dpd_6m": (180, "days past due"),
               "enquiries_6m": (20, "enquiries in 6 months"), "salary_credits": (120, "months of salary credits")}
    if key in unusual and n is not None and n > unusual[key][0]:
        return None, f"{n:g} {unusual[key][1]} is unusually high. Check it; if it is correct, send it again."
    if key == "card_dues" and n is not None and n > 5e5:
        return None, (f"{amount_words(n)} a month towards credit cards is unusually high. This question asks for the "
                      f"MONTHLY payment; if it is correct, send it again.")
    if key == "age" and n:
        worked = max((get(k) or 0) for k in _WORK_YEARS)
        if worked and worked > n - MIN_WORKING_AGE + 4:
            return (f"Age {n:g} does not fit {worked:g} years of work already entered. Enter the age in years, "
                    f"e.g. 35."), None
    return None, None


# ---------------------------------------------------------------------------
# Readiness gate: minimum critical information per loan type
# ---------------------------------------------------------------------------
MIN_COMMON = ["loan_type", "loan_amount", "age", "profile", "cibil", "overdue", "settled", "existing_emi", "pin"]

MIN_BY_LOAN = {
    "Home Loan": ["hl_purpose", "agreement_value", "prop_pin", "possession", "legal_cat"],
    "LAP": ["market_value", "prop_use", "prop_pin", "legal_cat"],
    "Working Capital": ["wc_limit", "business_years", "turnover_3y"],
    "Business Loan": ["business_years", "turnover", "net_profit"],
    "Personal Loan": ["net_salary", "employer", "current_job_years", "salary_mode"],
    "Professional Loan": ["profession", "practice_years", "itr_income"],
    "Machinery Loan": ["machine", "invoice_amt", "business_years"],
    "Commercial Vehicle": ["veh_cost", "buyer_type", "biz_income"],
    "Construction Equipment": ["equip_cost", "business_years"],
    "Education Loan": ["course", "country", "course_cost", "coapp_income"],
    "LRD": ["market_value", "monthly_rent", "tenant_cat"],
    "Construction Finance": ["project_cost", "rera", "pct_complete"],
}


def _own_flow(case) -> bool:
    """A template or a built category drives this case (not the car flowchart, business intake or old sets)."""
    return tflow.applies(case) or cflow.applies(case)


def critical_keys(case):
    """What the rules engine needs to match lenders (asked first, tagged "Needed to match lenders"). Every other
    applicable question is mandatory too: see unanswered()."""
    if tflow.applies(case):                  # the template's engine minimum (decision 1)
        return ["loan_type"] + [k for k in tflow.critical(case) if k != "loan_type"]
    if cflow.applies(case):
        return list(MIN_COMMON) + [k for k in cflow.critical(case) if k not in MIN_COMMON]
    if car_intake.is_car(case):
        return car_intake.required_keys(case)
    if bi.applies(case):
        return list(MIN_COMMON) + bi.critical(case)
    need = list(MIN_COMMON) + MIN_BY_LOAN.get(case.get("loan_type"), [])
    if case.get("loan_type") in ("Home Loan", "LAP") and case.get("profile"):
        need += ["net_salary"] if case.get("profile") == "Salaried" else ["itr_income"]
    return need


def missing_critical(case):
    if car_intake.is_car(case) and not _own_flow(case):
        return car_intake.open_keys(case)
    from app.intelligence import context
    from app.rag.eligibility import num
    zero = context.mode() == context.ON and num(case.get("loan_amount")) == 0       # "0" is not an answer
    return [k for k in critical_keys(case) if case.get(k) in (None, "") or (zero and k == "loan_amount")]


def enough_info(case):
    """The recommendation engine's gate (app/rag/workflow.py): the details lenders are matched on. The case
    questionnaire offers matching only when every question is answered (intake_complete)."""
    if car_intake.is_car(case) and not _own_flow(case):
        return car_intake.ready(case), car_intake.status_message(case)
    m = missing_critical(case)
    if not m:
        return True, "We have enough information to find suitable lenders."
    return False, "More information required: " + ", ".join(label_of(k) for k in m)


def unanswered(case):
    """Every applicable question not answered yet: all of them are mandatory (templates: the required ones)."""
    if tflow.applies(case):
        return tflow.unanswered_required(case)
    return [q.key for q in applicable(case) if not _answered(case, q.key)]


def intake_complete(case):
    """(complete, message): every applicable question answered, and the engine's gate passed. With the templates,
    the engine minimum is enough (decision 1: a partial case can be assessed; the rest shows as missing)."""
    if tflow.applies(case):
        return enough_info(case)
    left = unanswered(case)
    if left:
        return False, (f"{len(left)} more question{'' if len(left) == 1 else 's'} to answer before lenders can be "
                       f"matched. Every question is required.")
    return enough_info(case)


# ---------------------------------------------------------------------------
# Question flow
# ---------------------------------------------------------------------------
def applicable(case):
    """The questions for this case. LOAN_CHECKLIST=on: the 21-checkpoint flow (app/rag/checklist_flow.py), built from
    the same questions and keys."""
    if tflow.applies(case):                  # QUESTION_TEMPLATES=on: the template's sections, in order
        return [_loan_type_question()] + tflow.questions(case)
    from app.rag import screening_questions
    base = screening_questions.add(case, _applicable_today(case))     # LENDER_RULES: three screening questions
    if cflow.applies(case):                  # the category's own PDF order: the checkpoints do not reorder it
        return base
    from app.rag import checklist_flow
    return checklist_flow.flow(case, base) if checklist_flow.is_on() else base


def _loan_type_question():
    q = COMMON[0]
    if tflow.is_on():                        # every published template (one Car Loan)
        types = tflow.loan_types()
        if types:
            return Q(q.key, q.text, types, q.when)
    return q if not bi.is_on() else Q(q.key, q.text, case_loan_types(), q.when)


def _applicable_today(case):
    if cflow.applies(case):                  # NEW_QUESTIONNAIRE=on: the category's sections, in PDF order
        return [_loan_type_question()] + cflow.questions(case)
    if car_intake.is_car(case):
        return [_loan_type_question()] + car_intake.applicable(case)          # loan_type, then the car intake
    if bi.applies(case):              # the common questions not asked inside the intake, then the intake
        common = [Q(q.key, bi.COMMON_TEXT.get(q.key, q.text), q.options, q.when) for q in COMMON
                  if q.key in bi.COMMON_KEYS and q.key != "loan_type"]
        return [_loan_type_question()] + common + bi.questions(case)
    seen, out = set(), []
    for q in ALL_QUESTIONS:
        if q.key in seen:
            continue
        if q.when is None or q.when(case):
            seen.add(q.key); out.append(q if q.key != "loan_type" else _loan_type_question())
    return out


def _answered(case, key):
    return case.get(key) not in (None, "")


def skipped(case):
    return set(case.get("_skipped") or [])


def next_question(case):
    """The questions lenders are matched on first, then the rest; every question is asked (none can be skipped)."""
    if tflow.applies(case):                  # required first, then the optional ones not skipped
        key = tflow.next_key(case)
        return find_question(case, key) if key else None
    qs = [q for q in applicable(case) if not _answered(case, q.key)]
    from app.rag import checklist_flow
    if cflow.applies(case) or car_intake.is_car(case) or checklist_flow.is_on() or bi.applies(case):
        return qs[0] if qs else None                     # the flowchart's / the checkpoints' / the intake's order
    crit = set(critical_keys(case))
    return next((q for q in qs if q.key in crit), None) or (qs[0] if qs else None)


def find_question(case, key):
    return next((q for q in applicable(case) if q.key == key), None)


def progress(case):
    qs = applicable(case)
    done = sum(1 for q in qs if _answered(case, q.key))
    return done, len(qs)


_LABELS = {q.key: q.label for q in car_intake.ALL_FLOW}


def label_of(key):
    from app.rag.checklist_flow import LABELS
    from app.rag.screening_questions import LABELS as SCREENING_LABELS
    return ((tflow.label(key) if tflow.is_on() else None) or (cflow.label(key) if cflow.is_on() else None) or
            _LABELS.get(key) or LABELS.get(key) or SCREENING_LABELS.get(key) or
            bi.LABELS.get(key) or key.replace("_", " ").capitalize())


def prune_case(case):
    """Drop stale answers that no longer apply (e.g. user changed loan type) and unknown keys. Skips recorded by
    older versions are dropped too, so those questions are asked again."""
    from app.rag import checklist_flow
    if tflow.applies(case):                  # the template's pin, worked-out values, originals and skips are kept
        case = tflow.sync(case)
        keys = {q.key for q in applicable(case)} | tflow.kept_keys(case)
        return {k: v for k, v in case.items() if k in keys and v not in (None, "")}
    case = {k: v for k, v in case.items() if k != "_skipped"}
    if cflow.applies(case):                  # the category's own derived answers; no other intake's
        case = cflow.sync(case)
        keys = {q.key for q in applicable(case)} | cflow.kept_keys(case)
        return {k: v for k, v in case.items() if k in keys and v not in (None, "")}
    case = bi.sync(car_intake.sync(case))
    keys = {q.key for q in applicable(case)} | (car_intake.DERIVED_KEYS if car_intake.is_car(case) else set())
    if bi.applies(case):
        keys |= bi.kept_keys(case)
    if checklist_flow.is_on():
        case = checklist_flow.sync(case)
        keys |= checklist_flow.DERIVED
    return {k: v for k, v in case.items() if k in keys and v not in (None, "")}


NO_SKIP = ("Every question is required, so it cannot be skipped. If the customer does not know, choose "
           "'Do Not Know' where it is offered, or find out and answer.")


def apply_answer(case, key, value=None, skip=False, confirm=False):
    """Validate one answer and return (new case, error). No question can be skipped. An unusual answer returns a
    NeedsConfirm error; sent again with confirm=True it is stored."""
    case = dict(case)
    q = find_question(case, key)
    if q is None:
        return case, "That question does not apply to this case."
    if tflow.applies(case) and key != "loan_type":
        return _apply_template_answer(case, q, value, skip, confirm)
    if skip:
        return case, NO_SKIP
    norm, err = validate(q, value)
    if err:
        return case, err
    hard, warn = _check(q, norm, case)
    if hard:
        return case, hard
    if warn and not confirm:
        return case, NeedsConfirm(warn)
    case[key] = norm
    return prune_case(case), None


def _apply_template_answer(case, q, value, skip, confirm):
    """QUESTION_TEMPLATES=on. An optional question can be skipped (decision 1); a required one cannot. An option is
    stored as the engine's value with the partner's wording kept (Part 5 rules 10-11)."""
    key = q.key
    required = tflow.is_required(case, key)
    if skip or (isinstance(value, str) and value.strip().lower() == tflow.SKIP.lower()):
        if required:
            return case, "This question is needed to match lenders, so it cannot be skipped."
        case["_skipped"] = sorted(set(case.get("_skipped") or []) | {key})
        case = prune_case(case)
        tflow.record(case, key, None, "(skipped)", source="skip")
        return case, None
    norm, err = validate(q, value)
    if err:
        return case, err
    hard, warn = _check(q, norm, case)
    if hard:
        return case, hard
    if warn and not confirm:
        return case, NeedsConfirm(warn)
    stored, original = tflow.stored_value(case, key, norm)
    old = case.get(key)
    case[key] = stored
    orig = dict(case.get("_original") or {})
    if original is not None:
        orig[key] = original
    else:
        orig.pop(key, None)
    case["_original"] = orig
    if case.get("_skipped"):
        case["_skipped"] = [k for k in case["_skipped"] if k != key]
    case = prune_case(case)
    tflow.record(case, key, old, stored, original or (value if str(value) != str(stored) else None))
    return case, None


def answered_summary(case):
    """The case sheet's rows. With the new questionnaire, rows are grouped under their category section ("A. Builder
    purchase"), as the car flowchart's were."""
    if tflow.applies(case):                  # the template's sections; what the partner chose, not the engine code
        sk = tflow.skipped(case)
        return [{"key": q.key, "label": label_of(q.key), "value": tflow.shown_value(case, q.key), "skipped": False,
                 "section": tflow.section_title(case, q.key)} for q in applicable(case) if _answered(case, q.key)] + \
               [{"key": k, "label": label_of(k), "value": "Skipped", "skipped": True,
                 "section": tflow.section_title(case, k)} for k in sorted(sk) if tflow.find(case, k)]
    section = (lambda q: cflow.section_title(case, q.key)) if cflow.applies(case) else (lambda q: q.section)
    return [{"key": q.key, "label": label_of(q.key), "value": str(case[q.key]), "skipped": False,
             "section": section(q)} for q in applicable(case) if _answered(case, q.key)]


def question_payload(q, case):
    if q is None:
        return None
    from app.rag import checklist_flow
    kind = kind_of(q)
    note = (car_intake.required_note(q.key) if q.key in critical_keys(case) or q.key in car_intake.META_KEYS
            else "Required for the case")
    out = {"key": q.key, "text": q.text, "options": q.options, "kind": kind, "detail": car_intake.detail(q.key, case),
           "placeholder": PLACEHOLDER_BY_KEY.get(q.key) or bi.placeholder(q) or PLACEHOLDER.get(kind, ""),
           "required": True, "required_note": note}
    if (cflow.is_on() or tflow.is_on()) and q.key == "loan_type":     # the category's own headings follow
        out["checkpoint"], out["quick"] = None, []
        return out
    if tflow.applies(case):           # "A. Builder purchase · 2 of 5 · Possession"; optional ones can be skipped
        req = tflow.is_required(case, q.key)
        out["required"] = req
        out["required_note"] = ("Needed to match lenders" if q.key in critical_keys(case) else
                                "Required for the case" if req else "Optional: answer or skip")
        out["checkpoint"] = {"id": tflow.step_id(case, q.key), "heading": tflow.heading(case, q.key)}
        if not req:
            if q.options:
                out["options"] = list(q.options) + [tflow.SKIP]
                out["quick"] = []
            else:
                out["quick"] = [tflow.SKIP]
        else:
            out["quick"] = []
        return out
    if cflow.applies(case):           # "A. Builder purchase · 4 of 7 · Agreement value" (shown like a checkpoint heading)
        sid = cflow.step_id(case, q.key)
        out["checkpoint"] = {"id": sid, "heading": cflow.heading(case, q.key)} if sid else None
        out["quick"] = [bi.DO_NOT_KNOW] if (q.kind or "").endswith("_dk") else []
        return out
    if bi.applies(case):              # "5 of 15 · Project cost" (shown like a checkpoint heading)
        n = bi.step_of(case, q.key)
        out["checkpoint"] = {"id": n, "heading": bi.heading(case, q.key)} if n else None
        out["quick"] = [bi.DO_NOT_KNOW] if (q.kind or "").endswith("_dk") else []
        return out
    if checklist_flow.is_on():
        n = checklist_flow.checkpoint_of(q.key)
        out["checkpoint"] = {"id": n, "heading": checklist_flow.heading(q.key)} if n else None
        out["quick"] = checklist_flow.quick_answers(q)
    return out


def next_payload(case):
    q = next_question(case)
    done, total = progress(case)
    ready, msg = intake_complete(case)
    return {
        "question": question_payload(q, case),
        "answered": done, "total": total,
        "ready": ready, "message": msg,
        "missing": [] if ready else (unanswered(case) or missing_critical(case)),
        "summary": answered_summary(case),
        "check": car_intake.check(case) if car_intake.is_car(case) and not _own_flow(case) else None,
        "form": tflow.applies(case),                 # "Fill the form" is offered (QUESTION_TEMPLATES=on)
    }


def field_catalogue(loan_type: str = ""):
    """Compact list of the questions for free-text intake extraction (personal fields excluded). With the new
    questionnaire and a loan type whose category is built: only that category's questions (finding F3: the model
    reads a short list, never every category's). Otherwise the list as before, without the categories' questions."""
    from app.rag import checklist_flow, screening_questions
    screening = screening_questions.QUESTIONS if screening_questions.is_on() else []
    if loan_type and tflow.applies({"loan_type": loan_type}):
        q = _loan_type_question()
        return f"{q.key}: {q.text} Options: {', '.join(q.options)}\n" + tflow.catalogue(loan_type)
    if loan_type and cflow.applies({"loan_type": loan_type}):
        seen, out = set(), []
        for q in ([_loan_type_question()] + cflow.questions({"loan_type": loan_type}) + _all_category_questions(loan_type)
                  + screening):
            if q.key in seen or q.key in PERSONAL_KEYS:
                continue
            seen.add(q.key)
            out.append(f"{q.key}: {q.text}" + (f" Options: {', '.join(q.options)}" if q.options else ""))
        return "\n".join(out)
    seen, out = set(), []
    extra = checklist_flow.NEW if checklist_flow.is_on() else []
    business = bi.ALL_QUESTIONS if bi.is_on() else []        # after the others: a shared key keeps its usual text
    for q in extra + ALL_QUESTIONS + car_intake.FLOW + business + screening:
        if q.key in seen or q.key in PERSONAL_KEYS:
            continue
        if q.key == "loan_type":
            q = _loan_type_question()
        seen.add(q.key)
        out.append(f"{q.key}: {q.text}" + (f" Options: {', '.join(q.options)}" if q.options else ""))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# The category-wise questionnaire (NEW_QUESTIONNAIRE=on): its categories register on import; their names and keys
# join the sets above, so names never reach a model and their answers are kept with the case.
# ---------------------------------------------------------------------------
from app.rag import categories as _categories  # noqa: E402  (registers the built categories)

_categories.register_business()                  # the business intakes, which need COMMON above

PERSONAL_KEYS |= cflow.personal_keys()
NAME_KEYS |= cflow.name_keys()
KNOWN_KEYS |= cflow.known_keys()
PERSONAL_KEYS |= tflow.personal_keys()        # the 9PAISA templates' names, address, contacts (never to a model)
KNOWN_KEYS |= tflow.known_keys()
KNOWN_KEYS |= {"dpd_older", "pl_od", "hl_od"}   # LENDER_RULES screening questions (app/rag/screening_questions.py)


def _all_category_questions(loan_type: str):
    """Every question of a category, whichever branch: the note may state a branch's details before the branch
    question is answered (a resale's legal category in the first message)."""
    cat = cflow.REGISTRY.get(loan_type)
    return [q for s in cat.sections for st in s.steps for q in st.questions] if cat else []
