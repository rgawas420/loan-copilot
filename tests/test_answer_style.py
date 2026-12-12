"""Natural-answer checks (NATURAL_ANSWERS_PROMPT.md stage 2): soft lender claims are read like plain ones
(app/intelligence/validator.py), claims of review, RM confirmation, approval or a guarantee go to the single rewrite and
are removed if they stay, robotic writing is only recorded (app/intelligence/answer_style.py), and with
NATURAL_ANSWERS=off nothing changes."""
import re

import pytest

from langchain_core.documents import Document

import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.core.config import get_settings
from app.intelligence import answer_style as st, bands, validator as v
from app.rag import live_check


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "on")


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "off")


@pytest.fixture(autouse=True)
def names(monkeypatch):
    monkeypatch.setattr(v, "_names", lambda n: [re.compile(n, re.I)])


def T(band):
    return v.Truth("Bank A", band, {}, [])


def _status(answer, band):
    return [i.kind for i in v.check(answer, [T(band)])]


# ------------------------------------------------------------------ soft lender claims
@pytest.mark.parametrize("answer, band", [
    ("Bank A should accept this case.", bands.CONDITIONAL),
    ("Bank A is a good fit for this customer.", bands.NOT_VERIFIED),
    ("Bank A will surely sanction it.", bands.CONDITIONAL),
    ("Bank A fits their policy on every point.", bands.NOT_VERIFIED),
    ("Bank A mein loan ho jayega.", bands.CONDITIONAL),
    ("Bank A madhe loan manjur hoil.", bands.NOT_VERIFIED),
    ("Bank A is unlikely to approve this.", bands.CONDITIONAL),
    ("Bank A won't fund this property.", bands.NOT_VERIFIED),
    ("Bank A is not a good fit.", bands.ELIGIBLE),
    ("Bank A is worth exploring first.", bands.NOT_ELIGIBLE),
    ("I would start with Bank A.", bands.NOT_ELIGIBLE),
])
def test_a_soft_claim_beyond_the_band_is_caught(on, answer, band):
    assert _status(answer, band) == ["status"]


@pytest.mark.parametrize("answer, band", [
    ("Bank A is worth exploring, but the amount needs checking with the RM.", bands.CONDITIONAL),
    ("I would start with Bank A and keep Bank B as the second option.", bands.NOT_VERIFIED),
    ("Approach Bank A first.", bands.CONDITIONAL),
    ("Bank A should accept this case.", bands.ELIGIBLE),
    ("Bank A is unlikely to approve this.", bands.NOT_ELIGIBLE),
    ("Bank A: not verified, but worth exploring with the RM.", bands.NOT_VERIFIED),
    ("Bank A cha process lavkar hoil.", bands.CONDITIONAL),     # "will be": not a claim about the case
    ("Bank A mein 8.5% ho jayega.", bands.CONDITIONAL),
])
def test_a_soft_claim_within_the_band_passes(on, answer, band):
    assert _status(answer, band) == []


@pytest.mark.parametrize("answer", ["Bank A should accept this case.", "Bank A is unlikely to approve this.",
                                    "I would start with Bank A."])
def test_off_soft_wording_is_not_read(off, answer):
    assert _status(answer, bands.NOT_ELIGIBLE if "start" in answer else bands.CONDITIONAL) == []


# ------------------------------------------------------------------ claims not on record
@pytest.mark.parametrize("answer", [
    "Our team has reviewed the case and it looks fine.",
    "A senior advisor checked the documents.",
    "I checked with the RM and the case is acceptable.",
    "We have confirmed this with the lender.",
    "The RM has confirmed the funding.",
    "Bank A's RM has approved the file.",
    "The loan is approved.",
    "Your loan has been sanctioned by Bank A.",
    "This is guaranteed approval.",
    "It will definitely be approved.",
])
def test_a_claim_not_on_record_is_an_accuracy_issue(answer):
    assert [i.kind for i in st.accuracy(answer)] == ["claim"]


