"""Version 1 of the customer input templates, from 9PAISA.pdf (CUSTOMER_TEMPLATES_AUDIT.md section 2).

The PDF replaces the old questionnaires (owner, 2026-11-30). Keys follow the audit: an existing key is reused where
the meaning is the same, with the value the engine stores (an option is a label shown to the partner and the value
stored; the PDF's wording is the label). Questions the PDF does not ask are not asked (decision 8): the checks that
read them say "not verified".

LIBRARY holds each question once (Part 5 rule 1); a template lists sections of items that reference library keys,
each with an optional condition (conditions.py), a required flag and label / option overrides. build() returns the
plain data the database seed stores; nothing here touches the database.
"""
from copy import deepcopy
from typing import Dict, List, Optional

from app.rag.qtemplates.conditions import all_, any_, eq, has, isin, not_

SEED_VERSION = "9paisa-2026-11-30"
SALARIED, BUSINESS, PROFESSIONAL = "Salaried", "Self-Employed Business", "Self-Employed Professional"
DOC = ["Available", "Not available", "Not applicable"]
YN = ["Yes", "No"]
YND = ["Yes", "No", "Do Not Know"]
CONSTITUTIONS = ["Proprietorship", "Partnership", "LLP", ("Private Limited Company", "Private Limited"),
                 "Public Limited"]

TYPES = ("text", "long_text", "number", "currency", "percent", "date", "single", "multi", "yes_no", "ynd", "pin",
         "mobile", "email", "duration", "doc", "score")

LIBRARY: Dict[str, dict] = {}


def q(key: str, label: str, type_: str = "text", options=None, *, personal=False, period=None, help=None,
      placeholder=None, validation=None) -> str:
    """Add a library question (once) and return its key."""
    assert type_ in TYPES, type_
    if type_ == "doc":
        options = DOC
    elif type_ == "yes_no":
        options = YN
    elif type_ == "ynd":
        options = YND
    opts = None
    if options is not None:
        opts = [{"label": o[0], "value": o[1]} if isinstance(o, tuple) else {"label": o, "value": o} for o in options]
    entry = {"key": key, "label": label, "type": type_, "options": opts, "personal": personal, "period": period,
             "help": help, "placeholder": placeholder, "validation": validation or _default_validation(type_)}
    if key in LIBRARY:
        assert LIBRARY[key]["type"] == type_, f"{key}: one key, one type"
        return key
    LIBRARY[key] = entry
    return key


def _default_validation(type_: str) -> Optional[dict]:
    return {"pin": {"pattern": r"^[1-9][0-9]{5}$", "message": "A PIN code has 6 digits."},
            "mobile": {"pattern": r"^(\+91[- ]?)?[6-9][0-9]{9}$", "message": "Give a 10-digit mobile number."},
            "currency": {"min": 0, "message": "Give an amount in rupees."},
            "percent": {"min": 0, "max": 100, "message": "Give a percentage between 0 and 100."},
            "score": {"min": 300, "max": 900, "also": ["Not checked"], "message": "A CIBIL score is 300-900, or Not checked."},
            "number": {"min": 0}, "duration": {"min": 0, "max": 80}}.get(type_)


def item(key: str, when=None, required: Optional[bool] = None, label: str = None, options=None) -> dict:
    out = {"key": key, "when": when, "required": required}
    if label:
        out["label"] = label
    if options is not None:
        out["options"] = [{"label": o[0], "value": o[1]} if isinstance(o, tuple) else {"label": o, "value": o}
                          for o in options]
    return out


def sec(key: str, title: str, items: List, when=None) -> dict:
    return {"key": key, "title": title, "when": when,
            "items": [i if isinstance(i, dict) else item(i) for i in items]}


# The engine keys (audit section 1) and the branch questions: required (decision 2: shown first, the rest folded
# under "More details"). Everything else is optional.
REQUIRED = {
    "name", "mobile", "age", "pin", "profile", "cibil", "dpd_6m_any", "max_dpd_6m", "overdue_6m", "bounces_6m",
    "ownership_proof", "requirement", "loan_amount", "tenure_months", "product", "employer", "employer_category",
    "net_salary", "gross_salary", "existing_emi", "salary_mode", "current_job_years", "constitution",
    "business_years", "itr_turnover", "monthly_net_profit", "biz_income", "abb", "existing_ccod", "profession",
    "qualification", "practice_years", "receipts_annual", "prof_net_monthly", "hl_purpose_pick", "prop_type",
    "prop_pin", "market_value", "agreement_value", "possession", "own_contribution", "valuation", "bt_outstanding",
    "constr_cost", "plot_value", "lap_bt", "facility", "lap_prop_type", "prop_occupancy", "legal_cat", "od_limit",
    "wc_facility", "wc_request", "turnover_2y", "profit_2y", "stock", "debtors", "creditors", "stock_days",
    "debtor_days", "creditor_days", "collateral", "collateral_value", "prof_facility", "receipts_2y", "income_2y",
    "invoice_amt", "margin", "equip_cond", "car_txn", "onroad", "car_price", "refi_outstanding", "bt_closure",
    "topup_amount", "veh_type", "cv_request", "buyer_type", "seller_price", "equipment", "ce_request", "edu_path",
    "course", "country", "tuition", "coapp_income", "edu_security", "lrd_kind", "net_rent_credited", "tenant_cat",
    "project_cost", "pct_complete", "project_pin", "promoter_land", "promoter_cash", "install_pin", "biz_pin",
    "end_use", "existing_limits", "existing_outstanding", "monthly_rent", "prop_owner", "lap_ccod",
    "income_monthly", "down_payment", "cash_for_repayment", "procedures_month", "fee_per_procedure",
}

# ------------------------------------------------------------------ Part 1: common customer information
# A. Basic details
q("name", "Customer Name", "text", personal=True)
q("mobile", "Mobile Number", "mobile", personal=True)
q("age", "Customer Age", "number", validation={"min": 18, "max": 80, "message": "Age is 18-80 years."})
q("res_address", "Current Residential Address", "long_text", personal=True)
q("location", "Current Location (city / town)", "text")
q("pin", "PIN Code", "pin")
q("profile", "Customer Profile", "single", [SALARIED, ("Self-employed Business Owner", BUSINESS),
                                             ("Self-employed Professional", PROFESSIONAL)])
q("cibil", "CIBIL Score", "score")
q("dpd_6m_any", "Any DPD in any loan during the last 6 months?", "yes_no")
q("max_dpd_6m", "Highest days past due (DPD) in those 6 months", "number")
q("overdue_6m", "How many payments were past due in those 6 months?", "number")
q("bounces_6m", "Any EMI or cheque bounce?", "ynd")
q("enquiries_1m", "Number of credit enquiries in the last month", "number")
q("ownership_proof", "Ownership Proof Available", "single",
  ["Residence", "Business premises", "Residence and business premises", "The property or asset being financed",
   "None", "Do Not Know"])
q("requirement", "Loan Requirement", "single",
  ["Fresh Loan", "Balance Transfer (BT)", "BT + Top-up", "Top-up", "Enhancement", "Refinance", "Additional Funding"])

# B. Salaried
q("employer", "Employer / Company Name", "text", personal=True)
q("employer_category", "Employer Category", "single",
  [("Government", "Government / PSU"), ("Public Sector", "Government / PSU"), ("Listed Company", "Listed company"),
   ("Non-listed Private Company", "Unlisted company"), "Other"])
q("employment_status", "Employment Status", "single", ["Permanent", "Contractual", "Probation", "Other"])
q("designation", "Designation", "text")
q("gross_salary", "Monthly Gross Salary", "currency", period="month")
q("net_salary", "Monthly Net Salary", "currency", period="month")
q("existing_emi", "Monthly EMI Obligations", "currency", period="month", help="0 if none")
q("salary_mode", "Salary Credit Mode", "single",
  [("NEFT", "Bank Transfer"), ("RTGS", "Bank Transfer"), ("IMPS", "Bank Transfer"), "Cheque", "Cash"])
q("total_exp_years", "Total Work Experience (years)", "duration")
q("current_job_years", "Current Employer Experience (years)", "duration")
q("pf_deducted", "PF Deducted", "ynd")
q("doc_bank_statement", "Bank Statement Available", "doc")
q("doc_salary_slips", "Salary Slips Available", "doc")
q("doc_form16_itr", "Latest Form 16 / ITR Available", "doc")

# C. Self-employed business owner
q("biz_name", "Business Name", "text", personal=True)
q("biz_does", "Business Activity", "text")
q("constitution", "Business Constitution", "single", CONSTITUTIONS)
q("business_years", "Business Vintage (years)", "duration")
q("itr_turnover", "Annual ITR Turnover", "currency", period="year")
q("gst_turnover", "Annual GST Turnover", "currency", period="year")
q("biz_income", "Monthly Business Income", "currency", period="month")
q("monthly_net_profit", "Monthly Net Income / Profit", "currency", period="month")
q("premises_owned", "Business Premises", "single", ["Owned", "Rented"])
q("doc_itr", "ITR Available", "doc")
q("doc_gst", "GST Returns Available", "doc")
q("main_bank", "Current Account Bank Name", "text", personal=True)
q("credits_monthly", "Average Monthly Business Credits", "currency", period="month")
q("abb", "Average Bank Balance (ABB)", "currency")
q("existing_ccod", "Existing CC/OD Facility", "yes_no")
q("ccod_limit", "Existing CC/OD Sanctioned Limit", "currency")
q("ccod_util", "Current CC/OD Utilisation", "currency")

# D. Self-employed professional
q("profession", "Profession", "single", ["Doctor", "CA", "CS", "Architect", "Consultant", "Other"])
q("qualification", "Professional Degree / Qualification", "text")
q("registration", "Professional Registration", "ynd")
q("prof_exp_years", "Professional Experience (years)", "duration")
q("receipts_annual", "Annual Professional Receipts", "currency", period="year")
q("prof_income_monthly", "Monthly Professional Income", "currency", period="month")
q("prof_net_monthly", "Monthly Net Income", "currency", period="month")
q("practice_years", "Business Vintage (years in practice)", "duration")
q("practice_mode", "Independent Practice or Partnership", "single",
  [("Independent practice", "Independently"), ("Partnership", "Through a firm")])
q("practice_share", "Share in Practice Income (%)", "percent")

ON_SAL, ON_BIZ, ON_PROF = eq("profile", SALARIED), eq("profile", BUSINESS), eq("profile", PROFESSIONAL)


def part1(requirement=True, requirement_options=None, profile_fixed: Optional[str] = None,
          profile_options=None, enquiries=True) -> dict:
    items = ["name", "mobile", "age", "res_address", "location", "pin"]
    if not profile_fixed:
        items.append(item("profile", options=profile_options))
    items += ["cibil", "dpd_6m_any", item("max_dpd_6m", when=eq("dpd_6m_any", "Yes")),
              item("overdue_6m", when=eq("dpd_6m_any", "Yes")), "bounces_6m"]
    if enquiries:
        items.append("enquiries_1m")
    items.append("ownership_proof")
    if requirement:
        items.append(item("requirement", options=requirement_options))
    return sec("customer", "Customer basic details", items)


def salaried_block(when=ON_SAL) -> dict:
    return sec("salaried", "Salaried customer details",
               ["employer", "employer_category", "employment_status", "designation", "gross_salary", "net_salary",
                "existing_emi", "salary_mode", "total_exp_years", "current_job_years", "pf_deducted",
                "doc_bank_statement", "doc_salary_slips", "doc_form16_itr"], when=when)


def business_block(when=ON_BIZ) -> dict:
    return sec("business", "Business owner details",
               ["biz_name", "biz_does", "constitution", "business_years", "itr_turnover", "gst_turnover",
                "biz_income", "monthly_net_profit", "existing_emi", "premises_owned", "doc_itr", "doc_gst",
                "main_bank", "credits_monthly", "abb", "existing_ccod",
                item("ccod_limit", when=eq("existing_ccod", "Yes")), item("ccod_util", when=eq("existing_ccod", "Yes")),
                "doc_bank_statement"], when=when)


def professional_block(when=ON_PROF) -> dict:
    return sec("professional", "Professional details",
               ["profession", "qualification", "registration", "prof_exp_years", "receipts_annual",
                "prof_income_monthly", "prof_net_monthly", "existing_emi", "constitution", "practice_years",
                "practice_mode", item("practice_share", when=eq("practice_mode", "Through a firm")),
                "doc_itr", "doc_bank_statement"], when=when)


def profile_blocks() -> List[dict]:
    return [salaried_block(), business_block(), professional_block()]


