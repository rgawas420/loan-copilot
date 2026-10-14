"""Sections E (commercial details) and F (documents) of a recommendation: built from approved data only, a slab
payout is never resolved by guessing, net revenue waits for sharing terms, and the checklist follows the case."""
import uuid

import pytest
from fastapi.testclient import TestClient

import app.rag.case_sections as cs
from app.main import app                                    # creates the tables
from app.rag import lender_eligibility
from app.services import accounts, commercial, doc_checklist, policy_facts

SALARIED_HL = {"loan_type": "Home Loan", "profile": "Salaried", "hl_purpose": "New Purchase", "loan_amount": 5000000}


@pytest.fixture
def no_terms():
    commercial.update_terms({k: None for k in commercial.TERMS})
    yield
    commercial.update_terms({k: None for k in commercial.TERMS})


def _facts(monkeypatch, rows):
    monkeypatch.setattr(policy_facts, "current", lambda lenders, facts, product="": [
        {"product": "Home Loan", "customer_category": "", "effective_from": "2026-07-01", "source": "Slab Book.xlsx",
         "page": "Sheet: HL", **r} for r in rows if r.get("fact", "payout") in facts])


def test_flat_and_slab_payouts():
    assert cs.flat_payout("0.65%") == 0.0065
    assert cs.flat_payout("0.65 % on disbursal (0.65%)") == 0.0065
    assert cs.flat_payout("Up to 1 crore - 3.25% 1-2 crore - 3.50%") is None
    assert cs.flat_payout("as per grid") is None


def test_flat_payout_with_terms_gives_net_revenue(monkeypatch, no_terms):
    _facts(monkeypatch, [{"value": "0.65%"}])
    commercial.update_terms({"aggregator_share_pct": 90})
    c = cs.commercial({"top_lender": "HDFC Bank"}, SALARIED_HL)
    assert c["payout_rows"][0]["value"] == "0.65%" and c["payout_rows"][0]["source"] == "Slab Book.xlsx"
    by = {n["channel"]: n for n in c["net_revenue"]}
    assert by["aggregator"]["value"] == 29250 and by["aggregator"]["status"] == "Computed"
    assert by["in-house"]["status"] == "Unverified"                     # its share is not set: never assumed


def test_slab_payout_is_shown_not_resolved(monkeypatch, no_terms):
    _facts(monkeypatch, [{"value": "Up to 1 crore - 3.25% 1-2 crore - 3.50%"}])
    c = cs.commercial({"top_lender": "HDFC Bank"}, SALARIED_HL)
    assert c["net_revenue"] == [] and "slab" in c["note"] and c["payout_rows"]


def test_no_payout_says_so(monkeypatch, no_terms):
    _facts(monkeypatch, [])
    c = cs.commercial({"top_lender": "HDFC Bank"}, SALARIED_HL)
    assert c["payout_rows"] == [] and "No approved payout" in c["note"]


def test_checklist_follows_the_case():
    hl = doc_checklist.for_case(SALARIED_HL)
    items = [x for v in hl.values() for x in v]
    assert "Salary slips for the last 3 months" in items and "Agreement for sale or allotment letter" in items
    assert not any("ITR" in x for x in items) and not any("foreclosure" in x for x in items)
    bt = [x for v in doc_checklist.for_case({**SALARIED_HL, "hl_purpose": "Balance Transfer"}).values() for x in v]
    assert any("foreclosure" in x for x in bt) and "Agreement for sale or allotment letter" not in bt
    company = [x for v in doc_checklist.for_case({"loan_type": "Business Loan", "profile": "Self-Employed Business",
                                                  "constitution": "Pvt Ltd"}).values() for x in v]
    assert any("MOA" in x for x in company) and any("GST returns" in x for x in company)
    assert not any("Partnership deed" in x for x in company)


def test_checklist_lines_are_editable():
    line = doc_checklist.save({"grp": "KYC", "item": "Test-only document", "loan_types": "Home Loan, LAP"})
    assert line["loan_types"] == ["Home Loan", "LAP"]
    assert "Test-only document" in doc_checklist.for_case(SALARIED_HL)["KYC"]
    doc_checklist.save({**line, "active": False}, line["id"])
    assert "Test-only document" not in doc_checklist.for_case(SALARIED_HL)["KYC"]
    assert doc_checklist.remove(line["id"])
    with pytest.raises(doc_checklist.ChecklistError):
        doc_checklist.save({"grp": "", "item": "x"})


def test_lender_documents_come_from_approved_facts(monkeypatch):
    _facts(monkeypatch, [{"fact": "documents", "value": "Last 2 years ITR with CA seal"}])
    d = cs.documents({"top_lender": "HDFC Bank"}, SALARIED_HL)
    assert d["lender_specific"][0]["value"] == "Last 2 years ITR with CA seal" and d["standard"]["KYC"]


def test_add_skips_cases_still_missing_information(monkeypatch, no_terms):
    _facts(monkeypatch, [])
    assert "documents" not in cs.add({"status": "More Information Required"}, SALARIED_HL)
    out = cs.add({"status": "Strong Match", "top_lender": "HDFC Bank"}, SALARIED_HL)
    assert out["commercial"]["lender"] == "HDFC Bank" and out["documents"]["standard"]
    no_lender = cs.add({"status": "Not Suitable", "top_lender": None}, SALARIED_HL)
    assert "commercial" not in no_lender and no_lender["documents"]["standard"]


def test_recommendation_carries_the_sections(monkeypatch):
    import app.rag.workflow as wf
    monkeypatch.setattr(wf, "build_graph", lambda: type("G", (), {
        "invoke": lambda self, s: {**s, "result": {"status": "Not Suitable", "top_lender": None}, "trace": ["t"]}})())
    out = wf.run_recommendation(SALARIED_HL)
    assert out["documents"]["standard"]["KYC"] and out["trace"] == ["t"]


def test_lender_eligibility_uses_the_new_labels():
    assert lender_eligibility.LABELS[lender_eligibility.ELIGIBLE].startswith("Policy Match")
    assert lender_eligibility.LABELS[lender_eligibility.NO_POLICY].startswith("Unverified")


def test_checklist_admin_api():
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"docs-{uuid.uuid4().hex[:8]}@example.com", "name": "Docs",
                                           "password": "correct-horse"}).json()["user"]
    accounts.update_user(u["id"], -1, role="admin")
    got = c.get("/api/admin/kb/checklist").json()
    assert got["lines"] and "Home Loan" in got["loan_types"]
    new = c.post("/api/admin/kb/checklist", json={"grp": "KYC", "item": "API test document"}).json()["line"]
    assert c.put(f"/api/admin/kb/checklist/{new['id']}", json={"grp": "KYC", "item": "Renamed"}).json()["line"]["item"] == "Renamed"
    assert c.post("/api/admin/kb/checklist", json={"grp": "", "item": "x"}).status_code == 422
    assert c.delete(f"/api/admin/kb/checklist/{new['id']}").json()["ok"]
    assert c.delete(f"/api/admin/kb/checklist/{new['id']}").status_code == 404
