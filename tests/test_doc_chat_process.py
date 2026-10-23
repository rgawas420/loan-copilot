"""Document Chat processing and search: text read locally with its pages, a temporary original deleted once read,
the page limit, retries, idempotent jobs, embeddings only for documents big enough to need them, and search that
finds page 30, keeps every document in a comparison and never reaches another chat's files."""
import io
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import doc_chat_search, rerank, vectorstore
from app.services import doc_chat_process as process, doc_chat_store as store
from tests.test_attachment_search import FakeEmbeddings

FILLER = ("The borrower shall maintain the account in good order and submit stock statements every quarter. "
          "Any change in the constitution of the firm must be reported to the bank in writing. ")


def _pdf(pages):
    import pymupdf
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=9)
    return doc.tobytes()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    s = get_settings()
    for k, v in {"doc_chat_dir": tmp_path / "doc_chat", "doc_chat_db": tmp_path / "doc_chat.db",
                 "doc_chat_enabled": True, "doc_chat_max_pages": 300, "doc_chat_small_chunks": 40}.items():
        monkeypatch.setattr(s, k, v)
    queued = []
    monkeypatch.setattr(process, "enqueue", queued.append)
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: FakeEmbeddings())
    monkeypatch.setattr(rerank, "score", lambda q, p, weights=None: (rerank.lexical_scores(q, p), "lexical"))
    return queued


def _user():
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"dp-{uuid.uuid4().hex[:8]}@example.com", "name": "D",
                                           "password": "correct-horse"})
    return c, r.json()["user"]


def _chat(c):
    return c.post("/api/doc-chat/sessions", json={}).json()["id"]


def _upload(c, sid, name, data):
    return c.post(f"/api/doc-chat/sessions/{sid}/files", files={"file": (name, io.BytesIO(data))}).json()


def _policy(n=40, fee_page=30):
    pages = [f"Page {i} of the HDFC LAP policy. " + FILLER * 3 for i in range(1, n + 1)]
    pages[fee_page - 1] = "Processing fee: 1% of the loan amount plus GST, collected upfront. " + FILLER * 3
    return _pdf(pages)


def test_a_pdf_is_read_with_its_pages_and_the_temporary_original_deleted(isolated):
    c, u = _user()
    sid = _chat(c)
    f = _upload(c, sid, "policy.pdf", _pdf(["Page one text. " + FILLER, "Page two: ROI 9.5% p.a. " + FILLER]))
    assert isolated == [f["id"]]                                          # queued for the worker
    assert process.process(f["id"]) == "ready"
    got = c.get(f"/api/doc-chat/sessions/{sid}").json()["files"][0]
    assert got["status"] == "ready" and got["pages"] == 2 and got["chars"] > 100
    row = store.file_by_id(f["id"])
    folder = store.file_dir(row)
    assert not (folder / "original.pdf").exists()                         # temporary: only the text stays
    chunks = json.loads((folder / "index.chunks.json").read_text(encoding="utf-8"))
    assert any(ch["label"].startswith("Page 2") and "9.5%" in ch["text"] for ch in chunks)
    assert not (folder / "index.vec.npy").exists()                        # small: keyword search only
    assert "ROI 9.5%" in doc_chat_search.full_text(row)
    assert process.process(f["id"]) == "ready"                            # a repeated job changes nothing
    with store.closing(store._conn()) as db:
        detail = json.loads(db.execute("SELECT detail FROM doc_events WHERE kind='file_processed'").fetchone()[0])
    assert detail["pages"] == 2 and detail["embedded"] is False and "extract_s" in detail


def test_a_big_document_gets_an_embedding_index(monkeypatch):
    c, _ = _user()
    sid = _chat(c)
    f = _upload(c, sid, "policy.pdf", _policy())
    small = _upload(c, sid, "note.pdf", _pdf(["A one-page note. " + FILLER]))
    monkeypatch.setattr(get_settings(), "doc_chat_small_chunks", 10)
    assert process.process(f["id"]) == "ready" and process.process(small["id"]) == "ready"
    assert (store.file_dir(store.file_by_id(f["id"])) / "index.vec.npy").exists()
    assert not (store.file_dir(store.file_by_id(small["id"])) / "index.vec.npy").exists()


