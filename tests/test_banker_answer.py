"""A question asking only for bankers ("Bajaj home loan RM in Pune") is answered with the app's own table: no
passage search and no answer-writing model call. A question asking anything more still goes to the model."""
import pytest

import app.rag.bankers as bankers
import app.rag.chat as chat
import app.rag.followup as followup
import app.rag.retrieval as retrieval
import app.rag.states as states
from app.services import source_policy

AUG = "03 - Banker & RM Lists/Pan India RM List Aug 2026.xlsx"


def _match(n=12):
    rows = [(AUG, f"Lender Name: Lender {i:02d} | Type of Loan: Car Loan | City*: Pune | Bank/ NBFC RM Name: RM {i} | "
                  f"Bank/ NBFC RM Contact No: 90000{i:05d}") for i in range(n)]
    m = bankers.Match(loan_type="Car Loan", city="Pune", products=["Car Loan"])
    m = bankers.rank(m, rows, {AUG: {"title": "Pan India RM List Aug 2026"}}, {})
    m.source = "directory"
    return m


@pytest.fixture
def searched(monkeypatch):
    """Records whether the passage search ran; the banker directory returns _match()."""
    calls = []
    monkeypatch.setattr(retrieval, "vector_hits", lambda *a, **k: calls.append("vector") or [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda *a, **k: calls.append("keyword") or [])
    monkeypatch.setattr(chat, "_banker_question", lambda q, plan: _match())
    return calls


def test_a_banker_only_question_is_answered_with_the_apps_table(searched):
    prep = chat.Prepared("kb", "car loan RM contacts in Pune", {}, {}, None, [], [], "", use_llm=False)
    assert prep.banker_table and prep.direct and searched == []
    text = prep.direct
    assert "**Car loan bankers in Pune**" in text and "The best 10 of 12 matched bankers" in text
    assert "| 1 | Lender 00 | RM 0 [S1] | 9000000000 | Car Loan |" in text
    assert followup.read_lenders(text) == ([f"Lender {i:02d}" for i in range(10)], ["Lender 10", "Lender 11"])
    post = prep.finish(text)
    assert [s["ref"] for s in post["sources"]] == ["S1"]          # admins can open the RM list
    info = states.decide(prep, post, None)
    assert info["state"] == states.ANSWER_VERIFIED and info["more_bankers"]["remaining"] == 2


def test_a_question_asking_more_than_bankers_goes_to_the_model(searched):
    prep = chat.Prepared("kb", "car loan RM in Pune and their CIBIL cutoff", {}, {}, None, [], [], "", use_llm=False)
    assert not prep.banker_table and not prep.direct
    assert "BANKER MATCH" in prep.context


@pytest.mark.parametrize("question", [
    "car loan RM contacts in Pune",
    "car loan RM in Pune and their CIBIL cutoff",
])
def test_channel_partner_sees_only_five_ranked_contacts(searched, monkeypatch, question):
    monkeypatch.setattr(chat, "is_channel_partner", lambda: True)
    prep = chat.Prepared("kb", question, {}, {}, None, [], [], "", use_llm=False)
    assert prep.bankers.total == 12
    assert [b.phone for b in prep.bankers.top] == [f"90000{i:05d}" for i in range(5)]
    text = prep.direct or prep.context
    assert "9000000004" in text and "9000000005" not in text
    assert "Show more bankers" not in text
    assert "more_bankers" not in states.decide(prep, prep.finish(prep.direct or ""), None)


def test_channel_partner_result_shares_one_limit_across_lenders():
    partner = {"role": "user", "account_type": "partner"}
    result = {"rm_contacts": {"lenders": [
        {"lender": "First", "bankers": [1, 2, 3]},
        {"lender": "Second", "bankers": [4, 5, 6]},
    ]}}
    lenders = source_policy.result_for(partner, result)["rm_contacts"]["lenders"]
    assert [row["bankers"] for row in lenders] == [[1, 2, 3], [4, 5]]
    assert result["rm_contacts"]["lenders"][1]["bankers"] == [4, 5, 6]


def test_answer_marks_pending_lists_and_escapes_cells():
    m = _match(3)
    m.top[0].name, m.top[0].branch = "A | B", "Baner"
    text = bankers.answer(m, pending=True)
    assert "3 matched bankers, newest RM lists first." in text and "Show more bankers" not in text
    assert "| A / B | 9000000000 | Car Loan | Branch: Baner |" in text
    assert "pending admin approval" in text
