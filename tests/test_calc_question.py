"""Calculation questions in chat: detection, the app computing from extracted inputs, sharing terms from admin
settings (never assumed), and the answer prompt carrying the app's table."""
import uuid

from fastapi.testclient import TestClient

import app.rag.calc_question as cq
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.main import app
from app.services import accounts, commercial


def test_detects_calculation_requests_with_figures():
    for q in ["Calculate DSCR: PAT 12 lakh, depreciation 3L, interest 4L, repayment 10L a year",
              "BT savings for 45L outstanding at 9.6% for 16 years, new rate 8.5%",
              "how much will I earn on a 50 lakh disbursal at 0.65% payout",
              "MPBF by Nayak for projected turnover 3 cr and margin 10 lakh",
              "Compare interest cost for 40 lakh: HDFC 8.6% 20 years fees 10000, SBI 8.4% 20 years fees 25000"]:
        assert cq.detect(q), q


def test_concept_questions_and_policy_questions_are_not_calculations():
    for q in ["explain DSCR", "what is drawing power?", "HDFC balance transfer policy",
              "minimum CIBIL for HDFC home loan", "Bajaj LAP RM in Pune"]:
        assert not cq.detect(q), q


def test_dscr_from_the_proposed_loan():
    i = cq.CalcInputs(calculator="dscr", pat="12 lakh", depreciation="3L", interest="4L",
                      existing_annual_repayment="2 lakh", proposed_loan_amount="50 lakh", roi="9%", tenure_years="20")
    [r] = cq.run(i)
    assert r.status == "Computed" and r.value == round(19e5 / (2e5 + 12 * 44986.3), 2)


def test_missing_figure_stays_unverified():
    [r] = cq.run(cq.CalcInputs(calculator="dscr", pat="12 lakh", interest="4L", annual_debt_service="10L"))
    assert r.status == "Unverified" and "depreciation" in r.warnings[0]


def test_tandon_shows_both_methods_unless_one_is_asked():
    i = cq.CalcInputs(calculator="mpbf_tandon", current_assets="1 cr", other_current_liabilities="40 lakh")
    assert [r.value for r in cq.run(i)] == [45e5, 35e5]
    assert [r.value for r in cq.run(i.model_copy(update={"tandon_method": "2"}))] == [35e5]


def test_percent_inputs_become_fractions():
    [r] = cq.run(cq.CalcInputs(calculator="drawing_power", stock="40L", debtors="30L", unpaid_creditors="10L",
                               stock_margin_pct="25%", debtor_margin_pct="40"))
    assert r.value == 40.5e5 and not r.assumptions


def test_net_revenue_without_terms_is_unverified_for_each_channel():
    i = cq.CalcInputs(calculator="net_revenue", loan_amount="50 lakh", payout_pct="0.65%")
    rs = cq.run(i, terms={k: None for k in commercial.TERMS})
    assert [r.name for r in rs] == ["Net revenue (aggregator)", "Net revenue (in-house)"]
    assert all(r.status == "Unverified" and "₹32,500" in r.table() for r in rs)


def test_net_revenue_uses_the_admin_terms():
    terms = {"aggregator_share_pct": 90, "inhouse_share_pct": 50, "gst_rate_pct": 18, "tds_rate_pct": 2,
             "clawback_months": None}
    [r] = cq.run(cq.CalcInputs(calculator="net_revenue", loan_amount="50 lakh", payout_pct="0.65%",
                               channel="in-house"), terms=terms)
    assert r.value == 16250 and "| TDS deducted | ₹325 |" in r.table()


def test_sharing_terms_are_stored_validated_and_cleared():
    assert commercial.get_terms()["aggregator_share_pct"] is None
    assert commercial.update_terms({"aggregator_share_pct": "92.5", "clawback_months": 6})["aggregator_share_pct"] == 92.5
    assert commercial.share("aggregator") == 0.925 and commercial.tax_rates()["clawback_months"] == 6
    try:
        commercial.update_terms({"tds_rate_pct": 150})
        assert False, "accepted 150%"
    except commercial.TermsError:
        pass
    assert commercial.update_terms({"aggregator_share_pct": None, "clawback_months": ""})["aggregator_share_pct"] is None


def _user():
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"terms-{uuid.uuid4().hex[:8]}@example.com", "name": "Terms",
                                           "password": "correct-horse"}).json()["user"]
    return c, u


def test_admin_sharing_terms_api():
    c, u = _user()
    accounts.update_user(u["id"], -1, role="admin")
    assert _user()[0].get("/api/admin/billing/sharing-terms").status_code == 403
    body = {k: None for k in commercial.TERMS} | {"inhouse_share_pct": 50}
    assert c.put("/api/admin/billing/sharing-terms", json=body).json()["terms"]["inhouse_share_pct"] == 50
    assert c.put("/api/admin/billing/sharing-terms", json=body | {"gst_rate_pct": -1}).status_code == 400
    got = c.get("/api/admin/billing/sharing-terms").json()
    assert got["terms"]["inhouse_share_pct"] == 50 and "aggregator_share_pct" in got["labels"]
    commercial.update_terms({k: None for k in commercial.TERMS})


def test_chat_answer_carries_the_app_table_and_rules(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    i = cq.CalcInputs(calculator="current_ratio", current_assets="50 lakh", current_liabilities="40 lakh")
    monkeypatch.setattr(cq, "compute", lambda q, use_llm=True: cq.Calculation("current_ratio", i, cq.run(i)))
    prep = chat.Prepared("kb", "current ratio for CA 50 lakh and CL 40 lakh", {}, {}, None, [], [], "", use_llm=False)
    assert not prep.not_found and prep.bankers is None
    text = prep.messages[0].content + prep.messages[1].content
    assert "CALCULATION TABLE" in text and "| Current ratio | 1.25 |" in text and "Never calculate" in text
    assert "1.25" in prep.extra_text                                     # the figure check accepts the app's figures
    assert prep.trace("x", prep.finish("x"), None, {})["calculation"]["calculator"] == "current_ratio"


def test_the_extraction_prompt_names_every_key():
    for k in cq.CalcInputs.model_fields:                              # JSON mode does not send the schema
        assert f'"{k}"' in cq._SHAPE, k
    assert cq.CalcInputs(offers={}, balances=[]).offers == []        # {} / [] mix-ups from small models