def test_the_page_limit_and_a_retry(monkeypatch):
    c, u = _user()
    sid = _chat(c)
    f = _upload(c, sid, "long.pdf", _policy(n=5, fee_page=2))
    monkeypatch.setattr(get_settings(), "doc_chat_max_pages", 3)
    assert process.process(f["id"]) == "failed"
    got = c.get(f"/api/doc-chat/sessions/{sid}").json()["files"][0]
    assert got["status"] == "failed" and "5 pages: more than the 3-page limit" in got["error"]
    assert (store.file_dir(store.file_by_id(f["id"])) / "original.pdf").exists()     # kept for the retry
    monkeypatch.setattr(get_settings(), "doc_chat_max_pages", 300)
    assert c.post(f"/api/doc-chat/sessions/{sid}/files/{f['id']}/retry").json()["status"] == "uploaded"
    assert store.pending_ids() == [f["id"]] and process.process(f["id"]) == "ready"


def test_unreadable_files_fail_with_a_reason():
    c, _ = _user()
    sid = _chat(c)
    f = _upload(c, sid, "blank.txt", b"   \n\n  ")
    assert process.process(f["id"]) == "failed"
    assert "No readable text" in c.get(f"/api/doc-chat/sessions/{sid}").json()["files"][0]["error"]


def test_a_saved_file_keeps_its_original():
    c, _ = _user()
    sid = _chat(c)
    f = _upload(c, sid, "policy.pdf", _pdf(["Saved text. " + FILLER]))
    c.post(f"/api/doc-chat/sessions/{sid}/files/{f['id']}/retain", json={"retain": True})
    assert process.process(f["id"]) == "ready"
    assert (store.file_dir(store.file_by_id(f["id"])) / "original.pdf").exists()


def test_spreadsheets_keep_their_rows():
    c, _ = _user()
    sid = _chat(c)
    csv = "Lender,Product,ROI\n" + "\n".join(f"Bank {i},LAP,{8 + i / 10:.1f}%" for i in range(60))
    f = _upload(c, sid, "rates.csv", csv.encode())
    assert process.process(f["id"]) == "ready"
    hits = doc_chat_search.search("What is the ROI of Bank 42?", store.session_files(_user_id(c), sid))
    assert any("Bank 42" in p.text for p in hits)


def _user_id(c):
    return c.get("/api/auth/me").json()["user"]["id"]


def test_search_finds_page_30_and_cites_it():
    c, u = _user()
    sid = _chat(c)
    f = _upload(c, sid, "hdfc-lap.pdf", _policy())
    process.process(f["id"])
    hits = doc_chat_search.search("What is the processing fee?", store.session_files(u["id"], sid))
    fee = [p for p in hits if "Processing fee: 1%" in p.text]
    assert fee and fee[0].label.startswith("Page 30") and fee[0].file == "hdfc-lap.pdf"
    assert sum(len(p.text) for p in hits) <= doc_chat_search.BUDGET_CHARS


def test_a_code_the_question_names_keeps_its_passage(monkeypatch):
    """A cross-encoder cannot tell QX-12016 from QX-12036; the passage holding the exact code is kept anyway."""
    c, u = _user()
    sid = _chat(c)
    pages = [FILLER * 3 + f" For scheme code QX-12{i:03d}, the processing fee is {i / 10:.2f}% of the loan. " + FILLER * 3
             for i in range(1, 41)]
    f = _upload(c, sid, "schemes.pdf", _pdf(pages))
    process.process(f["id"])
    monkeypatch.setattr(rerank, "score", lambda q, p, weights=None: ([0.0 if "QX-12016" in t else 1.0 for t in p], "x"))
    hits = doc_chat_search.search("What is the processing fee for scheme QX-12016?", store.session_files(u["id"], sid))
    assert any("QX-12016" in p.text and "1.60%" in p.text for p in hits)
    common = doc_chat_search._exact("fee for 2024", [(None, [{"label": "", "text": f"2024 row {i}"} for i in range(9)], None)])
    assert common == []                                   # in more than EXACT_MAX_CHUNKS chunks: not distinctive


def test_small_documents_are_sent_whole_and_a_comparison_keeps_every_document():
    c, u = _user()
    sid = _chat(c)
    a = _upload(c, sid, "a.pdf", _pdf(["Lender A: processing fee 1%. " + FILLER]))
    b = _upload(c, sid, "b.pdf", _pdf(["Lender B: processing fee 2%. " + FILLER]))
    process.process(a["id"]), process.process(b["id"])
    files = store.session_files(u["id"], sid)
    hits = doc_chat_search.search("processing fee", files)
    assert {p.file for p in hits} == {"a.pdf", "b.pdf"}                   # both fit: everything sent
    big = _upload(c, sid, "big.pdf", _policy())
    process.process(big["id"])
    hits = doc_chat_search.search("Compare the processing fee in each document", store.session_files(u["id"], sid))
    assert {p.file for p in hits} == {"a.pdf", "b.pdf", "big.pdf"}


