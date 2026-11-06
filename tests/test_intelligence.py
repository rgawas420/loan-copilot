"""The shared turn context (app/intelligence): off does nothing, shadow records and changes no answer, partners never
see it, and a failure in it never reaches an answer."""
import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

import app.rag.chat as chat
from app import intelligence
from app.core.config import get_settings
from app.intelligence import context
from app.main import app
from app.services import audit, doc_chat_store as store, rag_debug
from tests.test_api import ADMIN, HL, no_kb
from tests.test_chat_stream import DOCS, FakeLLM, _events, _kb, _user
from tests.test_doc_chat_answer import _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)


def _mode(monkeypatch, value):
    monkeypatch.setattr(get_settings(), "ai_engine", value)


def _last_trace(user_id):
    with closing(rag_debug._conn()) as c:
        row = c.execute("SELECT data FROM rag_traces WHERE user_id=? ORDER BY ts DESC LIMIT 1", (user_id,)).fetchone()
    return json.loads(row["data"])


def _ask_new_chat(monkeypatch, question="Axis home loan code?"):
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": FakeLLM())
    _kb(monkeypatch, DOCS)
    c, u = _user()
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": question})
    assert r.status_code == 200
    return u, [(k, p) for k, p in _events(r.text) if k != "usage"], r.text


@pytest.mark.parametrize("value,expected", [("", "off"), ("off", "off"), ("nonsense", "off"), ("SHADOW", "shadow"),
                                            (" on ", "on")])
def test_only_known_values_switch_it_on(monkeypatch, value, expected):
    _mode(monkeypatch, value)
    assert intelligence.mode() == expected


def test_it_is_off_unless_switched_on():
    assert type(get_settings()).model_fields["ai_engine"].default == "off"


def test_new_chat_answers_are_the_same_in_every_mode(monkeypatch):
    _user()                                     # the very first account is an admin, who also receives sources
    seen = {}
    for value in ("off", "shadow", "on"):
        _mode(monkeypatch, value)
        _, events, _ = _ask_new_chat(monkeypatch)
        seen[value] = events
    assert seen["off"] == seen["shadow"]
    on = [(k, {x: y for x, y in p.items() if x != "verification"}) if k == "state" else (k, p) for k, p in seen["on"]]
    assert on == seen["off"]                    # on adds the verification status, and nothing else
    assert "verification" in dict(seen["on"])["state"]


def test_new_chat_trace_gets_the_context_only_when_active(monkeypatch):
    _mode(monkeypatch, "off")
    u, _, _ = _ask_new_chat(monkeypatch)
    assert "intelligence" not in _last_trace(u["id"])
    _mode(monkeypatch, "shadow")
    u, _, text = _ask_new_chat(monkeypatch)
    turn = _last_trace(u["id"])["intelligence"]
    assert turn["engine"] == "shadow" and turn["chat_type"] == "new_chat"
    assert turn["intent"] and turn["verification"] == context.NOT_ASSESSED and turn["rule_versions"] == {}
    assert "intelligence" not in text and "not_assessed" not in text        # never sent to the partner


def test_every_new_chat_exit_is_recorded_small_talk_too(monkeypatch):
    _mode(monkeypatch, "shadow")
    u, _, _ = _ask_new_chat(monkeypatch, "hi")
    assert _last_trace(u["id"])["intelligence"]["intent"] == context.SMALLTALK


def test_a_failure_in_the_context_never_reaches_the_answer(monkeypatch):
    _mode(monkeypatch, "shadow")

    def boom(data):
        raise RuntimeError("broken")
    monkeypatch.setattr(context, "_from_chat", boom)
    u, events, _ = _ask_new_chat(monkeypatch)
    assert any(k == "token" for k, _ in events) and "intelligence" not in _last_trace(u["id"])
    assert context.for_document_answer({"calc": 5}) == {}
    assert context.for_recommendation("c", None, {}) is None


def test_the_context_holds_no_input_values():
    data = {"mode": "kb", "calculation": {"calcs": [{"formula": "foir", "result": 0.4, "status": "computed",
                                                     "inputs": {"income": "₹1,23,456"}, "missing": []}]}}
    turn = context._from_chat(data).to_dict()
    assert turn["calculations"][0]["inputs"] == ["income"] and "1,23,456" not in json.dumps(turn)
    assert turn["intent"] == context.CALCULATION


