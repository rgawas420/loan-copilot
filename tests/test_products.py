"""Product profiles and lender parameter sets (stage 2 of the formula masters): each product's cap set, the labels on
every lender number, the Document Chat status rules and the admin approval of parameter sets."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.rag import formulas, lender_params as lp, products
from app.services import accounts, doc_chat_store as store

L, CR = 1e5, 1e7


def elig(pid, **v):
    return products.eligibility(pid, v)


def rows(r):
    return dict(r.rows)


def test_every_product_has_an_eligibility_formula_that_passes_its_workbook_case():
    for pid in products.PROFILES:
        f = formulas.get(f"eligibility.{pid}")
        assert f is not None and not f.run_cases(), pid


def test_ltv_is_never_applied_to_an_unsecured_loan():
    r = elig("pl", monthly_income=1 * L, existing_emi=20000, foir=0.6, roi=12, years=5, value=10 * L, ltv=0.5)
    assert r.value == pytest.approx(1798202, abs=1)            # FOIR, not 5 lakh by "LTV"
    assert "LTV" not in rows(r) and any("unsecured" in a for a in r.assumptions)


def test_secured_products_take_the_lowest_cap_and_name_the_binding_one():
    r = elig("hl", monthly_income=1 * L, existing_emi=20000, foir=0.6, roi=8.5, years=20, value=48 * L, ltv=0.8,
             product_cap=1 * CR)
    assert r.value == pytest.approx(38.4 * L) and rows(r)["Binding"] == "LTV"


def test_illustrative_defaults_are_labelled_and_never_a_match():
    r = elig("hl", monthly_income=1 * L, existing_emi=20000, value=48 * L)
    assert rows(r)["Parameter: FOIR"].endswith("(illustrative default, not a lender rule)")
    assert rows(r)["Document Chat status"].startswith(products.UNVERIFIED)


def test_missing_income_asks_for_it_and_says_where_it_is_found():
    r = elig("pl", existing_emi=20000)
    assert r.value is None and "salary slips" in rows(r)["To calculate this I need"]


def test_zero_income_is_not_eligible_zero():
    r = elig("pl", monthly_income=0, existing_emi=0, product_cap=1 * CR)
    assert "no positive income" in " ".join(r.warnings)


def test_a_pending_lender_set_is_evidence_not_policy():
    r = elig("hl", lender="ICICI", monthly_income=1 * L, existing_emi=20000, value=48 * L)
    assert "ICICI Bank evidence, pending verification" in rows(r)["Parameter: LTV"]
    assert rows(r)["Document Chat status"].startswith(products.UNVERIFIED)
    assert r.value == pytest.approx(38.4 * L)                 # the 80% band for a loan of 30-75 lakh


def test_ltv_bands_choose_the_band_the_loan_falls_in():
    bands = [[3000000, 0.90], [7500000, 0.80], [None, 0.75]]
    assert lp.ltv_band_cap(30 * L, bands)[0] == pytest.approx(27 * L)        # 90% band
    assert lp.ltv_band_cap(35 * L, bands)[0] == pytest.approx(30 * L)        # 90% of 35 = 31.5 > 30: capped at 30 L
    assert lp.ltv_band_cap(1 * CR, bands)[0] == pytest.approx(75 * L)        # 80% band stops at 75 L; top band 75%
    assert lp.ltv_band_cap(2 * CR, bands)[0] == pytest.approx(1.5 * CR)      # 75% top band


def test_lap_property_type_ltv_from_the_lenders_set():
    r = elig("lap", lender="Saraswat", property_type="commercial shop", monthly_income=5 * L, existing_emi=0,
             value=1 * CR, foir=0.6, roi=11, years=15, product_cap=10 * CR)
    assert r.value == pytest.approx(70 * L) and "commercial LTV" in rows(r)["Collateral value"]


def test_verified_set_gives_conditional_match_or_not_suitable(monkeypatch):
    s = {"id": "hl.test", "lender": "Test Bank", "product": "hl", "segment": "", "params": {"foir": 0.6, "ltv": 0.8,
         "max_loan": 1 * CR}, "status": lp.VERIFIED, "notes": "", "source": "x", "version": 1}
    monkeypatch.setattr(lp, "all_sets", lambda: [s])
    ok = elig("hl", lender="Test Bank", monthly_income=1 * L, existing_emi=20000, value=48 * L, roi=8.5, years=20,
              requested=30 * L)
    assert rows(ok)["Document Chat status"].startswith(products.CONDITIONAL)
    over = elig("hl", lender="Test Bank", monthly_income=1 * L, existing_emi=20000, value=48 * L, roi=8.5, years=20,
                requested=60 * L)
    assert rows(over)["Document Chat status"].startswith(products.NOT_SUITABLE)


def test_gates_stop_the_loan():
    r = elig("cv", value=20 * L, ltv=0.8, monthly_income=1.2 * L, foir=0.6, roi=12, years=5, asset_age=9,
             max_age_at_maturity=12)
    assert r.value is None and "12-year limit" in " ".join(r.warnings)
    r = elig("lap", monthly_income=2 * L, value=1 * CR, ltv=0.7, legal_ok=False)
    assert r.value is None and "not legally acceptable" in " ".join(r.warnings)


def test_education_tests_foir_after_the_moratorium():
    r = elig("education", course_cost=60 * L, monthly_income=1.2 * L, existing_emi=25000, foir=0.6, roi=11, years=10,
             moratorium_months=36, product_cap=1 * CR)
    assert r.value == pytest.approx(2456642, abs=2) and rows(r)["Binding"] == "FOIR (after moratorium)"


def test_builder_funding_need_caps_the_loan():
    r = elig("builder", annual_income=10 * CR, cfads=10 * CR, value=20 * CR, ltv=0.65, cost=7 * CR, ltc=0.7,
             equity=5 * CR, collections=1 * CR, roi=12, years=5, product_cap=100 * CR)
    assert r.value == pytest.approx(1 * CR) and rows(r)["Binding"] == "funding need"


def test_lrd_and_working_capital_profiles():
    assert elig("lrd", monthly_rent=1 * L, roi=0, years=10).value == pytest.approx(90000 * 120)
    wc = elig("wc", stock=170 * L, debtors=120 * L, creditors=40 * L, sanctioned_limit=150 * L,
              current_assets=400 * L, other_current_liabilities=100 * L)
    assert wc.value == pytest.approx(150 * L)                 # usable CC = lower of the limit and DP
    assert "MPBF (Tandon II: 0.75 × CA − OCL)" in rows(wc)


def test_card_outstanding_without_a_factor_is_reported_not_guessed():
    r = elig("hl", monthly_income=1 * L, existing_emi=0, card_outstanding=1 * L, value=1 * CR, ltv=0.8, foir=0.6,
             roi=9, years=20)
    assert any("card outstanding not counted" in a for a in r.assumptions)


# ------------------------------------------------------------------ store and admin API
def test_seed_is_pending_or_illustrative_and_nothing_is_verified():
    sets = lp.all_sets()
    assert {s["status"] for s in sets} <= {lp.PENDING, lp.ILLUSTRATIVE} and len(sets) >= len(lp.SEED)
    assert lp.find("Sample", "cv") is None                    # an illustrative set is never a lender's


def test_validate_rejects_bad_numbers():
    assert lp.validate({"ltv": 80}) and lp.validate({"nonsense": 1}) and not lp.validate({"foir": 0.6, "ltv": 0.8})


def test_admin_approves_edits_and_revokes_lender_sets():
    a = TestClient(app)
    u = a.post("/api/auth/register", json={"email": f"lp-{uuid.uuid4().hex[:8]}@example.com", "name": "A",
                                           "password": "correct-horse"}).json()["user"]
    partner = TestClient(app)
    partner.post("/api/auth/register", json={"email": f"lpp-{uuid.uuid4().hex[:8]}@example.com", "name": "P",
                                             "password": "correct-horse"})
    assert partner.get("/api/doc-chat/admin/lender-params").status_code == 403
    accounts.update_user(u["id"], -1, role="admin")
    pid = f"hl.test{uuid.uuid4().hex[:8]}"                    # tests share var/doc_chat.db: a fresh id each run
    body = {"lender": f"My Bank {pid[-8:]}", "product": "hl", "params": {"foir": 0.65, "ltv": 0.8}, "source": "circular 12/2026 p4"}
    s = a.put(f"/api/doc-chat/admin/lender-params/{pid}", json=body).json()["set"]
    assert s["status"] == lp.PENDING and s["version"] == 1
    assert a.post(f"/api/doc-chat/admin/lender-params/{pid}/approve", json={"version": 2}).status_code == 409
    s = a.post(f"/api/doc-chat/admin/lender-params/{pid}/approve", json={"version": 1}).json()["set"]
    assert s["status"] == lp.VERIFIED and s["approved_by"]
    assert lp.find(body["lender"], "hl")["status"] == lp.VERIFIED
    s = a.put(f"/api/doc-chat/admin/lender-params/{pid}", json={**body, "params": {"foir": 0.7}}).json()["set"]
    assert s["status"] == lp.PENDING and s["version"] == 2    # an edit must be approved again
    assert a.put("/api/doc-chat/admin/lender-params/hl.bad", json={**body, "params": {"ltv": 80}}).status_code == 400
    assert a.put("/api/doc-chat/admin/lender-params/hl.nosrc", json={**body, "source": ""}).status_code == 400
    assert a.post("/api/doc-chat/admin/lender-params/cv.sample.new/approve", json={"version": 1}).status_code == 400
    a.post(f"/api/doc-chat/admin/lender-params/{pid}/approve", json={"version": 2})
    s = a.delete(f"/api/doc-chat/admin/lender-params/{pid}/approve?version=2").json()["set"]
    assert s["status"] == lp.PENDING
    from contextlib import closing
    with closing(store._conn()) as c:                         # leave the shared database as it was
        c.execute("DELETE FROM lender_params WHERE id=?", (pid,))
        c.commit()
