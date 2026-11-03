"""Structured policy facts: imported as pending, used only once approved and in force, ahead of document text."""
from contextlib import closing
from datetime import date

import pytest

import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.services import policy_facts
from tests.test_kb_admin import _admin

CSV = """lender,product,fact,value,unit,customer_category,effective_from,effective_until,source,page
HDFC LTD,HL,roi,8.50% - 9.40%,,Salaried,2026-08-01,,HDFC HL rate sheet Aug 2026.pdf,2
HDFC Bank,Home Loan,roi,9.10%,,Salaried,2026-01-01,2026-07-31,HDFC HL rate sheet Jan 2026.pdf,2
ICICI Bank,Home Loan,payout,0.65%,,,2026-08-01,,AUG 26 PAYOUT SHEET.xls,
"""


@pytest.fixture(autouse=True)
def clean():
    yield
    policy_facts.delete([f["fact_id"] for f in policy_facts.listing()])


def test_import_validates_then_waits_for_approval():
    with pytest.raises(ValueError, match="Row 2: fact must be one of"):
        policy_facts.import_csv("lender,fact,value\nHDFC,interest,9%\n")
    with pytest.raises(ValueError, match="effective_from must be a date"):
        policy_facts.import_csv("lender,fact,value,effective_from\nHDFC,roi,9%,Aug 26\n")
    assert policy_facts.import_csv(CSV, "admin@example.com") == {"rows": 3, "added": 3, "skipped": 0}
    assert policy_facts.import_csv(CSV)["skipped"] == 3                          # same rows again
    assert policy_facts.current(["HDFC Bank"], ["roi"]) == []                   # pending: not used
    policy_facts.approve([f["fact_id"] for f in policy_facts.listing("pending")])
    rows = policy_facts.current(["HDFC Bank"], ["roi"], "Home Loan", today=date(2026, 10, 9))
    assert [(r["lender"], r["product"], r["value"]) for r in rows] == [("HDFC Bank", "Home Loan", "8.50% - 9.40%")]
    old = policy_facts.current(["HDFC Bank"], ["roi"], today=date(2026, 3, 1))
    assert [r["value"] for r in old] == ["9.10%"]                                # the rate in force then


def test_a_question_gets_the_approved_values_first(monkeypatch):
    policy_facts.import_csv(CSV)
    policy_facts.approve([f["fact_id"] for f in policy_facts.listing()])
    monkeypatch.setattr(retrieval, "vector_hits", lambda *a, **k: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda *a, **k: [])
    prep = chat.Prepared("kb", "What is the HDFC home loan ROI?", {}, {}, None, [], [], "", use_llm=False)
    assert not prep.not_found and prep.refs[0]["source"] == "Structured policy facts"
    assert "Rate of interest: 8.50% - 9.40%" in prep.context and "HDFC HL rate sheet Aug 2026.pdf" in prep.context
    assert "9.10%" not in prep.context                                           # expired
    assert prep.finish("HDFC home loan ROI is **8.50% - 9.40%** [S1]")["unsupported_figures"] == []
    assert chat.Prepared("kb", "Axis bank home loan ROI?", {}, {}, None, [], [], "", use_llm=False).facts is None


def test_admin_api():
    c = _admin()
    r = c.post("/api/admin/kb/facts/import", files={"file": ("facts.csv", CSV.encode(), "text/csv")})
    assert r.status_code == 200 and r.json()["added"] == 3
    pending = c.get("/api/admin/kb/facts?status=pending").json()["facts"]
    approved = c.post("/api/admin/kb/facts/approve", json={"ids": [f["fact_id"] for f in pending]}).json()
    assert approved["approved"] == 3 and "programs" in approved["rules"]       # lender rules rebuilt from the facts
    bad = c.post("/api/admin/kb/facts/import", files={"file": ("x.csv", b"lender,value\nA,1\n", "text/csv")})
    assert bad.status_code == 400 and "fact" in bad.json()["detail"]