def test_lender_outcomes_are_kept_as_name_and_outcome_only():
    data = {"mode": "kb", "profile": {"fields": {"loan_type": "LAP"}},
            "lender_outcomes": [{"lender": "Bank A", "outcome": "not_eligible", "failed": ["CIBIL: 640"]}]}
    turn = context._from_chat(data)
    assert turn.product == "LAP" and turn.intent == context.CUSTOMER_CASE
    assert turn.lenders == [{"lender": "Bank A", "outcome": "not_eligible"}]


def test_document_chat_answers_are_the_same_and_only_the_saved_meta_differs(monkeypatch):
    runs = {}
    for value in ("off", "shadow"):
        _mode(monkeypatch, value)
        c, u, sid, llm = _setup(monkeypatch, admin=False)
        ev, text, sources = _ask(c, sid, "What is the processing fee?")
        runs[value] = (text, sources, [k for k, _ in ev], llm.prompts, store.messages(u["id"], sid)[-1]["meta"])
        got = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()
        assert "intelligence" not in json.dumps(got)                     # the partner's view never has it
    assert runs["off"][:3] == runs["shadow"][:3]
    assert [p.split("DOCUMENT PASSAGES")[0] for p in runs["off"][3]] == [p.split("DOCUMENT PASSAGES")[0] for p in runs["shadow"][3]]
    assert "intelligence" not in runs["off"][4]
    turn = runs["shadow"][4]["intelligence"]
    assert turn["chat_type"] == "document_chat" and turn["intent"] == context.DOCUMENT_QUESTION


def test_document_context_keeps_formula_ids_not_input_values():
    meta = {"calc": [{"formula_id": "foir", "version": 2, "inputs": {"income": {"value": 123456}},
                      "result": {"value": 0.4, "status": "computed"}, "hypothetical": False}],
            "lenders": {"loan_type": "LAP", "outcomes": [{"lender": "Bank A", "outcome": "eligible"}]}, "case": "v1"}
    _settings = get_settings()
    old, _settings.ai_engine = _settings.ai_engine, "shadow"
    try:
        turn = context.for_document_answer(meta)["intelligence"]
    finally:
        _settings.ai_engine = old
    assert turn["intent"] == context.LENDER_MATCH and turn["product"] == "LAP" and turn["case_version"] == "v1"
    assert turn["calculations"][0]["version"] == 2 and "123456" not in json.dumps(turn)


def test_a_recommendation_is_the_same_and_the_context_goes_to_the_audit_log(monkeypatch):
    no_kb(monkeypatch)
    client = TestClient(app)
    _mode(monkeypatch, "off")
    off = client.post("/api/recommend", json={"case": HL}).json()
    assert client.get("/api/audit", headers=ADMIN).json()[0]["intelligence"] is None
    _mode(monkeypatch, "shadow")
    on = client.post("/api/recommend", json={"case": HL}).json()
    assert off == on and "intelligence" not in on
    row = client.get("/api/audit", headers=ADMIN).json()[0]
    turn = json.loads(row["intelligence"])
    assert turn["chat_type"] == "recommendation" and turn["product"] == "Home Loan"
    assert turn["lenders"][0] == {"lender": on["top_lender"], "outcome": on["status"]} and len(turn["lenders"]) > 1
    assert "Ravi" not in row["intelligence"]


def test_the_audit_column_is_added_to_an_older_database(tmp_path, monkeypatch):
    import sqlite3
    db = tmp_path / "old.db"
    with closing(sqlite3.connect(db)) as c:
        c.execute("CREATE TABLE audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, case_id TEXT, loan_type TEXT, "
                  "status TEXT, source TEXT, trace TEXT)")
        c.commit()
    monkeypatch.setattr(get_settings(), "audit_db", db)
    audit.init_db()
    audit.init_db()                                                       # a second start changes nothing
    audit.log_recommendation("c", "LAP", "Strong Match", "rules", [])
    assert audit.recent()[0]["intelligence"] is None
