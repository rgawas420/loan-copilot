"""Knowledge gaps Stage 7: why a lender's policy is missing (app/services/kg_diagnosis.py; KNOWLEDGE_GAPS_PROMPT.md
phase 8). Genuinely missing, an ingestion problem (facts waiting, wrong tags, no active version, not indexed, rules
never extracted), a retrieval problem (indexed but the search does not bring it back), outdated, or covered now.
The search is the real one with use_llm=False; here it is replaced so the tests need no index."""
import uuid
from contextlib import closing
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.rag import retrieval
from app.services import kg_diagnosis as kd
from app.services import knowledge_base as kb
from app.services import knowledge_gaps as kg
from app.services import policy_facts
from tests.test_support import _admin


@pytest.fixture
def lender(monkeypatch):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "on")
    kg.init_db()
    name = f"Diagbank {uuid.uuid4().hex[:6]}"
    yield name
    with closing(kb._db()) as db:
        for t in ("kb_docs", "kb_files"):
            db.execute(f"DELETE FROM {t} WHERE path LIKE ?", (f"kgdiag/{name}%",))
        db.execute("DELETE FROM kb_versions WHERE doc_id LIKE ?", (f"kgdiag-{name}%",))
        db.execute("DELETE FROM policy_facts WHERE source='kg-diag-test'")
        db.commit()


def _gap(lender, gap_type=kg.LENDER_POLICY_MISSING, loan_type="Home Loan"):
    items = kg.begin()
    kg._note(gap_type, lender, loan_type, ["ltv", "foir"], "test", items=items)
    kg.flush({"id": 1}, items, "chat")
    return kg.gaps(lender=lender, gap_type=gap_type)[0]["id"]


def _doc(lender, bank=None, product="Home Loan", status="ACTIVE", until=None, indexed=True, title=""):
    path = f"kgdiag/{lender} policy {uuid.uuid4().hex[:4]}.pdf"
    doc_id = f"kgdiag-{lender}-{uuid.uuid4().hex[:4]}"
    with closing(kb._db()) as db:
        db.execute("INSERT INTO kb_docs(path, doc_id, title, bank, product) VALUES (?,?,?,?,?)",
                   (path, doc_id, title or path, lender if bank is None else bank, product))
        db.execute("INSERT INTO kb_versions(doc_id, version, status, effective_until) VALUES (?,?,?,?)",
                   (doc_id, 1, status, until))
        if indexed is not None:
            db.execute("INSERT INTO kb_files(store, path, chunks, status) VALUES (?,?,?,?)",
                       (kb._store_key(), path, 12 if indexed else 0, "indexed" if indexed else "failed"))
        db.commit()
    return path


def _fact(lender, status="pending", until=None):
    from app.services.banker_directory import key
    with closing(policy_facts._db()) as db:
        db.execute("INSERT INTO policy_facts(lender, lender_key, product, fact, value, status, source, effective_until) "
                   "VALUES (?,?,?,?,?,?, 'kg-diag-test', ?)", (lender, key(lender), "Home Loan", "ltv", "80%", status, until))
        db.commit()


def _search(monkeypatch, paths=(), dropped="", selected=True):
    def fake(q, loan_type=None, use_llm=True, **kw):
        assert use_llm is False                                   # the diagnosis never calls the model
        cands = [SimpleNamespace(doc=SimpleNamespace(metadata={"source": p}), dropped=dropped, selected=selected,
                                 rerank=0.1) for p in paths]
        return SimpleNamespace(candidates=cands)
    monkeypatch.setattr(retrieval, "retrieve", fake)


def _result(gid):
    out = kd.diagnose(gid)
    return out["result"], {s["step"].split(".")[0]: s["status"] for s in out["steps"]}, out


def test_nothing_in_the_app_is_genuinely_missing(lender, monkeypatch):
    _search(monkeypatch)
    res, steps, out = _result(_gap(lender))
    assert res == kd.MISSING and steps["2"] == "problem" and "Ask the lender's RM" in out["next"]


