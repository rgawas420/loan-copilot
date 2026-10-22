"""Income and loan documents in Document Chat (ITR, Form 16, salary slips, sanction letters): what the model reads
is checked against the document, and the checks and summary are computed by the app. Every expected figure is
worked out by hand below."""
import pytest

from app.rag import doc_memory, income_docs as inc


def _e(kind, where, values, **meta):
    return {"kind": kind, "where": where, "values": values, **meta}


ITR_24 = _e("ITR", "Page 1", {"salary": "9,60,000.00", "other_sources": "40,000.00", "gross_total_income": "10,00,000.00",
                               "deductions": "1,50,000.00", "total_income": "8,50,000.00", "tax_payable": "70,200.00",
                               "taxes_paid": "60,000.00 + 10,200.00"},
            form="ITR-1", assessment_year="2024-25", name="RAVI KUMAR", filed="28/07/2024")
ITR_23 = _e("ITR", "Page 2", {"salary": "8,40,000.00", "other_sources": "20,000.00", "gross_total_income": "8,60,000.00",
                               "deductions": "1,50,000.00", "total_income": "7,10,000.00"},
            form="ITR-1", assessment_year="2023-24", name="RAVI KUMAR")
F16 = _e("Form 16", "Page 3", {"gross_salary": "10,10,000.00", "standard_deduction": "50,000.00",
                                "professional_tax": "2,500.00", "salary_income": "9,57,500.00", "tds": "60,000.00"},
         financial_year="2023-24", party="ACME SOFTWARE PVT LTD")
SLIPS = [_e("salary slip", f"Page {4 + i}", {"gross_earnings": g, "total_deductions": d, "net_pay": n},
            month=m, party="ACME SOFTWARE PVT LTD")
         for i, (m, g, d, n) in enumerate([("January 2026", "90,000.00", "12,000.00", "78,000.00"),
                                           ("February 2026", "90,000.00", "12,000.00", "78,000.00"),
                                           ("March 2026", "1,10,000.00", "15,000.00", "95,000.00")])]
HOME = _e("sanction letter", "Page 7", {"loan_amount": "30,00,000", "rate": "8.75", "tenure": "20 years", "emi": "26,511"},
          party="HDFC Bank", loan_type="Home Loan", date="12/01/2025")
ALL = [ITR_24, ITR_23, F16, *SLIPS, HOME]


def _text(entries):
    """A document that prints every figure of the entries (and the tenure's number), one page each."""
    pages = []
    for i, e in enumerate(entries, 1):
        figs = " ".join(p.split()[0] for v in e["values"].values() for p in v.split(" + "))
        pages.append(f"Page {i}\n{e['kind']} assessment year gross total income income tax return net pay earnings "
                     f"deductions rate of interest tenure EMI sanction letter\n{figs}\n")
    return "".join(pages)


def _read(entries, name="docs.pdf", text=None):
    return inc.read_text(text or _text(entries), name, read=lambda t: {"entries": [dict(e) for e in entries]})


def _an(entries=ALL, readings=None):
    docs, notes = inc.combine(readings or [_read(entries)])
    return inc.analyse(docs, notes)


def _check(a, what, doc=""):
    return next(r for d, c, r in a.checks if what in c and doc in d)


def test_figures_are_read_checked_and_periods_named():
    docs, notes = _read(ALL)
    assert notes == []
    itr = next(d for d in docs if d.kind == "ITR" and "2024-25" in d.period)
    assert itr.period == "AY 2024-25 (FY 2023-24)" and itr.form == "ITR-1"
    assert itr.get("taxes_paid") == 70200.0                              # 60,000 + 10,200, added by the app
    assert itr.values["gross_total_income"].where == "docs.pdf · Page 1"
    f16 = next(d for d in docs if d.kind == "Form 16")
    assert f16.period == "FY 2023-24"
    slip = next(d for d in docs if d.kind == "salary slip")
    assert slip.period == "Jan 2026" and slip.sort == (2026, 1)
    home = next(d for d in docs if d.kind == "sanction letter")
    assert home.get("tenure") == 240.0 and home.get("rate") == 8.75     # 20 years = 240 months


