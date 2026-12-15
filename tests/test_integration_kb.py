"""Integration: knowledge-base routes over HTTP, with the services, database and metering behind them.

- POST /api/kb/ask: visitor, user and admin; usage is metered to the right account; sources only for admins;
  a plan without knowledge-base answers is refused.
- POST /api/bankers/more: the next page of bankers, plan check, a failing RM list read.
- Admin: approve / revoke imported documents (and the audit trail), aliases reaching the matchers.
The model and vector search are stand-ins (no network, no tokens spent)."""
import uuid

import pytest
from fastapi.testclient import TestClient

import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.main import app
from app.rag import bankers, entities, metering
from app.services import accounts, aliases, billing
from app.services import banker_directory as bd
from tests.test_bankers import _many
from tests.test_billing import DOCS, UsageLLM, _ledger
from tests.test_kb_approval import DRIVE, OWN, folder  # noqa: F401  (fixture: a KB folder with one Drive import)


def _client(name="user"):
    for _ in range(2):                              # the very first account is an admin: take another one
        c = TestClient(app)
        u = c.post("/api/auth/register", json={"email": f"{name}-{uuid.uuid4().hex[:8]}@example.com", "name": name,
                                               "password": "correct-horse"}).json()["user"]
        if u["role"] != "admin":
            return c, u
    raise AssertionError("no ordinary account")


def _admin():
    c, u = _client("kbadmin")
    accounts.update_user(u["id"], -1, role="admin")
    return c, u


def _no_rag_plan(user_id):
    plan = billing.save_plan({"name": f"NoKB{uuid.uuid4().hex[:6]}", "price_minor": 0, "token_limit": 100_000,
                              "requests_per_minute": 1000, "max_concurrent": 100, "rag_enabled": False})
    billing.assign_plan(user_id, plan["id"])


@pytest.fixture
def kb(monkeypatch):
    llm = UsageLLM(callbacks=[metering.callback])
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(d, 0.8) for d in DOCS])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    return llm


