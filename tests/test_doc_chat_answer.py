"""Document Chat answers: fresh evidence from the chat's own documents for every question, cited by file and page,
never the knowledge base; figures checked; identical questions reuse the answer; follow-ups rewritten; spreadsheet
rows counted by the app; the plan's usage recorded; nobody else's chat reachable."""
import io
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import doc_chat_answer, rerank, retrieval, vectorstore
from app.services import accounts, doc_chat_process as process, doc_chat_store as store
from tests.test_attachment_search import FakeEmbeddings
from tests.test_chat_stream import _events
from tests.test_doc_chat_process import FILLER, _pdf, _policy


class FakeLLM:
    def __init__(self, answer="The processing fee is **1% of the loan amount plus GST** (HDFC LAP policy, page 30) [D1].",
                 fixed=None, rewrite="What does page 5 of the policy say?", variants=""):
        self.answer, self.fixed, self.rewrite, self.variants = answer, fixed, rewrite, variants
        self.prompts, self.invokes, self.msgs = [], [], []

    def stream(self, msgs):
        self.msgs.append(msgs)
        self.prompts.append("\n".join(m.content for m in msgs))
        for i in range(0, len(self.answer), 20):
            yield type("Chunk", (), {"content": self.answer[i:i + 20]})()

    def invoke(self, msgs):
        text = msgs if isinstance(msgs, str) else "\n".join(m.content for m in msgs)
        self.invokes.append(text)
        out = (self.rewrite if "standalone question" in text else self.variants if "search phrases" in text
               else (self.fixed or self.answer))
        return type("Msg", (), {"content": out})()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    s = get_settings()
    for k, v in {"doc_chat_dir": tmp_path / "doc_chat", "doc_chat_db": tmp_path / "doc_chat.db",
                 "doc_chat_enabled": True, "doc_chat_small_chunks": 40}.items():
        monkeypatch.setattr(s, k, v)
    monkeypatch.setattr(process, "enqueue", lambda fid: None)
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: FakeEmbeddings())
    monkeypatch.setattr(rerank, "score", lambda q, p, weights=None: (rerank.lexical_scores(q, p), "lexical"))

    def no_kb(*a, **k):
        raise AssertionError("Document Chat must never search the knowledge base")
    monkeypatch.setattr(retrieval, "vector_hits", no_kb)
    monkeypatch.setattr(retrieval, "keyword_hits", no_kb)


def _setup(monkeypatch, llm=None, files=(("hdfc-lap.pdf", None), ), admin=True):
    """admin: these tests check the citations themselves, which only admins receive (source_policy)."""
    llm = llm or FakeLLM()
    monkeypatch.setattr(doc_chat_answer, "get_llm", lambda kind="fast", max_tokens=None: llm)
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"da-{uuid.uuid4().hex[:8]}@example.com", "name": "A",
                                           "password": "correct-horse"}).json()["user"]
    if admin != (u["role"] == "admin"):
        if not admin:                                     # the very first account is an admin: take another one
            return _setup(monkeypatch, llm, files, admin)
        accounts.update_user(u["id"], -1, role="admin")
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    for name, data in files:
        f = c.post(f"/api/doc-chat/sessions/{sid}/files", files={"file": (name, io.BytesIO(data or _policy()))}).json()
        process.process(f["id"])
    return c, u, sid, llm


def _ask(c, sid, q):
    r = c.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": q})
    assert r.status_code == 200, r.text
    ev = _events(r.text)
    return ev, "".join(p for k, p in ev if k == "token"), next((p for k, p in ev if k == "sources"), None)


def test_non_admins_get_the_answer_but_never_its_sources(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, admin=False)
    assert u["role"] == "user"
    ev, text, sources = _ask(c, sid, "What is the processing fee?")
    assert sources == [] and "1% of the loan amount plus GST" in text and "hdfc-lap.pdf" not in str(ev)
    msgs = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"]
    assert msgs[1]["sources"] == [] and msgs[1]["text"] == llm.answer               # the answer itself unchanged
    stored = store.messages(u["id"], sid)[1]["sources"]                              # kept on the server
    assert stored and stored[0]["file"] == "hdfc-lap.pdf"
    _, again, sources = _ask(c, sid, "what is the  processing fee?")                 # a reused answer too
    assert sources == [] and again == text


