"""Answer validation (app/intelligence/validator.py): invented rates, wrong lender status and altered figures are caught on
both chats, an answer never shows an unchecked lender claim as verified, and nothing runs unless AI_ENGINE=on."""
import pytest

import app.rag.bankers as bankers_mod
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.core.config import get_settings
from app.intelligence import bands, context, validator as v
from app.rag import doc_calc, lender_eligibility as le, live_check, states
from app.services import doc_chat_store as store
from tests.test_chat_stream import FakeLLM, _events, _user
from tests.test_doc_chat_answer import FakeLLM as DocLLM, _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)
from tests.test_doc_lenders import _fact, _lender_kb
from tests.test_profile import AUG, PROFILE_Q, _match, _profile
from langchain_core.documents import Document


def _on(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_engine", "on")


def T(lender="Bank A", band=None, passages=(), **values):
    return v.Truth(lender, band, {k: set(x) for k, x in values.items()}, list(passages))


@pytest.fixture(autouse=True)
def names(monkeypatch):
    monkeypatch.setattr(v, "_names", lambda n: [__import__("re").compile(n, __import__("re").I)])


def _kinds(answer, *truths, typed=""):
    return [(i.lender, i.kind) for i in v.check(answer, list(truths), typed)]


# ------------------------------------------------------------------ status claims
@pytest.mark.parametrize("answer,truth", [
    ("Bank A is eligible for this customer.", bands.CONDITIONAL),
    ("Bank A is a Policy Match.", bands.NOT_VERIFIED),
    ("Bank A is eligible.", bands.NOT_ELIGIBLE),
    ("Bank A is a Strong Match.", bands.NOT_ELIGIBLE),
    ("Bank A is possible with a credit check.", bands.NOT_ELIGIBLE),
    ("Bank A is possible with a credit check.", bands.NOT_VERIFIED),
    ("Bank A is not eligible.", bands.NOT_VERIFIED),
    ("Bank A is not suitable.", bands.CONDITIONAL),
    ("Bank A rejected this profile.", bands.ELIGIBLE)])
def test_a_wrong_status_is_caught(answer, truth):
    assert _kinds(answer, T(band=truth)) == [("Bank A", "status")]


@pytest.mark.parametrize("answer,truth", [
    ("Bank A is eligible.", bands.ELIGIBLE),
    ("Bank A is not eligible.", bands.NOT_ELIGIBLE),
    ("Bank A is conditional on a credit check.", bands.CONDITIONAL),
    ("Bank A is unverified: its rules are not loaded.", bands.NOT_VERIFIED),
    ("Bank A: unverified, a detail is missing.", bands.CONDITIONAL),        # saying less is not a false claim
    ("Bank A needs a credit check.", bands.ELIGIBLE),
    ("Bank A has an RM in Pune.", bands.NOT_ELIGIBLE),
    ("Indicative eligibility with Bank A is about 50 lakh.", bands.NOT_VERIFIED)])
def test_a_true_or_modest_claim_passes(answer, truth):
    assert _kinds(answer, T(band=truth)) == []


def test_a_lender_the_app_did_not_assess_has_no_status_to_check():
    assert _kinds("Bank A is eligible.", T(band=None)) == []


def test_a_sentence_comparing_lenders_is_left_alone():
    assert _kinds("Bank A is eligible but Bank B is not.", T("Bank A", bands.NOT_ELIGIBLE), T("Bank B", bands.ELIGIBLE)) == []


def test_each_sentence_is_read_on_its_own():
    got = _kinds("Bank A is eligible. Bank B is eligible.", T("Bank A", bands.ELIGIBLE), T("Bank B", bands.NOT_ELIGIBLE))
    assert got == [("Bank B", "status")]


def test_a_table_row_belongs_to_the_lender_in_its_first_cell():
    table = "| Lender | Outcome | Reason |\n|---|---|---|\n| Bank A | Not Suitable - fails a loaded rule | Bank B accepts it |"
    assert _kinds(table, T("Bank A", bands.NOT_ELIGIBLE), T("Bank B", bands.ELIGIBLE)) == []
    assert _kinds(table, T("Bank A", bands.CONDITIONAL), T("Bank B", bands.ELIGIBLE)) == [("Bank A", "status")]


def test_the_row_number_column_is_skipped():
    table = "| # | Lender | Status |\n|---|---|---|\n| 1 | Bank A | Eligible |"
    assert _kinds(table, T(band=bands.NOT_VERIFIED)) == [("Bank A", "status")]


# ------------------------------------------------------------------ values
@pytest.mark.parametrize("answer,metric", [
    ("Bank A offers an ROI of 8.1%.", "roi"), ("Bank A's interest rate is 7.9%.", "roi"), ("Bank A LTV is up to 95%.", "ltv"),
    ("Bank A allows FOIR up to 90%.", "foir"), ("Bank A tenure is up to 40 years.", "tenure"),
    ("Bank A ROI is 8.5% to 12%.", "roi")])
def test_an_invented_value_is_caught(answer, metric):
    truth = T(roi=[8.5, 9.5], ltv=[75.0], foir=[55.0], tenure=[20.0])
    assert _kinds(answer, truth) == [("Bank A", "value")]


@pytest.mark.parametrize("answer", [
    "Bank A offers an ROI of 8.5%.", "Bank A ROI is 9% for salaried.", "Bank A rate 8.5% to 9.5%.", "Bank A LTV is 75%.",
    "Bank A allows FOIR up to 55%.", "Bank A tenure is up to 20 years.", "Bank A has 12% market share."])
def test_an_approved_value_passes(answer):
    assert _kinds(answer, T(roi=[8.5, 9.5], ltv=[75.0], foir=[55.0], tenure=[20.0])) == []


def test_a_value_in_a_passage_about_that_lender_passes_one_about_another_does_not():
    answer = "Bank A offers an ROI of 8.1%."
    assert _kinds(answer, T(passages=["Bank A home loan ROI 8.1% onwards"])) == []
    truths = v.Truth("Bank A", None, {}, [])                  # the passage belongs to Bank B, so it is not in Bank A's evidence
    assert _kinds(answer, truths) == [("Bank A", "value")]


def test_what_the_partner_typed_passes():
    assert _kinds("Bank A at ROI 7.5% gives this EMI.", T(), typed="what if Bank A offers 7.5%?") == []


def test_a_table_column_is_read_by_its_header():
    table = "| Lender | ROI | LTV |\n|---|---|---|\n| Bank A | 8.1% | 75% |"
    assert _kinds(table, T(roi=[8.5], ltv=[75.0])) == [("Bank A", "value")]
    assert _kinds(table.replace("8.1%", "8.5%"), T(roi=[8.5], ltv=[75.0])) == []


def test_a_percentage_unrelated_to_a_lender_term_is_ignored():
    assert _kinds("The customer's FOIR is 42%, and the bankers include one at Bank C.", T("Bank A")) == []


# ------------------------------------------------------------------ last resort
def test_repair_drops_only_failing_lines_and_says_so():
    answer = "Intro.\nBank A is eligible.\nBank B is fine."
    issues = v.check(answer, [T(band=bands.NOT_ELIGIBLE)])
    out = v.repair(answer, issues)
    assert "Bank A" not in out and "Intro." in out and "Bank B is fine." in out and v.REMOVED_NOTE in out
    assert v.repair(answer, []) == answer


# ------------------------------------------------------------------ the status
POST = {"sources": [{"source": "a.pdf", "source_type": "OFFICIAL_POLICY"}], "unsupported_figures": [], "contact_mismatches": [],
        "invalid_citations": [], "not_found": False}
HIGH = {"level": "high"}


def _status(post=POST, state=states.ANSWER_VERIFIED, conf=HIGH, strength="", shown=(), removed=0, conflict=False):
    return v.for_chat(post, state, conf, strength, list(shown), removed, conflict)["status"]


def test_verified_needs_everything():
    assert _status() == v.VERIFIED
    assert _status(shown=[bands.ELIGIBLE]) == v.VERIFIED


@pytest.mark.parametrize("kw", [
    {"conf": None}, {"conf": {"level": "medium"}}, {"state": states.STALE_SOURCE}, {"shown": [bands.CONDITIONAL]},
    {"shown": [bands.ELIGIBLE, bands.NOT_VERIFIED]},
    {"post": {**POST, "sources": []}},
    {"post": {**POST, "sources": [{"source": "a.pdf", "source_type": "RATE_SHEET"}]}},
    {"post": {**POST, "sources": [{"source": "a.pdf", "source_type": "OFFICIAL_POLICY", "warnings": ["OCR, not verified"]}]}},
    {"post": {**POST, "sources": [{"source": "Structured policy facts"}]}},
    {"post": {**POST, "sources": [{"app": True, "title": "Calculated by the app"}]}}])
def test_anything_open_is_conditional(kw):
    assert _status(**kw) == v.CONDITIONAL


def test_approved_values_from_the_lenders_own_source_can_be_verified():
    assert _status({**POST, "sources": [{"source": "Structured policy facts"}]}, strength="official") == v.VERIFIED


@pytest.mark.parametrize("kw", [
    {"post": {**POST, "unsupported_figures": ["₹9 lakh"]}}, {"post": {**POST, "contact_mismatches": ["98"]}},
    {"post": {**POST, "invalid_citations": ["S9"]}}, {"removed": 1}, {"conf": {"level": "low"}}, {"conflict": True}])
def test_a_gap_is_insufficient_evidence(kw):
    assert _status(**kw) == v.INSUFFICIENT


def test_nothing_found_is_not_verified():
    assert _status({**POST, "not_found": True}) == v.NOT_VERIFIED


def test_high_confidence_never_stands_in_for_evidence():
    assert _status({**POST, "sources": []}, conf=HIGH) == v.CONDITIONAL


def test_document_chat_stops_at_conditional_until_claims_are_checked():
    assert v.for_document(False, [], 0)["status"] == v.CONDITIONAL
    assert v.for_document(False, ["₹5 lakh"], 0)["status"] == v.INSUFFICIENT
    assert v.for_document(False, [], 1)["status"] == v.INSUFFICIENT
    assert v.for_document(True, [], 0)["status"] == v.NOT_VERIFIED


# ------------------------------------------------------------------ New Chat, end to end
DOC = Document(page_content="Source: Axis policy.pdf | Bank: Axis Bank\nAxis Bank home loan ROI 8.75% for salaried customers.",
               metadata={"source": "Axis policy.pdf", "corpus": "urban_money", "bank": "Axis Bank"}, id="p1")


class Scripted(FakeLLM):
    """Writes the first answer, then the rewrite when asked for one."""

    def __init__(self, first, rewrite=None):
        super().__init__((first,))
        self.rewrite, self.invokes = rewrite, []

    def invoke(self, msgs):
        self.invokes.append(msgs)
        return type("R", (), {"content": self.rewrite if self.rewrite is not None else self.pieces[0]})()


@pytest.fixture
def kb(monkeypatch):
    monkeypatch.setattr(v, "_names", lambda n: [__import__("re").compile(__import__("re").escape(x), __import__("re").I)
                                                for x in {n, n.split()[0]}])
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOC, 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(retrieval, "bank_keyword_hits", lambda q, k, banks: [])
    monkeypatch.setattr(retrieval, "raw_hits", lambda q, k: [])
    monkeypatch.setattr(live_check, "enabled", lambda: False)


def _ask_chat(monkeypatch, llm, q="What is the Axis Bank home loan ROI?"):
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    monkeypatch.setattr(chat, "_llm", lambda required=True: llm)
    c, _ = _user()
    return _events(c.post("/api/chat/stream", json={"mode": "kb", "question": q}).text)


def _final(events):
    text = "".join(p for k, p in events if k == "token")
    for k, p in events:
        if k == "replace":
            text = p
    return text


def test_new_chat_rewrites_an_invented_rate_once(monkeypatch, kb):
    _on(monkeypatch)
    llm = Scripted("Axis Bank home loan ROI is 7.2% [S1].", "Axis Bank home loan ROI is 8.75% [S1].")
    ev = _ask_chat(monkeypatch, llm)
    assert len(llm.invokes) == 1 and "ROI 7.2 for Axis Bank" in llm.invokes[0][-1].content
    assert "8.75%" in _final(ev) and "7.2%" not in _final(ev)


def test_new_chat_removes_a_rate_the_rewrite_keeps_and_never_calls_it_verified(monkeypatch, kb):
    _on(monkeypatch)
    llm = Scripted("Axis Bank home loan ROI is 7.2% [S1].")
    ev = _ask_chat(monkeypatch, llm)
    text = _final(ev)
    assert "7.2%" not in text and v.REMOVED_NOTE in text
    assert dict(ev)["state"]["verification"]["status"] == v.INSUFFICIENT


def test_new_chat_altered_figure_is_flagged_as_insufficient(monkeypatch, kb):
    _on(monkeypatch)
    ev = _ask_chat(monkeypatch, Scripted("The Axis Bank processing fee is ₹49,999 [S1]."))
    assert dict(ev)["state"]["verification"]["status"] == v.INSUFFICIENT


def test_new_chat_a_clean_answer_is_never_verified_without_an_official_source(monkeypatch, kb):
    _on(monkeypatch)
    ev = _ask_chat(monkeypatch, Scripted("Axis Bank home loan ROI is 8.75% [S1]."))
    assert _final(ev).startswith("Axis Bank home loan ROI is 8.75%")
    assert dict(ev)["state"]["verification"]["status"] == v.CONDITIONAL


@pytest.mark.parametrize("mode", ["off", "shadow"])
def test_nothing_runs_unless_on(monkeypatch, kb, mode):
    monkeypatch.setattr(get_settings(), "ai_engine", mode)
    monkeypatch.setattr(v, "check", lambda *a: pytest.fail("checked while not on"))
    llm = Scripted("Axis Bank home loan ROI is 7.2% [S1].")
    ev = _ask_chat(monkeypatch, llm)
    assert "verification" not in dict(ev)["state"]
    assert "7.2%" in _final(ev) or llm.invokes


def test_a_wrong_status_in_a_customer_case_is_removed_and_follow_ups_keep_working(monkeypatch, kb):
    _on(monkeypatch)
    monkeypatch.setattr(bankers_mod, "find", lambda *a, **k: _match([
        (AUG, "Lender Name: Axis Bank | Type of Loan: Home Loan | City*: Pune | Bank/ NBFC RM Name: Ajit | "
              "Bank/ NBFC RM Contact No: 8983240885")]))
    prep = chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=_profile())
    assert prep.profile.eligibility[0]["band"] == bands.NOT_VERIFIED
    answer = ("**Indicative eligibility: about ₹90 lakh**\n\nAxis Bank is eligible for this customer.\n\n"
              + prep.profile.sections(prep.bankers)[0][1])
    post = prep.finish(answer)
    assert [i.kind for i in post["lender_issues"]] == ["status"]
    out = prep.anchored(answer, post)
    assert "is eligible for this customer" not in out and prep.removed == 1
    assert prep.verification(prep.finish(out), states.ANSWER_VERIFIED, HIGH)["status"] == v.INSUFFICIENT