# ------------------------------------------------------------------ /api/kb/ask
def test_kb_ask_answers_and_meters_each_account(kb):
    c, u = _client("asker")
    r = c.post("/api/kb/ask", json={"question": "Axis home loan code?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "6159MUM" in body["answer"] and body["sources"] == []          # partners never see source files
    row = _ledger(u["id"])[-1]
    assert (row["input_tokens"], row["output_tokens"], row["usage_source"]) == (1250, 680, "provider")
    assert c.get("/api/usage/current").json()["used"] == 1930


def test_kb_ask_shows_sources_to_admins_only(kb):
    ac, _ = _admin()
    body = ac.post("/api/kb/ask", json={"question": "Axis home loan code?"}).json()
    assert body["sources"] and "Code Book.xlsx" in str(body["sources"])


def test_kb_ask_works_for_a_visitor_within_the_anonymous_allowance(kb):
    r = TestClient(app).post("/api/kb/ask", json={"question": "Axis home loan code?"})
    assert r.status_code == 200 and r.json()["sources"] == []


def test_kb_ask_is_refused_on_a_plan_without_knowledge_base_answers(kb):
    c, u = _client("nokb")
    _no_rag_plan(u["id"])
    r = c.post("/api/kb/ask", json={"question": "Axis home loan code?"})
    assert r.status_code == 403 and "rag_not_in_plan" in r.text
    assert _ledger(u["id"]) == []                                        # nothing spent


def test_kb_ask_validates_its_input(kb):
    c, _ = _client()
    assert c.post("/api/kb/ask", json={"question": "x"}).status_code == 422
    assert c.post("/api/kb/ask", json={"question": "q" * 501}).status_code == 422


def test_a_failing_model_is_a_clean_error_and_nothing_is_left_reserved(monkeypatch, kb):
    def boom(*a, **k):
        raise ValueError("provider exploded")
    monkeypatch.setattr(chat, "run", boom)
    c, u = _client("unlucky")
    r = c.post("/api/kb/ask", json={"question": "Axis home loan code?"})
    assert r.status_code == 502 and "exploded" not in r.text
    from app.services.db import transaction
    with transaction() as db:
        open_ = db.execute("SELECT COUNT(*) FROM ai_requests WHERE user_id=? AND status='reserved'", (u["id"],)).fetchone()[0]
    assert open_ == 0


# ------------------------------------------------------------------ /api/bankers/more
def test_more_bankers_pages_through_the_ranking(monkeypatch):
    monkeypatch.setattr(bankers, "find", lambda p, city, lenders=None, exclude=None, top=bankers.TOP: _many(35, p))
    assert TestClient(app).post("/api/bankers/more", json={"products": ["Car Loan"], "city": "Pune"}).status_code == 401
    pc, _ = _client()                       # a Channel Partner's answer lists five bankers, no "Show more" (24dd930)
    assert pc.post("/api/bankers/more", json={"products": ["Car Loan"], "city": "Pune"}).status_code == 403
    c, u = _client()
    accounts.update_user(u["id"], -1, role="support_manager")     # staff still page through the ranking
    first = c.post("/api/bankers/more", json={"products": ["Car Loan"], "city": "Pune"}).json()
    assert len(first["rows"]) == 20 and first["next"] == 20 and "path" not in first["rows"][0]
    last = c.post("/api/bankers/more", json={"products": ["Car Loan"], "city": "Pune", "offset": first["next"]}).json()
    assert len(last["rows"]) == 5 and last["next"] is None
    assert c.post("/api/bankers/more", json={"products": ["Car Loan"], "city": ""}).status_code == 422
    assert c.post("/api/bankers/more", json={"products": ["Car Loan"], "city": "Pune", "offset": 10001}).status_code == 422


def test_more_bankers_respects_the_plan_and_survives_a_read_failure(monkeypatch):
    c, u = _client()
    accounts.update_user(u["id"], -1, role="support_manager")

    def broken(*a, **k):
        raise OSError("RM list file locked")
    monkeypatch.setattr(bankers, "find", broken)
    r = c.post("/api/bankers/more", json={"products": ["Car Loan"], "city": "Pune"})
    assert r.status_code == 503 and "locked" not in r.text
    _no_rag_plan(u["id"])
    assert c.post("/api/bankers/more", json={"products": ["Car Loan"], "city": "Pune"}).status_code == 403


# ------------------------------------------------------------------ admin: approval and aliases
def test_approving_an_import_over_http_is_recorded(folder):
    ac, admin = _admin()
    r = ac.post("/api/admin/kb/approve", json={"paths": [DRIVE, OWN]}).json()
    assert r["approved"] == [DRIVE] and r["errors"][0]["path"] == OWN
    events = ac.get("/api/admin/kb/audit", params={"action": "approval"}).json()["events"]
    assert [(e["path"], e["actor"]) for e in events] == [(DRIVE, admin["email"])]
    assert ac.post("/api/admin/kb/approve", json={"paths": [DRIVE], "revoke": True}).json()["approved"] == [DRIVE]
    from app.services import kb_versions
    assert kb_versions.authority_map()[DRIVE]["approval"] == "pending"
    assert ac.post("/api/admin/kb/approve", json={"paths": []}).status_code == 422


def test_an_alias_added_over_http_reaches_the_matchers(monkeypatch):
    monkeypatch.setattr(bd, "rebuild_quietly", lambda: None)
    ac, _ = _admin()
    try:
        assert entities.find_banks("bhfl rm in pune") == []
        assert ac.post("/api/admin/kb/aliases", json={"kind": "bank", "alias": "BHFL",
                                                      "canonical": "Bajaj Finserv"}).status_code == 200
        assert entities.find_banks("bhfl rm in pune") == ["Bajaj Finserv"]
        listed = ac.get("/api/admin/kb/aliases").json()["aliases"]
        assert any(a["alias"].lower() == "bhfl" and a["canonical"] == "Bajaj Finserv" for a in listed)
        taken = ac.post("/api/admin/kb/aliases", json={"kind": "bank", "alias": "hdfc", "canonical": "ICICI Bank"})
        assert taken.status_code == 400 and "HDFC Bank" in taken.json()["detail"]
        assert ac.post("/api/admin/kb/aliases", json={"kind": "lender", "alias": "xy", "canonical": "Y"}).status_code == 422
        assert ac.post("/api/admin/kb/aliases/remove", json={"kind": "bank", "alias": "BHFL"}).json() == {"removed": True}
        assert entities.find_banks("bhfl rm in pune") == []
        assert ac.post("/api/admin/kb/aliases/remove", json={"kind": "bank", "alias": "BHFL"}).status_code == 404
    finally:
        for a in aliases.listing():
            aliases.remove(a["kind"], a["alias"])