def test_search_never_reaches_another_chat_or_user():
    me, mu = _user()
    other, ou = _user()
    sid = _chat(me)
    f = _upload(me, sid, "mine.pdf", _pdf(["Secret term sheet: ROI 7.1%. " + FILLER]))
    process.process(f["id"])
    osid = _chat(other)
    assert store.session_files(ou["id"], osid) == []
    with pytest.raises(store.DocChatError):
        store.session_files(ou["id"], sid)                                # not their chat
    sid2 = _chat(me)
    assert store.session_files(mu["id"], sid2) == []                      # my other chat: not linked
    me.delete(f"/api/doc-chat/sessions/{sid}/files/{f['id']}")
    assert store.session_files(mu["id"], sid) == []                       # removed: gone from search at once


def _txt(n):
    return f"Sanction letter {n}: processing fee {n}% of the loan amount. ".encode() + FILLER.encode()


def test_waiting_files_are_claimed_once_each_even_by_many_workers():
    import threading
    c, _ = _user()
    chats = [_chat(c), _chat(c)]                                          # (10 files per chat at most)
    ids = {_upload(c, chats[n % 2], f"f{n}.txt", _txt(n))["id"] for n in range(12)}
    got, lock = [], threading.Lock()

    def worker():
        while (row := store.claim_next()) is not None:
            with lock:
                got.append(row["id"])
    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(got) == sorted(ids)                                     # every file, none twice
    assert store.queue_report() == {"waiting": 0, "processing": 12, "oldest_wait_s": None}


def test_a_user_with_a_file_being_read_waits_behind_others():
    a, _ = _user()
    b, _ = _user()
    sa, sb = _chat(a), _chat(b)
    a1, a2 = _upload(a, sa, "a1.txt", _txt(1))["id"], _upload(a, sa, "a2.txt", _txt(2))["id"]
    b1 = _upload(b, sb, "b1.txt", _txt(3))["id"]
    assert store.claim_next()["id"] == a1                                 # oldest first
    assert store.claim_next()["id"] == b1                                 # a is being served: b before a's second
    assert store.claim_next()["id"] == a2 and store.claim_next() is None


def test_the_fallback_reads_only_files_left_waiting(monkeypatch):
    c, _ = _user()
    sid = _chat(c)
    f = _upload(c, sid, "late.txt", _txt(7))
    assert store.claim_next(min_wait_s=120) is None                       # fresh: left to the external workers
    monkeypatch.setattr(store, "_now", lambda: __import__("time").time() + 121)
    assert store.queue_report()["oldest_wait_s"] >= 120
    assert store.claim_next(min_wait_s=120)["id"] == f["id"]


def test_the_worker_reads_everything_waiting_and_requeues_on_shutdown():
    c, _ = _user()
    sid = _chat(c)
    ids = [_upload(c, sid, f"w{n}.txt", _txt(n))["id"] for n in range(3)]
    assert process.run_pending() == 3
    assert {f["status"] for f in c.get(f"/api/doc-chat/sessions/{sid}").json()["files"]} == {"ready"}
    f = _upload(c, sid, "cut.txt", _txt(9))
    assert store.claim_next()["id"] == f["id"]
    store.requeue(f["id"])                                                # a worker stopped in the middle
    assert store.pending_ids() == [f["id"]] and process.run_pending() == 1
    assert store.file_by_id(f["id"])["status"] == "ready" and ids


def test_a_files_index_is_read_once_and_forgotten_with_the_file(isolated):
    from app.rag import doc_memory
    c, u = _user()
    sid = _chat(c)
    f = _upload(c, sid, "policy.pdf", _policy())
    assert process.process(f["id"]) == "ready"
    row = store.file_by_id(f["id"])
    first = doc_chat_search.index(row)
    assert first.chunks and doc_chat_search.index(row) is first           # asked again: from memory
    assert doc_chat_search._index_of(row) is first and doc_memory.held(f["id"]) >= 1
    assert any("Processing fee" in p.text for p in doc_chat_search.search("processing fee", [row], 3000))
    (store.file_dir(row) / "index.chunks.json").write_text(json.dumps([{"label": "Page 1", "text": "read again"}]),
                                                           encoding="utf-8")
    assert doc_chat_search.index(row).chunks == [{"label": "Page 1", "text": "read again"}]   # changed on disk: new entry
    c.delete(f"/api/doc-chat/sessions/{sid}/files/{f['id']}")
    assert doc_memory.held(f["id"]) == 0
    assert not [x for x in doc_chat_search._indexes.values() if x is first or x.chunks[0]["text"] == "read again"]
