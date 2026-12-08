"""Approved values across lenders (Phase 6, app/services/fact_search.py): a question naming no lender gets every
lender's approved value, ranked by the app; the loan case's figures drop values for other customers, mark which
lenders the customer meets and give the EMI at each rate. Deterministic: no model."""
from types import SimpleNamespace

import pytest

import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.services import fact_search as fs, policy_facts

CSV = """lender,product,fact,value,customer_category,source,source_url,source_type,amount_min,amount_max
HDFC Bank,Home Loan,roi,8.75% - 9.65%,,HDFC rates,https://www.hdfcbank.com/hl,lender_official,,
ICICI Bank,Home Loan,roi,8.50%,,ICICI rate sheet.pdf,,,,
Axis Bank,Home Loan,roi,9.10%,Self-Employed,Axis rate sheet.pdf,,,,
Kotak Bank,Home Loan,roi,8.40%,,Kotak rates,,,,30 lakh
Bajaj Housing,Home Loan,roi,see rate card,,Bajaj sheet.pdf,,,,
HDFC Bank,Home Loan,min_cibil,750,,HDFC policy.pdf,,,,
ICICI Bank,Home Loan,min_cibil,700,,ICICI policy.pdf,,,,
Axis Bank,Home Loan,min_cibil,650,,Axis policy.pdf,,,,
HDFC Bank,Home Loan,ltv,80%,,HDFC policy.pdf,,,,
ICICI Bank,Home Loan,ltv,90%,,ICICI policy.pdf,,,,
Reserve Bank of India,Home Loan,ltv,80%,,RBI circular,https://rbi.org.in/ltv,regulator,3000001,7500000
SBI,LAP,roi,9.20%,,SBI LAP.pdf,,,,
"""


@pytest.fixture(autouse=True)
def facts():
    policy_facts.import_csv(CSV)
    policy_facts.approve([f["fact_id"] for f in policy_facts.listing("pending")])
    yield
    policy_facts.delete([f["fact_id"] for f in policy_facts.listing()])


def _plan(question, metrics, product="Home Loan", **case):
    return SimpleNamespace(question=question, metrics=metrics, products=[product] if product else [], banks=[],
                           loan_type=None, case=case)


def _lines(doc, label):
    return [ln for ln in doc.page_content.splitlines() if f"{label}:" in ln and ln.startswith("Lender:")]


def _order(doc, label):
    return [ln.split(" | ")[0].removeprefix("Lender: ") for ln in _lines(doc, label)]


def test_lowest_rate_first_and_values_that_cannot_be_read_last():
    doc = fs.across_lenders(_plan("Which bank has the lowest home loan ROI?", ["roi"]), {})
    assert _order(doc, "Rate of interest") == ["Kotak Mahindra Bank", "ICICI Bank", "HDFC Bank", "Axis Bank", "Bajaj Housing Finance"]
    assert "RANKED BY THE APP" in doc.page_content and "SBI" not in doc.page_content     # another product
    assert "Rank: 1" in _lines(doc, "Rate of interest")[0]


def test_the_customers_case_drops_other_customers_values_and_gives_the_emi():
    figures = {"employment": "Salaried", "loan_amount": "50 lakh", "tenure": "20 years"}
    doc = fs.across_lenders(_plan("lowest home loan ROI", ["roi"]), figures)
    order = _order(doc, "Rate of interest")
    assert "Axis Bank" not in order                                   # a self-employed rate
    assert "Kotak Mahindra Bank" not in order                                  # a rate for loans up to 30 lakh
    icici = next(ln for ln in _lines(doc, "Rate of interest") if ln.startswith("Lender: ICICI"))
    assert "EMI (app's calculation) for ₹50,00,000 over 20 years: ₹43,391 at 8.5%" in icici
    hdfc = next(ln for ln in _lines(doc, "Rate of interest") if ln.startswith("Lender: HDFC"))
    assert "at 8.75% to" in hdfc and "at 9.65%" in hdfc                # a range: EMI at both ends
    assert "Customer's figures used" in doc.page_content


def test_a_cibil_in_the_question_puts_the_lenders_it_meets_first():
    doc = fs.across_lenders(_plan("Home loan lenders accepting CIBIL 700?", ["cibil"]), {})
    lines = _lines(doc, "Minimum CIBIL")
    assert _order(doc, "Minimum CIBIL") == ["Axis Bank", "ICICI Bank", "HDFC Bank"]
    assert "Customer meets (CIBIL 700 vs minimum 650)" in lines[0]
    assert "Customer does not meet (CIBIL 700 vs minimum 750)" in lines[2]


def test_highest_ltv_first_and_the_regulators_ceiling_apart():
    doc = fs.across_lenders(_plan("max LTV for home loan", ["ltv"]), {})
    assert _order(doc, "Maximum LTV")[:2] == ["ICICI Bank", "HDFC Bank"]
    rbi = next(ln for ln in _lines(doc, "Maximum LTV") if "Reserve Bank" in ln)
    assert "Regulator's ceiling for every lender" in rbi and "Rank:" not in rbi


def test_no_loan_type_or_no_criterion_gives_nothing():
    assert fs.across_lenders(_plan("lowest ROI?", ["roi"], product=""), {}) is None
    assert fs.across_lenders(_plan("home loan banks?", []), {}) is None


def test_a_chat_question_naming_no_lender_gets_the_ranked_values(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda *a, **k: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda *a, **k: [])
    prep = chat.Prepared("kb", "Which bank has the lowest home loan ROI?", {}, {}, None, [], [], "", use_llm=False)
    assert prep.facts is not None and "ACROSS LENDERS: Home Loan" in prep.context
    assert prep.context.index("Lender: Kotak Mahindra Bank") < prep.context.index("Lender: HDFC Bank")
