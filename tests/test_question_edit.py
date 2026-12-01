"""Editing a sent question: the loan case forgets what the removed messages said (the main risk: an edited income must
not live on), a refused edit changes nothing, and nothing removed comes back."""
from contextlib import closing, contextmanager

from app.api import routes
from app.rag import case_memory
from app.services import accounts, loan_cases, rag_debug, usage
from tests.test_support import _admin, _new, _user

ASK = "Which bank can provide a LAP loan to a self-employed customer in Pune? Monthly income is 50,000"


@contextmanager
def _answering(cid, mid):
    token = rag_debug.message_link.set((cid, mid))
    try:
        yield
    finally:
        rag_debug.message_link.reset(token)


def _say(uid, cid, mid, text):
    """One message through the resolver, as the chat stream runs it while answering mid."""
    with _answering(cid, mid):
        r = case_memory.resolve(text, uid, cid).commit()
    if r.case and r.case.id:
        loan_cases.tag(uid, cid, mid, r.case.id)
    return r


def _q(i, text, mode="kb"):
    return {"id": f"q{i}", "role": "user", "text": text, "mode": mode}


def _a(i, text="An answer."):
    return {"id": f"a{i}", "role": "assistant", "kind": "answer", "mode": "kb", "text": text, "replyTo": f"q{i}"}


def _chat(c, messages, title="Chat"):
    return c.post("/api/conversations", json={"title": title, "data": {"messages": messages}}).json()["id"]


def _facts(uid, cid):
    cases = loan_cases.cases(uid, cid)
    return next((x for x in cases if x.active), None), cases


def _edit(c, cid, mid, text, **extra):
    return c.post(f"/api/conversations/{cid}/edit", json={"message_id": mid, "text": text, **extra})


def _messages(c, cid):
    return c.get(f"/api/conversations/{cid}").json()["data"]["messages"]


def test_an_edited_figure_does_not_live_on():
    c, u = _user()
    cid = _chat(c, [_q(1, ASK), _a(1), _q(2, "CIBIL is 750"), _a(2)])
    _say(u["id"], cid, "a1", ASK)
    _say(u["id"], cid, "a2", "CIBIL is 750")
    assert _facts(u["id"], cid)[0].facts["cibil"] == "750"

    edited = ASK.replace("50,000", "80,000")
    r = _edit(c, cid, "q1", edited)
    assert r.status_code == 200, r.text
    assert loan_cases.cases(u["id"], cid) == []                    # the case came from the removed exchange
    assert [m["id"] for m in _messages(c, cid)] == ["q1"] and _messages(c, cid)[0]["text"] == edited

    case = _say(u["id"], cid, "a9", edited).case                   # the new answer's turn
    assert "80,000" in case.facts["monthly_income"] and "cibil" not in case.facts
    assert "50,000" not in str([h["value"] for h in case.history])


def test_a_middle_edit_restores_what_it_replaced_and_drops_what_came_after():
    c, u = _user()
    cid = _chat(c, [_q(1, ASK), _a(1), _q(2, "Sorry, monthly income is 60,000"), _a(2), _q(3, "CIBIL is 750"), _a(3)])
    _say(u["id"], cid, "a1", ASK)
    _say(u["id"], cid, "a2", "Sorry, monthly income is 60,000")
    _say(u["id"], cid, "a3", "CIBIL is 750")
    assert "60,000" in _facts(u["id"], cid)[0].facts["monthly_income"]

    assert _edit(c, cid, "q2", "What documents are needed?").status_code == 200
    case = _facts(u["id"], cid)[0]
    assert "50,000" in case.facts["monthly_income"] and "cibil" not in case.facts
    assert case.facts["loan_type"]                                 # what the kept question said stays
    assert not [h for h in case.history if h["superseded_by"]]
    assert [m["id"] for m in _messages(c, cid)] == ["q1", "a1", "q2"]
    assert set(loan_cases.message_cases(u["id"], cid)) == {"a1"}   # a removed answer no longer counts for any case


def test_facts_from_before_they_knew_their_message_are_matched_by_their_text():
    c, u = _user()
    cid = _chat(c, [_q(1, ASK), _a(1), _q(2, "CIBIL is 750"), _a(2)])
    _say(u["id"], cid, "a1", ASK)
    _say(u["id"], cid, "a2", "CIBIL is 750")
    with closing(accounts._conn()) as db:                          # as rows stored before this feature look
        db.execute("UPDATE loan_case_facts SET message_id=NULL")
        db.execute("UPDATE loan_cases SET message_id=NULL")
        db.commit()
    assert _edit(c, cid, "q2", "What is the tenure?").status_code == 200
    case = _facts(u["id"], cid)[0]
    assert "cibil" not in case.facts and "50,000" in case.facts["monthly_income"]