# ------------------------------------------------------------------ Part 3: document availability
for k, label in (("doc_pan", "PAN"), ("doc_kyc", "Aadhaar / KYC"), ("doc_bank_statement", "Bank Statement"),
                 ("doc_itr", "ITR"), ("doc_salary_slips", "Salary Slips"), ("doc_form16", "Form 16"),
                 ("doc_gst", "GST Returns"), ("doc_financials", "Financial Statements"),
                 ("doc_business_proof", "Business Proof"), ("doc_property", "Property Documents"),
                 ("doc_loan_statement", "Loan Statement"), ("doc_foreclosure", "Foreclosure Letter"),
                 ("doc_other", "Other Supporting Documents")):
    q(k, label, "doc")
PART3 = ["doc_pan", "doc_kyc", "doc_bank_statement", "doc_itr", "doc_salary_slips", "doc_form16", "doc_gst",
         "doc_financials", "doc_business_proof", "doc_property", "doc_loan_statement", "doc_foreclosure", "doc_other"]


def documents(*extra, when_extra=None) -> dict:
    """Part 3 rows, then the category's own document lines. The same key asked earlier is not asked again."""
    return sec("documents", "Document availability", list(PART3) + [i if isinstance(i, dict) else item(i) for i in extra])


# ------------------------------------------------------------------ shared loan, property, BT questions
q("loan_amount", "Loan Amount Required", "currency")
q("tenure_months", "Preferred Tenure (months)", "number", validation={"min": 1, "max": 480})
q("product", "Loan Product", "single", [("Term Loan (TL)", "Term loan (TL)"), ("OD, if applicable", "Overdraft (OD)")])
q("end_use", "Purpose", "single", ["Business", "Working Capital", "Purchase", "Education", "Medical", "Personal",
                                   "Other"])
q("prop_location", "Property Location", "text")
q("prop_pin", "Property PIN Code", "pin")
q("market_value", "Property Value (estimated market value)", "currency")
q("agreement_value", "Agreement Value", "currency")
q("prop_ownership", "Property Ownership", "text")
q("prop_age", "Property / Building Age (years)", "number")
q("floor", "Floor", "text")
q("occupancy", "Current Occupancy", "single", ["Self-occupied", "Rented", "Vacant"])
q("bt_lender", "Existing Lender", "text", personal=True)
q("bt_orig_amount", "Original Loan Amount", "currency")
q("bt_outstanding", "Outstanding Balance (principal outstanding)", "currency")
q("bt_roi", "Current ROI (%)", "percent")
q("bt_emi", "Current EMI", "currency", period="month")
q("bt_tenure_left", "Remaining Tenure (months)", "number")
q("bt_emis_paid", "Number of EMIs Paid", "number")
q("bt_bounce_12m", "Any Late / Missed / Returned EMIs in Last 12 Months?", "ynd")
q("topup_required", "Top-up Required?", "yes_no")
q("bt_topup", "Top-up Amount", "currency")
q("bt_topup_purpose", "Top-up Purpose", "text")
q("bt_closure", "Foreclosure / Closure Amount", "currency")
q("doc_lod", "LOD (list of documents) Available", "doc")
q("doc_sanction_letter", "Existing Sanction Letter", "doc")
q("doc_repayment_schedule", "Repayment Schedule", "doc")
q("topup_amount", "Top-up / Additional Cash Required", "currency", help="0 if none")
q("topup_purpose", "Top-up Purpose", "text")

# ------------------------------------------------------------------ 1. Home Loan
HL_NEW, HL_RESALE, HL_BT, HL_SELF = "New Purchase", "Resale", "Balance Transfer", "Self Construction"
q("hl_purpose_pick", "Loan Requirement", "single",
  ["Fresh Purchase", "Builder Purchase", "Resale Purchase", "Seller BT", "Balance Transfer", "BT + Top-up",
   "Self-construction"])
q("prop_type", "Property Type", "single", ["Flat", "Independent House", "Row House", "Other"])
q("builder", "Builder Name", "text", personal=True)
q("possession", "Under Construction / Ready Possession", "single",
  [("Under Construction", "Under Construction"), ("Ready Possession", "Ready Possession")])
q("valuation", "Property / Asset Valuation", "currency")
q("own_contribution", "Own Contribution", "currency")
q("rera_no", "RERA Registration Number", "text")
q("seller_loan", "Does Seller Have an Existing Loan?", "yes_no")
q("seller_lender", "Seller's Existing Lender", "text", personal=True)
q("seller_foreclosure", "Seller's Foreclosure Amount", "currency")
q("doc_foreclosure_letter", "Foreclosure Letter Available", "doc")
q("doc_latest_loan_statement", "Latest Loan Statement Available", "doc")
for k, label, t in (("plot_owner", "Plot Owner", "text"), ("title_registered", "Registered Title Available", "ynd"),
                    ("plot_charge", "Existing Loan on Land", "ynd"), ("plot_area", "Plot Area", "text"),
                    ("plot_legal", "Land-use Classification", "text"), ("plot_value", "Plot Value", "currency"),
                    ("plan_authority", "Building Plan Approval Authority", "text"),
                    ("approved_plan", "Sanctioned Plan Available", "ynd"),
                    ("construction_permission", "Construction Permission Available", "ynd"),
                    ("builtup_area", "Planned Built-up Area", "text"), ("floors", "Number of Floors", "number"),
                    ("constr_cost", "Estimated Construction Cost", "currency"),
                    ("architect_est", "Architect / Engineer Estimate Available", "ynd"),
                    ("constr_stage", "Current Construction Stage", "text"),
                    ("spent_so_far", "Amount Already Spent", "currency"),
                    ("more_contribution", "Customer's Remaining Contribution", "currency"),
                    ("next_stage_funding", "Funding Required for Next Stage", "currency"),
                    ("completion_date", "Expected Completion Date", "date")):
    q(k, label, t, personal=(k == "plot_owner"))
q("building_use", "Residential / Mixed-use", "single", ["Residential", "Mixed-use"])
for k, label in (("doc_property_agreement", "Property Agreement"), ("doc_title", "Title Documents"),
                 ("doc_sanctioned_plan", "Sanctioned Plan"), ("doc_rera", "RERA Details, if applicable")):
    q(k, label, "doc")

_hl = lambda *picks: isin("hl_purpose_pick", *picks)          # noqa: E731
HOME_LOAN = {
    "category": "home_loan", "loan_type": "Home Loan", "title": "Home Loan", "derive": ["common", "home_loan"],
    "sections": [
        part1(requirement=False),
        sec("requirement", "Loan requirement", ["hl_purpose_pick", "loan_amount", "tenure_months", "product"]),
        *profile_blocks(),
        sec("property", "Property details",
            ["prop_type", "prop_location", "prop_pin", "market_value", "agreement_value", "prop_ownership",
             "prop_age", "floor", "occupancy", item("doc_property", label="Property Documents Available")],
            when=_hl("Fresh Purchase", "Builder Purchase", "Resale Purchase", "Seller BT")),
        sec("A", "A. Builder purchase",
            ["builder", "possession", "valuation", "own_contribution", "rera_no"],
            when=_hl("Fresh Purchase", "Builder Purchase")),
        sec("B", "B. Resale purchase",
            ["valuation", "own_contribution", item("seller_loan", when=eq("hl_purpose_pick", "Resale Purchase")),
             item("seller_lender", when=any_(eq("hl_purpose_pick", "Seller BT"), eq("seller_loan", "Yes"))),
             item("seller_foreclosure", when=any_(eq("hl_purpose_pick", "Seller BT"), eq("seller_loan", "Yes"))),
             item("doc_lod", when=any_(eq("hl_purpose_pick", "Seller BT"), eq("seller_loan", "Yes"))),
             item("doc_foreclosure_letter", when=any_(eq("hl_purpose_pick", "Seller BT"), eq("seller_loan", "Yes")))],
            when=_hl("Resale Purchase", "Seller BT")),
        sec("C", "C. Existing home loan balance transfer",
            ["bt_lender", "bt_outstanding", "bt_roi", "bt_emi", "bt_tenure_left", "bt_emis_paid", "bt_bounce_12m",
             item("topup_required", when=eq("hl_purpose_pick", "Balance Transfer")),
             item("bt_topup", when=any_(eq("hl_purpose_pick", "BT + Top-up"), eq("topup_required", "Yes"))),
             item("bt_topup_purpose", when=any_(eq("hl_purpose_pick", "BT + Top-up"), eq("topup_required", "Yes"))),
             item("market_value", label="Current Property Value"), "prop_pin", "prop_type",
             "doc_latest_loan_statement", "doc_foreclosure_letter", "doc_lod"],
            when=_hl("Balance Transfer", "BT + Top-up")),
        sec("D", "D. Self-construction",
            ["plot_owner", "title_registered", "plot_charge", "plot_area", "plot_legal", "plot_value",
             "plan_authority", "approved_plan", "construction_permission", "builtup_area", "floors", "building_use",
             "constr_cost", "architect_est", "constr_stage", "spent_so_far", "more_contribution",
             "next_stage_funding", "completion_date", "prop_pin"],
            when=_hl("Self-construction")),
        documents("doc_property_agreement", "doc_title", "doc_sanctioned_plan", "doc_rera"),
    ],
    "min_keys": [("loan_amount", None), ("prop_pin", None), ("hl_purpose", None),
                 ("net_salary", ON_SAL), ("turnover", ON_BIZ), ("gross_receipts", ON_PROF),
                 ("agreement_value", _hl("Fresh Purchase", "Builder Purchase", "Resale Purchase", "Seller BT")),
                 ("possession", _hl("Fresh Purchase", "Builder Purchase")),
                 ("bt_outstanding", _hl("Balance Transfer", "BT + Top-up")),
                 ("constr_cost", _hl("Self-construction")), ("plot_value", _hl("Self-construction"))],
}

# ------------------------------------------------------------------ 2. Personal Loan
q("app_loans_count", "Number of App Loans Availed", "number")
q("pl_purpose", "Loan Purpose", "text")
q("employer_type", "Employer Type", "single", ["Proprietorship", "Private Limited", "LLP", "Partnership", "Government"])
q("department", "Department", "text")
q("work_location", "Employment Location", "text")
q("work_pin", "Employment Location PIN Code", "pin")
q("emi_details", "Existing EMI Details", "long_text")
for k, label in (("doc_form16", "Form 16"), ("doc_existing_loan_statements", "Existing Loan Statements")):
    q(k, label, "doc")

_gov = eq("employer_type", "Government")
PERSONAL_LOAN = {
    "category": "personal_loan", "loan_type": "Personal Loan", "title": "Personal Loan", "profile": SALARIED,
    "derive": ["common"],
    "sections": [
        part1(requirement=False, profile_fixed=SALARIED),
        sec("credit", "Customer credit details", ["app_loans_count"]),
        sec("requirement", "Loan requirement", ["loan_amount", "pl_purpose", "tenure_months",
                                                item("product", options=[("Term Loan", "Term loan (TL)"),
                                                                         ("OD", "Overdraft (OD)")])]),
        sec("employment", "Employment / income details",
            ["net_salary", "existing_emi", "employer", "employer_type", "employer_category",
             item("employment_status", label="Permanent / Contractual"), "total_exp_years", "current_job_years",
             "pf_deducted", "salary_mode", "gross_salary", "doc_salary_slips", "doc_bank_statement"]),
        sec("government", "Additional government employee questions",
            ["designation", "department", "work_location", "work_pin"], when=_gov),
        sec("more_credit", "Additional credit details", ["emi_details"]),
        documents("doc_existing_loan_statements"),
    ],
    "min_keys": [("loan_amount", None), ("net_salary", None), ("current_job_years", None), ("salary_mode", None),
                 ("existing_emi", None)],
}

# ------------------------------------------------------------------ 3. Business Loan
q("doc_udyam", "Udyam Certificate, if applicable", "doc")
q("doc_qualification", "Qualification Certificate", "doc")
q("doc_registration", "Professional Registration", "doc")
_bl_bt = isin("requirement", "Balance Transfer (BT)", "BT + Top-up", "Top-up", "Enhancement")
BUSINESS_LOAN = {
    "category": "business_loan", "loan_type": "Business Loan", "title": "Business Loan", "derive": ["common"],
    "sections": [
        part1(requirement_options=[("Fresh", "Fresh Loan"), ("BT", "Balance Transfer (BT)"), "BT + Top-up", "Top-up",
                                   "Enhancement"],
              profile_options=[("Self-employed Business Owner", BUSINESS),
                               ("Self-employed Professional", PROFESSIONAL)]),
        sec("requirement", "Loan requirement",
            ["loan_amount", "end_use", item("facility", options=[("TL", "Term loan (TL)"), ("OD", "Overdraft (OD)"),
                                                                 ("CC", "Cash credit (CC)")]), "tenure_months"]),
        business_block(), professional_block(),
        sec("bt", "Balance transfer details",
            ["bt_lender", item("bt_orig_amount", when=ON_BIZ), "bt_outstanding", item("bt_emi", when=ON_BIZ),
             item("bt_roi", when=ON_BIZ), "topup_required",
             item("bt_topup", when=eq("topup_required", "Yes")),
             item("bt_topup_purpose", when=eq("topup_required", "Yes"))], when=_bl_bt),
        documents(item("doc_udyam", when=ON_BIZ), item("doc_qualification", when=ON_PROF),
                  item("doc_registration", when=ON_PROF), "doc_existing_loan_statements"),
    ],
    "min_keys": [("loan_amount", None), ("facility", None), ("turnover", ON_BIZ), ("net_profit", ON_BIZ),
                 ("constitution", None), ("business_years", ON_BIZ), ("gross_receipts", ON_PROF),
                 ("practice_years", ON_PROF), ("bt_outstanding", _bl_bt)],
}
q("facility", "Loan Product", "single", [("TL", "Term loan (TL)"), ("OD", "Overdraft (OD)"), ("CC", "Cash credit (CC)")])