def test_a_figure_not_in_the_document_is_dropped_and_reported():
    bad = _e("ITR", "Page 1", {"gross_total_income": "10,00,000.00", "total_income": "9,99,999.00"},
             form="ITR-1", assessment_year="2024-25")
    text = "Page 1\nITR assessment year gross total income total income\n10,00,000.00\n"
    docs, notes = _read([bad], text=text)
    assert docs[0].get("total_income") is None and docs[0].cell("total_income") == "not shown"
    assert any("9,99,999.00 was not found in the document" in n for n in notes)


def test_a_document_without_a_readable_year_is_not_used():
    docs, notes = _read([_e("ITR", "Page 1", {"gross_total_income": "10,00,000.00"}, form="ITR-1")])
    assert docs == [] and "year or month could not be read" in notes[0]


def test_the_checks_are_computed_by_the_app():
    a = _an()
    # ITR AY 2024-25: 9,60,000 + 40,000 = 10,00,000; 10,00,000 − 1,50,000 = 8,50,000
    assert _check(a, "heads add up", "2024-25").startswith("yes (₹10,00,000")
    assert _check(a, "Total income = gross", "2024-25").startswith("yes (₹8,50,000")
    assert _check(a, "heads add up", "2023-24").startswith("yes (₹8,60,000")      # 8,40,000 + 20,000
    # Form 16: 10,10,000 − (50,000 + 2,500) = 9,57,500
    assert _check(a, "Income from salary = gross salary").startswith("yes (₹9,57,500")
    # Form 16 9,57,500 against ITR 9,60,000: ₹2,500, within 1% of 9,60,000 (₹9,600)
    assert _check(a, "Form 16 income from salary against the ITR") == "agree"
    # slips: 90,000 − 12,000 = 78,000
    assert _check(a, "Gross earnings − total deductions") == "yes"
    # 30,00,000 at 8.75% for 240 months: EMI ₹26,511
    assert _check(a, "Printed EMI against the EMI formula") == "matches (₹26,511)"
    assert a.concerns == []


def test_differences_become_points_to_check_never_findings():
    itr = _e("ITR", "Page 1", {"salary": "9,00,000.00", "gross_total_income": "10,00,000.00",
                                "deductions": "1,50,000.00", "total_income": "8,00,000.00"},
             form="ITR-2", assessment_year="2024-25")
    loan = _e("sanction letter", "Page 2", {"loan_amount": "30,00,000", "rate": "8.75", "tenure": "240 months",
                                            "emi": "29,000"}, party="SBI", loan_type="Home Loan")
    f16 = _e("Form 16", "Page 3", {"gross_salary": "8,00,000.00", "salary_income": "7,50,000.00"},
             assessment_year="2024-25", party="ACME")
    a = _an([itr, loan, f16])
    assert _check(a, "heads add up").startswith("no: heads ₹9,00,000, printed ₹10,00,000")
    assert _check(a, "Total income = gross").startswith("no: ₹10,00,000 − ₹1,50,000 = ₹8,50,000, printed ₹8,00,000")
    assert _check(a, "Printed EMI").startswith("differs: formula ₹26,511, printed ₹29,000")
    assert _check(a, "Form 16 income from salary against the ITR").startswith("differ: Form 16 ₹7,50,000, ITR ₹9,00,000")
    # and Form 16's own: 8,00,000 with no deductions shown is not the 7,50,000 printed
    assert _check(a, "Income from salary = gross salary").startswith("no: ₹8,00,000 − ₹0 = ₹8,00,000, printed ₹7,50,000")
    assert len(a.concerns) == 5 and not any(w in " ".join(a.concerns).lower() for w in ("fraud", "misstat"))


def test_the_summary_is_calculated_and_says_how():
    rows = {r[0]: r for r in _an().summary}
    assert rows["Gross total income, AY 2024-25 (FY 2023-24)"][1] == "₹10,00,000"
    assert rows["Average monthly gross income, AY 2024-25 (FY 2023-24)"][1:3] == ("₹83,333", "gross total income ÷ 12 (calculated)")
    assert rows["Gross total income growth"][1] == "+16.3%"           # (10,00,000 − 8,60,000) ÷ 8,60,000
    assert rows["Net monthly salary, latest slip"][1] == "₹95,000"
    assert rows["Net monthly salary, average of 3 slips"][1] == "₹83,667"   # (78,000 + 78,000 + 95,000) ÷ 3
    assert rows["Average monthly gross salary, FY 2023-24"][1] == "₹84,167"  # 10,10,000 ÷ 12
    assert rows["EMIs of the sanctioned loans"][1] == "₹26,511"
    assert "not proof the loan was disbursed" in rows["EMIs of the sanctioned loans"][2]


