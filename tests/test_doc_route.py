"""The hybrid evidence strategy of Document Chat (app/rag/doc_route.py): whole-period financial questions answered
from the app's structured data over every transaction (never a sum of top passages), several statements combined,
specific questions from their most relevant passages, and the search widened when the evidence is weak or the
answer is not found. Expected figures come from the generators below, never from what the parser read."""
import calendar
from datetime import date, timedelta
from types import SimpleNamespace

from app.rag import doc_calc, doc_chat_answer, doc_chat_search, doc_route
from app.rag.rules import rupees
from app.services import doc_chat_store as store
from tests.test_doc_calc import no_models  # noqa: F401  (rules-only statement labels, fresh analyses)
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401
from tests.test_doc_chat_process import FILLER, _pdf
from tests.test_large_documents import make_statement

START, END = date(2024, 4, 1), date(2024, 6, 30)       # three full months


def daily_statement(opening: float, credit: float, debit: float, tag: str) -> bytes:
    """One credit and one debit every day from START to END, in the labelled-row layout."""
    lines, bal, day, n = ["Page 1", f"Statement of account {tag}"], opening, START, 0
    while day <= END:
        for amt, col, who in ((credit, "Deposit (Cr)", f"NEFT/CUSTOMER{n % 40:02d}/{tag}"),
                              (debit, "Withdrawal (Dr)", f"NEFT/SUPPLIER{n % 30:02d}/{tag}")):
            bal = round(bal + amt if col.startswith("Deposit") else bal - amt, 2)
            n += 1
            lines.append(f"S.no: {n} | Transaction ID: {tag}{n:06d} | Transaction date: {day:%d-%b-%Y} | "
                         f"Description: {who} | {col}: {amt:.2f} | Available Balance: {bal:.2f}")
        day += timedelta(days=1)
    return ("\n".join(lines) + "\n").encode()


def _eod(opening, credit, debit, d: date) -> float:
    return opening + ((d - START).days + 1) * (credit - debit)


def _abb(accounts) -> float:
    """Combined ABB from the generators: the accounts' end-of-day balances on the 5th, 10th, 15th, 20th, 25th and
    last day of each month added, averaged per month, then over the months."""
    months = []
    for mo in (4, 5, 6):
        days = [date(2024, mo, d) for d in (5, 10, 15, 20, 25, calendar.monthrange(2024, mo)[1])]
        months.append(sum(sum(_eod(*acc, d) for d in days) / len(days) for acc in accounts))
    return sum(months) / len(months)


A, B = (100000.0, 1000.0, 400.0), (50000.0, 3000.0, 2500.0)
DAYS = (END - START).days + 1


def _meta(u, sid):
    return [m for m in store.messages(u["id"], sid) if m["role"] == "assistant"][-1]["meta"]


# ------------------------------------------------------------------ whole-period questions
def test_a_monthly_summary_of_a_large_statement_uses_every_transaction_not_passages(monkeypatch):
    text, exp = make_statement(1_180)                     # ~200,000 characters: far over every passage budget
    c, u, sid, llm = _setup(monkeypatch, files=(("icici.txt", text.encode()),))
    _ask(c, sid, "Give me a monthly summary")
    meta, prompt = _meta(u, sid), llm.prompts[0]
    assert meta["route"] == "whole_period" and meta["statements"] == 1
    assert "#### MONTH-WISE TABLE" in prompt and "WHOLE-PERIOD QUESTION" in prompt
    assert f"the app read ALL {exp['rows']} transactions" in prompt
    assert meta["search_chars"] == doc_chat_search.BUDGET_CHARS and not meta["sent_whole"]   # passages only to cite
    assert "calc" not in meta


def test_two_statements_are_combined_from_every_transaction(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("hdfc.txt", daily_statement(*A, "HDFC")),
                                                ("icici.txt", daily_statement(*B, "ICICI"))))
    _ask(c, sid, "What is the total turnover across both accounts?")
    prompt = llm.prompts[0]
    assert "COMBINED BANKING" in prompt
    assert "STATEMENT ANALYSIS (built by the app from the uploaded statement; copy exactly) — hdfc.txt" in prompt
    assert "STATEMENT ANALYSIS (built by the app from the uploaded statement; copy exactly) — icici.txt" in prompt
    gross = DAYS * (A[1] + B[1])
    assert f"Combined gross BTO: {rupees(gross)} over 3 months ({rupees(gross / 3)} a month)" in prompt
    assert f"**{rupees(DAYS * (A[2] + B[2]))}**" in prompt                     # combined debits, full months
    assert f"over 3 months" in prompt and rupees(_abb([A, B])) in prompt     # combined ABB
    assert _meta(u, sid)["route"] == "whole_period"