def test_the_status_reaches_the_turn_context():
    turn = context._from_chat({"mode": "kb", "state": {"state": "ANSWER_VERIFIED", "verification": {"status": v.CONDITIONAL}}})
    assert turn.verification == v.CONDITIONAL


# ------------------------------------------------------------------ Document Chat, end to end
def _doc_setup(monkeypatch, answer, fixed=None):
    llm = DocLLM(answer=answer, fixed=fixed)
    c, u, sid, _ = _setup(monkeypatch, llm)
    monkeypatch.setattr(doc_calc, "facts", lambda files, use_llm=True: ([_fact("statement.salary_latest", 90000, source="hdfc.pdf")], {}))
    monkeypatch.setattr(v, "_names", lambda n: [__import__("re").compile(__import__("re").escape(n), __import__("re").I)])

    def results(fields, lenders):
        return [{"lender": "Bank A", "outcome": le.NOT_ELIGIBLE, "label": le.LABELS[le.NOT_ELIGIBLE], "failed": ["CIBIL: low"],
                 "missing": [], "deviations": []}]
    _lender_kb(monkeypatch, results)
    _ask(c, sid, "The customer is salaried, LAP needed in Pune.")
    return c, u, sid, llm


Q = "Based on these documents, which banks can provide LAP to this customer?"


