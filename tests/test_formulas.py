"""The formula library (app/rag/formulas.py) and its calculators: every formula's hand-worked test cases pass,
edge cases (zero denominators, missing or negative inputs, 0% loans) give "Unverified" instead of a number, and a
formula is Verified only after an admin approves its exact version.

Expected values are worked out by hand (each case's note shows the arithmetic) or are the figures published in
standard EMI tables; none comes from the code under test."""
import math
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import calculators as calc, formulas
from app.services import accounts, doc_chat_store as store


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "doc_chat_dir", tmp_path / "doc_chat")
    monkeypatch.setattr(s, "doc_chat_db", tmp_path / "doc_chat.db")
    monkeypatch.setattr(store, "ensure_sweeper", lambda: None)


@pytest.mark.parametrize("fid", sorted(formulas.FORMULAS))
def test_every_formula_passes_its_hand_worked_cases(fid):
    f = formulas.FORMULAS[fid]
    assert f.cases, f"{fid} has no test cases"
    assert f.source and f.method and f.expression and f.inputs
    assert f.run_cases() == []


def test_emi_matches_standard_tables_and_handles_zero_rate():
    assert calc.loan_emi(10e5, 10, 20).value == pytest.approx(9650.22, abs=0.01)
    assert calc.loan_emi(50e5, 8.5, 20).value == pytest.approx(43391.16, abs=0.5)    # ₹50 lakh, 8.5%, 20 years
    assert calc.loan_emi(1.2e5, 0, 1).value == pytest.approx(10000)
    for bad in (calc.loan_emi(0, 10, 5), calc.loan_emi(1e5, -1, 5), calc.loan_emi(1e5, 10, 0), calc.loan_emi(None, 10, 5)):
        assert bad.value is None and bad.status == calc.UNVERIFIED


def test_foir_with_several_obligations_and_bad_inputs():
    r = calc.foir(50000, {"Car": 5000, "Personal": 7000, "Card": 3000})
    assert r.value == pytest.approx(0.30) and any("no proposed loan" in a for a in r.assumptions)
    assert calc.foir(60000, {"Car": 10000}, 15000).value == pytest.approx(25000 / 60000, abs=1e-4)
    assert calc.foir(0, {"Car": 1}).value is None                                      # zero income: no ratio
    assert calc.foir(50000, {"Car": -5}).value is None
    assert calc.foir(80000, {"HL": 20000}, income_basis="gross").name == "DBR"
    with pytest.raises(ValueError):
        calc.foir(1, income_basis="weekly")


def test_ltv_on_each_valuation_basis():
    assert calc.ltv(40e5, market_value=50e5).value == pytest.approx(0.8)
    assert calc.ltv(40e5, agreement_value=45e5, basis="agreement_value").value == pytest.approx(40 / 45, abs=1e-4)
    assert calc.ltv(40e5, 50e5, 45e5, "lower_of").value == pytest.approx(40 / 45, abs=1e-4)
    assert calc.ltv(40e5, 50e5, None, "lower_of").value is None                       # both values needed
    assert calc.ltv(60e5, market_value=50e5).warnings                                # more than the property
    assert calc.ltv(40e5, market_value=0).value is None


def test_abb_bto_and_reconciliation_by_hand():
    assert calc.abb({"2026-04": [10000, 20000, 30000, 40000, 50000, 60000], "2026-05": [0] * 5 + [60000]}).value == 22500
    adjusted = calc.bto({"a": 10e5, "b": 12e5}, {"a": 2e5})
    assert adjusted.value == pytest.approx(120e5)
    gross = formulas.get("banking.bto.gross").compute({"credits": {"a": 10e5, "b": 12e5}})
    assert gross.value == pytest.approx(132e5) and gross.formula_id == "banking.bto.gross"
    ok = calc.balance_reconciliation(1000, 500, 300, 1200)
    assert ok.value == 0 and not ok.warnings
    gap = calc.balance_reconciliation(1000, 500, 300, 1150)
    assert gap.value == -50 and "do not reconcile" in gap.warnings[0]