# ------------------------------------------------------------------ 4. Loan Against Property
q("lap_bt", "Fresh LAP / BT + Top-up", "single", [("Fresh LAP", "Fresh"), ("BT + Top-up", "Balance transfer / top-up")])
q("lap_prop_type", "Property Type", "single",
  ["Flat", "House", "Shop", "Office", "Mixed-use Building", "Factory", "Warehouse", "Open Plot", "School", "Hospital",
   "Hotel", "Hostel"])
q("prop_occupancy", "Property Occupancy", "single", ["Self-occupied", "Rented", "Partly rented", "Vacant"])
q("prop_owner", "Registered Owners", "text", personal=True)
q("owner_relation", "Relationship to Borrower", "text", personal=True)
q("all_owners_mortgage", "All Owners Agree to Mortgage", "ynd")
q("legal_cat", "Land Classification", "single", ["NA", "R-Zone", "Gaothan", "Gunthewari", "Other"])
q("existing_mortgage", "Existing Mortgage", "yes_no")
q("mortgage_lender", "Existing Lender (mortgage)", "text", personal=True)
q("mortgage_outstanding", "Outstanding Amount (mortgage)", "currency")
q("monthly_rent", "Monthly Rental Income", "currency", period="month")
for k, label in (("doc_registered_deed", "Registered Deed"), ("doc_title_chain", "Title Chain"),
                 ("doc_property_card", "Property Card / 7/12"), ("doc_oc", "Occupancy Certificate")):
    q(k, label, "doc")
q("other_approvals", "Other Approvals", "text")
q("title_issues", "Any of these issues?", "multi",
  ["Title dispute", "Leasehold restriction", "Power of attorney", "Inheritance", "None of these"])
q("affordable_emi", "Comfortable EMI", "currency", period="month")
q("disbursal", "Full Disbursement / Stage-wise Disbursement", "single",
  [("Full disbursement", "At once"), ("Stage-wise disbursement", "In stages")])
q("income_source", "Repayment Income Source", "text")
q("income_regular", "Income Regular / Seasonal", "single", ["Regular", "Seasonal"])
q("od_limit", "Required OD Limit", "currency")
q("od_use_normal", "Expected Normal Usage", "currency")
q("od_use_peak", "Peak Usage", "currency")
q("od_purpose", "Purpose", "text")
q("od_type", "Regular OD / Dropline OD / Hybrid OD", "single", ["Regular", "Dropline", "Hybrid"])
q("od_repay_monthly", "Expected Monthly Repayment", "currency", period="month")
q("lap_ccod", "Existing CC/OD Limit", "currency", help="0 if none")
q("ccod_avg_util", "Average Utilisation", "currency")
q("ccod_peak_util", "Peak Utilisation", "currency")
q("ccod_renewal", "Renewal Date", "date")
q("ccod_excess", "Any Limit Overrun", "ynd")
q("bt_facility", "Existing TL / OD", "single", ["TL", "OD"])
q("bt_renewal", "Existing OD Renewal Date", "date")
q("bt_switch", "Preferred New Facility", "single", ["Same facility", "Switch TL to OD", "Switch OD to TL"])
q("doc_original_list", "Original Property Documents List", "doc")

_lap_od = eq("facility", "Overdraft (OD)")
_lap_bt = eq("lap_bt", "Balance transfer / top-up")
LAP = {
    "category": "lap", "loan_type": "LAP", "title": "Loan Against Property", "derive": ["common", "lap"],
    "sections": [
        part1(requirement=False),
        sec("requirement", "Loan requirement",
            ["lap_bt", item("facility", label="TL / OD", options=[("TL", "Term loan (TL)"), ("OD", "Overdraft (OD)")]),
             item("loan_amount", when=not_(_lap_od)), "end_use", "tenure_months"]),
        *profile_blocks(),
        sec("property", "Property details",
            [item("prop_location", label="Exact Property Location"), "prop_pin",
             item("market_value", label="Estimated Market Value"), "lap_prop_type", "prop_occupancy", "prop_owner",
             "owner_relation", "all_owners_mortgage", "plot_area", item("builtup_area", label="Built-up Area"),
             item("prop_age", label="Building Age (years)"), item("constr_stage", label="Construction Stage"),
             "legal_cat", "existing_mortgage", item("mortgage_lender", when=eq("existing_mortgage", "Yes")),
             item("mortgage_outstanding", when=eq("existing_mortgage", "Yes")),
             item("monthly_rent", when=isin("prop_occupancy", "Rented", "Partly rented"))]),
        sec("property_docs", "Property documents",
            ["doc_registered_deed", "doc_title_chain", "doc_property_card", "doc_sanctioned_plan", "doc_oc",
             "other_approvals", "title_issues"]),
        sec("A", "A. LAP term loan", ["affordable_emi", "disbursal", "income_source", "income_regular"],
            when=eq("facility", "Term loan (TL)")),
        sec("B", "B. LAP overdraft",
            ["od_limit", "od_use_normal", "od_use_peak", "od_purpose", "credits_monthly", "abb", "od_type",
             "od_repay_monthly", "lap_ccod", item("ccod_avg_util", when={"key": "lap_ccod", "gt": 0}),
             item("ccod_peak_util", when={"key": "lap_ccod", "gt": 0}),
             item("ccod_renewal", when={"key": "lap_ccod", "gt": 0}),
             item("ccod_excess", when={"key": "lap_ccod", "gt": 0})], when=_lap_od),
        sec("C", "C. LAP balance transfer + top-up",
            ["bt_lender", "bt_facility", item("bt_orig_amount", label="Original Loan Amount / Limit"), "bt_outstanding",
             "bt_closure", "bt_roi", "bt_emi", "bt_tenure_left", item("bt_renewal", when=eq("bt_facility", "OD")),
             "bt_topup", "bt_topup_purpose", "bt_switch", "doc_sanction_letter",
             item("doc_loan_statement", label="Last 12 Months Loan Statements"), "doc_foreclosure",
             "doc_original_list"], when=_lap_bt),
        documents(),
    ],
    "min_keys": [("loan_amount", None), ("market_value", None), ("prop_type", None), ("prop_pin", None),
                 ("legal_cat", None), ("facility", None), ("net_salary", ON_SAL), ("net_profit", ON_BIZ),
                 ("gross_receipts", ON_PROF), ("bt_outstanding", _lap_bt)],
}

# ------------------------------------------------------------------ 5. Working Capital
q("biz_pin", "Business PIN Code", "pin")
q("biz_location", "Business Location", "text")
q("promoters_cibil", "Promoters' CIBIL Scores", "text")
q("wc_facility", "Facility Required", "single",
  [("CC", "Cash credit (CC)"), ("OD", "Overdraft (OD)"), ("Working Capital Term Loan", "Working capital term loan"),
   ("LC", "Letter of credit (LC)"), ("BG", "Bank guarantee (BG)")])
q("wc_request", "Fresh / Enhancement / Takeover", "single", ["Fresh", "Enhancement", "Takeover"])
q("turnover_2y", "Annual Turnover – Last 2 Financial Years (previous / latest)", "text",
  help="Two amounts, e.g. 1.2 Cr / 1.5 Cr")
q("profit_2y", "Annual Net Profit – Last 2 Financial Years (previous / latest)", "text")
q("gst_sales_ytd", "Current Year GST Sales", "currency")
q("existing_limits", "Existing CC/OD Limits", "currency", help="0 if none")
q("existing_outstanding", "Existing Utilisation", "currency")
for k, label in (("stock_days", "Stock Holding Days"), ("debtor_days", "Customer Collection Days"),
                 ("creditor_days", "Supplier Credit Days")):
    q(k, label, "number")
for k, label in (("stock", "Current Stock Value"), ("debtors", "Current Receivables"), ("creditors", "Current Payables"),
                 ("overdue_receivables", "Overdue Receivables"), ("peak_need", "Additional Funding During Peak Months")):
    q(k, label, "currency")
q("existing_banks", "Existing Bank Names", "text", personal=True)
q("doc_current_account_statements", "Current Account Statements", "doc")
q("collateral", "Collateral Available", "yes_no")
q("collateral_type", "Property / Security Type", "text")
q("collateral_owner", "Owner", "text", personal=True)
q("collateral_value", "Property / Security Value", "currency")
q("collateral_mortgaged", "Existing Mortgage on the Collateral", "ynd")
q("collateral_free_wanted", "Collateral-free Facility Required", "yes_no")
for k, label in (("doc_audited_financials", "Audited Financial Statements"), ("doc_stock_statement", "Stock Statements"),
                 ("doc_debtors_creditors", "Debtor / Creditor Details"),
                 ("doc_existing_sanctions", "Existing Sanction Letters")):
    q(k, label, "doc")

WORKING_CAPITAL = {
    "category": "working_capital", "loan_type": "Working Capital", "title": "Working Capital Facility",
    "profile": BUSINESS, "derive": ["common", "working_capital"],
    "sections": [
        part1(requirement=False, profile_fixed=BUSINESS),
        sec("business_details", "Customer details",
            ["biz_name", "constitution", "biz_does", "business_years", "biz_location", "biz_pin", "promoters_cibil"]),
        sec("requirement", "Loan requirement",
            ["wc_facility", item("loan_amount", label="Amount Required"), "end_use", "wc_request"]),
        sec("financials", "Business financial details",
            ["turnover_2y", "profit_2y", "gst_sales_ytd", "credits_monthly", "abb", "existing_emi", "existing_limits",
             item("existing_outstanding", when={"key": "existing_limits", "gt": 0})]),
        sec("cycle", "Working capital cycle",
            ["stock_days", "debtor_days", "creditor_days", "stock", "debtors", "creditors", "overdue_receivables",
             "peak_need"]),
        sec("banking", "Banking details", ["existing_banks", "doc_current_account_statements"]),
        sec("collateral", "Collateral",
            ["collateral", item("collateral_type", when=eq("collateral", "Yes")),
             item("collateral_owner", when=eq("collateral", "Yes")),
             item("collateral_value", when=eq("collateral", "Yes")),
             item("collateral_mortgaged", when=eq("collateral", "Yes")),
             item("collateral_free_wanted", when=eq("collateral", "No"))]),
        documents("doc_audited_financials", "doc_stock_statement", "doc_debtors_creditors", "doc_existing_sanctions"),
    ],
    "min_keys": [("wc_facility", None), ("loan_amount", None), ("business_years", None), ("turnover", None),
                 ("net_profit", None), ("constitution", None), ("stock", None), ("debtors", None),
                 ("creditors", None)],
}

# ------------------------------------------------------------------ 6. Professional Loan
q("prof_facility", "Facility", "single", [("Professional Overdraft (OD)", "Overdraft"),
                                          ("Professional Equipment Finance", "Equipment")])
q("practice_type", "Practice Type", "text")
q("install_pin", "Practice / Clinic / Office PIN Code", "pin")
q("receipts_2y", "Gross Professional Receipts – Last 2 Years (previous / latest)", "text")
q("income_2y", "Net Income – Last 2 Years (previous / latest)", "text")
q("doc_itr_3y", "Last 3 Years ITR Available", "doc")
q("fee_bank", "Bank Receiving Professional Fees", "text", personal=True)
q("enquiries_6m", "Credit Enquiries – Last 6 Months", "number")
q("od_request", "Fresh / Enhancement / Takeover", "single", ["Fresh", "Enhancement", "Takeover"])
q("od_kind", "Regular OD / Dropline OD", "single", ["Regular", "Dropline"])
q("od_security", "Collateral-free / Property-backed", "single",
  [("Collateral-free", "No"), ("Property-backed", "Yes")])
