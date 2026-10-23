"""Chat uploads: a long upload is searched as a whole (page 30 of a 40-page file is found), and uploads expire
ATTACHMENT_RETENTION_DAYS after last use; the cleanup deletes only expired uploads and interrupted leftovers."""
import json
import time
from types import SimpleNamespace

import pytest

import app.rag.chat as chat
from app.rag import attachment_search as search, rerank, vectorstore
from app.services import attachments, ingestion


class FakeEmbeddings:
    """Bag of words hashed into 64 dimensions: enough for 'fee' to be near 'fee'."""
    def _vec(self, text):
        v = [0.0] * 64
        for w in search._terms(text):
            v[hash(w) % 64] += 1.0
        n = sum(x * x for x in v) ** 0.5 or 1.0
        return [x / n for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: FakeEmbeddings())
    monkeypatch.setattr(rerank, "score", lambda q, passages, weights=None: (rerank.lexical_scores(q, passages), "lexical"))


def _pages(n=40):
    filler = "The borrower shall maintain the account in good order and submit statements every quarter. " * 14
    parts = [ingestion.Part(f"Page {i}", text=filler, page=i) for i in range(1, n + 1)]
    parts[29] = ingestion.Part("Page 30", text="Processing fee: 2.5% of the loan amount plus GST, collected upfront.\n"
                                             + filler, page=30)
    return parts


def test_chunks_keep_their_page_and_table_titles():
    parts = [ingestion.Part("Page 2", text="Intro"),
             ingestion.Part("Sheet: LAP", context="Lender | ROI", rows=[f"Bank {i} | {8 + i / 10}%" for i in range(200)])]
    chunks = search.chunks_from_parts(parts)
    assert chunks[0] == {"label": "Page 2", "text": "Intro"}
    table = [c for c in chunks if c["label"].startswith("Sheet: LAP")]
    assert len(table) > 1 and all(c["text"].startswith("Lender | ROI") and len(c["text"]) <= 1000 for c in table)
    assert table[0]["label"].startswith("Sheet: LAP · rows 1–") and table[-1]["label"].endswith("–200")
    assert search.chunks_from_parts([ingestion.Part(rows=["a | b"])])[0]["label"] == "Rows 1–1"


def test_page_30_of_a_long_upload_is_found():
    chunks = search.chunks_from_parts(_pages())
    vecs = FakeEmbeddings().embed_documents([c["text"] for c in chunks])
    import numpy as np
    keep = search.select("What is the processing fee?", chunks, np.asarray(vecs, dtype="float32"))
    assert any("Processing fee: 2.5%" in chunks[i]["text"] for i in keep)
    assert sum(len(chunks[i]["text"]) for i in keep) <= search.BUDGET_CHARS and keep == sorted(keep)


def test_context_sends_a_short_file_whole_and_searches_a_long_one(tmp_path):
    assert search.context("anything", "A short note.") == ("A short note.", False)
    text = attachments._render(_pages())
    search.build(tmp_path / "doc", search.chunks_from_parts(_pages()))
    body, searched = search.context("processing fee", text, str(tmp_path / "doc"))
    assert searched and "(Page 30)" in body and "Processing fee: 2.5%" in body and len(body) <= search.BUDGET_CHARS + 200
    body, _ = search.context("processing fee", text)                   # an older upload with no index: text chunks
    assert "Processing fee: 2.5%" in body


def test_a_summary_request_reads_the_whole_document():
    chunks = search.chunks_from_parts(_pages())
    keep = search.select("Summarize this document", chunks)
    labels = {chunks[i]["label"] for i in keep}
    assert "Page 1" in labels and any(int(lb.split()[1]) >= 35 for lb in labels)


# ------------------------------------------------------------------ retention and cleanup
@pytest.fixture
def store(tmp_path, monkeypatch):
    s = SimpleNamespace(attachment_dir=tmp_path, attachment_max_mb=20, attachment_retention_days=30)
    monkeypatch.setattr(attachments, "get_settings", lambda: s)
    monkeypatch.setattr(attachments, "extract", lambda p: _pages())
    return tmp_path


def test_an_upload_expires_30_days_after_last_use(store):
    info = attachments.save(7, "policy.pdf", b"%PDF-1.4")
    assert info["retention_days"] == 30 and info["searchable"]
    assert abs(info["expires_at"] - (time.time() + 30 * 86400)) < 60
    d = store / "7"
    assert (d / f"{info['id']}.chunks.json").exists() and (d / f"{info['id']}.vec.npy").exists()
    f = d / f"{info['id']}.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data.update(last_used=time.time() - 10 * 86400, expires_at=time.time() + 20 * 86400)
    f.write_text(json.dumps(data), encoding="utf-8")
    got = attachments.load(7, [info["id"]])[0]                          # using it pushes the expiry forward
    assert got.index == str(d / info["id"])
    assert json.loads(f.read_text(encoding="utf-8"))["expires_at"] > time.time() + 29 * 86400
    assert "(Page 30)" in chat._attachment_section([got], "what is the processing fee")[0][1]


