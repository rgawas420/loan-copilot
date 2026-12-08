"""Tools > Calculators (PARTNER_TOOLS_PROMPT.md Stage 1): the four calculators, their input reading, the formula fixes
found in the Stage 0 audit (TOOLS_AUDIT.md section 1), the API switches and permissions, and the PDF."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import calc_masters as M
from app.rag import calculators as C
from app.rag import tools_calc as T
from app.rag.eligibility import emi, emi_to_principal


# ------------------------------------------------------------------ formula fixes (audit section 1)
def test_emi_to_principal_counts_whole_months_like_emi():
    """Audit problem 1: at 2.55 years the EMI turned back into ₹9,88,667, not the ₹10,00,000 it repays."""
    e = emi(1_000_000, 10, 2.55)
    assert round(emi_to_principal(e, 10, 2.55)) == 1_000_000
    assert round(emi_to_principal(emi(2_500_000, 9.5, 20), 9.5, 20)) == 2_500_000      # whole years unchanged


def test_dscr_refuses_negative_add_backs_and_flags_negative_cash():
    """Audit problem 3: a negative depreciation was accepted; a loss showed only 'below 1.25'."""
    bad = C.dscr(100_000, -5_000, 20_000, 100_000)
    assert bad.value is None and "depreciation cannot be negative" in bad.warnings[0]
    loss = C.dscr(-200_000, 50_000, 20_000, 100_000)
    assert loss.value == -1.3 and any("cash flow is negative" in w for w in loss.warnings)
    ok = C.dscr(1_200_000, 300_000, 200_000, 1_000_000)
    assert ok.value == 1.7 and not ok.warnings


def test_structured_schedule_adds_up_and_matches_the_text_schedule():
    """Audit problem 2: the schedule was text only."""
    months = M.amortisation(1_000_000, 9, 5)
    assert len(months) == 60 and months[-1]["balance"] < 0.01
    assert abs(sum(m["principal"] for m in months) - 1_000_000) < 0.01
    years = M.yearly(months)
    assert [y["year"] for y in years] == [1, 2, 3, 4, 5]
    assert round(years[0]["interest"]) == 83_270 and round(years[0]["balance"]) == 834_170
    assert M.schedule(1_000_000, 9, 5).value == round(sum(m["interest"] for m in months)) == 245_501
    odd = M.yearly(M.amortisation(500_000, 8, 30 / 12))                # 30 months: a half year at the end
    assert [y["year"] for y in odd] == [1, 2, 3]


@pytest.mark.parametrize("loan,cap", [(10_00_000, 0.9), (30_00_000, 0.9), (30_00_001, 0.8), (75_00_000, 0.8),
                                      (75_00_001, 0.75)])
def test_rbi_home_ltv_slabs(loan, cap):
    assert C.rbi_home_ltv_cap(loan) == cap


@pytest.mark.parametrize("value,most", [(20_00_000, 18_00_000), (35_00_000, 30_00_000), (40_00_000, 32_00_000),
                                        (95_00_000, 75_00_000), (2_00_00_000, 1_50_00_000)])
def test_rbi_home_max_loan_stays_inside_each_slab(value, most):
    got = C.rbi_home_max_loan(value)
    assert round(got) == most
    assert got / value <= C.rbi_home_ltv_cap(got) + 1e-9          # the loan found is allowed at its own slab


# ------------------------------------------------------------------ calculators
def test_emi_matches_the_formula_code_and_new_chat():
    r = T.emi({"amount": "10 lakh", "rate": "9%", "tenure": 5, "tenure_unit": "years"})
    assert r["headline"] == {"label": "Monthly EMI", "value": 20_758, "text": "₹20,758"}
    assert ["Total interest", "₹2,45,501"] in r["rows"] and ["Total payment", "₹12,45,501"] in r["rows"]
    assert r["headline"]["value"] == round(C.loan_emi(1_000_000, 9, 5).value)
    x = r["extra"]
    assert x["months"] == 60 and len(x["monthly"]) == 60 and len(x["yearly"]) == 5
    assert x["principal"] + x["interest"] == x["total"]
    assert T.ROUNDING in r["assumptions"] and r["disclaimer"] == T.DISCLAIMER
    assert "*₹20,758*" in r["share_text"] and r["share_text"].endswith("9paisa Loan Copilot")


def test_emi_months_and_indian_formats_give_the_same_answer():
    a = T.emi({"amount": "10,00,000", "rate": "9", "tenure": "60", "tenure_unit": "months"})
    b = T.emi({"amount": "₹ 10 lakh", "rate": 9, "tenure": "5", "tenure_unit": "years"})
    c = T.emi({"amount": 1_000_000, "rate": 9.0, "tenure": 5})
    assert a["headline"] == b["headline"] == c["headline"]
    assert T.emi({"amount": "1.5 cr", "rate": 8.5, "tenure": 20})["extra"]["principal"] == 15_000_000


def test_emi_zero_rate_and_prepayment():
    z = T.emi({"amount": "1.2 lakh", "rate": 0, "tenure": 12, "tenure_unit": "months"})
    assert z["headline"]["value"] == 10_000 and z["extra"]["interest"] == 0
    p = T.emi({"amount": "10 lakh", "rate": 9, "tenure": 5, "prepayment": "1 lakh", "prepay_after": 12})
    sec = p["sections"][0]
    assert sec["title"] == "Part-prepayment of ₹1,00,000 after 12 EMIs"
    assert ["Outstanding after prepayment", "₹7,34,170"] in sec["rows"]
    assert "assumes no prepayment charge" in p["assumptions"]


@pytest.mark.parametrize("data,problem", [
    ({"amount": "abc", "rate": 9, "tenure": 5}, "Loan amount: enter a number"),
    ({"rate": 9, "tenure": 5}, "Loan amount: enter an amount"),
    ({"amount": "-5 lakh", "rate": 9, "tenure": 5}, "Loan amount: must be more than 0"),
    ({"amount": "5L", "rate": 90, "tenure": 5}, "Interest rate: enter a rate between 0 and 50"),
    ({"amount": "5L", "rate": 9, "tenure": 5.55}, "Tenure: enter whole months"),
    ({"amount": "5L", "rate": 9, "tenure": 0}, "Tenure: enter whole months"),
    ({"amount": "5L", "rate": 9, "tenure": 41}, "Tenure: enter whole months"),
    ({"amount": "5L", "rate": 9, "tenure": 5, "prepayment": "1L"}, "Prepayment after (EMIs paid): enter an amount"),
    ({"amount": "5L", "rate": 9, "tenure": 5, "prepayment": "1L", "prepay_after": 60}, "must be fewer than the months"),
])
def test_emi_refuses_bad_inputs_with_a_plain_reason(data, problem):
    with pytest.raises(T.ToolInputError) as e:
        T.emi(data)
    assert any(problem in x for x in e.value.problems), e.value.problems


def test_foir_with_a_proposed_loan():
    r = T.foir({"income": "1,00,000", "existing_emis": [{"name": "Car", "amount": "15k"}],
                "loan_amount": "20 lakh", "rate": 10.5, "tenure": 5})
    rows = dict(r["rows"])
    assert r["headline"]["label"] == "FOIR after the new loan" and r["headline"]["text"] == "57.99%"
    assert rows["FOIR now"] == "15%" and rows["Proposed EMI"] == "₹42,988"
    assert rows["Against the limit"] == "Above the limit by ₹7,988 a month"
    assert rows["Room for a new EMI"] == "₹35,000"
    assert rows["Loan that room supports (10.5%, 60 months)"] == "₹16,28,369"
    assert any("not a lender's rule" in a for a in r["assumptions"])


def test_foir_room_only_and_own_limit_and_gross_basis():
    r = T.foir({"income": "80k", "foir_limit": "60%", "existing_emis": [{"amount": "10000"}, {"amount": ""}]})
    assert r["headline"] == {"label": "Room for a new EMI", "value": 38_000, "text": "₹38,000"}
    assert "FOIR limit 60% as entered" in r["assumptions"]
    none = T.foir({"income": "80k"})
    assert any("No existing EMIs entered" in w for w in none["warnings"])
    g = T.foir({"income": "1 lakh", "income_basis": "gross", "proposed_emi": "30k", "rate": 10, "tenure": 5})
    assert g["headline"]["label"] == "DBR after the new loan" and dict(g["rows"])["Gross monthly income"] == "₹1,00,000"
    with pytest.raises(T.ToolInputError) as e:
        T.foir({"income": "1 lakh", "loan_amount": "10 lakh"})
    assert "also enter the interest rate and the tenure" in e.value.problems[0]
    with pytest.raises(T.ToolInputError):
        T.foir({"income": "1 lakh", "foir_limit": 150})


def test_ltv_rbi_slab_and_lower_of_values():
    r = T.ltv({"market_value": "50 lakh", "agreement_value": "48 lakh", "loan_amount": "40 lakh"})
    rows = dict(r["rows"])
    assert r["headline"]["text"] == "83.33%"
    assert rows["Value used"] == "₹48,00,000 (Lower of market and agreement value)"
    assert rows["Against the cap"] == "Above the 80% cap: the loan can be at most ₹38,40,000"
    assert rows["Most loan on this value"] == "₹38,40,000" and rows["Own contribution on ₹48,00,000"] == "₹9,60,000"
    assert C.RBI_HOME_LTV_NOTE in r["assumptions"]


def test_ltv_own_cap_value_only_and_non_home():
    r = T.ltv({"market_value": "1 cr", "ltv_cap": 70, "purpose": "other"})
    assert r["headline"] == {"label": "Most loan on this value", "value": 7_000_000, "text": "₹70,00,000"}
    assert T.ltv({"market_value": "1 cr"})["headline"]["value"] == 7_500_000         # RBI 75% slab
    lap = T.ltv({"market_value": "1 cr", "loan_amount": "50 lakh", "purpose": "other"})
    assert lap["headline"]["text"] == "50%" and "Against the cap" not in dict(lap["rows"])
    with pytest.raises(T.ToolInputError) as e:
        T.ltv({"market_value": "1 cr", "purpose": "other"})
    assert "Enter the loan amount, or an LTV cap" in e.value.problems[0]
    with pytest.raises(T.ToolInputError) as e:
        T.ltv({"loan_amount": "10 lakh"})
    assert "market value or the agreement value" in e.value.problems[0]


def test_dscr_with_existing_and_proposed_loan():
    r = T.dscr({"pat": "12 lakh", "depreciation": "3 lakh", "interest": "2 lakh", "existing_emi": "40k",
                "loan_amount": "30 lakh", "rate": 11, "tenure": 7})
    rows = dict(r["rows"])
    assert r["headline"] == {"label": "DSCR", "value": 1.55, "text": "1.55"}
    assert rows["Total debt service a year"] == "₹10,96,408" and rows["Reading"] == "Comfortable: 1.25 or more"
    assert rows["Cash flow needed for 1.25"].startswith("₹13,70,510 a year")
    assert rows["Most new loan at DSCR 1.25 (11%, 84 months)"] == "₹42,82,880"
    assert not r["warnings"]


def test_dscr_bands_loss_and_missing_debt():
    tight = T.dscr({"pat": "5 lakh", "depreciation": "1 lakh", "interest": "1 lakh", "existing_emi": "50k"})
    assert tight["extra"]["band"] == "Tight"
    weak = T.dscr({"pat": "-2 lakh", "depreciation": "1 lakh", "interest": "50k", "existing_emi": "20k"})
    assert weak["extra"]["band"] == "Weak" and any("cash flow is negative" in w for w in weak["warnings"])
    no_existing = T.dscr({"pat": "10 lakh", "depreciation": "1 lakh", "interest": "1 lakh", "loan_amount": "20 lakh",
                          "rate": 10, "tenure": 5})
    assert any("may be overstated" in w for w in no_existing["warnings"])
    with pytest.raises(T.ToolInputError) as e:
        T.dscr({"pat": "10 lakh", "depreciation": "1 lakh", "interest": "1 lakh"})
    assert "DSCR needs the debt" in e.value.problems[0]
    with pytest.raises(T.ToolInputError):
        T.dscr({"pat": "10 lakh", "depreciation": "-1 lakh", "interest": "1 lakh", "existing_emi": "10k"})


# ------------------------------------------------------------------ API
def _client():
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"tools-{uuid.uuid4().hex[:8]}@example.com", "name": "T",
                                           "password": "correct-horse"})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def tools_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    monkeypatch.setattr(get_settings(), "tool_calculators", "on")


def test_switches_off_hide_everything():
    c = _client()
    assert c.get("/api/tools").json() == {"enabled": False, "tools": []}
    assert c.post("/api/tools/calc/emi", json={"amount": "10 lakh", "rate": 9, "tenure": 5}).status_code == 404
    assert TestClient(app).get("/api/tools").status_code == 401


def test_page_on_calculators_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    c = _client()
    assert c.get("/api/tools").json() == {"enabled": True, "tools": []}
    assert c.post("/api/tools/calc/emi", json={"amount": "10 lakh", "rate": 9, "tenure": 5}).status_code == 404


def test_api_calculates_and_explains_bad_inputs(tools_on):
    c = _client()
    tools = c.get("/api/tools").json()
    assert tools["enabled"] and [t["id"] for t in tools["tools"]] == ["emi", "foir", "ltv", "dscr"]
    r = c.post("/api/tools/calc/emi", json={"amount": "10 lakh", "rate": 9, "tenure": 5})
    assert r.status_code == 200 and r.json()["headline"]["value"] == 20_758
    bad = c.post("/api/tools/calc/emi", json={"amount": "x", "rate": 9, "tenure": 5})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "tool_input"
    assert bad.json()["detail"]["problems"][0].startswith("Loan amount")
    assert c.post("/api/tools/calc/xyz", json={}).status_code == 404
    assert c.post("/api/tools/calc/emi", json={str(i): i for i in range(60)}).status_code == 422
    assert TestClient(app).post("/api/tools/calc/emi", json={"amount": 1}).status_code == 401


def test_calculators_cost_nothing(tools_on):
    """Code only: no usage is recorded, so the plan's question limit is untouched."""
    c = _client()
    before = c.get("/api/usage/current").json()
    for tool, data in (("emi", {"amount": "5 lakh", "rate": 9, "tenure": 3}), ("foir", {"income": "50k"}),
                       ("ltv", {"market_value": "40 lakh"}),
                       ("dscr", {"pat": "5L", "depreciation": "1L", "interest": "1L", "existing_emi": "20k"})):
        assert c.post(f"/api/tools/calc/{tool}", json=data).status_code == 200
    assert c.get("/api/usage/current").json() == before


def test_customers_may_use_the_calculators(tools_on, monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "on")
    c = TestClient(app)
    c.post("/api/auth/register", json={"email": f"cust-{uuid.uuid4().hex[:8]}@example.com", "name": "C",
                                       "password": "correct-horse", "account_type": "customer"})
    assert "tools_calculators" in c.get("/api/auth/me").json()["features"]
    assert len(c.get("/api/tools").json()["tools"]) == 4
    assert c.post("/api/tools/calc/foir", json={"income": "50k"}).status_code == 200


def test_pdf(tools_on):
    import pymupdf
    c = _client()
    r = c.post("/api/tools/calc/emi/pdf", json={"amount": "10 lakh", "rate": 9, "tenure": 5})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert 'filename="9paisa-EMI-Calculator-' in r.headers["content-disposition"]
    doc = pymupdf.open("pdf", r.content)
    text = "".join(p.get_text() for p in doc)
    assert "EMI Calculator" in text and "₹20,758" in text and "Repayment schedule by year" in text
    assert "Tools | Loan calculator" in text and "Indicative only" in text
    assert c.post("/api/tools/calc/emi/pdf", json={"amount": "x"}).status_code == 422