def test_abb_is_the_statement_analysis_not_a_one_formula_plan(monkeypatch):
    def no_plan(*a, **k):
        raise AssertionError("a plain whole-period figure is the statement analysis")
    monkeypatch.setattr(doc_calc, "run", no_plan)
    c, u, sid, llm = _setup(monkeypatch, files=(("hdfc.txt", daily_statement(*A, "HDFC")),))
    _ask(c, sid, "What is the ABB?")
    assert "#### DAILY ABB TABLE" in llm.prompts[0]


def test_calculate_the_statement_figures_is_the_statement_analysis(monkeypatch):
    """The production question of 2026-10-23: "calculate" with ABB, BTO, cheques, loan EMI and monthly entries is
    the statement analysis (a formula plan read "loan EMI" as a loan to compute and had no cheque counts)."""
    def no_plan(*a, **k):
        raise AssertionError("statement figures come from the statement analysis")
    monkeypatch.setattr(doc_calc, "run", no_plan)
    c, u, sid, llm = _setup(monkeypatch, files=(("statement.txt", daily_statement(*A, "ICICI")),))
    _ask(c, sid, "Read attached bank statement and calculate average bank balance (ABB), banking turnover (BTO), "
                 "inward and outward cheque count, loan emi, monthly credit and debit entries")
    prompt = llm.prompts[0]
    for block in ("#### DAILY ABB TABLE", "#### BTO TABLE", "#### CHEQUE TABLE", "#### EMI TOTAL", "#### MONTHLY TABLE"):
        assert block in prompt, block
    assert _meta(u, sid)["route"] == "whole_period"


def test_the_customers_question_on_a_total_amount_statement_is_the_analysis(monkeypatch):
    """The question asked of CA 139.pdf on 2026-11-05: it must reach the analysis, not a formula with missing inputs."""
    from tests.test_statement import _parsik

    def no_plan(*a, **k):
        raise AssertionError("statement figures come from the statement analysis")
    monkeypatch.setattr(doc_calc, "run", no_plan)
    c, u, sid, llm = _setup(monkeypatch, files=(("CA 139.txt", _parsik().encode()),))
    _ask(c, sid, "Read bank statement and provide ABB, and banking related insight on credit perspective")
    assert "#### DAILY ABB TABLE" in llm.prompts[0] and "#### CREDIT SIGNALS" in llm.prompts[0]
    assert "#### BTO TABLE" not in llm.prompts[0]
    assert _meta(u, sid)["route"] == "whole_period"


def test_pdf_reader_is_not_pymupdf_2():
    """PyMuPDF 2.0 moved every number's points and commas after its digits on a real bank statement ("200046.00"
    read as "20004600 ."), so no transaction was read and GST returns lost their figures (production, 2026-10-23).
    A simple generated PDF does not show it, so the version is checked; requirements.txt pins it below 2.0."""
    import pymupdf
    assert int(pymupdf.__version__.split(".")[0]) < 2, f"PyMuPDF {pymupdf.__version__}: check numbers on a real statement first"


def test_a_formula_on_a_statement_still_gets_the_calculation(monkeypatch):
    called = []
    monkeypatch.setattr(doc_calc, "run", lambda *a, **k: called.append(a[0]))
    c, u, sid, llm = _setup(monkeypatch, files=(("hdfc.txt", daily_statement(*A, "HDFC")),))
    _ask(c, sid, "Calculate the FOIR from the bank statement EMIs for a salary of 80,000")
    assert called


def test_a_statement_whose_transactions_cannot_be_read_is_never_totalled_from_a_sample(monkeypatch):
    scanned = ("Statement of account\nOpening balance 1,20,000.00\nThe rows of this scan could not be read.\n"
               + FILLER * 20 + "\nClosing balance 98,450.00\n").encode()
    c, u, sid, llm = _setup(monkeypatch, files=(("scan.txt", scanned),))
    _ask(c, sid, "What are the total credits?")
    meta = _meta(u, sid)
    assert meta["route"] == "whole_period" and meta["route_reason"].endswith("not readable")
    assert "WHOLE-PERIOD QUESTION WITHOUT STRUCTURED DATA" in llm.prompts[0]