def test_an_expired_upload_becomes_a_notice(store):
    info = attachments.save(7, "policy.pdf", b"%PDF-1.4")
    f = store / "7" / f"{info['id']}.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({**data, "expires_at": time.time() - 1}), encoding="utf-8")
    got = attachments.load(7, [info["id"]])
    assert got[0].kind == "expired" and got[0].name == "policy.pdf" and "attach it again" in got[0].text
    assert [p.name for p in (store / "7").iterdir()] == [f"{info['id']}.gone"]          # text, chunks, vectors gone
    assert "expired, no longer available" in chat._attachment_section(got, "q")[0][1]
    assert attachments.load(8, [info["id"]]) == []                      # another user sees nothing


def test_the_cleanup(store):
    now = time.time()
    keep = attachments.save(7, "a.pdf", b"%PDF-1.4")
    old = attachments.save(7, "b.pdf", b"%PDF-1.4")
    f = store / "7" / f"{old['id']}.json"
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "expires_at": now - 1}), encoding="utf-8")
    d = store / "7"
    orphan, fresh = d / ("a" * 24 + ".png"), d / ("b" * 24 + ".png")    # left by interrupted uploads
    orphan.write_bytes(b"x"), fresh.write_bytes(b"x")
    import os
    os.utime(orphan, (now - 2 * 86400, now - 2 * 86400))
    tomb = d / ("c" * 24 + ".gone")
    tomb.write_text("{}"), os.utime(tomb, (now - 200 * 86400, now - 200 * 86400))
    legacy = d / ("d" * 24 + ".json")                                   # saved before expiry existed: by its age
    legacy.write_text(json.dumps({"name": "old.pdf", "text": "x"})), os.utime(legacy, (now - 31 * 86400,) * 2)
    other = store / "kb_notes.txt"
    other.write_text("not an upload")
    (store / "shared").mkdir()
    (store / "shared" / ("e" * 24 + ".json")).write_text("{}")
    done = attachments.sweep()
    assert done["expired"] == 2 and done["orphans"] == 1 and done["tombstones"] == 1 and done["errors"] == 0
    assert (d / f"{keep['id']}.json").exists() and fresh.exists() and not orphan.exists() and not tomb.exists()
    assert (d / f"{old['id']}.gone").exists() and not (d / f"{old['id']}.chunks.json").exists()
    assert other.exists() and (store / "shared" / ("e" * 24 + ".json")).exists()          # never touched


def test_delete_removes_the_index_too(store):
    info = attachments.save(7, "policy.pdf", b"%PDF-1.4")
    assert attachments.delete(7, info["id"]) and list((store / "7").iterdir()) == []
    assert not attachments.delete(7, "../../etc/passwd")


def test_loan_terms_worded_differently_still_match():
    from app.rag.attachment_search import candidates, expand
    assert "foreclosure" in expand("What do I pay to close my loan early?")
    assert "ltv" in expand("max loan to value for LAP")
    assert expand("Who is the RM in Pune?") == "Who is the RM in Pune?"          # nothing touched: unchanged
    chunks = [{"label": f"Page {i}", "text": f"General terms of the facility, section {i}."} for i in range(30)]
    chunks[17] = {"label": "Page 17", "text": "Foreclosure: 4% of the principal outstanding within 12 months."}
    assert candidates("What do I pay to close my loan early?", chunks)[0] == 17


def test_keyword_statistics_made_once_score_as_before():
    import math
    from collections import Counter

    def reference(query, docs, k1=1.5, b=0.75):           # the BM25 before the statistics were kept
        toks = [search._terms(d) for d in docs]
        n = len(toks) or 1
        avg = sum(len(t) for t in toks) / n or 1
        df = Counter(w for t in toks for w in set(t))
        out = []
        for t in toks:
            tf = Counter(t)
            out.append(sum(math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5)) * tf[w] * (k1 + 1)
                           / (tf[w] + k1 * (1 - b + b * len(t) / avg)) for w in dict.fromkeys(search._terms(query)) if tf[w]))
        return out

    docs = ["Page 3\nProcessing fee 1% of the loan amount", "Rate of interest 9.5% p.a. floating, rate reset yearly",
            "Foreclosure charges nil after 12 EMIs; foreclosure by own funds", "", "fee fee fee waiver on fee"]
    terms = search.Terms(docs)
    for q in ("processing fee", "close my loan early", "rate of interest", "nothing matches", "fee 2024"):
        assert search._bm25(search.expand(q), [], terms=terms) == pytest.approx(reference(search.expand(q), docs), abs=1e-12)
    chunks = [{"label": d.split("\n")[0] if "\n" in d else "", "text": d.split("\n")[-1]} for d in docs]
    assert search.candidates("processing fee", chunks) == search.candidates("processing fee", chunks, terms=search.Terms(search.chunk_texts(chunks)))


def test_scanned_pages_are_labelled_ocr():
    from app.rag.attachment_search import chunks_from_parts
    from app.services.ingestion import Part
    got = chunks_from_parts([Part(label="Page 1", text="ROI 9.5%"), Part(label="Page 2", text="ROI 8.5%", ocr=True)])
    assert [c["label"] for c in got] == ["Page 1", "Page 2 · OCR"]