def test_document_chat_rewrites_a_wrong_lender_status(monkeypatch):
    _on(monkeypatch)
    c, u, sid, llm = _doc_setup(monkeypatch, "Bank A is eligible for this customer.", "Bank A is not suitable: CIBIL is low.")
    ev, _, _ = _ask(c, sid, Q)
    assert any(k == "replace" and "not suitable" in p for k, p in ev)
    assert store.messages(u["id"], sid)[-1]["text"] == "Bank A is not suitable: CIBIL is low."


def test_document_chat_removes_a_wrong_status_the_rewrite_keeps(monkeypatch):
    _on(monkeypatch)
    c, u, sid, _ = _doc_setup(monkeypatch, "Bank A is eligible for this customer.", "Bank A is eligible for this customer.")
    ev, _, _ = _ask(c, sid, Q)
    m = store.messages(u["id"], sid)[-1]
    assert "is eligible" not in m["text"] and v.REMOVED_NOTE in m["text"]
    assert m["meta"]["verification_status"]["status"] == v.INSUFFICIENT
    assert dict(ev)["message"]["verification_status"]["status"] == v.INSUFFICIENT
    got = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"][-1]
    assert got["verification_status"]["status"] == v.INSUFFICIENT


def test_document_chat_invented_rate_is_caught(monkeypatch):
    _on(monkeypatch)
    c, u, sid, _ = _doc_setup(monkeypatch, "Bank A offers an ROI of 6.1%.", "Bank A offers an ROI of 6.1%.")
    _ask(c, sid, Q)
    assert "6.1" not in store.messages(u["id"], sid)[-1]["text"].split("Note")[0]


