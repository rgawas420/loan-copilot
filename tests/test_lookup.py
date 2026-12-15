"""Table lookup (exact rows and counts for list / contact / count questions) and the answer source check rewrite."""
import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.rag.chat as chat
import app.rag.retrieval as retrieval
import app.rag.vectorstore as vectorstore
from app.core.config import get_settings
from app.main import app
from app.rag import lookup
from app.services import knowledge_base as kb


class FakeStore:
    def __init__(self):
        self.docs = {}

    def add_documents(self, docs, ids=None):
        self.docs.update(zip(ids, docs))

    def delete(self, ids=None):
        for i in ids:
            self.docs.pop(i, None)


@pytest.fixture
def folder(monkeypatch, tmp_path):
    root = tmp_path / "Urban Money"
    root.mkdir()
    monkeypatch.setattr(get_settings(), "urban_money_dir", root)
    monkeypatch.setattr(get_settings(), "kb_index_db", tmp_path / "kb.db")
    monkeypatch.setattr(get_settings(), "kb_cache_dir", tmp_path / "cache")
    monkeypatch.setattr(vectorstore, "is_pinecone", lambda: True)
    store = FakeStore()
    monkeypatch.setattr(vectorstore, "get_vectorstore", lambda: store)
    from app.services import kb_versions
    kb_versions._invalidate()
    return root


def _xlsx(path: Path, rows):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RMs"
    for r in rows:
        ws.append(r)
    wb.save(path)


RM_LIST = [["Bank", "Product", "City", "RM Name", "Mobile"],
           ["Axis Bank", "Personal Loan", "Pune", "Sachin Agarwal", "9800000001"],
           ["HDFC Bank", "Personal Loan", "Pune", "Neha Joshi", "9800000002"],
           ["ICICI Bank", "PL", "Pune", "Amit Kale", "9800000003"],
           ["HDFC Bank", "Home Loan", "Pune", "Ravi Patil", "9800000004"],
           ["Axis Bank", "Personal Loan", "Delhi", "Karan Mehra", "9800000005"],
           ["HDFC Bank", "Business Loan", "Pune", "Sneha Rao", "9800000006"]]


def test_list_question_gets_every_matching_row_and_the_count(folder):
    _xlsx(folder / "Pan India RM List may-2026.xlsx", RM_LIST)
    kb.sync()
    look = lookup.find("list of rm in pune releletd personal loan", [], ["Personal Loan"])
    assert look.total == 3 and look.filters["words"] == ["pune"]          # the typo is not a filter
    rows = "\n".join(look.files[0]["rows"])
    assert all(n in rows for n in ("Sachin Agarwal", "Neha Joshi", "Amit Kale"))          # "PL" counts as personal loan
    assert "Karan Mehra" not in rows and "Ravi Patil" not in rows                         # Delhi, home loan
    text = look.documents()[0].page_content
    assert "TABLE LOOKUP" in text and "Matching rows in this file: 3 (all shown)." in text

    look = lookup.find("HDFC BANK Business Loan rm list in pune", ["HDFC Bank"], ["Business Loan"])
    assert look.total == 1 and "Sneha Rao" in look.files[0]["rows"][0]


def test_count_question_is_counted_in_code(folder):
    _xlsx(folder / "Pan India RM List may-2026.xlsx", RM_LIST)
    kb.sync()
    look = lookup.find("how many records in Pan India RM List may-2026", [], [])
    assert look.count_question and look.total == 6                       # from the file name, every row


def test_product_filter_is_dropped_when_no_row_names_a_product(folder):
    _xlsx(folder / "Bajaj SM contact details.xlsx", [["City", "SM Name", "Mobile"], ["Pune", "Sanket Gaikwad", "9811111111"],
                                                     ["Mumbai", "Rohit Shah", "9822222222"]])
    kb.sync()
    look = lookup.find("Who is the home loan RM for Bajaj Finserv in Pune?", ["Bajaj Finserv"], ["Home Loan"])
    assert look.relaxed == ["product"] and look.total == 1 and "Sanket Gaikwad" in look.files[0]["rows"][0]
    assert "No row names the product" in look.documents()[0].page_content


