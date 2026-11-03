"""Document Chat: a newer copy of a file already in the chat (app/rag/doc_versions.py). The app suggests it, the
partner decides: "replace" keeps the older file but stops using it (and "use again" brings it back), "keep both"
stops the suggestion. Until then answers are told the two overlap. Nothing is deleted or overwritten."""
from fastapi.testclient import TestClient

from app.main import app
from app.rag import doc_versions
from app.services import accounts, doc_chat_store as store
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)


def _statement(account="XXXXXXXX9876", months=(4, 5, 6), year=26) -> bytes:
    lines, bal = ["HDFC BANK LTD   Statement of account", f"Account No : {account}", "Opening Balance 20,000.00"], 20000.0
    for mo in months:
        for day, text, amount, sign in ((1, f"NEFT CR-ACME CORP SALARY {mo:02d}", 60000, 1),
                                        (5, "NACH-HDFC BANK LTD EMI 4455", 10000, -1),
                                        (15, "UPI-GROCERY STORE", 2000, -1), (28, "ATM CASH WDL", 3000, -1)):
            bal += sign * amount
            lines.append(f"{day:02d}/{mo:02d}/{year} {text:<40} {amount:,.2f}   {bal:,.2f}")
    return "\n".join(lines).encode()


def _view(c, sid):
    return c.get(f"/api/doc-chat/sessions/{sid}").json()


def _ids(c, sid):
    return {f["name"]: f["id"] for f in _view(c, sid)["files"]}


def test_fingerprints_are_read_by_code():
    s = doc_versions.read(_statement().decode())
    assert (s.kind, s.key, s.label) == ("bank_statement", "acct:9876", "account ending 9876")
    assert (s.start.month, s.end.month) == (4, 6)
    itr = doc_versions.read("ITR-V Acknowledgement\nPAN: ABCDE1234F\nAssessment Year: 2024-25\nGross total income 9,00,000")
    assert (itr.kind, itr.key, itr.period) == ("itr", "pan:ABCDE1234F", "AY 2024-25")
    gst = doc_versions.read("Form GSTR-3B\nGSTIN: 27ABCDE1234F1Z5\nTax period: April 2024\nOutward supplies 12,00,000")
    assert (gst.kind, gst.key, gst.period) == ("gst_return", "gstin:27ABCDE1234F1Z5:3B", "April 2024")
    assert doc_versions.read("Processing fee: 1% of the loan amount").kind == ""


def test_an_overlapping_statement_of_the_same_account_is_suggested_and_nothing_else(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("old.txt", _statement(months=(4, 5, 6))),
                                                ("new.txt", _statement(months=(5, 6, 7))),
                                                ("other-account.txt", _statement("XXXX1111", (4, 5, 6))),
                                                ("next-quarter.txt", _statement(months=(10, 11, 12)))))
    sug = _view(c, sid)["suggestions"]
    assert [(s["file_name"], s["replaces_name"]) for s in sug] == [("new.txt", "old.txt")]
    assert "account ending 9876" in sug[0]["reason"] and "overlapping" in sug[0]["reason"]


def test_until_the_partner_decides_the_answer_is_told_the_files_overlap(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("old.txt", _statement(months=(4, 5, 6))),
                                                ("new.txt", _statement(months=(5, 6, 7)))))
    _ask(c, sid, "What are the total credits?")
    assert "FILE VERSIONS" in llm.prompts[-1] and "may be counted twice" in llm.prompts[-1]


def test_replace_keeps_the_older_file_but_answers_stop_using_it_and_use_again_brings_it_back(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("old.txt", _statement(months=(4, 5, 6))),
                                                ("new.txt", _statement(months=(5, 6, 7)))))
    ids = _ids(c, sid)
    r = c.post(f"/api/doc-chat/sessions/{sid}/files/{ids['new.txt']}/replaces", json={"other": ids["old.txt"]})
    assert r.status_code == 200 and r.json()["suggestions"] == []
    files = {f["name"]: f for f in r.json()["files"]}
    assert files["old.txt"]["superseded_by"] == ids["new.txt"] and files["new.txt"]["superseded_by"] is None
    assert [f["name"] for f in store.session_files(u["id"], sid)] == ["new.txt"]       # answers use the newer one
    _ask(c, sid, "What are the total credits?")
    assert "File: old.txt" not in llm.prompts[-1] and '"old.txt" was replaced by a newer copy' in llm.prompts[-1]
    r = c.post(f"/api/doc-chat/sessions/{sid}/files/{ids['old.txt']}/use-again")
    assert {f["name"]: f["superseded_by"] for f in r.json()["files"]} == {"old.txt": None, "new.txt": None}
    assert len(store.session_files(u["id"], sid)) == 2


def test_removing_the_newer_copy_brings_the_older_one_back(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("old.txt", _statement(months=(4, 5, 6))),
                                                ("new.txt", _statement(months=(5, 6, 7)))))
    ids = _ids(c, sid)
    c.post(f"/api/doc-chat/sessions/{sid}/files/{ids['new.txt']}/replaces", json={"other": ids["old.txt"]})
    c.delete(f"/api/doc-chat/sessions/{sid}/files/{ids['new.txt']}")
    assert [f["name"] for f in store.session_files(u["id"], sid)] == ["old.txt"]


def test_keep_both_stops_the_suggestion_and_the_overlap_note(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("old.txt", _statement(months=(4, 5, 6))),
                                                ("new.txt", _statement(months=(5, 6, 7)))))
    ids = _ids(c, sid)
    r = c.post(f"/api/doc-chat/sessions/{sid}/files/{ids['new.txt']}/keep-both", json={"other": ids["old.txt"]})
    assert r.json()["suggestions"] == [] and len(store.session_files(u["id"], sid)) == 2
    _ask(c, sid, "What are the total credits?")
    assert "FILE VERSIONS" not in llm.prompts[-1]


def test_earlier_answers_stay_when_a_file_is_replaced(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("old.txt", _statement(months=(4, 5, 6))),
                                                ("new.txt", _statement(months=(5, 6, 7)))))
    _ask(c, sid, "What are the total credits?")
    ids = _ids(c, sid)
    c.post(f"/api/doc-chat/sessions/{sid}/files/{ids['new.txt']}/replaces", json={"other": ids["old.txt"]})
    msgs = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["text"] == llm.answer


def test_nobody_else_can_replace_files_and_the_chat_takes_its_choices_with_it(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("old.txt", _statement(months=(4, 5, 6))),
                                                ("new.txt", _statement(months=(5, 6, 7)))))
    ids = _ids(c, sid)
    accounts.register("intruder-versions@example.com", "I", "correct-horse")
    c2 = TestClient(app)
    c2.post("/api/auth/login", json={"email": "intruder-versions@example.com", "password": "correct-horse"})
    r = c2.post(f"/api/doc-chat/sessions/{sid}/files/{ids['new.txt']}/replaces", json={"other": ids["old.txt"]})
    assert r.status_code == 404 and len(store.session_files(u["id"], sid)) == 2
    assert c.post(f"/api/doc-chat/sessions/{sid}/files/{ids['new.txt']}/replaces",
                  json={"other": ids["new.txt"]}).status_code == 400                  # not itself
    c.post(f"/api/doc-chat/sessions/{sid}/files/{ids['new.txt']}/replaces", json={"other": ids["old.txt"]})
    store.delete_session(u["id"], sid)
    from contextlib import closing
    with closing(store._conn()) as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM doc_file_versions WHERE session_id=?", (sid,)).fetchone()["n"] == 0