def test_document_chat_altered_figure_is_insufficient(monkeypatch):
    _on(monkeypatch)
    c, u, sid, _ = _setup(monkeypatch, DocLLM(answer="The processing fee is ₹49,999 [D1].", fixed="The processing fee is ₹49,999 [D1]."))
    _ask(c, sid, "What is the processing fee?")
    assert store.messages(u["id"], sid)[-1]["meta"]["verification_status"]["status"] == v.INSUFFICIENT


def test_document_chat_a_clean_answer_is_conditional_not_verified(monkeypatch):
    _on(monkeypatch)
    c, u, sid, _ = _setup(monkeypatch)
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    assert dict(ev)["message"]["verification_status"]["status"] == v.CONDITIONAL


def test_document_chat_questions_outside_lender_matching_skip_the_lender_check(monkeypatch):
    _on(monkeypatch)
    monkeypatch.setattr(v, "check", lambda *a: pytest.fail("a document's own rates are not lender claims"))
    c, u, sid, _ = _setup(monkeypatch, DocLLM(answer="HDFC charges a processing fee of 1% of the loan amount plus GST [D1]."))
    _ask(c, sid, "What is the processing fee?")


def test_document_chat_with_the_flag_off_has_no_status(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_engine", "off")
    c, u, sid, _ = _setup(monkeypatch)
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    assert "verification_status" not in dict(ev)["message"]
    assert "verification_status" not in store.messages(u["id"], sid)[-1]["meta"]


def test_a_failure_in_the_check_leaves_the_answer(monkeypatch, kb):
    _on(monkeypatch)

    def boom(*a):
        raise RuntimeError("broken")
    monkeypatch.setattr(v, "check", boom)
    assert "8.75%" in _final(_ask_chat(monkeypatch, Scripted("Axis Bank home loan ROI is 8.75% [S1].")))


