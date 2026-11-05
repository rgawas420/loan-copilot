"""Natural wording reaches the right route (app/rag/spelling.py; Hindi / Marathi in Document Chat via
app/rag/language.py): a misspelt or Hinglish question takes the route its correct English form takes, so a
whole-period figure is still computed from every transaction, never from a sample of passages. The messages are
the ones partners write (spec of 2026-11-02). The route checks read the corrected text; nothing else changes."""
import pytest

from app.rag import (calc_question, cross_check, doc_calc, doc_policy, doc_route, financials, gst, income_docs,
                     language, profile, spelling, statement)
from tests.test_doc_calc import no_models  # noqa: F401
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401
from tests.test_doc_route import A, _meta, daily_statement


# ------------------------------------------------------------------ the corrector
@pytest.mark.parametrize("typed, meant", [
    ("calculate avrage bank balnce", "calculate average bank balance"),
    ("find all credts in this statment", "find all credits in this statement"),
    ("find transection in statment", "find transaction in statement"),
    ("cheque bounse kitne hai", "cheque bounce kitne hai"),
    ("calclate loan eligibilty", "calculate loan eligibility"),
    ("custmer incom is 2 lakh", "customer income is 2 lakh"),
    ("calulate dscr and foir", "calculate dscr and foir"),
    ("summery of the statment", "summary of the statement"),
    ("compair bank credits with gst turnover", "compare bank credits with gst turnover"),
    ("averge monthly balence", "average monthly balance"),
    ("intrest rate and tenur", "interest rate and tenure"),
    ("vehical loan", "vehicle loan"),
    ("avg bal of the txns", "average balance of the transactions"),
])
def test_misspelt_finance_words_are_corrected(typed, meant):
    assert spelling.fix(typed) == meant


@pytest.mark.parametrize("text", [
    "Bajaj Finance Pune RM", "HDFC Bank Kotak Mahindra Shriram Poonawalla Piramal Aditya Birla",
    "statement of account for Rajesh Gawas", "Balaji Traders paid 26,511 on 3 May", "Sanjay Santosh Manager",
    "ICICI LAP 1.2 cr 9.5% 15 years 85k", "at least 6 months salary credited", "debts and debited amounts",
    "what is the latest rate", "pending landing trading spending lending", "transfer the loan", "trans union cibil",
    "customer ko kitna loan mil sakta hai?", "Income 2L hai, existing EMI 40k, FOIR calculate karo.",
])
def test_names_numbers_and_real_words_are_never_changed(text):
    assert spelling.fix(text) == text


def test_empty_text():
    assert spelling.fix("") == "" and spelling.fix(None) == ""


# ------------------------------------------------------------------ each route check: typo == correct spelling
PAIRS = [
    ("calculate avrage bank balnce", "calculate average bank balance"),
    ("find all credts in this statment", "find all credits in this statement"),
    ("how many cheque bounses", "how many cheque bounces"),
    ("total depostis and withdrawls", "total deposits and withdrawals"),
    ("calclate loan eligibilty on this statment", "calculate loan eligibility on this statement"),
    ("summery of the balance sheet", "summary of the balance sheet"),
    ("compair gst turnover with bank credits", "compare gst turnover with bank credits"),
    ("calulate the current ratio and dscr from financials", "calculate the current ratio and dscr from financials"),
    ("what documents are mising for lap", "what documents are missing for lap"),
    ("check the custmer against this policy", "check the customer against this policy"),
]
CHECKS = {
    "doc_calc.wanted": lambda q: doc_calc.wanted(q, None),
    "doc_calc.product_eligibility": doc_calc.product_eligibility,
    "statement.wanted": lambda q: statement.wanted(q, False),
    "financials.wanted": lambda q: financials.wanted(q, False),
    "gst.wanted": gst.wanted, "gst.wants_bank": gst.wants_bank, "gst.wants_books": gst.wants_books,
    "gst.appraisal": gst.appraisal, "income_docs.wanted": income_docs.wanted, "cross_check.wanted": cross_check.wanted,
    "doc_policy.wanted": doc_policy.wanted, "doc_policy.wants_documents": doc_policy.wants_documents,
}


@pytest.mark.parametrize("typed, clean", PAIRS)
def test_every_route_check_reads_a_typo_like_the_correct_spelling(typed, clean):
    for name, check in CHECKS.items():
        assert check(typed) == check(clean), (name, typed)


def test_document_chat_routes_misspelt_whole_period_questions_to_every_transaction():
    stmt = [{"id": "s"}]
    import app.rag.doc_coverage as cov
    orig, cov.transactions = cov.transactions, (lambda f: [1])
    try:
        for typed in ("calculate avrage bank balnce", "find all credts in this statment", "how many cheque bounses",
                      "total depostis this month", "averge monthly balence", "summery of the statment"):
            assert doc_route.classify(typed, stmt).kind == doc_route.WHOLE_PERIOD, typed
        assert doc_route.classify("Who paid 26,511 on 3 May?", stmt).kind == doc_route.SPECIFIC   # unchanged
    finally:
        cov.transactions = orig


def test_new_chat_calculation_and_customer_detection_tolerate_typos():
    assert calc_question.detect("calulate dscr pat 12L depreciaton 3L intrest 4L repayment 10L")
    assert calc_question.detect("currnt ratio for current assets 50 lakh and current liabilities 40 lakh")
    clean = "Salaried customer income 85,000 a month wants a 40 lakh home loan in Pune, which bank can fund him?"
    typed = "Salaried custmer incom 85,000 a month wants a 40 lakh home loan in Pune, which bank can fund him?"
    assert profile.detect(typed) == profile.detect(clean)


# ------------------------------------------------------------------ end to end in Document Chat
def test_a_misspelt_abb_question_gets_the_statement_analysis_over_every_transaction(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("hdfc.txt", daily_statement(*A, "HDFC")),))
    _ask(c, sid, "calculate avrage bank balnce")
    assert _meta(u, sid)["route"] == "whole_period"
    prompt = llm.prompts[0]
    assert "#### DAILY ABB TABLE" in prompt and "WHOLE-PERIOD QUESTION" in prompt
    assert "calculate avrage bank balnce" in prompt          # the model reads the user's own words


def test_a_hinglish_question_is_routed_in_english_and_answered_in_hinglish(monkeypatch):
    seen = []
    monkeypatch.setattr(language, "_translate", lambda q: seen.append(q) or "What is the total of credits in this statement?")
    c, u, sid, llm = _setup(monkeypatch, files=(("hdfc.txt", daily_statement(*A, "HDFC")),))
    asked = "is statement me total credit kitna aaya hai batao"
    _ask(c, sid, asked)
    assert seen == [asked]                                     # translated once, for routing and search
    assert _meta(u, sid)["route"] == "whole_period"
    prompt = llm.prompts[0]
    assert "#### MONTHLY TABLE" in prompt or "STATEMENT ANALYSIS" in prompt
    assert asked in prompt                                     # the user's own words still reach the model
    assert language.rules("hi-latn").split("\n")[0] in prompt   # and the answer is asked for in Hinglish


def test_an_english_question_is_never_translated(monkeypatch):
    monkeypatch.setattr(language, "_translate", lambda q: (_ for _ in ()).throw(AssertionError("translated")))
    c, u, sid, llm = _setup(monkeypatch, files=(("hdfc.txt", daily_statement(*A, "HDFC")),))
    _ask(c, sid, "What is the total of credits in this statement?")
    assert _meta(u, sid)["route"] == "whole_period"