def test_a_repeated_question_keeps_the_facts_of_the_earlier_one():
    c, u = _user()
    cid = _chat(c, [_q(1, ASK), _a(1), _q(2, ASK), _a(2)])
    _say(u["id"], cid, "a1", ASK)
    with closing(accounts._conn()) as db:
        db.execute("UPDATE loan_case_facts SET message_id=NULL")
        db.execute("UPDATE loan_cases SET message_id=NULL")
        db.commit()
    assert _edit(c, cid, "q2", "Something else entirely").status_code == 200
    assert "50,000" in _facts(u["id"], cid)[0].facts["monthly_income"]


def test_case_sheet_values_stay_and_a_chain_stays_joined():
    c, u = _user()
    cid = _chat(c, [_q(1, ASK), _a(1), _q(2, "Sorry, monthly income is 60,000"), _a(2)])
    _say(u["id"], cid, "a1", ASK)
    _say(u["id"], cid, "a2", "Sorry, monthly income is 60,000")
    case = _facts(u["id"], cid)[0]
    with _answering(cid, "a2"):                                    # a sheet change synced during the removed answer
        loan_cases.record(u["id"], cid, case.id, {"monthly_income": "₹70,000"}, {"monthly_income": 70000.0},
                          kind="case_sheet", source="case sheet")
    assert _edit(c, cid, "q2", "What documents are needed?").status_code == 200
    case = _facts(u["id"], cid)[0]
    assert "70,000" in case.facts["monthly_income"]                # the sheet would not write it again
    assert [h["value"] for h in case.history if h["superseded_by"]] and "60,000" not in str(case.history)
    assert sum(1 for h in case.history if not h["superseded_by"] and h["field"] == "monthly_income") == 1


def test_the_case_of_the_latest_remaining_answer_is_active_again():
    c, u = _user()
    second = "Another customer, salaried in Mumbai, needs a home loan"
    cid = _chat(c, [_q(1, ASK), _a(1), _q(2, second), _a(2)])
    first = _say(u["id"], cid, "a1", ASK).case
    assert _say(u["id"], cid, "a2", second).case.id != first.id
    r = _edit(c, cid, "q2", "What documents are needed?")
    assert r.status_code == 200 and r.json()["loan_case"]["id"] == first.id
    active, cases = _facts(u["id"], cid)
    assert active.id == first.id and len(cases) == 1


def test_a_refused_edit_changes_nothing(monkeypatch):
    c, u = _user()
    msgs = [_q(1, ASK), _a(1), _q(2, "CIBIL is 750"), _a(2)]
    cid = _chat(c, msgs)
    _say(u["id"], cid, "a1", ASK)
    _say(u["id"], cid, "a2", "CIBIL is 750")

    def refuse(*a, **k):
        raise usage.QuotaError(429, "quota_exceeded", "You have used your allowance.", plan="Free")
    monkeypatch.setattr(usage, "reserve", refuse)
    r = _edit(c, cid, "q1", "Changed question")
    assert r.status_code == 429 and r.json()["detail"]["code"] == "quota_exceeded"
    assert [m["text"] for m in _messages(c, cid)] == [m["text"] for m in msgs]
    assert _facts(u["id"], cid)[0].facts["cibil"] == "750"


def test_the_check_itself_uses_no_allowance():
    """The limit check reserves and releases: its row is 'refused', which no allowance count includes, and it holds no
    reservation. The new answer's own request is what counts."""
    from app.services.db import read
    c, u = _user()
    cid = _chat(c, [_q(1, ASK), _a(1)])
    assert _edit(c, cid, "q1", "Changed question").status_code == 200
    with read() as db:
        rows = [dict(r) for r in db.execute("SELECT status, actual_tokens FROM ai_requests WHERE user_id=?", (u["id"],))]
        ledger = db.execute("SELECT COUNT(*) FROM usage_ledger WHERE user_id=?", (u["id"],)).fetchone()[0]
    assert len(rows) == 1 and rows[0]["status"] == "refused" and not rows[0]["actual_tokens"] and ledger == 0


def test_only_typed_questions_with_only_chat_after_them_can_be_edited():
    c, u = _user()
    intake = {"id": "u1", "role": "user", "text": "Salaried", "mode": "answer"}
    note = {"id": "n1", "role": "assistant", "kind": "question", "text": "City?", "key": "city"}
    result = {"id": "r1", "role": "assistant", "kind": "result", "text": "Top lender"}
    cid = _chat(c, [_q(1, ASK), _a(1), intake, note, _q(2, "Later"), _a(2), result, _q(3, "After the card"), _a(3)])
    assert _edit(c, cid, "u1", "Self-employed").status_code == 400          # an intake answer
    assert _edit(c, cid, "q1", "Changed").status_code == 400                # intake came after it
    assert _edit(c, cid, "q2", "Changed").status_code == 400                # a recommendation came after it
    assert _edit(c, cid, "a3", "Changed").status_code == 404                # not a question
    assert _edit(c, cid, "nope", "Changed").status_code == 404
    assert _edit(c, cid, "q3", "After the card").status_code == 400         # unchanged
    assert _edit(c, cid, "q3", "Changed").status_code == 200
    other, _ = _user("Other")
    assert _edit(other, cid, "q3", "Mine now").status_code == 404
    assert c.post(f"/api/conversations/{cid}/edit", json={"message_id": "q3", "text": "x" * 20_001}).status_code == 422   # MAX_CHAT_INPUT_CHARS