def test_an_answer_from_page_30_cited_by_file_and_page(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    ev, text, sources = _ask(c, sid, "What is the processing fee?")
    kinds = [k for k, _ in ev]
    assert kinds[0] == "status" and "token" in kinds and kinds[-2:] == ["usage", "done"]
    assert "Processing fee: 1%" in llm.prompts[0] and "[D1] File: hdfc-lap.pdf · Page" in llm.prompts[0]
    assert "I couldn't find this in the attached documents." in llm.prompts[0]           # the not-found rule
    assert sources[0]["file"] == "hdfc-lap.pdf" and sources[0]["ref"] == "D1"
    msgs = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["sources"] == sources
    assert c.get("/api/doc-chat/sessions").json()["sessions"][0]["title"] == "What is the processing fee?"


def test_the_passages_are_the_question_s_own(monkeypatch):
    pages = [f"Page {i}. " + FILLER * 3 for i in range(1, 41)]
    pages[29] = "Processing fee: 1% of the loan amount. " + FILLER * 3
    pages[4] = "Foreclosure: allowed after 12 EMIs with 4% charges. " + FILLER * 3
    c, u, sid, llm = _setup(monkeypatch, files=(("policy.pdf", _pdf(pages)),))
    _ask(c, sid, "What is the processing fee?")
    _ask(c, sid, "What are the foreclosure charges?")
    assert "Foreclosure: allowed after 12 EMIs" in llm.prompts[1]                   # fresh evidence each time
    assert "The processing fee is" not in llm.prompts[1].split("CONVERSATION SO FAR")[0]   # no earlier answer as evidence


class FailingLLM(FakeLLM):
    def __init__(self, error):
        super().__init__()
        self.error = error

    def stream(self, msgs):
        raise self.error
        yield


def test_provider_failures_say_why(monkeypatch):
    """The main chat's wording: an empty AI account or an oversized request is named, not "something went wrong"."""
    from tests.test_llm_failover import _status_error
    import groq
    import openai
    cases = [(_status_error(openai.RateLimitError, 429, "You have no credits remaining", "insufficient_quota"),
              "run out of credit"),
             (_status_error(groq.APIStatusError, 413, "Request too large on tokens per minute (TPM)", "rate_limit_exceeded"),
              "more document text than the AI provider accepts")]
    for error, words in cases:
        c, u, sid, _ = _setup(monkeypatch, FailingLLM(error))
        r = c.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": "What is the processing fee?"})
        err = next(p for k, p in _events(r.text) if k == "error")
        assert words in err["message"], err


def test_a_document_that_fits_is_sent_whole_with_the_documents_first(monkeypatch):
    """Like ChatGPT or Claude: a 40-page policy reaches the model whole (every page, for summaries and questions
    worded unlike the text), and the instructions and documents open every prompt unchanged, for prompt caching."""
    monkeypatch.setattr(type(get_settings()), "limits_on", property(lambda self: False))   # as in production now
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    _ask(c, sid, "Résume les conditions de remboursement anticipé")
    p = llm.prompts[0]
    assert "hdfc-lap.pdf · Page 1\n" in p and "hdfc-lap.pdf · Page 40\n" in p and "Processing fee: 1%" in p
    first, second = llm.msgs[0], llm.msgs[1]
    assert first[0].content == second[0].content == doc_chat_answer.SYSTEM            # no per-question rules in it
    docs = first[1].content.split("CONVERSATION SO FAR")[0].split("RULES FOR THIS QUESTION")[0]
    assert second[1].content.startswith(docs)                                         # the same documents prefix


class TooLargeOnceLLM(FakeLLM):
    """Refuses any prompt over 20,000 characters, as Groq does over its tokens-per-minute limit."""
    def stream(self, msgs):
        from tests.test_llm_failover import _status_error
        import groq
        if sum(len(m.content) for m in msgs) > 20000:
            self.msgs.append(None)
            raise _status_error(groq.APIStatusError, 413, "Request too large on tokens per minute (TPM)", "rate_limit_exceeded")
        yield from super().stream(msgs)


def test_too_much_text_for_the_provider_falls_back_to_the_best_passages(monkeypatch):
    monkeypatch.setattr(type(get_settings()), "limits_on", property(lambda self: False))
    c, u, sid, llm = _setup(monkeypatch, TooLargeOnceLLM())
    ev, text, sources = _ask(c, sid, "What is the processing fee?")
    assert llm.msgs[0] is None and text.startswith("The processing fee is")
    assert any(k == "status" and "most relevant parts" in p["text"] for k, p in ev)
    assert "Processing fee: 1%" in llm.prompts[0] and len(llm.prompts[0]) < 20000
    meta = store.messages(u["id"], sid)[-1]["meta"]
    assert meta["shrunk"] is True


def test_a_plan_allowance_too_small_for_the_whole_document_gets_the_best_passages(monkeypatch):
    """The Free plan's 10,000 tokens cannot take a 40-page policy whole: the question is answered from the best
    passages (the earlier 12,000-character budget) instead of being refused."""
    monkeypatch.setattr(type(get_settings()), "limits_on", property(lambda self: True))
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    p = llm.prompts[0]
    assert "Processing fee: 1%" in p and "hdfc-lap.pdf · Page 1\n" not in p and len(p) < 20000


def test_the_conversation_keeps_recent_turns_nearly_whole_and_older_ones_short():
    history = [{"role": "user" if i % 2 == 0 else "assistant", "text": f"turn{i} " + "x" * 2000} for i in range(14)]
    text = doc_chat_answer._history_text(history)
    lines = text.splitlines()
    assert len(lines) == doc_chat_answer.HISTORY_TURNS and "turn2 " in lines[0]      # the oldest two dropped
    assert len(lines[0]) < 320 and 1500 < len(lines[-1]) < 1530


def test_regenerate_replaces_the_last_answer_and_never_reuses_it(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    first_id = next(p for k, p in ev if k == "message")["id"]
    r = c.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": "What is the processing fee?", "replace_last": True})
    new_id = next(p for k, p in _events(r.text) if k == "message")["id"]
    assert len(llm.prompts) == 2 and new_id != first_id                              # answered again, not reused
    msgs = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["id"] == new_id


def test_an_edited_question_replaces_the_last_exchange_only(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    _ask(c, sid, "What is the tenure?")
    c.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": "What is the maximum tenure?", "replace_last": True})
    msgs = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"]
    assert [m["text"] for m in msgs if m["role"] == "user"] == ["What is the processing fee?", "What is the maximum tenure?"]
    assert "What is the tenure?" not in llm.prompts[-1]                              # gone from the history too


def test_an_answer_is_rated_and_counted_and_only_by_its_owner(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    mid = next(p for k, p in ev if k == "message")["id"]
    assert c.post(f"/api/doc-chat/sessions/{sid}/messages/{mid}/feedback", json={"rating": "up"}).json()["feedback"] == "up"
    c.post(f"/api/doc-chat/sessions/{sid}/messages/{mid}/feedback", json={"rating": "down"})
    assert c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"][1]["feedback"] == "down"
    m = store.metrics(1)["answers"]
    assert m["rated_down"] >= 1                                                      # the latest rating counts once
    _, again, _ = _ask(c, sid, "What is the processing fee?")                        # a reused answer starts unrated
    assert c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"][-1]["feedback"] is None
    assert c.post(f"/api/doc-chat/sessions/{sid}/messages/{mid}/feedback", json={"rating": "meh"}).status_code == 422
    other = TestClient(app)
    other.post("/api/auth/register", json={"email": f"dc-{uuid.uuid4().hex[:8]}@example.com", "name": "C",
                                           "password": "correct-horse"})
    assert other.post(f"/api/doc-chat/sessions/{sid}/messages/{mid}/feedback", json={"rating": "up"}).status_code == 404


def test_a_citation_opens_its_whole_page_and_pages_through_the_file(monkeypatch):
    monkeypatch.setattr(type(get_settings()), "limits_on", property(lambda self: False))
    llm = FakeLLM(answer="The processing fee is 1% of the loan amount plus GST [D31].")
    c, u, sid, _ = _setup(monkeypatch, llm)
    _, _, sources = _ask(c, sid, "What is the processing fee?")
    s = sources[0]
    page = c.get(f"/api/doc-chat/sessions/{sid}/files/{s['file_id']}/page", params={"order": s["order"]}).json()
    assert page["label"] == s["label"] and page["file"] == "hdfc-lap.pdf"
    assert any(p["order"] == s["order"] and p["text"].startswith(s["excerpt"][:100]) for p in page["parts"])
    nxt = c.get(f"/api/doc-chat/sessions/{sid}/files/{s['file_id']}/page", params={"order": page["next"]}).json()
    assert nxt["label"] != page["label"] and nxt["prev"] is not None
    assert c.get(f"/api/doc-chat/sessions/{sid}/files/{s['file_id']}/page", params={"order": 99999}).status_code == 404
    assert c.get(f"/api/doc-chat/sessions/{sid}/files/{'0' * 24}/page", params={"order": 0}).status_code == 404


def _chunks(monkeypatch, chunks, embedded=False):
    """search() over these chunks; embedded: with an embedding index, as every file over 40 chunks has."""
    import numpy as np
    from app.rag import doc_chat_search
    vecs = np.asarray(FakeEmbeddings().embed_documents([c["label"] + "\n" + c["text"] for c in chunks]),
                      dtype="float32") if embedded else None
    monkeypatch.setattr(doc_chat_search, "_load", lambda f: (chunks, vecs))
    return doc_chat_search, {"id": "f1", "name": "policy.pdf"}


def test_a_large_budget_is_used_on_a_large_file_with_the_passage_s_page_whole(monkeypatch):
    """The best passages alone are ~15 chunks; the rest of the budget brings their page (a condition that runs on
    into the next chunk) and further matches, so a 300-page file gets about the budget, not 15k characters."""
    chunks = [{"label": f"Page {n // 2 + 1}", "text": f"Clause {n}. " + FILLER * 5} for n in range(600)]
    chunks[300] = {"label": "Page 151", "text": "Processing fee: 1% of the loan amount. " + FILLER * 4}
    chunks[301] = {"label": "Page 151", "text": "Plus GST at 18%, collected upfront. " + FILLER * 4}
    search, f = _chunks(monkeypatch, chunks, embedded=True)
    got = search.search("What is the processing fee?", [f], budget=60000)
    orders = {p.order for p in got}
    assert {300, 301} <= orders                                                    # the fee and its continuation
    assert sum(len(p.text) for p in got) > 45000                                   # the budget is used
    small = search.search("What is the processing fee?", [f], budget=12000)
    assert 300 in {p.order for p in small} and sum(len(p.text) for p in small) <= 12000


def test_a_table_split_over_chunks_comes_whole(monkeypatch):
    rows = [{"label": f"Sheet: ROI · rows {k * 20 + 1}–{k * 20 + 20}", "text": "\n".join(
        f"Lender: Bank {k * 20 + r} | Product: LAP | ROI: {9 + r / 10:.1f}%" for r in range(20))} for k in range(3)]
    rows[1]["text"] = "Lender: Velora Finance | Product: LAP | ROI: 11.5%\n" + rows[1]["text"]
    chunks = [{"label": f"Page {n}", "text": FILLER * 5} for n in range(60)] + rows
    search, f = _chunks(monkeypatch, chunks)
    got = {p.order for p in search.search("Velora Finance rate", [f], budget=6000)}
    assert {60, 61, 62} <= got                                                     # the whole table, not one block


def test_other_wordings_find_a_passage_the_question_shares_no_words_with(monkeypatch):
    chunks = [{"label": f"Page {n}", "text": f"Clause {n}. " + FILLER * 3} for n in range(80)]
    chunks[70] = {"label": "Page 70", "text": "Co-applicant: the spouse is a mandatory co-borrower. " + FILLER * 2}
    search, f = _chunks(monkeypatch, chunks)
    q = "Does his wife have to sign too?"
    assert 70 not in {p.order for p in search.search(q, [f], budget=4000)}
    assert 70 in {p.order for p in search.search(q, [f], budget=4000, variants=["co-applicant spouse mandatory"])}


def test_wordings_are_written_only_for_files_too_long_to_send_whole(monkeypatch):
    monkeypatch.setattr(type(get_settings()), "limits_on", property(lambda self: False))
    llm = FakeLLM(variants="1. processing charges\n- PF\n\n• part-payment charges\nPF\na fourth one")
    c, u, sid, _ = _setup(monkeypatch, llm)
    _ask(c, sid, "What is the processing fee?")
    assert not any("search phrases" in x for x in llm.invokes)                     # 40 pages fit: sent whole
    store.update_conf({"context_chars": 4000})
    _ask(c, sid, "Which charges apply on part payment?")
    assert any("search phrases" in x for x in llm.invokes)
    assert store.messages(u["id"], sid)[-1]["meta"]["variants"] == ["processing charges", "PF", "part-payment charges"]


def test_full_width_citations_still_cite(monkeypatch):
    c, u, sid, _ = _setup(monkeypatch, FakeLLM(answer="**Processing fee:** 1% of the loan amount【D1】 (page 30)."))
    _, _, sources = _ask(c, sid, "What is the processing fee?")
    assert [s["ref"] for s in sources] == ["D1"]
    assert c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"][-1]["text"].endswith("amount[D1] (page 30).")


def test_a_figure_not_in_the_documents_is_corrected(monkeypatch):
    llm = FakeLLM(answer="The processing fee is 3% [D1].", fixed="The processing fee is 1% of the loan amount [D1].")
    c, u, sid, _ = _setup(monkeypatch, llm)
    ev, text, _ = _ask(c, sid, "What is the processing fee?")
    assert ("replace", "The processing fee is 1% of the loan amount [D1].") in ev
    assert c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"][-1]["text"].startswith("The processing fee is 1%")


def test_an_identical_question_reuses_the_answer(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _, first, _ = _ask(c, sid, "What is the processing fee?")
    _, again, sources = _ask(c, sid, "what is the  processing fee?")
    assert again == first and sources and len(llm.prompts) == 1                     # no second model call
    f = c.post(f"/api/doc-chat/sessions/{sid}/files", files={"file": ("other.pdf", io.BytesIO(_pdf(["Other. " + FILLER])))}).json()
    process.process(f["id"])
    _ask(c, sid, "What is the processing fee?")
    assert len(llm.prompts) == 2                                                     # the files changed: answered again


def test_a_follow_up_is_rewritten_with_the_conversation(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    _ask(c, sid, "and on page 5?")
    assert any("standalone question" in x and "and on page 5?" in x for x in llm.invokes)
    assert "(Interpreted as: What does page 5 of the policy say?)" in llm.prompts[1]


def test_spreadsheet_rows_are_selected_and_counted_by_the_app(monkeypatch):
    csv = "Lender,Product,City,ROI\n" + "\n".join(f"Bank {i},LAP,{['Pune', 'Mumbai', 'Goa'][i % 3]},{8 + i / 10:.1f}%"
                                                  for i in range(60))
    c, u, sid, llm = _setup(monkeypatch, files=(("rates.csv", csv.encode()),))
    _ask(c, sid, "Which lenders are in Goa?")
    p = llm.prompts[0]
    assert "ROW MATCH" in p and "20 of 60 rows contain 'goa'" in p
    assert p.count("City: Goa") >= 20


def test_no_document_yet(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=())
    _, text, sources = _ask(c, sid, "What is the fee?")
    assert text.startswith("Attach a document") and sources == [] and not llm.prompts


def test_nobody_else_can_ask_in_my_chat_and_deleting_it_deletes_the_answers(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    other = TestClient(app)
    other.post("/api/auth/register", json={"email": f"db-{uuid.uuid4().hex[:8]}@example.com", "name": "B",
                                           "password": "correct-horse"})
    assert other.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": "fee?"}).status_code == 404
    assert other.get(f"/api/doc-chat/sessions/{sid}/messages").status_code == 404
    c.delete(f"/api/doc-chat/sessions/{sid}")
    with store.closing(store._conn()) as db:
        assert db.execute("SELECT COUNT(*) FROM doc_messages WHERE session_id=?", (sid,)).fetchone()[0] == 0


def test_row_match_ignores_what_is_asked_and_steps_aside_for_the_analysis(monkeypatch):
    """"cheque count" and "bank" say what is asked, not which rows: they never select rows (a statement question
    once got "2 of 511 rows contain 'bank'")."""
    from app.rag import doc_chat_search
    rows = "\n".join([f"Lender: Bank {i} | City: {'Pune' if i % 5 == 0 else 'Delhi'} | Note: {'bank' if i == 3 else 'nbfc'}"
                      for i in range(40)])
    monkeypatch.setattr(doc_chat_search, "_load", lambda f: ([{"label": "Sheet: L · rows 1–40", "text": rows}], None))
    f = {"id": "x", "name": "lenders.xlsx"}
    assert doc_chat_answer.row_match("count the bank entries and cheque count", [f]) is None
    title, body = doc_chat_answer.row_match("How many lenders in Pune?", [f])
    assert "8 of 40 rows contain 'pune'" in body


def test_income_documents_are_read_checked_and_given_to_the_answer(monkeypatch):
    """An ITR and salary slips in the chat: the app's reading, checks and summary go to the model with the
    income rules; the model is told to keep document figures, calculations and observations apart."""
    from app.rag import income_docs
    from tests.test_income_docs import ITR_24, SLIPS, _text
    entries = [ITR_24, *SLIPS]
    monkeypatch.setattr(income_docs, "_model_read", lambda t: {"entries": [dict(e) for e in entries]})
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer="**Taxable income for AY 2024-25 is ₹8,50,000** [D1]."),
                            files=(("itr-and-slips.txt", _text(entries).encode()),))
    ev, text, _ = _ask(c, sid, "What is the taxable income in the ITR and the net pay?")
    p = llm.prompts[0]
    assert "INCOME DOCUMENTS (read and checked by the app)" in p and "ITR SUMMARY" in p
    assert "| Total income (taxable) | ₹8,50,000 |" in p
    assert "Net monthly salary, average of 3 slips | ₹83,667" in p
    assert "**From the documents**" in p and "**Calculated by the app**" in p
    assert any(k == "status" and "income and loan documents" in v["text"] for k, v in ev)
    assert store.messages(u["id"], sid)[-1]["meta"]["income"] is True


def test_a_chat_without_income_documents_never_reads_for_them(monkeypatch):
    from app.rag import income_docs
    monkeypatch.setattr(income_docs, "_model_read", lambda t: (_ for _ in ()).throw(AssertionError("read")))
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the income criterion in this policy?")
    assert "INCOME DOCUMENTS" not in llm.prompts[0]


def test_documents_compared_with_each_other_reach_the_answer_and_a_follow_up(monkeypatch):
    """"Do the slips match the bank?": the app's cross-document table goes to the model with its rules; a
    follow-up ("and the EMIs?") is rewritten with the conversation and compared again from fresh facts."""
    from app.rag import doc_calc
    from tests.test_cross_check import F
    facts = [F("slip.net_pay_by_month", {"2026-03": 95_000}, source="slips.txt"),
             F("statement.salary_by_month", {"2026-03": 90_000}, source="bank.txt", status="inferred (narration)"),
             F("sanction.emi:HDFC Bank", 26_511, source="slips.txt"),
             F("statement.emi:HDFC", 26_511, label="EMI: HDFC (latest instalment)")]
    monkeypatch.setattr(doc_calc, "facts", lambda files, use_llm=True: (facts, {}))
    llm = FakeLLM(answer="**March net pay differs from the salary credited by ₹5,000** [D1].",
                  rewrite="Do the sanctioned EMIs match the EMIs debited in the bank statement?")
    c, u, sid, llm = _setup(monkeypatch, llm, files=(("notes.txt", b"Salary slip and bank statement notes " * 20),))
    ev, _, _ = _ask(c, sid, "Do the salary slips match the bank credits?")
    p = llm.prompts[0]
    assert "CROSS-DOCUMENT CHECKS (computed by the app" in p
    assert "| Mar 2026 | ₹95,000 | ₹90,000 | -₹5,000 | differs: explain |" in p
    assert "Never call it fraud" in p
    assert any(k == "status" and "Comparing the documents" in v["text"] for k, v in ev)
    _ask(c, sid, "and the EMIs?")
    assert "(Interpreted as: Do the sanctioned EMIs match" in llm.prompts[1]
    assert "| HDFC Bank | ₹26,511 | ₹26,511 (HDFC) | debited in the bank |" in llm.prompts[1]
    assert store.messages(u["id"], sid)[-1]["meta"]["cross_check"] is True


def _big_statement(monkeypatch, llm, rows=1_180):
    """A ~200,000-character statement (over the 100,000-character setting) in a chat."""
    from app.rag import statement
    from tests.test_large_documents import make_statement
    monkeypatch.setattr(statement, "_model_labels", lambda *a, **k: None)
    text, exp = make_statement(rows, special_at=rows - 20)
    c, u, sid, llm = _setup(monkeypatch, llm, files=(("statement.txt", text.encode()),))
    return c, u, sid, llm, exp


def test_a_lookup_in_a_statement_too_large_to_send_whole(monkeypatch):
    """"Find the payment to Zenith Motors" near the end of a 200k-character statement: every transaction is
    searched by the app, and the model is told it was given passages, not the whole text. (With plan limits on,
    the Free plan's allowance would cut the setting to 12,000 first: the plan applies before the model.)"""
    monkeypatch.setattr(type(get_settings()), "limits_on", property(lambda self: False))
    c, u, sid, llm, exp = _big_statement(monkeypatch, FakeLLM(answer="One payment to Zenith Motors [D1]."))
    _ask(c, sid, "Find the payment to Zenith Motors")
    p = llm.prompts[0]
    assert "MATCHING TRANSACTIONS (every transaction searched by the app, not a sample)" in p
    assert f"All {exp['rows']} transactions of the statement" in p and "ZENITH MOTORS PVT LTD" in p
    assert "DOCUMENT COVERAGE" in p and "the rest of the text was NOT given to you" in p
    assert f"the app read ALL {exp['rows']} transactions" in p
    assert "never say you read or checked the whole document" in p                    # the coverage rule
    meta = store.messages(u["id"], sid)[-1]["meta"]
    assert meta["sent_whole"] is False and meta["transactions_found"] == 1 and meta["doc_chars"] > 190_000
    assert meta["budget"]["setting"] == 100_000 and meta["budget"]["chars"] <= 100_000


class RefusesOver(FakeLLM):
    """Refuses any prompt over `limit` characters (a provider's tokens-per-minute or context limit)."""
    def __init__(self, limit, **k):
        super().__init__(**k)
        self.limit = limit

    def stream(self, msgs):
        from tests.test_llm_failover import _status_error
        import groq
        if sum(len(m.content) for m in msgs) > self.limit:
            self.msgs.append(None)
            raise _status_error(groq.APIStatusError, 413, "Request too large on tokens per minute (TPM)", "rate_limit_exceeded")
        yield from super().stream(msgs)


def test_a_refused_request_retries_with_what_the_smaller_model_takes_before_the_small_budget(monkeypatch):
    from app.rag import context_budget
    monkeypatch.setattr(type(get_settings()), "limits_on", property(lambda self: False))
    monkeypatch.setattr(context_budget, "plan", lambda setting, a, o: context_budget.Budget(
        setting, setting, "big-model", 1_000_000, "setting", "small-model", 45_000))
    monkeypatch.setattr(context_budget, "fits", lambda m, a, o: 45_000 if m == "small-model" else 10 ** 7)
    c, u, sid, llm, exp = _big_statement(monkeypatch, RefusesOver(90_000))
    _ask(c, sid, "What do the transactions in the middle of the statement show?")
    assert llm.msgs[0] is None and llm.msgs[1] is not None                 # refused once, then answered
    assert 30_000 < len(llm.prompts[0]) < 90_000                           # ~45,000 of text, not 12,000
    assert "the rest of the text was NOT given to you" in llm.prompts[0]
    assert store.messages(u["id"], sid)[-1]["meta"]["shrunk"] is True