def test_no_lookup_for_policy_questions_unknown_places_or_removed_files(folder):
    path = folder / "rms.xlsx"
    _xlsx(path, RM_LIST)
    kb.sync()
    assert lookup.find("What is the maximum LTV for HDFC home loan?", ["HDFC Bank"], ["Home Loan"]) is None
    assert lookup.find("rm list in nagpur", [], []) is None                # nothing to filter on: normal search answers
    assert lookup.find("Sachin Agarwal", [], []).total == 1               # a bare name is a row lookup
    path.unlink()
    kb.sync()
    assert lookup.find("Sachin Agarwal", [], []) is None


def test_row_index_is_built_for_files_indexed_before_it_existed(folder):
    _xlsx(folder / "rms.xlsx", RM_LIST)
    kb.sync()
    from contextlib import closing
    with closing(kb._db()) as db:                     # as if synced by a version without the row index
        lookup.remove_rows(db, "rms.xlsx")
        db.execute("DELETE FROM kb_meta WHERE key='rows'")
        db.commit()
    assert lookup.find("Sachin Agarwal", [], []) is None
    r = kb.sync()
    assert r["indexed"] == [] and lookup.find("Sachin Agarwal", [], []).total == 1


# ------------------------------------------------------------------ in the chat
class FakeLLM:
    def __init__(self, pieces, fixed=None):
        self.pieces, self.fixed, self.prompts = pieces, fixed, []

    def stream(self, msgs):
        self.prompts.append("\n".join(m.content for m in msgs))
        for p in self.pieces:
            yield type("Chunk", (), {"content": p})()

    def invoke(self, msgs):
        self.prompts.append("\n".join(m.content for m in msgs))
        return type("Msg", (), {"content": self.fixed})()


def _events(text):
    return [(b.split("\n")[0].removeprefix("event: "), json.loads(b.split("\n", 1)[1].removeprefix("data: ")))
            for b in text.strip().split("\n\n")]


def _client(staff: bool = False):
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"l-{uuid.uuid4().hex[:8]}@example.com", "name": "L",
                                           "password": "correct-horse"}).json()["user"]
    if staff:       # a Channel Partner's answer leaves RM-contact rows out (24dd930); staff see them, whatever the order
        from app.services import accounts
        accounts.update_user(u["id"], -1, role="support_manager")
    return c


def test_chat_answers_a_list_question_from_the_rows(folder, monkeypatch):
    _xlsx(folder / "rms.xlsx", RM_LIST)
    kb.sync()
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])     # passage search finds nothing
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    llm = FakeLLM(["Pune personal loan RMs: Sachin Agarwal, Neha Joshi, Amit Kale [S1]"])
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    ev = _events(_client().post("/api/chat/stream", json={"mode": "kb", "question": "personal loan rm list pune"}).text)
    # A banker question (product + city) is answered from the banker directory built by the sync, with the app's
    # own table: no model call
    assert ("status", {"stage": "read", "text": "Matched 3 bankers in Pune"}) in ev
    text = "".join(p for k, p in ev if k == "token")
    assert "Neha Joshi" in text and "Ravi Patil" not in text and llm.prompts == []
    assert not any(k == "verification" for k, _ in ev)

    llm = FakeLLM(["Neha Joshi [S1]; CIBIL 700 [S1]"])  # asking more than bankers: the model writes it
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    _events(_client().post("/api/chat/stream", json={"mode": "kb", "question": "personal loan rm list pune and cibil cutoff"}).text)
    assert "BANKER MATCH" in llm.prompts[0] and "Neha Joshi" in llm.prompts[0] and "Ravi Patil" not in llm.prompts[0]

    llm = FakeLLM(["3 rows [S1]"])                       # not a banker question: the exact rows, counted
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    ev = _events(_client().post("/api/chat/stream", json={"mode": "kb", "question": "how many records for pune personal loan"}).text)
    assert ("status", {"stage": "read", "text": "Found 3 matching rows in 1 table"}) in ev
    assert "TABLE LOOKUP" in llm.prompts[0]


def test_answer_failing_the_source_check_is_rewritten_once(folder, monkeypatch):
    _xlsx(folder / "rms.xlsx", RM_LIST)
    kb.sync()
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    llm = FakeLLM(["Sachin Agarwal: 9800000009 [S1]"], fixed="Sachin Agarwal: 9800000001 [S1]")
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    ev = _events(_client(staff=True).post("/api/chat/stream", json={"mode": "kb", "question": "Sachin Agarwal"}).text)
    assert ("status", {"stage": "check", "text": "Double-checking figures against the sources"}) in ev
    assert ("replace", "Sachin Agarwal: 9800000001 [S1]") in ev
    assert "9800000009" in llm.prompts[1] and not any(k == "verification" for k, _ in ev)

    llm = FakeLLM(["Sachin Agarwal: 9800000009 [S1]"], fixed="Sachin Agarwal: 9800000777 [S1]")   # no better
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    ev = _events(_client(staff=True).post("/api/chat/stream", json={"mode": "kb", "question": "Sachin Agarwal"}).text)
    assert not any(k == "replace" for k, _ in ev)
    assert ("verification", {"unsupported": ["9800000009"]}) in ev