def test_attachments_and_mode_stay_on_the_edited_question():
    c, _ = _user()
    q = {**_q(1, "Read this", "ask"), "attachments": [{"id": "f1", "name": "x.pdf"}]}
    cid = _chat(c, [q, _a(1)])
    assert _edit(c, cid, "q1", "Read this carefully").status_code == 200
    kept = _messages(c, cid)[0]
    assert kept["attachments"][0]["id"] == "f1" and kept["mode"] == "ask" and kept["text"] == "Read this carefully"


def test_an_older_tab_cannot_bring_removed_messages_back():
    c, _ = _user()
    msgs = [_q(1, ASK), _a(1), _q(2, "Second"), _a(2)]
    cid = _chat(c, msgs)
    stale = c.get(f"/api/conversations/{cid}").json()["data"]
    rev = _edit(c, cid, "q1", "Changed question").json()["rev"]
    assert c.patch(f"/api/conversations/{cid}", json={"data": stale}).status_code == 409
    assert [m["id"] for m in _messages(c, cid)] == ["q1"]
    fresh = c.get(f"/api/conversations/{cid}").json()["data"]
    assert fresh["rev"] == rev
    fresh["messages"].append(_a(1))
    assert c.patch(f"/api/conversations/{cid}", json={"data": fresh}).status_code == 200   # this tab keeps saving
    assert c.patch(f"/api/conversations/{cid}", json={"title": "Renamed"}).status_code == 200


def test_the_title_follows_the_first_question_only_while_it_is_automatic():
    c, _ = _user()
    cid = _chat(c, [_q(1, "**Old question**"), _a(1), _q(2, "Second"), _a(2)], title="**Old question**")
    r = _edit(c, cid, "q2", "Second changed", title="Second changed", auto_title="Second")
    assert r.json()["conversation"]["title"] == "**Old question**"          # not the first question
    r = _edit(c, cid, "q1", "New question", title="New question", auto_title="Old question")
    assert r.json()["conversation"]["title"] == "New question"              # also a title with pasted Markdown

    c.patch(f"/api/conversations/{cid}", json={"title": "My own name"})
    r = _edit(c, cid, "q1", "Third wording", title="Third wording", auto_title="New question")
    assert r.json()["conversation"]["title"] == "My own name"


def test_a_ticket_about_a_removed_answer_survives():
    a, _ = _admin()
    c, _ = _user()
    cid = _chat(c, [_q(1, "Axis code?"), _a(1, "6159MUM")])
    ticket = _new(c, "Is this right?", "ai_answer", ai_conversation_id=cid, ai_message_id="a1")
    assert _edit(c, cid, "q1", "HDFC code?").status_code == 200
    kept = c.get(f"/api/support/conversations/{ticket['id']}").json()
    assert kept["context"]["answer"] == "6159MUM" and kept["status"] == "open"
    assert a.get(f"/api/admin/support/conversations/{ticket['id']}").json()["context"]["question"] == "Axis code?"


def test_the_chat_stream_records_which_answer_wrote_a_fact(monkeypatch):
    """The real path: the link comes from the request and the stream, not from a test helper. Then a real edit."""
    from tests.test_chat_stream import FakeLLM, _events
    import app.rag.chat as chat
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": FakeLLM())
    c, u = _user()
    text = "Which bank can give a LAP to a self-employed customer in Pune? Monthly income is 50,000"
    cid = _chat(c, [_q(1, text), {**_a(1), "text": ""}])
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": text, "conversation_id": cid, "message_id": "a1"})
    assert r.status_code == 200, r.text
    assert [k for k, _ in _events(r.text)][-1] == "done", r.text[-300:]
    with closing(accounts._conn()) as db:
        facts = db.execute("SELECT field, message_id FROM loan_case_facts WHERE user_id=?", (u["id"],)).fetchall()
        made = db.execute("SELECT message_id FROM loan_cases WHERE user_id=?", (u["id"],)).fetchall()
    assert facts and {f["message_id"] for f in facts} == {"a1"} and [m["message_id"] for m in made] == ["a1"]
    assert "monthly_income" in {f["field"] for f in facts}

    assert _edit(c, cid, "q1", text.replace("50,000", "80,000")).status_code == 200
    assert loan_cases.cases(u["id"], cid) == []
