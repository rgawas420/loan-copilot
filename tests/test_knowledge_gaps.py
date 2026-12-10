"""Knowledge gaps Stage 2: gap records (app/services/knowledge_gaps.py; KNOWLEDGE_GAPS_AUDIT.md section 5,
decision 10). Collected per request, saved once, deduplicated, no customer values, purged with the answer log's
retention, deleted with the account, nothing with the switch off."""
import json
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.intelligence import lender_status as ls
from app.services import knowledge_gaps as kg
from app.services.db import iso, now, read, transaction

SECRET_CITY_VALUE = "Flat 12, Sunshine Towers"          # an address: never what is stored as the location


@pytest.fixture
def gaps_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "admin")
    kg.init_db()                                        # app/main.py does this at startup
    lender =f"Gapco {uuid.uuid4().hex[:6]}"            # a fresh lender per test: rows never collide
    yield lender


def _rows(lender):
    with read() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM kg_gaps WHERE lender=?", (lender,))]
        hits = [dict(r) for r in c.execute("SELECT h.* FROM kg_gap_hits h JOIN kg_gaps g ON g.id=h.gap_id "
                                           "WHERE g.lender=?", (lender,))]
    return rows, hits


def _results(lender, code, missing=()):
    return [{"lender": lender, "loan_type": "Home Loan", "status_code": code, "missing": list(missing),
             "conflict_fields": ["foir"] if code == ls.POLICY_CONFLICT else [], "policy_silent": [],
             "policy_last_verified": "2025-01-01"}]


def test_off_collects_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "off")
    assert kg.begin() is None
    assert kg.flush({"id": 1}, None) == 0


def test_missing_policy_is_a_lender_policy_gap_counted_once_per_answer(gaps_on):
    items = kg.begin()
    kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", "Pune", items=items)
    kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", "Pune", items=items)
    assert kg.flush({"id": 7}, items, "chat", conversation_id="c1", message_id="m1") == 1
    rows, hits = _rows(gaps_on)
    assert len(rows) == 1 and rows[0]["gap_type"] == kg.LENDER_POLICY_MISSING and rows[0]["hits"] == 1
    assert "min_cibil" in json.loads(rows[0]["policy_fields"]) and rows[0]["status"] == kg.OPEN
    assert hits[0]["location"] == "Pune" and hits[0]["conversation_id"] == "c1"


def test_the_same_gap_later_is_one_row_with_more_hits(gaps_on):
    for i in range(3):
        items = kg.begin()
        kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", items=items)
        kg.flush({"id": 7}, items)
    rows, hits = _rows(gaps_on)
    assert len(rows) == 1 and rows[0]["hits"] == 3 and len(hits) == 3


def test_each_status_gives_its_gap_type(gaps_on):
    items = kg.begin()
    for code, lender in ((ls.RETRIEVAL_FAILURE, gaps_on + " R"), (ls.POLICY_CONFLICT, gaps_on + " C"),
                         (ls.POLICY_OUTDATED, gaps_on + " O"), (ls.DOES_NOT_MATCH, gaps_on + " D"),
                         (ls.STRONG_MATCH, gaps_on + " S")):
        kg.note_lender_results(_results(lender, code), "Home Loan", items=items)
    kg.flush({"id": 7}, items)
    got = {r["lender"]: r["gap_type"] for s in ("R", "C", "O", "D", "S") for r in _rows(f"{gaps_on} {s}")[0]}
    assert got == {gaps_on + " R": kg.RETRIEVAL_FAILURE, gaps_on + " C": kg.POLICY_CONFLICT,
                   gaps_on + " O": kg.POLICY_OUTDATED}                     # a verified result is no knowledge gap
    assert json.loads(_rows(gaps_on + " C")[0][0]["policy_fields"]) == ["foir"]


def test_missing_customer_details_are_field_names_never_values(gaps_on):
    items = kg.begin()
    results = _results(gaps_on, ls.MORE_INFORMATION_REQUIRED,
                       ["CIBIL: CIBIL score not given", "Repayment capacity (FOIR): Income not captured"])
    kg.note_lender_results(results, "Home Loan", SECRET_CITY_VALUE, items=items)
    kg.flush({"id": 7}, items)
    with read() as c:
        hit = c.execute("SELECT h.* FROM kg_gap_hits h JOIN kg_gaps g ON g.id=h.gap_id WHERE g.gap_type=? "
                        "ORDER BY h.id DESC LIMIT 1", (kg.CUSTOMER_DATA_MISSING,)).fetchone()
    assert json.loads(hit["customer_fields"]) == ["CIBIL", "Repayment capacity (FOIR)"]
    assert "not given" not in hit["customer_fields"]


