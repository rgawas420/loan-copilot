"""Stage 4 of the four business loan types (NEW_LOAN_TYPES_PROMPT.md): the result carries the code's figures, the
RM lists and the knowledge base are read under the names they use for these loans, lender facts can be filed for
the new types, the documents list and the 21-point checklist know them, and New Chat routes "msme" to MSME Loan.
With NEW_LOAN_TYPES off, every one of these is as before."""
from types import SimpleNamespace

import pytest

import app.rag.bankers as bankers
from app.core.config import get_settings
from app.rag import business_intake as bi
from app.rag import checklist, retrieval, workflow
from app.rag.policies import Program
from app.services import doc_checklist, fact_programs
from tests.test_business_intake import walk


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")


# ------------------------------------------------------------------ RM lists
def _banker(strong):
    return bankers.Banker(lender="Test Bank", name="Test Banker", phone="9876500011", match="Strong" if strong else "Good",
                          path="rm.xlsx", title="RM list", recency=202611, priority=1)


@pytest.fixture
def directory(monkeypatch):
    """The RM lists: 'Term Loan' has a banker listed for it; every product also returns one listed with no type."""
    asked = []

    def fake(product, city, lenders=None, exclude=None, top=bankers.TOP):
        asked.append(product)
        return bankers.Match(loan_type=product, city=city, products=[product],
                             top=[_banker(product == "Term Loan")])
    monkeypatch.setattr(bankers, "_find", fake)
    return asked


def test_rm_lists_are_tried_under_their_own_names_closest_first(on, directory):
    m = bankers.find("MSME Loan", "Pune")
    assert directory == ["MSME", "Business Loan", "Working Capital", "Term Loan"]
    assert m.loan_type == "MSME Loan" and m.listed_as == "Term Loan"
    text = bankers.answer(m)
    assert "no separate MSME Loan column" in text and "**Term Loan**" in text and "Test Banker" in text


def test_with_no_banker_listed_for_any_product_the_first_search_is_kept_and_says_so(on, monkeypatch):
    monkeypatch.setattr(bankers, "_find", lambda p, c, *a, **k: bankers.Match(loan_type=p, city=c, top=[_banker(False)]))
    m = bankers.find("Medical Equipment Loan", "Pune")
    assert m.listed_as == "Medical Equipment Loans" and "listed without a loan type" in bankers.answer(m)


def test_off_the_rm_search_is_unchanged(directory):
    m = bankers.find("Machinery Loan", "Pune")
    assert directory == ["Machinery Loan"] and m.listed_as == "" and "column" not in bankers.answer(m)


# ------------------------------------------------------------------ knowledge base
def _capture(monkeypatch):
    from app.rag import vectorstore as v
    seen = []
    monkeypatch.setattr(v, "get_vectorstore", lambda: None)
    monkeypatch.setattr(v, "is_pinecone", lambda: False)
    monkeypatch.setattr(v, "dict_filters", lambda: True)
    monkeypatch.setattr(v, "_scored", lambda vs, q, k, f: seen.append(f) or [])
    return seen


def test_the_knowledge_base_reads_the_related_loan_types(on, monkeypatch):
    seen = _capture(monkeypatch)
    retrieval.vector_hits("collateral free limit", 6, "MSME Loan")
    assert seen[1] == {"loan_type": {"$in": ["MSME Loan", "Business Loan", "Working Capital", "Machinery Loan",
                                            "Unknown"]}}


def test_off_the_knowledge_base_filter_is_unchanged(monkeypatch):
    seen = _capture(monkeypatch)
    retrieval.vector_hits("collateral free limit", 6, "Business Loan")
    assert seen[1] == {"loan_type": {"$in": ["Business Loan", "Unknown"]}}


# ------------------------------------------------------------------ New Chat routing
@pytest.mark.parametrize("q,off,on_", [
    ("msme loan rm list in Pune", ["Business Loan"], ["MSME Loan"]),
    ("udyam micro unit rm in Pune", [], ["MSME Loan"]),
    ("RM for MRI machine loan in Pune", ["Machinery Loan"], ["Medical Equipment Loan"]),
    ("home loan rm in Pune", ["Home Loan"], ["Home Loan"]),
])
def test_the_planner_routes_the_product(monkeypatch, q, off, on_):
    assert retrieval.understand(q, [], None, use_llm=False).products == off
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")
    assert retrieval.understand(q, [], None, use_llm=False).products == on_


def test_a_follow_up_in_an_msme_case_searches_msme(on):
    plan = retrieval.understand("provide rm list", [], "MSME Loan", use_llm=False, case={"loan_type": "MSME Loan"})
    assert plan.products == ["MSME Loan"]