def test_routes():
    stmt = [{"id": "s"}]
    with_txns = lambda f: [1] if f["id"] == "s" else []                       # noqa: E731
    import app.rag.doc_coverage as cov
    orig = cov.transactions
    cov.transactions = with_txns
    try:
        for q in ("What is the total turnover?", "ABB for the last 6 months", "Monthly credits and debits",
                  "How many bounces are there?", "Average balance in the account", "total credit in June"):
            assert doc_route.classify(q, stmt).kind == doc_route.WHOLE_PERIOD, q
        for q in ("What was the balance on 5 April?", "Who paid 26,511 on 3 May?", "What is the IFSC code?"):
            assert doc_route.classify(q, stmt).kind == doc_route.SPECIFIC, q
        assert doc_route.classify("Summarise the statement", stmt).kind == doc_route.WHOLE_PERIOD   # names a measure
        assert doc_route.classify("Summarise the policy", [{"id": "p"}]).kind == doc_route.WHOLE_DOCUMENT
        two = [{"id": "p"}, {"id": "q"}]
        assert doc_route.classify("Reconcile the ITR with the GST returns", two).kind == doc_route.WHOLE_PERIOD
        assert doc_route.classify("Compare the two policies", two).kind == doc_route.WHOLE_DOCUMENT
    finally:
        cov.transactions = orig


# ------------------------------------------------------------------ specific questions: narrow, then widen
class NotFoundFirst(FakeLLM):
    """Answers "not found" from the first passages, and the fact once given more of the document."""

    def stream(self, msgs):
        self.msgs.append(msgs)
        self.prompts.append("\n".join(m.content for m in msgs))
        text = (doc_chat_answer.NOT_FOUND if len(self.prompts) == 1 else
                "The penal interest is **2% a month** (page 33) [D1].")
        for i in range(0, len(text), 20):
            yield type("Chunk", (), {"content": text[i:i + 20]})()


def _policy_pages():
    pages = [f"Page {i}. " + FILLER * 3 for i in range(1, 41)]
    pages[32] = "Penal interest: 2% per month on overdue amounts. " + FILLER * 3
    return _pdf(pages)


def _admin_budget(monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "plan_limits_enabled", False)   # the admin's budget, not the free plan's


def test_weak_passages_are_widened_before_answering(monkeypatch):
    _admin_budget(monkeypatch)
    c, u, sid, llm = _setup(monkeypatch, files=(("policy.pdf", _policy_pages()),))
    store.update_conf({"specific_chars": 4000})
    _ask(c, sid, "What are the late payment charges?")   # no passage shares its words: weak evidence
    meta = _meta(u, sid)
    assert meta["route"] == "specific" and meta["expanded"] == "weak_evidence" and len(llm.prompts) == 1
    assert "Penal interest: 2% per month" in llm.prompts[0]


def test_a_specific_question_gets_its_passages_and_is_widened_when_not_found(monkeypatch):
    _admin_budget(monkeypatch)
    monkeypatch.setattr(doc_route, "weak", lambda *a: False)
    llm = NotFoundFirst()
    c, u, sid, _ = _setup(monkeypatch, llm, files=(("policy.pdf", _policy_pages()),))
    store.update_conf({"specific_chars": 4000})
    ev, text, _ = _ask(c, sid, "What are the late payment charges?")
    meta = _meta(u, sid)
    assert meta["route"] == "specific" and meta["search_chars"] == doc_chat_search.BUDGET_CHARS   # the floor
    assert meta["expanded"] == "not_found" and len(llm.prompts) == 2
    assert len(llm.prompts[1]) > len(llm.prompts[0])                         # more of the document the second time
    assert ("replace", "") in ev and any(k == "status" and "searching more" in p["text"] for k, p in ev)
    final = [m for m in store.messages(u["id"], sid) if m["role"] == "assistant"][-1]["text"]
    assert "2% a month" in final and doc_chat_answer.NOT_FOUND not in final


def test_a_found_answer_is_not_widened(monkeypatch):
    _admin_budget(monkeypatch)
    c, u, sid, llm = _setup(monkeypatch, files=(("policy.pdf", _policy_pages()),))
    store.update_conf({"specific_chars": 4000})
    _ask(c, sid, "What is the penal interest?")
    assert len(llm.prompts) == 1 and _meta(u, sid)["expanded"] is None


def test_weak_evidence():
    p = lambda s: SimpleNamespace(score=s)                                    # noqa: E731
    assert doc_route.weak([p(0.05), p(0.1)], sent_whole=False)
    assert not doc_route.weak([p(0.05), p(0.9)], sent_whole=False)
    assert not doc_route.weak([p(0.05)], sent_whole=True)                     # nothing more to search
    assert not doc_route.weak([p(None)], sent_whole=False)                    # no reranker: no judgement