def test_ratios_and_zero_denominators():
    assert calc.current_ratio(15, 10).value == 1.5 and calc.current_ratio(15, 0).value is None
    assert calc.quick_ratio(15, 5, 10).value == 1.0 and calc.quick_ratio(15, 5, 0).value is None
    assert calc.debt_to_equity(30, 20).value == 1.5 and calc.debt_to_equity(30, -1).value is None
    assert calc.interest_coverage(20, 4).value == 5 and calc.interest_coverage(20, 0).value is None
    assert calc.dscr(12, 3, 4, 10).value == 1.9 and calc.dscr(12, 3, 4, 0).value is None
    assert calc.margin(10, 0).value is None and calc.working_capital(10, 15).warnings


def test_margin_money_never_assumes_an_ltv_cap():
    assert calc.margin_money(60e5, ltv_cap=0.8).value == 12e5
    assert calc.margin_money(60e5).value is None                                     # no loan, no cap: ask


def test_status_needs_an_approval_of_this_exact_version_and_passing_cases():
    f = formulas.get("ratio.current")
    assert formulas.status(f, {}) == formulas.PENDING
    assert formulas.status(formulas.get("loan.foir"), {}) == formulas.CONFIGURABLE      # lenders define it differently
    assert formulas.status(f, {"ratio.current": {"version": f.version}}) == formulas.VERIFIED
    assert formulas.status(f, {"ratio.current": {"version": "0"}}) == formulas.PENDING    # an older version's approval
    broken = formulas.Formula("x", "1", "X", "ratio", "", "", "", (), "", "src", formulas.STANDARD,
                              lambda v: calc.current_ratio(1, 1), (formulas.Case({}, 2.0, 0.0, "1 ÷ 1 is not 2"),))
    assert formulas.status(broken, {"x": {"version": "1"}}) == formulas.FAILING          # approval cannot verify it


def test_admins_approve_a_version_and_others_cannot(monkeypatch):
    a = TestClient(app)
    u = a.post("/api/auth/register", json={"email": f"fa-{uuid.uuid4().hex[:8]}@example.com", "name": "A",
                                           "password": "correct-horse"}).json()["user"]
    partner = TestClient(app)
    partner.post("/api/auth/register", json={"email": f"fp-{uuid.uuid4().hex[:8]}@example.com", "name": "P",
                                             "password": "correct-horse"})
    assert partner.get("/api/doc-chat/admin/formulas").status_code == 403
    accounts.update_user(u["id"], -1, role="admin")
    rows = {f["id"]: f for f in a.get("/api/doc-chat/admin/formulas").json()["formulas"]}
    assert rows["ratio.current"]["status"] == formulas.PENDING and rows["ratio.current"]["cases"]
    assert a.post("/api/doc-chat/admin/formulas/ratio.current/approve", json={"version": "9"}).status_code == 409
    r = a.post("/api/doc-chat/admin/formulas/ratio.current/approve", json={"version": "1", "note": "checked"})
    assert r.status_code == 200 and r.json()["formula"]["status"] == formulas.VERIFIED
    assert partner.post("/api/doc-chat/admin/formulas/ratio.current/approve", json={"version": "1"}).status_code == 403
    a.delete("/api/doc-chat/admin/formulas/ratio.current/approve")
    rows = {f["id"]: f for f in a.get("/api/doc-chat/admin/formulas").json()["formulas"]}
    assert rows["ratio.current"]["status"] == formulas.PENDING
    assert a.post("/api/doc-chat/admin/formulas/nope/approve", json={"version": "1"}).status_code == 404


def test_nothing_is_verified_out_of_the_box():
    assert all(f["status"] != formulas.VERIFIED for f in formulas.catalogue())
    assert math.isclose(formulas.get("loan.total_interest").compute({"principal": 1e5, "roi": 10, "years": 1}).value,
                        5499.06, abs_tol=0.05)