q("equipment_name", "Equipment Name", "text")
q("model", "Make and Model", "text")
q("equip_cond", "New / Used", "single", ["New", "Used"])
q("quotation", "Equipment Quotation Available", "ynd")
q("invoice_amt", "Total Machine / Equipment Cost", "currency")
q("margin", "Customer Contribution", "currency")
q("mfg_year", "Year of Manufacture / Used Equipment Age", "number")
q("machine_condition", "Condition", "single", ["Good", "Average", "Poor"])
q("residual_life", "Remaining Useful Life (years)", "number")
q("equip_use", "New Practice / Expansion / Replacement", "single", ["New practice", "Expansion", "Replacement"])
q("revenue_start", "Expected Revenue Start Date", "date")
q("monthly_gain", "Expected Monthly Income from Equipment", "currency", period="month")
q("emi_capacity", "Additional EMI Capacity", "currency", period="month")

_pod, _peq = eq("prof_facility", "Overdraft"), eq("prof_facility", "Equipment")
PROFESSIONAL_LOAN = {
    "category": "professional_loan", "loan_type": "Professional Loan", "title": "Professional Loan",
    "profile": PROFESSIONAL, "derive": ["common", "professional"],
    "sections": [
        part1(requirement=False, profile_fixed=PROFESSIONAL),
        sec("facility", "Facility", ["prof_facility"]),
        professional_block(when=None),
        sec("A_customer", "A. Professional overdraft – customer details",
            ["practice_type", "install_pin", "premises_owned"], when=_pod),
        sec("A_financial", "A. Professional overdraft – financial details",
            ["receipts_2y", "income_2y", "doc_itr_3y", "fee_bank", "credits_monthly", "abb", "enquiries_6m"], when=_pod),
        sec("A_requirement", "A. OD requirement",
            ["od_limit", item("od_purpose", label="Practice Expense Purpose"), "od_request",
             item("bt_lender", when=isin("od_request", "Enhancement", "Takeover")),
             item("ccod_limit", label="Existing Sanctioned Limit", when=isin("od_request", "Enhancement", "Takeover")),
             item("ccod_util", label="Amount Utilised", when=isin("od_request", "Enhancement", "Takeover")),
             "od_kind", "od_security"], when=_pod),
        sec("B", "B. Professional equipment finance",
            ["equipment_name", "model", "equip_cond", "install_pin", "quotation", "invoice_amt", "margin",
             "loan_amount", "tenure_months", item("mfg_year", when=eq("equip_cond", "Used")),
             item("machine_condition", when=eq("equip_cond", "Used")),
             item("valuation", when=eq("equip_cond", "Used")), item("residual_life", when=eq("equip_cond", "Used")),
             "equip_use", "revenue_start", "receipts_2y", "income_2y", "monthly_gain", "emi_capacity"], when=_peq),
        documents("doc_qualification", "doc_registration"),
    ],
    "min_keys": [("prof_facility", None), ("profession", None), ("practice_years", None), ("gross_receipts", None),
                 ("loan_amount", None), ("invoice_amt", _peq)],
}

# ------------------------------------------------------------------ 7. Machinery Loan
q("biz_profile", "Business Profile", "text")
q("manufacturer", "Make", "text")
q("capacity", "Production Capacity", "text")
q("machine_origin", "Indian / Imported", "single", ["Indian", "Imported"])
q("supplier", "Supplier Name", "text", personal=True)
q("gst_amt", "GST", "currency")
q("freight", "Freight", "currency")
q("installation", "Installation", "currency")
q("import_duty", "Import Duty, if applicable", "currency")
q("advance_paid", "Advance Paid", "currency")
q("doc_financials_machinery", "Financial Statements", "doc")
q("machine_loans_outstanding", "Existing Machinery Loan Balances", "currency")
q("cost_savings", "Expected Cost Savings", "currency", period="month")
q("doc_purchase_orders", "Supporting Purchase Orders / Cost Estimates", "doc")

MACHINERY = {
    "category": "machinery", "loan_type": "Machinery Loan", "title": "Machinery Loan", "profile": BUSINESS,
    "derive": ["common", "equipment_cost"],
    "sections": [
        part1(requirement_options=[("Fresh", "Fresh Loan"), "Refinance", ("BT", "Balance Transfer (BT)")],
              profile_fixed=BUSINESS),
        sec("business_details", "Customer details", ["biz_profile", item("biz_location", label="Business Location"),
                                                     "biz_pin"]),
        sec("requirement", "Loan requirement", ["loan_amount", "end_use", "tenure_months"]),
        sec("machine", "Machine details",
            [item("equipment_name", label="Machine Name"), "manufacturer", item("model", label="Model"), "capacity",
             "equip_cond", "machine_origin", "supplier", item("quotation", label="Itemised Quotation Available"),
             item("invoice_amt", label="Total Installed Cost"), "gst_amt", "freight", "installation",
             item("import_duty", when=eq("machine_origin", "Imported")), "margin", "advance_paid"]),
        sec("used", "For used machinery",
            [item("mfg_year", label="Year of Manufacture"), "machine_condition",
             item("valuation", label="Independent Valuation"), "residual_life"], when=eq("equip_cond", "Used")),
        sec("financials", "Business financial details",
            ["constitution", "business_years", "turnover_2y", "profit_2y", "doc_itr", "doc_financials_machinery",
             item("main_bank", label="Business Bank"), "credits_monthly", "abb",
             item("existing_emi", label="Total Monthly EMIs"), "machine_loans_outstanding", "ccod_util",
             item("monthly_gain", label="Expected Additional Monthly Profit"), "cost_savings", "doc_purchase_orders"]),
        documents(),
    ],
    "min_keys": [("loan_amount", None), ("invoice_amt", None), ("turnover", None), ("net_profit", None),
                 ("business_years", None), ("constitution", None), ("valuation", eq("equip_cond", "Used"))],
}

# ------------------------------------------------------------------ 8. Car Loan
CAR_NEW, CAR_USED, CAR_REFI, CAR_BT = ("New car purchase", "Used car purchase", "Refinance of owned car",
                                       "Balance transfer / top-up")
q("car_txn", "Loan Requirement", "single",
  [("New Car Purchase", CAR_NEW), ("Used Car Purchase", CAR_USED), ("Refinance of Owned Car", CAR_REFI),
   ("Existing Car Loan BT", CAR_BT), ("BT + Top-up", CAR_BT)])
q("income_monthly", "Monthly Income", "currency", period="month")
q("employer_or_business", "Employer / Business Name", "text", personal=True)
q("work_or_vintage_years", "Work Experience / Business Vintage (years)", "duration")
q("doc_itr_or_slips", "ITR / Salary Slips", "doc")
for k, label, t in (("car_make", "Car Make", "text"), ("car_model", "Model", "text"), ("variant", "Variant", "text"),
                    ("dealer", "Dealer Name", "text"), ("dealer_city", "Dealer City", "text"),
                    ("reg_city", "Registration City and State", "text"), ("exshowroom", "Ex-showroom Price", "currency"),
                    ("reg_cost", "Registration Cost", "currency"), ("insurance_premium", "Insurance", "currency"),
                    ("accessories", "Accessories", "currency"), ("onroad", "On-road Price", "currency"),
                    ("discounts", "Discounts", "currency"), ("exchange_value", "Exchange Adjustment", "currency"),
                    ("booking_advance", "Booking Advance", "currency"),
                    ("down_payment", "Additional Customer Contribution / Down Payment", "currency"),
                    ("delivery_date", "Expected Delivery Date", "date"),
                    ("payment_due", "Dealer Payment Deadline", "date"),
                    ("reg_date", "First Registration Date", "date"), ("rc_owner", "Registered Owner", "text"),
                    ("car_price", "Seller Price", "currency"), ("owner_no", "Number of Owners", "number"),
                    ("km_run", "Odometer Reading (km)", "number"), ("reg_state", "Registration State", "text"),
                    ("noc_status", "RTO NOC, if applicable", "text"), ("hypo_outstanding", "Foreclosure Amount", "currency"),
                    ("purchase_date", "Purchase Date", "date"), ("vehicle_location", "Current Vehicle Location", "text"),
                    ("market_value_car", "Estimated Market Value", "currency"),
                    ("refi_lender", "Current Lender", "text"), ("refi_outstanding", "Closure Amount", "currency"),
                    ("borrowers", "Borrowers", "text"), ("refi_disb_date", "Loan Disbursement Date", "date"),
                    ("refi_orig_amount", "Original Loan Amount", "currency"),
                    ("refi_orig_tenure", "Original Tenure (months)", "number"), ("refi_emi", "EMI", "currency"),
                    ("refi_emis_paid", "Number of EMIs Paid", "number"),
                    ("quote_valid_till", "Foreclosure Quote Validity", "date")):
    q(k, label, t, personal=k in ("dealer", "rc_owner", "refi_lender", "borrowers"))
q("fuel_type", "Fuel Type", "single", ["Petrol", "Diesel", "CNG", "Electric", "Hybrid"])
q("applicant_type", "Individual / Business Registration", "single",
  [("Individual", "Individual"), ("Business", "Proprietorship")])
q("vehicle_use", "Private / Commercial Use", "single",
  [("Private", "Personal / private (white plate)"), ("Commercial", "Commercial (yellow plate)")])
q("seller_type", "Direct Owner / Dealer", "single", [("Direct owner", "Individual"), ("Dealer", "Dealer")])
q("car_issues", "Accident / Flood / Major Repair History", "ynd")
q("existing_hypo", "Existing Loan on the Car", "single", [("No loan", "Free"), ("Loan running", "Financed")])
q("lender_noc", "Loan NOC Available", "ynd")
q("applicant_is_owner", "Is the Applicant the Registered Owner?", "yes_no")
q("refi_delays", "Late / Returned EMIs in Last 12 Months", "ynd")
for k, label in (("doc_rc", "RC"), ("doc_insurance", "Insurance"), ("doc_service_records", "Service Records")):
    q(k, label, "doc")

_c = lambda *v: isin("car_txn", *v)          # noqa: E731
CAR_LOAN = {
    "category": "car_loan", "loan_type": "Car Loan", "title": "Car Loan", "derive": ["common", "car"],
    "sections": [
        part1(requirement=False),
        sec("requirement", "Loan requirement", ["car_txn"]),
        sec("financial", "Common customer financial details",
            ["income_monthly", "existing_emi", "employer_or_business", "work_or_vintage_years", "doc_bank_statement",
             "doc_itr_or_slips"]),
        sec("A", "A. New car purchase",
            ["car_make", "car_model", "variant", "fuel_type", "applicant_type", "vehicle_use", "dealer", "dealer_city",
             "reg_city", "exshowroom", "reg_cost", "insurance_premium", "accessories", "onroad", "discounts",
             "exchange_value", "booking_advance", "down_payment", "delivery_date", "payment_due", "tenure_months"],
            when=_c(CAR_NEW)),
        sec("B", "B. Used car purchase",
            [item("car_make", label="Make"), "car_model", "variant", item("mfg_year", label="Manufacture Year"),
             "reg_date", "rc_owner", "seller_type", "car_price", item("valuation", label="Independent Valuation"),
             "loan_amount", "down_payment", "tenure_months", "owner_no", "km_run", "car_issues", "doc_rc",
             "doc_insurance", "doc_service_records", "reg_state", "noc_status", "existing_hypo",
             item("hypo_outstanding", when=eq("existing_hypo", "Financed")),
             item("lender_noc", label="Seller Loan NOC", when=eq("existing_hypo", "Financed")), "vehicle_use"],
            when=_c(CAR_USED)),
        sec("C", "C. Refinance of owned car",
            ["rc_owner", "applicant_is_owner", "car_make", "car_model", "variant", "mfg_year", "reg_date",
             "purchase_date", "owner_no", "km_run", item("reg_city", label="Registration Location"),
             "vehicle_location", "vehicle_use", "market_value_car", item("valuation", label="Independent Valuation"),
             "car_issues", "existing_hypo", item("refi_lender", when=eq("existing_hypo", "Financed")),
             item("refi_outstanding", when=eq("existing_hypo", "Financed")),
             item("lender_noc", label="Previous Loan NOC"), "doc_rc", "doc_insurance", "loan_amount", "tenure_months"],
            when=_c(CAR_REFI)),
        sec("D", "D. Existing car loan BT / top-up",
            ["refi_lender", "borrowers", "refi_disb_date", "refi_orig_amount", "refi_orig_tenure", "refi_outstanding",
             "bt_roi", "refi_emi", "bt_tenure_left", "refi_emis_paid", "refi_delays", "bt_closure", "quote_valid_till",
             "topup_amount", item("topup_purpose", when={"key": "topup_amount", "gt": 0}),
             item("valuation", label="Car Current Value"), item("car_model", label="Make / Model"), "reg_date",
             item("km_run", label="Odometer"), "doc_rc", "doc_insurance", "doc_sanction_letter", "doc_loan_statement",
             "doc_repayment_schedule", "doc_foreclosure", "tenure_months"],
            when=_c(CAR_BT)),
        documents(),
    ],
    "min_keys": [("car_txn", None), ("loan_amount", None), ("net_salary", ON_SAL),
                 ("income_amt", isin("profile", BUSINESS, PROFESSIONAL)), ("onroad", _c(CAR_NEW)),
                 ("car_price", _c(CAR_USED)), ("valuation", _c(CAR_USED, CAR_REFI, CAR_BT)),
                 ("refi_outstanding", _c(CAR_BT))],
}