def test_missing_items_are_not_shown_never_zero():
    a = _an([_e("salary slip", "Page 1", {"net_pay": "50,000.00"}, month="April 2026", party="X")])
    title, body = a.section()
    assert "| Apr 2026 | X | not shown | not shown | ₹50,000 |" in body
    assert not [c for c in a.checks if "Gross earnings" in c[1]]       # nothing to check without the gross


def test_the_same_document_twice_is_counted_once_or_its_conflict_left_out():
    same = _an(readings=[_read([ITR_24], "a.pdf"), _read([ITR_24], "b.pdf")])
    assert len(same.of("ITR")) == 1 and any("the figures agree" in n for n in same.notes)
    other = dict(ITR_24, values={**ITR_24["values"], "total_income": "8,60,000.00"})
    diff = _an(readings=[_read([ITR_24], "a.pdf"), _read([other], "b.pdf")])
    d = diff.of("ITR")[0]
    assert d.get("total_income") is None and d.cell("total_income") == "conflict"
    assert any("Total income" in n and "not used" in n for n in diff.notes)


def test_facts_for_calculations():
    fs = {k: (v, unit, status) for k, _, v, unit, _, _, status in inc.facts(_an())}
    assert fs["itr.gross_total_income:AY 2024-25 (FY 2023-24)"][:2] == (1000000.0, "₹ per year")
    assert fs["form16.salary_income:FY 2023-24"][0] == 957500.0
    assert fs["slip.net_pay_latest"][:2] == (95000.0, "₹ per month")
    assert fs["slip.net_pay_by_month"][0] == {"2026-01": 78000.0, "2026-02": 78000.0, "2026-03": 95000.0}
    assert fs["sanction.emi:HDFC Bank"][0] == 26511.0 and "not proof of disbursement" in fs["sanction.emi:HDFC Bank"][2]
    assert fs["sanction.tenure:HDFC Bank"][:2] == (240.0, "months")


def test_which_files_are_income_documents():
    assert set(inc.kinds_in("FORM NO. 16 [See rule 31(1)(a)] Certificate under section 203 TAN of the deductor "
                            "Income chargeable under the head Salaries")) == {"Form 16"}
    assert inc.kinds_in("Indian Income Tax Return Acknowledgement ITR-1 Assessment Year 2024-25 Gross Total Income "
                        "Total Income") == ["ITR"]
    assert inc.kinds_in("Payslip for March 2026 Earnings Basic Deductions Net Pay") == ["salary slip"]
    assert inc.kinds_in("Sanction letter. Rate of interest 8.75% Tenure 240 months EMI ₹26,511") == ["sanction letter"]
    assert inc.kinds_in("Balance sheet as at 31 March 2025, share capital, reserves") == []


def test_a_lender_policy_is_not_a_sanction_letter():
    """A policy speaks of rates, tenures, fees and applicants too (Document Chat's policy tests caught this)."""
    from tests.test_doc_policy import POLICY, POLICY_B
    assert inc.kinds_in(POLICY.decode()) == [] and inc.kinds_in(POLICY_B.decode()) == []


def test_a_reading_is_filed_under_its_file_and_forgotten_with_it(monkeypatch):
    from app.rag import doc_calc, doc_chat_search
    monkeypatch.setattr(doc_chat_search, "full_text", lambda f: _text(ALL))
    from app.rag import gst
    monkeypatch.setattr(gst, "_ocr_pages", lambda f: set())
    calls = []
    monkeypatch.setattr(inc, "_model_read", lambda t: calls.append(1) or {"entries": [dict(e) for e in ALL]})
    f = {"id": "f-income-1", "name": "docs.pdf", "extractor_version": 1}
    a = inc.analyse_files([f], use_llm=True)
    assert len(a.docs) == 7 and inc.analyse_files([f], use_llm=True) is not None and len(calls) == 1   # read once
    assert doc_memory.held("f-income-1") >= 1
    doc_memory.forget(["f-income-1"])
    assert not [k for k in doc_calc._analyses if k[1] == "f-income-1"]


@pytest.mark.parametrize("q", ["what is the taxable income in the ITR", "net pay from the salary slips",
                               "list existing loan EMIs", "do a credit appraisal from all documents"])
def test_income_questions(q):
    assert inc.wanted(q)