def test_payout_grid_becomes_pending_facts(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in [["Bank Name", "HOME LOAN (HL)", "LOAN AGAINST PROPERTY (LAP)", "SME"],
              ["Aadhar housing Finance", 0.01, 0.012, "-"], ["ICICI BANK", 0.0065, "-", "Case to case"]]:
        ws.append(r)
    for c in ("B2", "C2", "B3"):
        ws[c].number_format = "0.00%"
    wb.save(tmp_path / "Slab Book Secured July 2026.xlsx")
    r = policy_facts.extract_payout_grid(tmp_path / "Slab Book Secured July 2026.xlsx")
    assert r == {"rows": 3, "added": 3, "skipped": 0}
    rows = {(f["lender"], f["product"], f["value"], f["effective_from"], f["status"]) for f in policy_facts.listing()}
    assert rows == {("Aadhar Housing Finance", "Home Loan", "1%", "2026-07-01", "pending"),
                    ("Aadhar Housing Finance", "LAP", "1.2%", "2026-07-01", "pending"),
                    ("ICICI Bank", "Home Loan", "0.65%", "2026-07-01", "pending")}


def test_payout_grid_without_a_lender_header_and_with_remarks(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in [["", "BUSINESS LOAN (BL)", "PERSONAL LOAN (PL)", "T & C/ Remarks"],
              ["Aditya Birla Finance Limited", "4%", "Refer Sheet", "Payout 0.5% lower for top-up"]]:
        ws.append(r)
    wb.save(tmp_path / "Slab Book Unsecured July 2026.xlsx")
    assert policy_facts.extract_payout_grid(tmp_path / "Slab Book Unsecured July 2026.xlsx")["added"] == 1
    f = policy_facts.listing()[0]
    assert (f["lender"], f["product"], f["value"]) == ("Aditya Birla Capital", "Business Loan", "4%")


def test_verification_follows_approval_dates_and_source():
    today = date(2026, 10, 15)
    v = policy_facts.verification
    assert v({"status": "pending"}, today) == policy_facts.UNVERIFIED
    assert v({"status": "approved"}, today) == policy_facts.VERIFIED
    assert v({"status": "approved", "effective_until": "2026-09-30"}, today) == policy_facts.EXPIRED
    assert v({"status": "approved", "source_type": "public"}, today) == policy_facts.PARTIALLY_VERIFIED
    assert v({"status": "approved", "source_type": "lender_official"}, today) == policy_facts.VERIFIED


def test_external_sources_are_recorded_and_shown(monkeypatch):
    with pytest.raises(ValueError, match="needs its source_url"):
        policy_facts.import_csv("lender,fact,value,source_type\nHDFC Bank,ltv,90%,regulator\n")
    with pytest.raises(ValueError, match="source_type must be"):
        policy_facts.import_csv("lender,fact,value,source_type\nHDFC Bank,ltv,90%,blog\n")
    with pytest.raises(ValueError, match="source_url must be a web address"):
        policy_facts.import_csv("lender,fact,value,source_url\nHDFC Bank,ltv,90%,hdfc.com\n")
    with pytest.raises(ValueError, match="amount_max must be an amount"):
        policy_facts.import_csv("lender,fact,value,amount_max\nHDFC Bank,ltv,90%,lots\n")
    policy_facts.import_csv(
        "lender,product,fact,value,source,source_url,source_type,published_on,amount_max\n"
        "HDFC Bank,Home Loan,ltv,90%,HDFC home loan page,https://www.hdfcbank.com/home-loan,lender_official,2026-09-01,30 lakh\n"
        "HDFC Bank,Home Loan,foir,65%,Loan blog,https://example.com/hdfc,public,,\n", "admin@example.com")
    pending = policy_facts.listing("pending")
    assert {r["verification"] for r in pending} == {policy_facts.UNVERIFIED} and not any(r["verified_at"] for r in pending)
    policy_facts.approve([r["fact_id"] for r in pending], "admin@example.com")
    rows = {r["fact"]: r for r in policy_facts.listing("approved")}
    assert rows["ltv"]["verification"] == policy_facts.VERIFIED and rows["ltv"]["verified_at"]
    assert rows["ltv"]["amount_max"] == 3e6 and rows["ltv"]["published_on"] == "2026-09-01"
    assert rows["foir"]["verification"] == policy_facts.PARTIALLY_VERIFIED
    monkeypatch.setattr(retrieval, "vector_hits", lambda *a, **k: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda *a, **k: [])
    prep = chat.Prepared("kb", "What is the HDFC home loan LTV and FOIR?", {}, {}, None, [], [], "", use_llm=False)
    assert "URL: https://www.hdfcbank.com/home-loan" in prep.context and "Loan amount: up to ₹30,00,000" in prep.context
    assert "Partially verified: public source only" in prep.context


def test_an_old_table_gets_the_new_columns(tmp_path, monkeypatch):
    import sqlite3
    from app.services import knowledge_base
    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as c:            # the table as the first release created it
        c.executescript(policy_facts.SCHEMA)
        c.execute("INSERT INTO policy_facts(lender, lender_key, fact, value, status) VALUES ('A', 'a', 'roi', '9%', 'approved')")
        c.commit()
    monkeypatch.setattr(knowledge_base.get_settings(), "kb_index_db", path)
    with closing(knowledge_base._db()) as db:
        cols = {r["name"] for r in db.execute("PRAGMA table_info(policy_facts)")}
        row = dict(db.execute("SELECT * FROM policy_facts").fetchone())
    assert set(policy_facts.COLUMNS) <= cols
    assert row["value"] == "9%" and row["source_type"] == "" and policy_facts.verification(row) == policy_facts.VERIFIED


def test_an_internal_and_an_official_value_that_differ_are_both_shown_and_neither_becomes_a_rule(monkeypatch):
    from app.services import fact_programs
    policy_facts.import_csv(
        "lender,product,fact,value,source,source_url,source_type\n"
        "HDFC Bank,Home Loan,foir,60%,HDFC HL policy Aug 2026.pdf,,\n"
        "HDFC Bank,Home Loan,foir,65%,HDFC home loan page,https://www.hdfcbank.com/home-loan,lender_official\n")
    policy_facts.approve([f["fact_id"] for f in policy_facts.listing("pending")])
    monkeypatch.setattr(retrieval, "vector_hits", lambda *a, **k: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda *a, **k: [])
    prep = chat.Prepared("kb", "What is the HDFC home loan FOIR?", {}, {}, None, [], [], "", use_llm=False)
    assert "Maximum FOIR: 60%" in prep.context and "HDFC HL policy Aug 2026.pdf" in prep.context
    assert "Maximum FOIR: 65%" in prep.context and "URL: https://www.hdfcbank.com/home-loan" in prep.context
    conflict = next(ln for ln in prep.context.splitlines() if ln.startswith("CONFLICT:"))
    assert "60% per Internal document" in conflict and "65% per Lender's official" in conflict
    rows = [r for r in policy_facts.listing("approved")]
    _, report = fact_programs.build(rows, set())
    assert any("foir has different values" in r for r in report)            # a conflict is not a rule


def test_answers_say_when_the_official_page_changed_or_no_longer_states_a_value(monkeypatch):
    url = "https://www.hdfcbank.com/home-loan"
    page = {"url": url, "title": "HDFC home loan page"}
    row = {"lender": "HDFC Bank", "lender_key": "hdfcbank", "product": "Home Loan", "unit": "", "customer_category": "",
           "evidence": "", "amount_min": None, "amount_max": None}
    rows = [{**row, "fact": "roi", "value": "8.50%"}, {**row, "fact": "tenure", "value": "30 years"}]
    from app.services.banker_directory import key
    for r in rows:
        r["lender_key"] = key("HDFC Bank")
    policy_facts.save_from_page(rows, page, policy_facts.LENDER_OFFICIAL, "test")
    policy_facts.approve([f["fact_id"] for f in policy_facts.listing("pending")])
    policy_facts.save_from_page(rows, page, policy_facts.LENDER_OFFICIAL, "test")        # seen again: last_seen
    monkeypatch.setattr(retrieval, "vector_hits", lambda *a, **k: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda *a, **k: [])
    ask = lambda: chat.Prepared("kb", "HDFC home loan ROI and tenure?", {}, {}, None, [], [], "", use_llm=False).context
    ctx = ask()
    facts = [ln for ln in ctx.splitlines() if ln.startswith("Lender: HDFC Bank")]
    assert facts and all(f"Last confirmed on the official page: {date.today().isoformat()}" in ln for ln in facts)
    assert "Check with the lender:" not in ctx
    # the page now states another rate (pending) and no tenure
    policy_facts.save_from_page([{**rows[0], "value": "8.75%"}], page, policy_facts.LENDER_OFFICIAL, "test", complete=True)
    ctx = ask()
    roi = next(ln for ln in ctx.splitlines() if "Rate of interest" in ln)
    tenure = next(ln for ln in ctx.splitlines() if "Maximum tenure" in ln)
    assert "8.50%" in roi and "now states a different value" in roi and "8.75%" not in ctx   # unapproved: never shown
    assert "no longer states this value" in tenure and "Last confirmed" not in tenure


def test_official_page_dates_are_shown_as_the_date_in_india():
    assert policy_facts.day("2026-11-03T20:00:00+00:00") == "2026-11-04"        # 01:30 in India
    assert policy_facts.day("2026-11-03T10:00:00+00:00") == "2026-11-03"
    assert policy_facts.day(None) == ""