# ------------------------------------------------------------------ 9. Commercial Vehicle
CV_REQ = ["New vehicle", "Used vehicle", "Refinance of an owned vehicle", "Balance transfer / top-up"]
VEH = ["Pickup / mini-truck / light goods", "Medium or heavy truck / trailer", "Tipper / dumper / transit mixer",
       "Refrigerated truck / insulated van", "Tanker", "Bus", "Taxi / cab / auto / passenger van"]
q("buyer_type", "First Commercial Vehicle or Existing Owner", "single",
  [("First commercial vehicle", "First-Time Buyer"), ("Existing owner", "Fleet Owner")])
q("cv_experience_role", "Driver / Owner / Fleet Operator", "single", ["Driver", "Owner", "Fleet operator"])
q("cv_experience_years", "Experience (years)", "duration")
q("fleet_total", "Number of Vehicles Owned", "number")
q("fleet_financed", "Number of Financed Vehicles", "number")
q("fleet_emi", "Total Fleet EMI", "currency", period="month")
q("veh_use", "Purpose", "text")
q("cv_request", "New / Used / Refinance / BT / Top-up", "single",
  [("New", CV_REQ[0]), ("Used", CV_REQ[1]), ("Refinance", CV_REQ[2]), ("BT", CV_REQ[3]), ("Top-up", CV_REQ[3])])
q("veh_model", "Make / Model / Variant", "text")
q("veh_type", "Vehicle Type", "single",
  [("Pickup / Mini Truck / Light Goods Vehicle", VEH[0]), ("Medium / Heavy Truck", VEH[1]),
   ("Multi-axle / Tractor-trailer", VEH[1]), ("Tipper / Dumper / Transit Mixer", VEH[2]),
   ("Refrigerated Truck / Insulated Van", VEH[3]), ("Water / Milk / Fuel / Chemical Tanker", VEH[4]),
   ("School / Staff / Passenger Bus", VEH[5]), ("Taxi / Cab / Auto-rickshaw / Passenger Van", VEH[6])])
q("turnover_last", "Last Year Turnover", "currency", period="year")
q("net_profit_last", "Net Profit (last year)", "currency", period="year")
q("net_monthly", "Monthly Cash Available After Expenses and EMIs", "currency", period="month")
q("existing_vehicle_loans", "Existing Vehicle Loan Details", "long_text")
for k, label, t in (("cv_goods", "Goods to Carry / Cargo", "text"), ("payload", "Payload", "text"),
                    ("routes", "Routes", "text"), ("delivery_contracts", "Delivery Contracts", "text"),
                    ("trips_month", "Expected Paid Trips (per month)", "number"),
                    ("rate_per_trip", "Rate per Trip", "currency"),
                    ("cost_payer", "Fuel / Loading / Maintenance Cost Responsibility", "text"),
                    ("loaded_trips", "Loaded Trips (per month)", "number"), ("freight_rate", "Freight Rate", "currency"),
                    ("empty_return_pct", "Empty Return Trips (%)", "percent"),
                    ("payment_days", "Customer Payment Period (days)", "number"),
                    ("chassis_cost", "Chassis Cost", "currency"), ("body_cost", "Body / Insulated Body Cost", "currency"),
                    ("trailer_cost", "Trailer Cost", "currency"), ("hirer", "Contractor / Project / Hiring Company", "text"),
                    ("contract_months_left", "Contract Duration Remaining (months)", "number"),
                    ("working_days", "Working Days per Month", "number"), ("temperature", "Temperature", "text"),
                    ("transport_contract", "Transport / Route Contract", "text"),
                    ("reefer_cost", "Refrigeration Unit Cost", "currency"),
                    ("contract_revenue", "Monthly Revenue / Collections", "currency"),
                    ("opex_monthly", "Operating / Fuel and Staff Expenses (monthly)", "currency"),
                    ("liquid_type", "Liquid Type", "text"), ("tank_capacity", "Tank Capacity", "text"),
                    ("tank_builder", "Tank Builder", "text"), ("cargo_approvals", "Cargo-specific Approvals", "text"),
                    ("seats", "Seating Capacity", "number"), ("permit", "Route Permit", "text"),
                    ("permit_expiry", "Permit Expiry", "date"), ("trips_day", "Trips per Day", "number"),
                    ("km_day", "Kilometres per Day", "number"), ("seller_price", "Seller Price", "currency"),
                    ("dealer_due", "Dealer Payment Date", "date"),
                    ("closure_proof", "Loan Closure Proof / NOC", "text")):
    q(k, label, t)
q("work_orders", "Work Order Available", "ynd")
q("pay_basis", "Payment per Trip / Tonne / Cubic Metre / Day", "single",
  ["Per trip", "Per tonne", "Per cubic metre", "Per day"])
q("min_work", "Minimum Guaranteed Work", "ynd")
q("bus_use", "School / Employer / Public Route", "single", ["School", "Employer", "Public route"])
q("operation_model", "Aggregator / Corporate / Fixed Route / Direct Booking", "single",
  ["Aggregator", "Corporate contract", "Fixed route", "Direct bookings"])
q("driver", "Owner-driven / Driver-operated", "single", [("Owner-driven", "Owner drives"),
                                                         ("Driver-operated", "Hired driver")])
q("veh_docs_current", "Documents current", "multi", ["RC", "Fitness certificate", "Permit", "Insurance", "None of these"])
q("seller_noc_pending", "Seller Loan / NOC Pending", "ynd")

_v = lambda *t: isin("veh_type", *t)           # noqa: E731
_r = lambda *t: isin("cv_request", *t)          # noqa: E731
COMMERCIAL_VEHICLE = {
    "category": "commercial_vehicle", "loan_type": "Commercial Vehicle", "title": "Commercial Vehicle Loan",
    "profile": BUSINESS, "derive": ["common", "cv"],
    "sections": [
        part1(requirement=False, profile_fixed=BUSINESS),
        sec("customer_cv", "Customer details",
            ["constitution", "biz_location", "biz_pin", "buyer_type", "cv_experience_role", "cv_experience_years",
             "fleet_total", item("fleet_financed", when={"key": "fleet_total", "gt": 0}),
             item("fleet_emi", when={"key": "fleet_financed", "gt": 0})]),
        sec("requirement", "Loan requirement", ["loan_amount", "veh_use", "tenure_months", "cv_request"]),
        sec("vehicle", "Vehicle details",
            ["veh_model", item("mfg_year", label="Manufacture Year"), "fuel_type", "veh_type"]),
        sec("financials", "Business financial details",
            ["turnover_last", "net_profit_last", "biz_income", "net_monthly", "doc_bank_statement",
             "existing_vehicle_loans"]),
        sec("pickup", "For pickup / mini truck",
            ["cv_goods", "payload", "routes", "delivery_contracts", "trips_month", "rate_per_trip", "cost_payer"],
            when=_v(VEH[0])),
        sec("heavy", "For heavy truck",
            ["cv_goods", "payload", "routes", "loaded_trips", "freight_rate", "empty_return_pct", "payment_days",
             "chassis_cost", "body_cost", "trailer_cost"], when=_v(VEH[1])),
        sec("tipper", "For tipper / dumper / transit mixer",
            ["hirer", "work_orders", "contract_months_left", "pay_basis", "min_work", "working_days", "cost_payer"],
            when=_v(VEH[2])),
        sec("reefer", "For refrigerated vehicle",
            ["cv_goods", "temperature", "transport_contract", "chassis_cost", "body_cost", "reefer_cost",
             "contract_revenue", "opex_monthly"], when=_v(VEH[3])),
        sec("tanker", "For tanker",
            ["liquid_type", "tank_capacity", "routes", "hirer", "rate_per_trip", "tank_builder", "cargo_approvals"],
            when=_v(VEH[4])),
        sec("bus", "For bus",
            ["bus_use", "seats", "transport_contract", "permit", "permit_expiry", "trips_day", "contract_revenue",
             "opex_monthly"], when=_v(VEH[5])),
        sec("taxi", "For taxi / cab / passenger van",
            ["operation_model", "driver", "trips_month", "km_day", "net_monthly"], when=_v(VEH[6])),
        sec("new", "New vehicle",
            [item("onroad", label="On-road Cost"), "chassis_cost", item("body_cost", label="Body Fabrication"),
             item("reg_cost", label="Registration"), "insurance_premium", "accessories", "advance_paid",
             item("down_payment", label="Customer Contribution"), "dealer_due"], when=_r(CV_REQ[0])),
        sec("used", "Used vehicle",
            ["seller_price", item("valuation", label="Independent Valuation"), "reg_date",
             item("km_run", label="Kilometres Run"), item("car_issues", label="Accident / Repair History"),
             "veh_docs_current", "seller_noc_pending"], when=_r(CV_REQ[1])),
        sec("refinance", "Refinance",
            [item("rc_owner", label="RC Owner"), item("valuation", label="Vehicle Valuation"),
             item("topup_amount", label="Cash Required"), item("refi_lender", label="Existing Lender"),
             "closure_proof"], when=_r(CV_REQ[2])),
        sec("bt", "BT / Top-up",
            [item("refi_lender", label="Existing Lender"), "bt_closure", "bt_roi", item("refi_emi", label="EMI"),
             "bt_tenure_left", "topup_amount", item("topup_purpose", when={"key": "topup_amount", "gt": 0})],
            when=_r(CV_REQ[3])),
        documents(),
    ],
    "min_keys": [("veh_type", None), ("cv_request", None), ("buyer_type", None), ("biz_income", None),
                 ("loan_amount", None), ("onroad", _r(CV_REQ[0])), ("seller_price", _r(CV_REQ[1])),
                 ("valuation", _r(CV_REQ[1], CV_REQ[2])), ("veh_cost", _r(CV_REQ[0], CV_REQ[1], CV_REQ[2]))],
}

# ------------------------------------------------------------------ 10. Construction Equipment
CE_REQ = ["New equipment", "Used equipment", "Refinance of owned equipment", "Balance transfer / top-up"]
EQUIP = ["Excavator / backhoe loader", "Wheel loader / skid-steer / bulldozer", "Crane",
         "Concrete batching plant / pump", "Road roller / paver / grader", "Crusher / screening plant",
         "Piling rig / drilling"]
q("ce_role", "Contractor / Operator / Equipment Owner", "single", ["Contractor", "Operator", "Equipment owner"])
q("industry_years", "Industry Experience (years)", "duration")
q("units_owned", "Existing Machines", "number")
q("ce_financed", "Number of Financed Machines", "number")
q("ce_request", "New Equipment / Used Equipment / Refinance / BT / Top-up", "single",
  [("New Equipment", CE_REQ[0]), ("Used Equipment", CE_REQ[1]), ("Refinance", CE_REQ[2]), ("BT", CE_REQ[3]),
   ("Top-up", CE_REQ[3])])
q("ce_use", "Own Project / Hiring", "single", [("Own project", "Own project"), ("Hiring", "Hired out")])
q("expected_revenue", "Expected Monthly Revenue", "currency", period="month")
q("equipment", "Equipment Type", "single",
  [("Excavator / Backhoe Loader", EQUIP[0]), ("Wheel Loader / Skid-steer Loader / Bulldozer", EQUIP[1]),
   ("Mobile Crane / Crawler Crane / Tower Crane", EQUIP[2]), ("Concrete Batching Plant / Concrete Pump", EQUIP[3]),
   ("Road Roller / Paver / Motor Grader", EQUIP[4]), ("Crusher / Screening Plant", EQUIP[5]),
   ("Piling Rig / Drilling Equipment", EQUIP[6])])