# ------------------------------------------------------------------ lender facts
def _fact(fact, value, product="MSME Loan"):
    return {"lender": "Test Bank", "product": product, "fact": fact, "value": value, "customer_category": "",
            "effective_from": "2026-01-01"}


def test_facts_for_a_new_type_build_a_program_only_when_on(monkeypatch):
    facts = [_fact("min_cibil", "700"), _fact("foir", "60%"), _fact("ltv", "70%")]   # CIBIL + two more: the rule
    programs, report = fact_programs.build(facts, set())
    assert programs == [] and any("not a questionnaire loan type" in r for r in report)
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")
    programs, _ = fact_programs.build(facts, set())
    p = Program(**programs[0])
    assert p.loan_type == "MSME Loan" and p.min_cibil == 700


# ------------------------------------------------------------------ documents
def _docs(case):
    return [x for v in doc_checklist.for_case(case).values() for x in v]


def test_documents_follow_the_intake_answers(on):
    doc_checklist.init_db()
    refi = _docs({"loan_type": "Machinery Loan", "profile": bi.BUSINESS, "mach_request": "Refinance of owned machine"})
    new = _docs({"loan_type": "Machinery Loan", "profile": bi.BUSINESS, "mach_request": "New machine"})
    assert any("Purchase invoice, payment proof" in d for d in refi) and not any("Purchase invoice, payment" in d for d in new)
    msme = _docs({"loan_type": "MSME Loan", "profile": bi.BUSINESS, "msme_facility": "CC or OD",
                  "constitution": "Private Limited"})
    assert "Udyam registration certificate" in msme and any("debtor ageing" in d for d in msme)
    assert not any("Quotations of the assets" in d for d in msme)
    assert any(d.startswith("MOA, AOA") for d in msme)                # "Private Limited" matches the "Pvt Ltd" line
    pf = _docs({"loan_type": "Project Finance", "profile": bi.BUSINESS})
    assert any("Detailed project report" in d for d in pf)
    hl = _docs({"loan_type": "Home Loan", "profile": "Salaried", "hl_purpose": "Resale"})
    assert not any("Udyam registration certificate" == d or "DPR" in d for d in hl)


# ------------------------------------------------------------------ the result
def test_the_result_carries_the_figures_and_flags(on):
    case, _, _ = walk("MSME Loan", {"ccod_util_pct": "95"})
    out = workflow._finish({"status": "More Information Required", "evidence_source": "none",
                            "message": "No lender policy"}, case)
    b = out["business_figures"]
    labels = {r["label"]: r["value"] for r in b["rows"]}
    assert labels["CGTMSE screen"] == "Looks eligible to be screened" and labels["Drawing power"] == "₹46,25,000"
    assert all(r["how"] for r in b["rows"]) and any("illustrative" in a for a in b["assumptions"])
    assert any("CC/OD used 95%" in f for f in out["red_flags"])


def test_off_the_result_has_no_business_figures():
    out = workflow._finish({"status": "More Information Required", "evidence_source": "none"},
                           {"loan_type": "Machinery Loan", "profile": bi.BUSINESS, "machine": "Test"})
    assert "business_figures" not in out


# ------------------------------------------------------------------ the 21-point checklist
def test_checklist_applies_asset_and_facility_checkpoints(on):
    by_id = {c.id: c for c in checklist.CHECKPOINTS}
    med = {"loan_type": "Medical Equipment Loan", "profile": bi.PROFESSIONAL}
    msme = {"loan_type": "MSME Loan", "profile": bi.BUSINESS}
    assert by_id[19].applies(med) and by_id[17].applies(med) and not by_id[9].applies(med)
    assert by_id[9].applies(msme) and by_id[16].applies(msme) and not by_id[19].applies(msme)
    assert by_id[9].applies({"loan_type": "Project Finance"}) and by_id[19].applies({"loan_type": "Project Finance"})


def test_typed_customer_reader_routes_the_type(on, monkeypatch):
    from app.rag import profile
    from app.rag.profile import ExtractedProfile
    seen = {}

    def fake(llm, schema, prompt):
        seen["prompt"] = prompt
        return ExtractedProfile(loan_type="Business Loan", loan_amount="40 lakh")
    monkeypatch.setattr("app.rag.llm.get_llm", lambda *_: object())
    monkeypatch.setattr("app.rag.llm.structured", fake)
    p = profile.extract("MSME customer, udyam micro, needs 40 lakh CC")
    assert p.loan_type == "MSME Loan" and "MSME Loan" in seen["prompt"] and "Udyam" in seen["prompt"]
