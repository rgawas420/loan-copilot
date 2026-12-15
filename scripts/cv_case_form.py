"""Put the "Commercial Vehicle (CV) Loan - Customer Case Form" into Admin > Customer input templates.

The form (owner, 2026-12-15) becomes a DRAFT of the Commercial Vehicle template: an admin opens it in the admin
panel, previews it and publishes it there. Nothing is published here.

What it does:
  1. Adds the form's new questions to the question library (once; an existing key is left as it is).
  2. Builds the template's sections in the form's order. Questions the template already asks are reused (Firm Type is
     "constitution", Fleet Count is "fleet_total", New / Used is "cv_request" and so on), so the engine keys, derive
     steps and minimum keys keep working. The per-vehicle-type sections, the New vehicle section and Documents stay.
  3. Saves that as the draft (refuses to overwrite a draft an admin is working on, unless --force).

Run:  .\\venv\\Scripts\\python.exe scripts/cv_case_form.py [--force]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag.qtemplates import seed as S  # noqa: E402
from app.services import qt_admin  # noqa: E402
from app.services import question_templates as qt  # noqa: E402

CATEGORY = "commercial_vehicle"
ACTOR = "CV case form script"
NOTE = "Commercial Vehicle (CV) Loan - Customer Case Form (2026-12-15)"

USED = S.CV_REQ[1:]                                   # sale purchase, refinance, BT / top-up
FIRMS = ["Partnership", "LLP", "Private Limited"]
CREDIT = ["Clean", "Minor issues", "Major issues"]
ISSUES = ["DPD / Overdue", "Written-off", "Settlement", "Restructured", "Others"]
VINTAGE = ["Less than 6 months", "6-12 months", "1-3 years", "More than 3 years"]

# New library questions: key, label, type, options, extras
NEW_QUESTIONS = [
    ("cv_contact_person", "Contact Person Name", "text", None, {"personal": True}),
    ("cv_contact_mobile", "Contact Person Mobile", "mobile", None, {"personal": True}),
    ("cv_itr_years", "ITR Available", "single", ["2 years", "3 years", "More than 3 years", "Not available"], {}),
    ("cv_borrower_category", "Borrower Category", "single",
     ["FTU / FTB - starting a new business", "Retailer - existing business with 0-3 CVs", "SFO - 2-3 CVs",
      "MFO - 4-9 CVs", "LFO - 10 or more CVs", "Strategic - 25 to 50+ CVs"], {}),
    ("cv_turnover_current", "Current Year Turnover (FY)", "currency", None, {"period": "year"}),
    ("cv_units", "Number of Units", "number", None, {"validation": {"min": 1, "max": 500}}),
    ("cv_unit_price", "Unit Price (per unit)", "currency", None, {}),
    ("cv_category", "Vehicle Category", "single", ["SCV", "ICV", "LCV", "MCV", "HCV", "Tractor-Trailer"], {}),
    ("cv_owner_serial", "Serial Owner Number", "number", None,
     {"help": "1 if the seller is the first owner, 2 if the second, and so on.", "validation": {"min": 1, "max": 20}}),
    ("cv_last_purchase", "Last CV Purchased (month / year)", "text", None, {"placeholder": "e.g. 03/2025"}),
    ("cv_fleet_excel", "Fleet List in Excel", "doc", None, {"help": "Needed when the fleet is more than 10 vehicles."}),
]
for who, title in (("pd", "Partners / Directors"), ("firm", "Firm")):
    NEW_QUESTIONS += [
        (f"cv_{who}_credit", f"{title} Credit History - Overall", "single", CREDIT, {}),
        (f"cv_{who}_issue_type", f"{title} Credit Issue Type", "multi", ISSUES, {}),
        (f"cv_{who}_issue_vintage", f"{title} Credit Issue Vintage", "single", VINTAGE, {}),
        (f"cv_{who}_issue_reason", f"{title} Reason Behind the Issue", "long_text", None, {}),
    ]


def add_questions() -> list:
    """Create the new library questions that are not there yet; returns the keys created."""
    have, made = qt.library(), []
    for key, label, type_, options, extra in NEW_QUESTIONS:
        if key in have:
            continue
        qt_admin.save_question({"key": key, "label": label, "type": type_, "options": options, **extra}, ACTOR, True)
        made.append(key)
    return made


def _it(key, label=None, when=None, options=None) -> dict:
    out = {"key": key, "when": when}
    if label:
        out["label"] = label
    if options is not None:
        out["options"] = [{"label": o[0], "value": o[1]} if isinstance(o, tuple) else {"label": o, "value": o}
                          for o in options]
    return out


def _sec(key, title, items, when=None) -> dict:
    return {"key": key, "title": title, "when": when, "items": [i if isinstance(i, dict) else _it(i) for i in items]}


def _credit(who: str, title: str) -> dict:
    issue = {"key": f"cv_{who}_credit", "in": ["Minor issues", "Major issues"]}
    return _sec(f"{who}_credit", f"{title} credit history",
                [f"cv_{who}_credit", _it(f"cv_{who}_issue_type", "Issue Type", issue),
                 _it(f"cv_{who}_issue_vintage", "Issue Vintage", issue),
                 _it(f"cv_{who}_issue_reason", "Reason Behind the Issue", issue)],
                when={"key": "constitution", "in": FIRMS})


def form_sections(current: list) -> list:
    """The form's sections, carrying the required flags of the current version."""
    by_key = {s["key"]: s for s in current}
    req = {it["key"]: it.get("required") for s in current for it in s["items"]}
    sale, refi, bt = S.CV_REQ[1], S.CV_REQ[2], S.CV_REQ[3]
    out = [
        by_key["customer"],
        _sec("contact", "Customer / contact details",
             ["cv_contact_person", "cv_contact_mobile"]),
        _sec("customer_cv", "Business details", [
            _it("biz_does", "Nature of Business"), _it("biz_location", "Business Location"), "biz_pin",
            _it("constitution", "Firm Type", options=[("Proprietary", "Proprietorship"), "Partnership", "LLP",
                                                      ("Pvt Ltd", "Private Limited")]),
            _it("fleet_total", "Fleet Count (CVs owned)"),
            _it("fleet_financed", when={"key": "fleet_total", "gt": 0}),
            _it("fleet_emi", when={"key": "fleet_financed", "gt": 0}),
            "cv_itr_years", "cv_borrower_category", "buyer_type", "cv_experience_role", "cv_experience_years"]),
        _sec("financials", "Income details", [
            _it("biz_income", "Total Monthly Income"), _it("monthly_net_profit", "Monthly Profit"),
            "cv_turnover_current", _it("existing_emi", "Existing EMI (total)"), "turnover_last", "net_profit_last",
            "net_monthly", "doc_bank_statement"]),
        _sec("requirement", "Vehicle requirement", [
            _it("veh_model", "Vehicle Make & Model"), "cv_units", "cv_unit_price",
            _it("cv_request", "Vehicle Type (New / Used)",
                options=[("New", S.CV_REQ[0]), ("Used - Sale Purchase", sale), ("Used - Refinance", refi),
                         ("Used - Balance Transfer", bt), ("Used - Top-up", bt)]),
            "cv_category", _it("veh_type", "Vehicle Body / Use"), "fuel_type", "loan_amount", "tenure_months",
            "veh_use"]),
        _sec("used", "Used vehicle details", [
            _it("mfg_year", "Manufacturing Year"), _it("valuation", "Estimated Valuation"), "cv_owner_serial",
            _it("seller_price", when={"key": "cv_request", "eq": sale}),
            _it("reg_date", when={"key": "cv_request", "eq": sale}),
            _it("km_run", "Kilometres Run", {"key": "cv_request", "eq": sale}),
            _it("car_issues", "Accident / Repair History", {"key": "cv_request", "eq": sale}),
            _it("veh_docs_current", when={"key": "cv_request", "eq": sale}),
            _it("seller_noc_pending", when={"key": "cv_request", "eq": sale}),
            _it("rc_owner", "RC Owner", {"key": "cv_request", "eq": refi}),
            _it("closure_proof", when={"key": "cv_request", "eq": refi})],
            when={"key": "cv_request", "in": USED}),
        _sec("bt", "BT / Top-up details", [
            _it("refi_lender", "Existing Lender Name"), _it("bt_outstanding", "Outstanding Amount"),
            _it("bt_emis_paid", "EMI Paid (months)"), _it("topup_amount", "Top-up Required"),
            _it("topup_purpose", when={"key": "topup_amount", "gt": 0}), "bt_closure", "bt_roi",
            _it("refi_emi", "EMI"), "bt_tenure_left"],
            when={"key": "cv_request", "in": [refi, bt]}),
        _sec("fleet", "Existing fleet details", [
            _it("existing_vehicle_loans", "Fleet List (one line per vehicle: make & model, financier, New / Used, "
                                          "manufacturing year, loan amount, EMIs paid, EMIs remaining, serial no.)"),
            "cv_last_purchase", _it("cv_fleet_excel", when={"key": "fleet_total", "gt": 10})],
            when={"key": "fleet_total", "gt": 0}),
        _credit("pd", "Partners / Directors"),
        _credit("firm", "Firm"),
    ]
    keep = ("pickup", "heavy", "tipper", "reefer", "tanker", "bus", "taxi", "new", "documents")
    out += [by_key[k] for k in keep if k in by_key]
    for s in out:
        for it in s["items"]:
            it["required"] = bool(it.get("required") or req.get(it["key"]))
    return out


def run(force: bool = False) -> dict:
    qt.init_db()
    made = add_questions()
    t = qt_admin.template(CATEGORY)
    if t.get("draft") and not force:
        raise SystemExit(f"Commercial Vehicle already has a draft (v{t['draft_version']}). "
                         "Publish or discard it in the admin panel first, or run with --force to replace it.")
    current = (t.get("current") or t.get("draft"))["sections"]
    out = qt_admin.save_draft(CATEGORY, form_sections(current), ACTOR, NOTE)
    return {"questions_added": made, "draft_version": out["version"],
            "sections": [s["title"] for s in out["draft"]["sections"]]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--force", action="store_true", help="replace an existing draft")
    print(json.dumps(run(p.parse_args().force), indent=2))