for k, label, t in (("ce_work", "Work Type", "text"), ("bucket_capacity", "Bucket / Blade Capacity", "text"),
                    ("attachments", "Attachments", "text"), ("billable_month", "Billable Hours per Month", "number"),
                    ("rate_unit", "Rate (per hour / cubic metre / shift / day)", "currency"),
                    ("guaranteed_hours", "Guaranteed Hours", "number"), ("terrain", "Material / Terrain", "text"),
                    ("workload", "Confirmed Monthly Workload / Volume", "text"), ("shifts", "Shifts", "number"),
                    ("maint_cost", "Tyre / Track / Maintenance Costs (monthly)", "currency"),
                    ("load_capacity", "Load Capacity", "text"), ("lift_height", "Lifting Height", "text"),
                    ("radius", "Working Radius", "text"), ("hire_period", "Hire Period", "text"),
                    ("hire_monthly", "Monthly Hire Charges", "currency"),
                    ("mobilisation_cost", "Transport / Assembly / Mobilisation Costs", "currency"),
                    ("output_required", "Required Output", "text"), ("site_setup_cost", "Site Setup Costs", "currency"),
                    ("project", "Project", "text"), ("machine_specs", "Machine Specifications", "text"),
                    ("billable_days", "Expected Billable Days", "number"), ("material", "Material", "text"),
                    ("raw_material", "Raw Material Source", "text"), ("site_permissions", "Site Permissions", "text"),
                    ("monthly_orders", "Monthly Orders", "text"), ("margin_per_tonne", "Margin per Tonne", "currency"),
                    ("pile_diameter", "Pile Diameter", "text"), ("drill_depth", "Drilling Depth", "text"),
                    ("ground", "Ground Conditions", "text"), ("payment_terms", "Payment Schedule", "text"),
                    ("attachments_cost", "Attachments Cost", "currency"), ("supplier_due", "Supplier Payment Date", "date"),
                    ("operating_hours", "Operating Hours", "number"), ("repair_history", "Repair History", "text"),
                    ("serial_no", "Serial Number", "text")):
    q(k, label, t)
q("doc_ownership_invoice", "Ownership Invoice", "doc")
q("charge_released", "Previous Lender Charge Release", "ynd")

_e = lambda *t: isin("equipment", *t)           # noqa: E731
_cr = lambda *t: isin("ce_request", *t)          # noqa: E731
CONSTRUCTION_EQUIPMENT = {
    "category": "construction_equipment", "loan_type": "Construction Equipment",
    "title": "Construction Equipment Finance", "profile": BUSINESS, "derive": ["common", "ce"],
    "sections": [
        part1(requirement=False, profile_fixed=BUSINESS),
        sec("customer_ce", "Customer details",
            ["biz_location", "biz_pin", "ce_role", "industry_years", "units_owned",
             item("ce_financed", when={"key": "units_owned", "gt": 0}), item("existing_emi", label="Total Existing EMIs"),
             item("enquiries_6m", label="Credit Enquiries")]),
        sec("requirement", "Loan requirement", ["ce_request", "loan_amount", "tenure_months"]),
        sec("machine", "Machine details",
            [item("equipment_name", label="Machine Name"), "manufacturer", item("model", label="Model"),
             item("capacity", label="Capacity"), item("mfg_year", label="Manufacture Year"), "ce_use",
             item("work_orders", label="Work Orders"), "expected_revenue",
             item("net_monthly", label="Monthly Cash Available After Expenses"), "equipment"]),
        sec("excavator", "Excavator",
            ["ce_work", "bucket_capacity", "attachments", "billable_month", "rate_unit", "guaranteed_hours",
             item("cost_payer", label="Diesel / Operator / Transport Costs")], when=_e(EQUIP[0])),
        sec("loader", "Loader / bulldozer",
            ["terrain", "bucket_capacity", item("pay_basis", label="Earning Basis"), "workload", "shifts",
             "maint_cost"], when=_e(EQUIP[1])),
        sec("crane", "Crane",
            ["load_capacity", "lift_height", "radius", "hirer", "hire_period", "hire_monthly", "mobilisation_cost"],
            when=_e(EQUIP[2])),
        sec("concrete", "Concrete equipment",
            ["output_required", "workload", "rate_unit", "supplier", "site_setup_cost"], when=_e(EQUIP[3])),
        sec("road", "Road equipment",
            ["project", "work_orders", item("contract_months_left", label="Remaining Project Duration (months)"),
             "machine_specs", "billable_days", "rate_unit"], when=_e(EQUIP[4])),
        sec("crusher", "Crusher",
            ["material", item("capacity", label="Capacity per Hour"), "raw_material", "site_permissions",
             "monthly_orders", "margin_per_tonne"], when=_e(EQUIP[5])),
        sec("piling", "Piling / drilling",
            ["pile_diameter", "drill_depth", "ground", "workload", "rate_unit", "payment_terms", "mobilisation_cost"],
            when=_e(EQUIP[6])),
        sec("new", "New equipment",
            [item("invoice_amt", label="Delivered Cost"), "gst_amt", "attachments_cost", "freight", "installation",
             "advance_paid", "margin", "supplier_due"], when=_cr(CE_REQ[0])),
        sec("used", "Used equipment",
            ["seller_price", item("valuation", label="Independent Valuation"), "operating_hours", "repair_history",
             "doc_ownership_invoice", "serial_no", item("seller_noc_pending", label="Existing Loan / NOC")],
            when=_cr(CE_REQ[1])),
        sec("refinance", "Refinance",
            [item("topup_amount", label="Cash Required"), item("valuation", label="Machine Valuation"),
             "machine_condition", "operating_hours", item("doc_ownership_invoice", label="Ownership Proof"),
             "charge_released"], when=_cr(CE_REQ[2])),
        sec("bt", "BT / Top-up",
            [item("refi_lender", label="Existing Lender"), item("bt_closure", label="Foreclosure"), "bt_roi",
             item("refi_emi", label="EMI"), "bt_tenure_left", item("topup_amount", label="Top-up"),
             item("topup_purpose", label="Purpose")], when=_cr(CE_REQ[3])),
        documents(),
    ],
    "min_keys": [("equipment", None), ("ce_request", None), ("loan_amount", None), ("invoice_amt", _cr(CE_REQ[0])),
                 ("seller_price", _cr(CE_REQ[1])), ("valuation", _cr(CE_REQ[1], CE_REQ[2])),
                 ("equip_cost", _cr(CE_REQ[0], CE_REQ[1], CE_REQ[2]))],
}

# ------------------------------------------------------------------ 11. Education Loan
EDU_INDIA, EDU_ABROAD, EDU_BT = "Study in India", "Study abroad", "Balance transfer / additional funding"
q("edu_path", "Study in India / Study Abroad / Education Loan BT or Additional Funding", "single",
  [EDU_INDIA, EDU_ABROAD, ("Education Loan BT / Additional Funding", EDU_BT)])
for k, label, t in (("student_age", "Student Age", "number"), ("course", "Course", "text"),
                    ("specialization", "Specialisation", "text"), ("institute", "Institution / University", "text"),
                    ("campus", "Campus", "text"), ("academic_score", "Latest Academic Marks", "text"),
                    ("entrance_rank", "Entrance Exam Rank", "text"), ("course_start", "Course Start Date", "date"),
                    ("course_end", "Course End Date", "date"), ("tuition", "Tuition Fees", "currency"),
                    ("hostel_fees", "Hostel Fees", "currency"), ("equipment_fees", "Equipment Costs", "currency"),
                    ("other_fees", "Other Compulsory Expenses", "currency"),
                    ("edu_paid", "Amount Already Paid", "currency"),
                    ("family_contribution", "Family Contribution", "currency"),
                    ("scholarship", "Scholarship / Stipend", "currency"),
                    ("first_payment", "First Payment Deadline", "date"), ("coapplicant", "Co-applicant Name", "text"),
                    ("coapp_age", "Co-applicant Age", "number"), ("coapp_occupation", "Occupation", "text"),
                    ("coapp_years", "Work / Business Experience (years)", "duration"),
                    ("coapp_income", "Co-applicant Net Monthly Salary / Annual Income", "currency"),
                    ("coapp_emi", "Co-applicant Monthly EMIs", "currency"),
                    ("coapp_cibil", "Co-applicant CIBIL", "score"), ("coapp_overdues", "Recent Overdues", "ynd"),
                    ("collateral_details", "Security Type / Details", "text"),
                    ("edu_collateral_value", "Estimated Value of Security", "currency"),
                    ("emi_start_pref", "Preferred EMI Start", "text"), ("citizenship", "Citizenship", "text"),
                    ("perm_pin", "Permanent PIN Code", "pin"), ("country", "Destination Country", "text"),
                    ("intake", "Intake", "text"), ("pending_conditions", "Pending Admission Conditions", "text"),
                    ("test_scores", "Entrance / Language Test Scores", "text"),
                    ("living_exp", "Living Expenses", "currency"), ("travel_cost", "Travel", "currency"),
                    ("insurance_cost", "Insurance", "currency"), ("first_due", "First Payment Amount", "currency"),
                    ("payment_deadline", "Payment Deadline", "date"), ("visa_status", "Visa Status", "text"),
                    ("coapp_pin", "Co-applicant PIN Code", "pin"), ("other_dues", "Outstanding Dues", "currency"),
                    ("borrower", "Borrower", "text"), ("student_location", "Student Current Location", "text"),
                    ("bt_disbursed", "Disbursed Amount", "currency"), ("bt_undrawn", "Undisbursed Amount", "currency"),
                    ("unpaid_interest", "Unpaid Interest", "currency"), ("student_employer", "Employer", "text"),
                    ("student_job_country", "Country of Employment", "text"),
                    ("student_salary", "Net Monthly Salary", "currency"),
                    ("student_cibil", "Student CIBIL", "score"),
                    ("originals_held", "Existing Lender-held Originals", "text")):
    q(k, label, t, personal=k in ("coapplicant", "borrower", "student_employer"))
q("admission", "Admission Confirmed / Provisional", "single", ["Confirmed", "Provisional", "Not yet"])
q("admission_letter", "Admission Letter / Offer", "doc")
q("backlogs", "Backlogs", "ynd")
q("study_gaps", "Study Gaps", "ynd")
q("course_mode", "Full-time / Part-time / Online", "single", ["Full-time", "Part-time", "Online"])
q("coapp_relation", "Relationship", "single", ["Parent", "Spouse", "Sibling", "Other relative", "Other"])
q("doc_coapp_income", "Income Proof", "doc")
q("edu_security", "Collateral-free / Secured", "single", [("Collateral-free", "Collateral-free"),
                                                          ("Secured", "Can offer security")])
q("interest_during_course", "Interest Payment During Course", "ynd")
q("interest_payer", "Who Pays Interest During Course", "text")
q("offer_type", "Admission Offer", "single", ["Unconditional", "Conditional"])
q("cost_currency", "Destination / Payment Currency", "single", ["INR", "USD", "GBP", "EUR", "CAD", "AUD", "Other"])
q("visa_needs", "Required before the visa", "multi", ["Sanction letter", "Proof of funds", "None of these"])
q("edu_bt_goal", "Lower Cost / Lower EMI / Different Tenure / Additional Funding / Collateral Release", "single",
  [("Lower cost", "Lower borrowing cost"), ("Lower EMI / different tenure", "Different EMI or tenure"),
   ("Additional funding", "Additional funding"), ("Collateral release", "Release of collateral")])
q("edu_bt_reason", "Reason for BT", "text")
q("course_status", "Course Ongoing / Completed", "single", ["Ongoing", "Completed"])
q("edu_stage", "Study Period / Moratorium / EMI Stage", "single", ["Study period", "Moratorium", "EMI repayment"])
q("student_employed", "Student Employment", "yes_no")
q("salary_currency", "Salary Currency", "single", ["INR", "USD", "GBP", "EUR", "CAD", "AUD", "Other"])
q("doc_disbursement_history", "Disbursement History", "doc")