def test_the_users_own_files_are_never_stored_as_sources(gaps_on):
    items = kg.begin()
    kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", items=items)
    kg.flush({"id": 7}, items, sources=[{"source": "hdfc_policy.pdf"}, {"attachment": True, "title": "Ramesh PAN.jpg"},
                                        {"web": True, "url": "https://www.hdfcbank.com/x"}])
    hit = _rows(gaps_on)[1][0]
    assert json.loads(hit["sources"]) == ["hdfc_policy.pdf", "https://www.hdfcbank.com/x"]


def test_a_resolved_gap_met_again_is_open_again(gaps_on):
    items = kg.begin()
    kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", items=items)
    kg.flush({"id": 7}, items)
    with transaction() as c:
        c.execute("UPDATE kg_gaps SET status='resolved' WHERE lender=?", (gaps_on,))
    items = kg.begin()
    kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", items=items)
    kg.flush({"id": 7}, items)
    assert _rows(gaps_on)[0][0]["status"] == kg.OPEN


def test_hits_expire_and_go_with_the_account_but_the_gap_stays(gaps_on):
    items = kg.begin()
    kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", items=items)
    kg.flush({"id": 424242}, items)
    with transaction() as c:
        c.execute("UPDATE kg_gap_hits SET ts=? WHERE gap_id=(SELECT id FROM kg_gaps WHERE lender=?)",
                  (iso(now() - timedelta(days=200)), gaps_on))
    kg.purge(90)
    rows, hits = _rows(gaps_on)
    assert rows and not hits
    items = kg.begin()
    kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", items=items)
    kg.flush({"id": 424242}, items)
    kg.forget_user(424242)
    assert not _rows(gaps_on)[1]


def test_answer_states_kb_gaps_and_unmatched_figures(gaps_on):
    from app.rag import states
    items = kg.begin()
    kg.note_answer_state(states.RETRIEVAL_FAILURE, "LAP", items=items)
    kg.note_answer_state(states.ANSWER_VERIFIED, "LAP", ["45,00,000", "8.5%"], items=items)
    kg._collected.set(items)
    kg.note_kb_gap(gaps_on, "Personal Loan")
    types = [g["gap_type"] for g in items]
    assert types == [kg.RETRIEVAL_FAILURE, kg.SOURCE_VERIFICATION_REQUIRED, kg.LENDER_POLICY_MISSING]
    assert "45,00,000" not in json.dumps(items)                          # the count, never the figures


def test_the_streamed_pipeline_sees_the_collector(gaps_on):
    """The route starts collecting, then the pipeline runs through metering.bind: its notes reach the route."""
    from app.rag import metering

    def pipeline():
        kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan")
        yield "token", "x"

    items = kg.begin()
    list(metering.bind(metering.Meter(None), pipeline()))
    assert [g["lender"] for g in items] == [gaps_on]


def test_a_recommendation_records_its_lenders_gaps(gaps_on, monkeypatch):
    from app.main import app
    from app.rag import workflow
    comparison = [{"lender": gaps_on, "program": "HL", "status": "Strong Match", "checks": [], "sample": True,
                   "status_code": ls.POLICY_NOT_AVAILABLE, "coverage": ls.SAMPLE, "evaluation": ls.MATCH,
                   "conflict_fields": [], "policy_silent": [], "policy_last_verified": "2026-09-15"}]
    monkeypatch.setattr(workflow, "run_recommendation", lambda case: {
        "status": "Strong Match", "top_lender": None, "comparison": comparison, "trace": [], "evidence_source": "x"})
    r = TestClient(app).post("/api/recommend", json={"case": {"loan_type": "Home Loan", "location": "Pune"}})
    if r.status_code == 401:                             # ACCOUNT_TYPES=on locally: the route needs a login
        pytest.skip("recommend needs a login here")
    assert r.status_code == 200, r.text
    rows, hits = _rows(gaps_on)
    assert rows and rows[0]["gap_type"] == kg.LENDER_POLICY_MISSING and hits[0]["source"] == "recommend"


def test_admin_reads(gaps_on):
    items = kg.begin()
    kg.note_lender_results(_results(gaps_on, ls.POLICY_NOT_AVAILABLE), "Home Loan", "Pune", items=items)
    kg.flush({"id": 7}, items)
    g = kg.gaps(lender=gaps_on)[0]
    assert g["type_label"] == "Lender policy missing" and "gap_key" not in g
    assert kg.hits(g["id"])[0]["location"] == "Pune"