CODE_BOOK = [["BANK NAME", "HL", "LAP", "BL", "PL"],
             ["Kotak Bank", "171504070", "171504070", "171504070", "171504070"],
             ["HDFC Bank", "616973", "616973", "616973", "616973"],
             ["Axis Finance", "AFLR865", "AFLR865", "-", "-"],
             ["DCB", "DEL0330", "DEL0330", "-", "-"]]
CAR_CODES = [["PRODUCT", "BANK NAME", "CODE"],
             ["NEW CAR LOAN", "Kotak Mahindra Prime - Car", "56395314"],
             ["NEW CAR LOAN", "HDFC Bank", "616973-CAR"]]


def test_codes_for_several_lenders_come_from_each_lenders_product_row(folder):
    """One search would let the first file with any match (a car-loan sheet with a CODE column) answer for every
    lender; each lender is searched on its own, keeping the product filter before the code-column preference."""
    _xlsx(folder / "Code Book-3.xlsx", CODE_BOOK[:2])
    _xlsx(folder / "Code Book-6.xlsx", CODE_BOOK)                       # the newest edition, by its number
    _xlsx(folder / "Vehicle CODES.xlsx", CAR_CODES)
    kb.sync()
    look = lookup.find("LAP Urban Money code for Kotak Bank, HDFC Bank, Axis Finance, DCB, Nobody Finance",
                       ["Kotak Mahindra Bank", "HDFC Bank", "Axis Finance"], ["LAP"])
    rows = [r for f in look.files for r in f["rows"]]
    assert all("Code Book-6" in f["path"] for f in look.files)
    assert any("Kotak" in r and "LAP: 171504070" in r for r in rows) and any("AFLR865" in r for r in rows)
    assert any("DEL0330" in r for r in rows)               # a lender the bank list does not know, by its own name
    assert not any("CAR" in r for r in rows) and look.missing == ["Nobody Finance"]   # never "finance" rows
    assert "No row in any table names: Nobody Finance." in look.documents()[0].page_content


def test_edition_numbers_in_file_names():
    assert [lookup._edition(p) for p in ["x/Code Book-6.xlsx", "Payout v2.xls", "RM list (3).xlsx",
                                         "Pan India RM list Aug 2026.xlsx", "CODES AND CONTACTS.xls"]] == [6, 2, 3, 0, 0]


def test_imported_rows_cite_the_sheet_they_came_from_newest_first():
    """A structured import holds rows of several sheets; the answer cites each sheet (dated editions first),
    not "Structured Urban Money codes"."""
    from app.rag.lookup import Lookup
    look = Lookup(question="Kotak code", filters={"bank": ["Kotak"]}, relaxed=[], total=3, count_question=False,
                  file_count=1)
    look.files = [{"path": "Structured Package/urban_money_codes.csv", "title": "Structured Urban Money codes",
                   "meta": {"title": "Structured Urban Money codes"}, "matched": 3,
                   "rows": ["Sheet: codes: BANK NAME: KOTAK | CODE: 171504070 | SOURCE TITLE: Code Book-6.xlsx",
                            "Sheet: codes: BANK NAME: KOTAK | CODE: 171504070 | SOURCE TITLE: 215 PLUS CODES APRIL 2026.xls",
                            "Sheet: codes: BANK NAME: KOTAK | CODE: 171504070 | SOURCE TITLE: AUG  26 - CODES AND CONTACTS.xls"]}]
    docs = look.documents()
    assert [d.metadata["title"] for d in docs] == ["AUG  26 - CODES AND CONTACTS", "215 PLUS CODES APRIL 2026", "Code Book-6"]
    assert all(d.metadata["via"] == "Structured Urban Money codes" for d in docs)
    assert "Document: AUG  26 - CODES AND CONTACTS (rows imported from it into Structured Urban Money codes)" in docs[0].page_content
    assert "Matching rows in this file: 1 (all shown)." in docs[0].page_content