_ei, _ea, _eb = eq("edu_path", EDU_INDIA), eq("edu_path", EDU_ABROAD), eq("edu_path", EDU_BT)
_study = isin("edu_path", EDU_INDIA, EDU_ABROAD)
EDUCATION = {
    "category": "education_loan", "loan_type": "Education Loan", "title": "Education Loan",
    "derive": ["common", "education"],
    "sections": [
        part1(requirement=False, profile_fixed="student", enquiries=False),
        sec("path", "Education loan type", ["edu_path"]),
        sec("student", "Student details",
            ["student_age", item("citizenship", when=_ea), item("perm_pin", when=_ea), item("country", when=_ea),
             "course", item("specialization", when=_ei), "institute", "campus", item("intake", when=_ea),
             item("admission", when=_ei), "admission_letter", item("offer_type", when=_ea),
             item("pending_conditions", when=all_(_ea, eq("offer_type", "Conditional"))), "academic_score",
             item("entrance_rank", when=_ei), item("test_scores", when=_ea), "backlogs", "study_gaps", "course_start",
             "course_end", item("course_mode", when=_ei)], when=_study),
        sec("costs", "Financial details",
            ["tuition", item("hostel_fees", when=_ei), item("equipment_fees", when=_ei), item("other_fees", when=_ei),
             item("living_exp", when=_ea), item("travel_cost", when=_ea), item("insurance_cost", when=_ea),
             item("cost_currency", when=_ea), "edu_paid", "scholarship", "family_contribution",
             item("loan_amount", label="Loan Required / Loan Amount in INR"), item("first_due", when=_ea),
             item("first_payment", label="First Payment Deadline", when=_ei),
             item("payment_deadline", when=_ea), item("visa_status", when=_ea), item("visa_needs", when=_ea)],
            when=_study),
        sec("coapplicant", "Co-applicant",
            ["coapplicant", "coapp_age", "coapp_relation", item("coapp_pin", when=_ea), "coapp_occupation",
             "coapp_years", "coapp_income", "doc_coapp_income", "coapp_emi", item("other_dues", when=_ea),
             "coapp_cibil", item("coapp_overdues", when=_ei)], when=_study),
        sec("security", "Security and repayment",
            ["edu_security", item("collateral_details", when=eq("edu_security", "Can offer security")),
             item("collateral_owner", when=eq("edu_security", "Can offer security")),
             item("edu_collateral_value", when=eq("edu_security", "Can offer security")),
             item("interest_during_course", when=_ei), item("interest_payer", when=_ea),
             item("emi_start_pref", when=_ei), "tenure_months"], when=_study),
        sec("C", "C. Education loan BT / additional funding",
            ["bt_lender", "borrower", "coapplicant", "edu_bt_reason", "edu_bt_goal", "course", "institute",
             "country", "course_status", "student_location", "coapp_pin",
             item("bt_orig_amount", label="Original Sanction Amount"), "bt_disbursed", "bt_undrawn",
             item("bt_outstanding", label="Principal Outstanding"), "unpaid_interest",
             item("bt_closure", label="Closure Amount"), "bt_roi", "edu_stage",
             item("bt_emi", label="Monthly EMI / Interest"), "bt_tenure_left",
             item("bt_bounce_12m", label="Late / Missed Payments in Last 12 Months"),
             item("topup_amount", label="Additional Funding Amount"),
             item("topup_purpose", label="Additional Funding Purpose", when={"key": "topup_amount", "gt": 0}),
             "student_employed", item("student_employer", when=eq("student_employed", "Yes")),
             item("student_job_country", when=eq("student_employed", "Yes")),
             item("student_salary", when=eq("student_employed", "Yes")),
             item("salary_currency", when=eq("student_employed", "Yes")),
             item("coapp_income", label="Co-applicant Income"), "existing_emi", "student_cibil", "coapp_cibil",
             "collateral_details", "originals_held", "doc_sanction_letter", "doc_disbursement_history",
             "doc_loan_statement", "doc_repayment_schedule", "doc_foreclosure"], when=_eb),
        documents(),
    ],
    "min_keys": [("edu_path", None), ("course", None), ("country", None), ("coapp_income", None),
                 ("loan_amount", _study), ("tuition", _study), ("course_cost", _ei), ("bt_outstanding", _eb)],
}

# ------------------------------------------------------------------ 12. LRD
q("lrd_kind", "Fresh / BT / Top-up", "single", ["Fresh", ("BT", "Balance transfer"), "Top-up"])
q("legal_structure", "Legal Structure", "single", ["Individual"] + [o if isinstance(o, str) else o for o in CONSTITUTIONS])
q("co_owners", "Co-owners", "text", personal=True)
q("coowners_consent", "All Owners Agree to Mortgage", "ynd")
q("lrd_prop_type", "Property Type", "text")
q("leased_area", "Leased Area", "text")
q("existing_loan", "Property Already Mortgaged", "yes_no")
q("rent_assigned", "Rent Already Assigned", "yes_no")
q("tenant", "Tenant Names", "text", personal=True)
q("tenant_cat", "Main Tenant Type", "single", ["Bank", "MNC", "Corporate", "Retail Brand", "Government", "Other"])
q("rent_per_tenant", "Monthly Rent per Tenant", "text")
q("lease_registered", "Lease Registered", "ynd")
q("lease_start", "Lease Start Date", "date")
q("lease_expiry", "Lease Expiry", "date")
q("lockin_left_months", "Remaining Lock-in (months)", "number")
q("early_exit", "Early Termination Rights", "ynd")
q("notice_months", "Notice Period (months)", "number")
q("renewal_option", "Renewal Options", "ynd")
q("base_rent", "Base Rent Excluding GST and Maintenance", "currency", period="month")
q("net_rent_credited", "Actual Bank Credit After TDS and Deductions", "currency", period="month")
q("next_escalation", "Next Rent Increase", "date")
q("rent_escalation", "Rent Increase Amount (%)", "percent")
q("rent_free_due", "Rent-free Period", "ynd")
q("security_deposit", "Security Deposit", "currency")
q("advance_rent", "Advance Rent", "currency")
for k, label in (("doc_lease_deeds", "Lease Deeds"), ("doc_lease_amendments", "Lease Amendments"),
                 ("doc_rent_statements", "Rent Statements"), ("doc_property_tax", "Property Tax Receipts")):
    q(k, label, "doc")

LRD = {
    "category": "lrd", "loan_type": "LRD", "title": "Lease Rental Discounting", "derive": ["common", "lrd"],
    "sections": [
        part1(requirement=False, profile_fixed="owner", enquiries=False),
        sec("requirement", "Loan requirement", ["lrd_kind", "loan_amount", "end_use", "tenure_months"]),
        sec("borrower", "Borrower details",
            ["legal_structure", "prop_owner", "co_owners", "coowners_consent",
             item("existing_emi", label="Other Monthly EMIs")]),
        sec("property", "Property details",
            ["lrd_prop_type", item("prop_location", label="Location"), "prop_pin",
             item("market_value", label="Market Value"), "leased_area", "existing_loan",
             item("mortgage_lender", when=eq("existing_loan", "Yes")),
             item("mortgage_outstanding", when=eq("existing_loan", "Yes")), "rent_assigned"]),
        sec("rental", "Rental details",
            ["tenant", "tenant_cat", "rent_per_tenant", "lease_registered", "lease_start", "lease_expiry",
             "lockin_left_months", "early_exit", "notice_months", "renewal_option", "base_rent", "net_rent_credited",
             "next_escalation", "rent_escalation", "rent_free_due", "security_deposit", "advance_rent"]),
        sec("bt", "Balance transfer details",
            ["bt_lender", "bt_outstanding", "bt_roi", "bt_emi", "bt_tenure_left",
             item("bt_topup", when=eq("lrd_kind", "Top-up"))], when=isin("lrd_kind", "Balance transfer", "Top-up")),
        documents("doc_lease_deeds", "doc_lease_amendments", "doc_rent_statements", "doc_title",
                  "doc_sanctioned_plan", "doc_oc", "doc_property_tax"),
    ],
    "min_keys": [("market_value", None), ("net_rent_credited", None), ("monthly_rent", None), ("tenant_cat", None),
                 ("prop_pin", None), ("loan_amount", None)],
}

# ------------------------------------------------------------------ 13. Construction Finance
for k, label, t in (("developer", "Developer / Company Name", "text"), ("promoters", "Promoters", "text"),
                    ("proj_completed", "Number of Similar Projects Completed", "number"),
                    ("project_location", "Project Location", "text"), ("project_pin", "Project PIN Code", "pin"),
                    ("project_phase", "Project Phase", "text"), ("first_disbursement", "First Disbursement Date", "date"),
                    ("land_owner", "Land Owner", "text"), ("units_total", "Total Units", "number"),
                    ("saleable_area", "Saleable Area (sq ft)", "number"),
                    ("developer_share", "Developer's Share (%)", "percent"),
                    ("project_cost", "Total Project Cost", "currency"), ("land_cost", "Land Cost", "currency"),
                    ("construction_cost", "Construction Cost", "currency"),
                    ("approval_cost", "Approval Costs", "currency"), ("interest_cost", "Interest Cost", "currency"),
                    ("cost_to_complete", "Remaining Project Cost", "currency"),
                    ("promoter_land", "Promoter Land Contribution", "currency"),
                    ("promoter_cash", "Promoter Cash Contribution", "currency"),
                    ("promoter_balance", "Remaining Promoter Contribution", "currency"),
                    ("pct_complete", "Construction Completion Percentage", "percent"),
                    ("remaining_work", "Remaining Work", "text"), ("units_booked", "Units Booked", "number"),
                    ("units_sold", "Units Sold", "number"), ("sold_value", "Agreement Values (units sold)", "currency"),
                    ("collection", "Collections Received", "currency"),
                    ("collections_overdue", "Overdue Collections", "currency"),
                    ("unsold_units", "Developer-owned Unsold Units", "number"),
                    ("recent_rate", "Recent Sales Prices (per sq ft)", "currency"),
                    ("sold_6m", "Units Sold in Last 6 Months", "number"),
                    ("cash_plan", "Quarter-wise Funding Requirement", "long_text"),
                    ("expected_collections", "Expected Buyer Collections", "long_text"),
                    ("repay_start", "Expected Loan Repayment Start", "date"),
                    ("proj_loan_detail", "Existing Project Lenders and Outstanding Loans", "long_text"),
                    ("charge_land", "Charges over Land", "text"), ("charge_units", "Charges over Unsold Units", "text"),
                    ("charge_collections", "Charges over Buyer Collections", "text"),
                    ("other_commitments", "Other Loans / Guarantees / Commitments", "long_text")):
    q(k, label, t, personal=k in ("developer", "promoters", "land_owner"))
q("project_use", "Residential / Commercial / Mixed-use", "single", ["Residential", "Commercial", "Mixed-use"])
q("group_overdue", "Overdues / Repayment Delays", "ynd")
q("existing_proj_loan", "Existing Project Lenders", "yes_no")
for k, label in (("doc_title_deed", "Title Deed"), ("doc_development_agreement", "Development Agreement"),
                 ("doc_landowner_consent", "Landowner Consent"), ("doc_commencement", "Commencement Permission"),
                 ("doc_project_report", "Project Report"), ("doc_cost_to_complete", "Engineer-certified Cost-to-complete"),
                 ("doc_unit_sales", "Unit-wise Sales"), ("doc_collections", "Collection Records"),
                 ("doc_project_bank", "Project Bank Statements")):
    q(k, label, "doc")

CONSTRUCTION_FINANCE = {
    "category": "construction_finance", "loan_type": "Construction Finance",
    "title": "Construction Finance – Builders and Developers", "profile": BUSINESS,
    "derive": ["common", "construction_finance"],
    "sections": [
        part1(requirement=False, profile_fixed=BUSINESS, enquiries=False),
        sec("borrower", "Borrower details",
            ["developer", item("constitution", label="Legal Entity"), "promoters", "proj_completed",
             "project_location", "project_pin", "project_use"]),
        sec("requirement", "Loan requirement",
            [item("loan_amount", label="Required Construction Finance"), "project_phase", "first_disbursement"]),
        sec("land", "Land and approvals",
            ["land_owner", "doc_title_deed", "doc_development_agreement", "doc_landowner_consent", "rera_no",
             "doc_sanctioned_plan", "doc_commencement", "other_approvals"]),
        sec("project", "Project details",
            ["units_total", "saleable_area", "developer_share", "project_cost", "land_cost", "construction_cost",
             "approval_cost", "interest_cost", "cost_to_complete", "promoter_land", "promoter_cash",
             "promoter_balance", "pct_complete", "remaining_work", item("completion_date", label="Expected Completion Date")]),
        sec("sales", "Sales and collections",
            ["units_booked", "units_sold", "sold_value", "collection", "collections_overdue", "unsold_units",
             "recent_rate", "sold_6m"]),
        sec("cash_flow", "Cash flow", ["cash_plan", "expected_collections", "repay_start"]),
        sec("existing", "Existing finance",
            ["existing_proj_loan", item("proj_loan_detail", when=eq("existing_proj_loan", "Yes")), "charge_land",
             "charge_units", "charge_collections", "other_commitments", "group_overdue"]),
        documents("doc_project_report", "doc_cost_to_complete", "doc_unit_sales", "doc_collections", "doc_project_bank"),
    ],
    "min_keys": [("project_cost", None), ("pct_complete", None), ("project_pin", None), ("loan_amount", None),
                 ("promoter_contribution", None)],
}

