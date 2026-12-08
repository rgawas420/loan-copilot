"""Points a lender will look at closely, worked out by code from the case's answers and the indicative eligibility
(app/rag/eligibility.py). Shown before the lender list in the recommendation and given to the model as risk flags.

Nothing here is a lender rule: thresholds are the common market norms, each flag says what was found and why it
matters, and the lender's own policy decides. A figure the partner did not give produces no flag (never assumed).
"""
from typing import List, Optional

from app.rag.eligibility import emi, num
from app.rag.rules import rupees

LOW_CIBIL = 700                 # below this most lenders decline or ask for a deviation
RETIRE_SALARIED, RETIRE_SELF = 60, 65
MAX_ENQUIRIES_3M = 3
NEW_JOB_YEARS = 1


def foir_with_loan(case: dict, e: dict) -> Optional[dict]:
    """FOIR including the requested loan's EMI at the assumed rate and tenure (labelled assumptions)."""
    income, req = e.get("monthly_income_used"), e.get("requested")
    roi, years = e.get("assumed_ROI_%"), e.get("assumed_tenure_yrs")
    if not income or not req or roi is None or not years or e.get("method") != "FOIR":
        return None
    new = emi(req, roi, years)
    existing = e.get("existing_emi") or 0
    return {"new_emi": round(new), "existing_emi": round(existing), "income": round(income),
            "foir": round((new + existing) / income, 4), "usual": e.get("assumed_FOIR"), "roi": roi, "years": years}


def red_flags(case: dict, e: dict) -> List[str]:
    out = []
    yes = lambda k: case.get(k) == "Yes"
    if yes("overdue"):
        out.append("Current overdue / DPD reported: most lenders decline until it is cleared.")
    if yes("settled"):
        out.append("A settled or written-off account reported: most lenders decline; a few consider it with a "
                   "closure / NOC letter.")
    if "Do Not Know" in (case.get("overdue"), case.get("settled")):
        out.append("Overdue / settlement history not known: pull the bureau report before logging the file.")
    from app.rag.eligibility import NTC, cibil_reading
    cibil = str(case.get("cibil") or "")
    if cibil_reading(cibil)[1] == NTC:
        out.append("New to credit (no CIBIL score): lenders assess NTC profiles separately; this is not a low score.")
    elif cibil.lower().startswith("not"):
        out.append("CIBIL not checked: the match is indicative until the score is known.")
    elif num(cibil) is not None and num(cibil) < LOW_CIBIL:
        out.append(f"CIBIL {cibil} is below {LOW_CIBIL}: most lenders need {LOW_CIBIL}-750 or more.")

    f = foir_with_loan(case, e)
    if f and f["usual"] and f["foir"] > f["usual"]:
        out.append(f"FOIR with this loan is about {f['foir']:.0%} (existing EMIs {rupees(f['existing_emi'])} + new EMI "
                   f"about {rupees(f['new_emi'])} at an assumed {f['roi']:g}% for {f['years']:g} years, on income "
                   f"{rupees(f['income'])}), above the usual {f['usual']:.0%}.")
    mx, req = e.get("indicative_max_loan"), e.get("requested")
    if mx is not None and req and req > mx:
        out.append(f"Requested {rupees(req)} is more than the indicative eligibility {rupees(mx)}: reduce the amount, "
                   f"extend the tenure, add a co-applicant's income or close an existing loan.")

    salaried = case.get("profile") == "Salaried"
    if case.get("salary_mode") == "Cash":
        out.append("Salary is paid in cash: most lenders need salary credited to a bank account.")
    elif case.get("salary_mode") == "Cheque":
        out.append("Salary is paid by cheque: some lenders ask for 6 months' salary credits in the bank statement.")
    job = num(case.get("current_job_years"))
    if salaried and job is not None and job < NEW_JOB_YEARS:
        out.append(f"{job:g} years in the current job: many lenders need at least 1 year (or 6 months with total "
                   f"experience of 2 years or more).")
    age, years = num(case.get("age")), e.get("assumed_tenure_yrs")
    if age and years and case.get("profile"):
        limit = RETIRE_SALARIED if salaried else RETIRE_SELF
        if age + years > limit:
            out.append(f"Age at the end of an assumed {years:g}-year tenure would be {age + years:g}, above the usual "
                       f"{limit} for a {'salaried' if salaried else 'self-employed'} customer: the lender may cut the "
                       f"tenure, which lowers the eligible amount.")
    if net_over_gross(case):
        out.append(f"In-hand salary {rupees(num(case['net_salary']))} is more than the gross salary "
                   f"{rupees(num(case['gross_salary']))}: check the salary slip.")
    if yes("existing_pl"):
        out.append("An existing personal loan is running" + (f" (outstanding {case['pl_outstanding']})"
                   if case.get("pl_outstanding") else "") + ": some lenders limit the number of unsecured loans.")
    enq = num(case.get("enquiries_3m"))
    if enq is not None and enq > MAX_ENQUIRIES_3M:
        out.append(f"{enq:g} loan enquiries in the last 3 months: lenders read many enquiries as credit hunger.")
    if yes("bounce_overdue"):
        out.append("EMI / cheque bounces reported: lenders check the last 6-12 months' bank statements.")
    out += _checklist_flags(case)
    from app.rag import business_figures          # the four business loans (NEW_LOAN_TYPES=on; else nothing)
    out += business_figures.red_flags(case)
    return out


MAX_ENQUIRIES_6M, MAX_DPD, MIN_SALARY_CREDITS = 6, 30, 3


def _checklist_flags(case: dict) -> List[str]:
    """Flags for the 21-point checklist answers (app/rag/checklist_flow.py). "Do Not Know" is never read as a number."""
    out = []
    count = lambda k: None if str(case.get(k) or "") == "Do Not Know" else num(case.get(k))
    overdues, dpd, enq = count("overdue_6m"), count("max_dpd_6m"), count("enquiries_6m")
    if overdues:
        out.append(f"{overdues:g} overdue or bounced payment{'' if overdues == 1 else 's'} in the last 6 months: most "
                   "lenders want none, or a few of under 30 days.")
    if dpd is not None and dpd > MAX_DPD:
        out.append(f"Highest DPD {dpd:g} days in the last 6 months: above {MAX_DPD} days most lenders decline or ask "
                   "for a deviation.")
    if enq is not None and enq > MAX_ENQUIRIES_6M:
        out.append(f"{enq:g} loan enquiries in the last 6 months: lenders read many enquiries as credit hunger.")
    if "Do Not Know" in (case.get("overdue_6m"), case.get("max_dpd_6m"), case.get("enquiries_6m")):
        out.append("Credit report details for the last 6 months are not known: pull the bureau report before "
                   "logging the file.")
    credits = count("salary_credits")
    if case.get("profile") == "Salaried" and credits is not None and credits < MIN_SALARY_CREDITS:
        out.append(f"{credits:g} month{'' if credits == 1 else 's'} of salary credits: many lenders need "
                   f"{MIN_SALARY_CREDITS} or more.")
    return out


def net_over_gross(case: dict) -> bool:
    net, gross = num(case.get("net_salary")), num(case.get("gross_salary"))
    return bool(net and gross and net > gross)