@pytest.mark.parametrize("answer", [
    "No lender has approved this case yet.",
    "Final approval rests with the lender's credit team.",
    "Once the RM confirms the funding, apply.",
    "Confirm the maximum funding with the RM before login.",
    "The project is approved by HDFC, which helps.",              # the property's approval, not the loan's
    "I checked your bank statement: the ABB is ₹1.2 lakh.",       # the assistant read the document
    "Bank A offers pre-approved loans to salary account holders.",
    "It can't be approved until the overdue is cleared.",
    "| Bank A | Approved | 8.5% |",                               # a table row is the app's own, not prose
])
def test_a_denied_deferred_or_true_statement_is_not_a_claim(answer):
    assert st.accuracy(answer) == []


# ------------------------------------------------------------------ style notes (recorded only)
def test_a_stock_opener_is_noted():
    assert "stock_opener" in st.style("Based on the available data, Bank A looks good.")
    assert "stock_opener" in st.style("**According to the knowledge base**, the ROI is 8.5%.")
    assert st.style("I would start with Bank A.") == []


def test_more_than_two_questions_are_noted():
    two = "Does the customer have an overdue? Has any loan been settled?"
    assert st.style(two) == []
    assert st.style(two + " What is the property value?") == ["too_many_questions:3"]


def test_a_question_about_a_held_detail_is_noted_including_none_and_unknown():
    q = "What is the customer's CIBIL score? Any existing EMIs?"
    assert st.style(q, {"cibil": "745"}) == ["asks_held_detail:cibil"]
    assert st.style(q, {"existing_emi": "None"}) == ["asks_held_detail:existing_emi"]
    assert st.style(q, {"cibil": "Unknown"}) == ["asks_held_detail:cibil"]
    assert st.style(q, {}) == []


def test_a_repeated_sentence_and_a_label_stack_are_noted():
    s = "I would approach Bank A first because the CIBIL and age meet its rules."
    assert "repeated_sentence" in st.style(f"{s}\n\n### Lenders\n{s} [S1]")
    labels = "Status: open\nNot verified: rate\nAs per policy: LTV\nStatus: pending"
    assert "label_stack" in st.style(labels)


# ------------------------------------------------------------------ in New Chat
DOC = Document(page_content="Bank A home loan: salaried customers in Pune, CIBIL 700 and above.",
               metadata={"source": "bank_a.pdf", "title": "Bank A home loan"})


@pytest.fixture
def kb(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOC, 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(retrieval, "bank_keyword_hits", lambda q, k, banks: [])
    monkeypatch.setattr(retrieval, "raw_hits", lambda q, k: [])
    monkeypatch.setattr(live_check, "enabled", lambda: False)


def _prep():
    prep = chat.Prepared("kb", "Which lender should I approach first?", {}, {}, None, [], [], "", use_llm=False)
    prep.not_found = False                    # an answered question: the checks run on the model's text
    return prep


def test_new_chat_sends_a_claim_to_the_rewrite_and_removes_it_if_it_stays(on, kb):
    prep = _prep()
    answer = "I would start with Bank A.\n\nThe RM has confirmed the funding.\n\nKeep the ITRs ready."
    post = prep.finish(answer)
    assert [i.kind for i in post["style_issues"]] == ["claim"]
    assert chat.Prepared.problems(post) >= 1                     # goes to the existing single rewrite
    out = prep.anchored(answer, post)
    assert "RM has confirmed" not in out and v.REMOVED_NOTE in out and prep.removed == 1
    assert "I would start with Bank A." in out


def test_new_chat_records_style_without_a_rewrite(on, kb):
    prep = _prep()
    post = prep.finish("Based on the available data, I would start with Bank A.")
    assert post["style"] == ["stock_opener"] and post["style_issues"] == []
    assert chat.Prepared.problems(post) == 0


def test_the_trace_records_style_and_claims_for_the_answer_quality_tab(on, kb):
    prep = _prep()
    answer = "Based on the available data, the RM has confirmed the funding."
    t = prep.trace(answer, prep.finish(answer), None, {})
    assert t["answer_style"]["style"] == ["stock_opener"]
    assert len(t["answer_style"]["claims"]) == 1 and "confirmed by an RM" in t["answer_style"]["claims"][0]


def test_off_new_chat_runs_no_style_check(off, kb, monkeypatch):
    monkeypatch.setattr(st, "check", lambda *a: pytest.fail("checked while off"))
    post = _prep().finish("The RM has confirmed the funding.")
    assert "style" not in post and "style_issues" not in post