# ------------------------------------------------------------------ 14. Project Funding
for k, label, t in (("project_name", "Project Name", "text"), ("project_activity", "Project Activity", "text"),
                    ("borrowing_entity", "Borrowing Entity", "text"),
                    ("lease_left_months", "Remaining Lease Tenure (months)", "number"),
                    ("renewal_rights", "Renewal Rights", "text"),
                    ("project_funding_total", "Total Project Funding", "currency"),
                    ("initial_wc", "Initial Working Capital", "currency"), ("civil_cost", "Civil Work", "currency"),
                    ("equipment_cost", "Equipment", "currency"), ("contingency", "Contingency", "currency"),
                    ("idc", "Interest During Construction", "currency"), ("subsidies", "Subsidies", "currency"),
                    ("grants", "Grants", "currency"), ("other_funding", "Other Funding", "currency"),
                    ("funding_received", "Amount Actually Received", "currency"),
                    ("approvals_available", "Approvals Available", "long_text"),
                    ("pending_permissions", "Pending Permissions", "long_text"),
                    ("approval_dates", "Expected Approval Dates", "text"), ("work_completed", "Work Completed", "text"),
                    ("cod_date", "Expected Commercial Operations Date", "date"), ("customers", "Customers", "text"),
                    ("purchase_orders", "Purchase Orders", "text"), ("sales_agreements", "Sales Agreements", "text"),
                    ("breakeven_util", "Break-even Capacity Utilisation (%)", "percent"),
                    ("breakeven_date", "Expected Break-even Date", "date"),
                    ("cash_for_repayment", "Expected Cash Available for Repayment (yearly)", "currency"),
                    ("delayed_sales_scenario", "Delayed Sales Scenario", "long_text"),
                    ("existing_loans", "Existing Loans", "long_text"), ("guarantees", "Guarantees", "text"),
                    ("existing_security", "Existing Security", "text"), ("assets_pledged", "Assets Already Pledged", "text")):
    q(k, label, t, personal=k in ("project_name", "borrowing_entity", "customers"))
q("project_kind", "New Venture / Expansion / Modernisation", "single", ["New venture", "Expansion", "Modernisation"])
q("site_owned", "Site Owned / Leased", "single", ["Owned", "Leased"])
q("overdues", "Overdues", "ynd")
for k, label in (("doc_dpr", "Detailed Project Report"), ("doc_cost_estimates", "Cost Estimates"),
                 ("doc_projected_cash_flows", "Projected Cash Flows"),
                 ("doc_promoter_contribution", "Promoter Contribution Proof")):
    q(k, label, "doc")

PROJECT_FUNDING = {
    "category": "project_funding", "loan_type": "Project Finance", "title": "Project Funding Finance",
    "profile": BUSINESS, "derive": ["common", "project"],
    "sections": [
        part1(requirement=False, profile_fixed=BUSINESS, enquiries=False),
        sec("project", "Project details",
            ["project_name", "project_activity", "project_kind", "borrowing_entity", "promoters", "proj_completed",
             "project_location", "project_pin", "site_owned", item("lease_left_months", when=eq("site_owned", "Leased")),
             item("renewal_rights", when=eq("site_owned", "Leased"))]),
        sec("requirement", "Loan requirement",
            ["project_funding_total", item("loan_amount", label="Term Loan Required"), "initial_wc",
             "first_disbursement"]),
        sec("cost", "Project cost",
            ["land_cost", "civil_cost", "equipment_cost", "contingency", "idc", "project_cost", "promoter_land",
             "promoter_cash", item("promoter_balance", label="Remaining Contribution")]),
        sec("other_funding", "Other funding", ["subsidies", "grants", "other_funding", "funding_received"]),
        sec("approvals", "Approvals", ["approvals_available", "pending_permissions", "approval_dates"]),
        sec("execution", "Execution", ["work_completed", "remaining_work", "cod_date"]),
        sec("revenue", "Revenue and repayment",
            ["customers", "purchase_orders", "sales_agreements", "breakeven_util", "breakeven_date",
             "cash_for_repayment", "delayed_sales_scenario"]),
        sec("liabilities", "Existing liabilities",
            ["existing_loans", "guarantees", "overdues", "existing_security", "assets_pledged"]),
        documents("doc_dpr", "doc_cost_estimates", "doc_projected_cash_flows", "doc_financials",
                  "doc_promoter_contribution"),
    ],
    "min_keys": [("project_cost", None), ("loan_amount", None), ("project_pin", None), ("promoter_cash", None),
                 ("promoter_land", None), ("cash_for_repayment", None)],
}

# ------------------------------------------------------------------ 15. Medical Equipment Finance
for k, label, t in (("lead_practitioner", "Lead Practitioner", "text"), ("specialty", "Specialty", "text"),
                    ("operational_date", "Expected Operational Date", "date"),
                    ("site_prep_cost", "Site Preparation", "currency"), ("equip_age", "Age (years)", "number"),
                    ("service_history", "Service History", "text"), ("warranty", "Warranty", "text"),
                    ("qualified_operators", "Qualified Operators", "text"),
                    ("equipment_approvals", "Equipment-specific Approvals", "text"),
                    ("procedures_month", "Expected Patients / Tests / Procedures per Month", "number"),
                    ("existing_volumes", "Existing Volumes / Referrals", "text"),
                    ("fee_per_procedure", "Fee per Procedure", "currency"),
                    ("consumables_cost", "Consumable Costs (monthly)", "currency"),
                    ("staff_cost", "Staffing Costs (monthly)", "currency"),
                    ("payment_sources", "Payment Sources", "text"), ("collection_cycle", "Collection Period", "text"),
                    ("equipment_leases", "Equipment Leases", "text")):
    q(k, label, t, personal=k == "lead_practitioner")
q("borrower_kind", "Individual Practitioner / Clinic / Diagnostic Centre / Hospital", "single",
  ["Individual practitioner", "Clinic", "Diagnostic centre", "Hospital"])
q("med_cond", "New / Refurbished / Imported", "single", ["New", "Refurbished", "Imported"])
q("med_use", "New Facility / Replacement / Additional Service", "single",
  ["New facility", "Replacement", "Additional service"])

MEDICAL = {
    "category": "medical_equipment", "loan_type": "Medical Equipment Loan", "title": "Medical Equipment Finance",
    "profile": PROFESSIONAL, "derive": ["common", "medical"],
    "sections": [
        part1(requirement=False, profile_fixed=PROFESSIONAL),
        sec("borrower", "Borrower details",
            ["borrower_kind", "lead_practitioner", "qualification", "registration", "specialty",
             item("practice_years", label="Years of Practice"), item("install_pin", label="Installation PIN Code"),
             item("premises_owned", label="Premises Owned / Leased",
                  options=[("Owned", "Owned"), ("Leased", "Rented")])]),
        sec("equipment", "Equipment details",
            ["equipment_name", "manufacturer", item("model", label="Model"), "med_cond", "med_use", "operational_date",
             "supplier", item("quotation", label="Itemised Quotation"), item("invoice_amt", label="Equipment Cost"),
             item("gst_amt", label="Taxes"), "accessories", "installation", "site_prep_cost", "margin", "loan_amount",
             "tenure_months", item("payment_due", label="Payment Deadline")]),
        sec("refurbished", "Refurbished equipment",
            ["equip_age", "service_history", "warranty", "residual_life", "valuation"], when=eq("med_cond", "Refurbished")),
        sec("revenue", "Revenue assessment",
            ["qualified_operators", "equipment_approvals", "procedures_month", "existing_volumes", "fee_per_procedure",
             "consumables_cost", "staff_cost", item("maint_cost", label="Maintenance Costs (monthly)"),
             "payment_sources", "collection_cycle"]),
        sec("financial", "Financial details",
            ["receipts_2y", "income_2y", "doc_itr", "doc_bank_statement", "existing_loans", "equipment_leases",
             item("emi_capacity", label="Monthly EMI Capacity"), "enquiries_6m"]),
        documents(),
    ],
    "min_keys": [("invoice_amt", None), ("loan_amount", None), ("install_pin", None), ("gross_receipts", None),
                 ("qualification", None), ("practice_years", None), ("monthly_gain", None)],
}

# ------------------------------------------------------------------ 16. MSME / SME / CGTMSE
q("udyam_class", "Udyam Classification", "single", ["Micro", "Small", "Medium"])
q("registered_office", "Registered Office", "text", personal=True)
q("operating_unit", "Operating Unit", "text")
q("msme_facility", "Term Loan / CC / OD / Both", "single",
  [("Term Loan", "Term loan (TL)"), ("CC", "Cash credit (CC)"), ("OD", "Overdraft (OD)"), ("Both", "Both")])
q("needed_by", "Required Funding Date", "date")
q("assets_to_buy", "Assets to be Purchased", "text")
q("doc_quotations", "Asset Quotations", "doc")
q("supplier_dues", "Supplier Dues", "currency")
q("cgtmse_in_sanction", "Existing Sanction Letter Mentions CGTMSE", "ynd")
q("cgtmse_lender", "Existing Lender (CGTMSE)", "text", personal=True)
q("cgtmse_facility", "Facility (CGTMSE)", "text")
q("cgtmse_amount", "CGTMSE-covered Amount", "currency")
q("charged_assets", "Existing Charged Business Assets", "text")
q("cheque_returns", "Cheque Returns", "ynd")
q("excess_drawings", "Excess Drawings", "ynd")

_term = isin("msme_facility", "Term loan (TL)", "Both")
_wc = isin("msme_facility", "Cash credit (CC)", "Overdraft (OD)", "Both")
MSME = {
    "category": "msme", "loan_type": "MSME Loan", "title": "MSME / SME / CGTMSE", "profile": BUSINESS,
    "derive": ["common", "msme"],
    "sections": [
        part1(requirement_options=[("Fresh", "Fresh Loan"), "Enhancement", ("Takeover", "Balance Transfer (BT)")],
              profile_fixed=BUSINESS),
        sec("enterprise", "Enterprise details",
            ["biz_name", "biz_does", "udyam_class", "constitution", item("promoters", label="Owners / Promoters"),
             "business_years", "registered_office", "operating_unit", item("biz_pin", label="PIN Code"),
             "premises_owned"]),
        sec("requirement", "Loan requirement",
            [item("loan_amount", label="Amount Required"), "end_use", "msme_facility", "needed_by"]),
        sec("term", "Term loan details",
            ["assets_to_buy", "doc_quotations", item("invoice_amt", label="Total Cost"),
             item("margin", label="Promoter Contribution")], when=_term),
        sec("wc", "Working capital details",
            ["stock_days", "debtor_days", "creditor_days", item("stock", label="Current Stock"),
             item("debtors", label="Receivables"), "overdue_receivables", item("creditors", label="Supplier Dues")],
            when=_wc),
        sec("financial", "Financial details",
            ["turnover_2y", "profit_2y", "gst_sales_ytd", "credits_monthly", item("abb", label="ABB – Last 6 Months"),
             item("existing_banks", label="Existing Lenders"), item("existing_limits", label="Sanctioned Limits"),
             item("existing_outstanding", label="Outstanding Balances"), item("existing_emi", label="Monthly EMIs"),
             item("ccod_util", label="CC/OD Utilisation")]),
        sec("cgtmse", "CGTMSE details",
            ["cgtmse_in_sanction", item("cgtmse_lender", when=eq("cgtmse_in_sanction", "Yes")),
             item("cgtmse_facility", when=eq("cgtmse_in_sanction", "Yes")),
             item("cgtmse_amount", when=eq("cgtmse_in_sanction", "Yes")),
             item("collateral_free_wanted", label="Customer Seeking Collateral-free Funding"), "charged_assets"]),
        sec("credit", "Credit profile",
            ["promoters_cibil", item("overdues", label="Overdues"), "cheque_returns", "excess_drawings",
             "enquiries_6m"]),
        documents(item("doc_udyam", label="Udyam Certificate"), "doc_existing_sanctions"),
    ],
    "min_keys": [("loan_amount", None), ("turnover", None), ("net_profit", None), ("business_years", None),
                 ("constitution", None), ("facility", isin("msme_facility", "Term loan (TL)", "Cash credit (CC)",
                                                           "Overdraft (OD)")), ("invoice_amt", _term)],
}

# ------------------------------------------------------------------ "Other" (decision 6): Part 1 only
OTHER = {
    "category": "other", "loan_type": "Other", "title": "Other loan", "derive": ["common"],
    "sections": [part1(), *profile_blocks(), sec("requirement", "Loan requirement", ["loan_amount", "tenure_months"]),
                 documents()],
    "min_keys": [("loan_amount", None)],
}

TEMPLATES = [HOME_LOAN, PERSONAL_LOAN, BUSINESS_LOAN, LAP, WORKING_CAPITAL, PROFESSIONAL_LOAN, MACHINERY, CAR_LOAN,
             COMMERCIAL_VEHICLE, CONSTRUCTION_EQUIPMENT, EDUCATION, LRD, CONSTRUCTION_FINANCE, PROJECT_FUNDING, MEDICAL,
             MSME, OTHER]


def _finish(t: dict) -> dict:
    t = deepcopy(t)
    for s in t["sections"]:
        for it in s["items"]:
            if it.get("required") is None:
                it["required"] = it["key"] in REQUIRED
    t["min_keys"] = [{"key": k, "when": w} for k, w in t["min_keys"]]
    t.setdefault("profile", None)
    return t


def build() -> dict:
    """{"version", "library": {key: question}, "templates": [template]} as plain JSON-able data."""
    return {"version": SEED_VERSION, "library": deepcopy(LIBRARY), "templates": [_finish(t) for t in TEMPLATES]}