def test_facts_waiting_for_approval_are_an_ingestion_problem(lender, monkeypatch):
    _fact(lender)
    res, steps, out = _result(_gap(lender))
    assert res == kd.INGESTION and "wait for approval" in out["steps"][0]["detail"]


def test_expired_facts_are_outdated(lender):
    _fact(lender, status="approved", until=(date.today() - timedelta(days=3)).isoformat())
    assert _result(_gap(lender))[0] == kd.OUTDATED


def test_a_document_without_the_lender_tag_is_an_ingestion_problem(lender, monkeypatch):
    _doc(lender, bank="")                                         # names the lender, tagged with none
    res, steps, _ = _result(_gap(lender))
    assert res == kd.INGESTION and steps["3"] == "problem"


def test_a_document_for_another_loan_type(lender):
    _doc(lender, product="Personal Loan")
    res, steps, out = _result(_gap(lender))
    assert res == kd.INGESTION and "Personal Loan" in out["steps"][-1]["detail"]


def test_no_active_version_and_expired_versions(lender):
    _doc(lender, status="ARCHIVED")
    assert _result(_gap(lender))[0] == kd.INGESTION
    other = f"{lender} b"
    _doc(other, until=(date.today() - timedelta(days=1)).isoformat())
    assert _result(_gap(other))[0] == kd.OUTDATED


def test_not_indexed_is_an_ingestion_problem(lender):
    _doc(lender, indexed=False)
    res, steps, _ = _result(_gap(lender))
    assert res == kd.INGESTION and steps["5"] == "problem"


def test_indexed_but_not_found_by_the_search_is_retrieval(lender, monkeypatch):
    _doc(lender)
    _search(monkeypatch, paths=["somewhere/else.pdf"])
    res, steps, _ = _result(_gap(lender))
    assert res == kd.RETRIEVAL and steps["6"] == "problem"


def test_found_but_filtered_out_is_retrieval(lender, monkeypatch):
    path = _doc(lender)
    _search(monkeypatch, paths=[path], dropped="older edition")
    res, _, out = _result(_gap(lender))
    assert res == kd.RETRIEVAL and "older edition" in out["steps"][-1]["detail"]


def test_found_by_the_search_but_no_rules_means_the_rules_were_never_extracted(lender, monkeypatch):
    path = _doc(lender)
    _search(monkeypatch, paths=[path])
    res, steps, out = _result(_gap(lender))
    assert res == kd.INGESTION and steps["6"] == "ok" and "extract them as policy facts" in out["steps"][-1]["detail"]


def test_a_failed_search_is_not_called_missing(lender, monkeypatch):
    _doc(lender)
    monkeypatch.setattr(retrieval, "retrieve", lambda *a, **k: 1 / 0)
    res, steps, _ = _result(_gap(lender))
    assert steps["6"] == "unknown" and res == kd.INGESTION         # never "retrieval" or "missing" on an outage


def test_customer_detail_gaps_are_not_applicable(lender):
    assert _result(_gap(lender, kg.CUSTOMER_DATA_MISSING))[0] == kd.NOT_APPLICABLE


def test_the_route_saves_the_result_on_the_gap_for_the_dashboard(lender, monkeypatch):
    _search(monkeypatch)
    a, au = _admin()
    gid = _gap(lender)
    out = a.post(f"/api/admin/kg/gaps/{gid}/diagnose").json()
    assert out["result"] == kd.MISSING
    assert a.get(f"/api/admin/kg/gaps/{gid}").json()["diagnosis"]["result"] == kd.MISSING
    assert a.get("/api/admin/kg/summary", params={"lender": lender}).json()["diagnosed"] == {kd.MISSING: 1}
    assert a.post("/api/admin/kg/gaps/999999999/diagnose").status_code == 404
