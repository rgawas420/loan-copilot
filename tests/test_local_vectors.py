"""Local vector index (VECTOR_STORE=local): search, filters, upserts, saving, sync and the move from Pinecone."""
import hashlib
import re
from types import SimpleNamespace

import numpy as np
import pytest
from langchain_core.documents import Document

import app.rag.vectorstore as vectorstore
from app.core.config import get_settings
from app.rag.localvectors import LocalVectorStore, import_from_pinecone
from app.services import knowledge_base as kb

DIM = 32


def embed(text: str):
    """Bag of words hashed into DIM buckets: texts sharing words are close, without a model."""
    v = np.zeros(DIM, dtype=np.float32)
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1
    return v.tolist()


def make(path, model="test-model"):
    return LocalVectorStore(path, embed_query=embed, embed_documents=lambda ts: [embed(t) for t in ts],
                            model=model, dim=DIM)


def docs(*specs):
    return [Document(page_content=t, metadata=m) for t, m in specs]


def test_search_ranks_by_cosine_and_applies_pinecone_style_filters(tmp_path):
    vs = make(tmp_path / "v.npz")
    vs.add_documents(docs(("hdfc home loan roi 8.5", {"corpus": "urban_money", "bank": "HDFC Bank"}),
                          ("axis home loan roi 9.1", {"corpus": "urban_money", "bank": "Axis Bank"}),
                          ("sample lender policy foir", {"corpus": "policy", "loan_type": "Home Loan"})),
                     ids=["h", "a", "p"])
    hits = vs.similarity_search_with_score("hdfc home loan roi", k=3)
    assert hits[0][0].id == "h" and hits[0][1] == pytest.approx(1.0, abs=0.2) and hits[0][1] >= hits[1][1]
    assert [d.id for d, _ in vs.similarity_search_with_score("home loan", k=5, filter={"corpus": "urban_money"})] \
        in (["h", "a"], ["a", "h"])
    banked = vs.similarity_search_with_score("home loan", k=5, filter={"corpus": "urban_money",
                                                                        "bank": {"$in": ["Axis Bank"]}})
    assert [d.id for d, _ in banked] == ["a"] and banked[0][0].metadata["bank"] == "Axis Bank"
    assert vs.similarity_search_with_score("home loan", k=5, filter={"bank": {"$in": ["Nobody"]}}) == []
    assert [d.id for d, _ in vs.similarity_search_with_score("foir", k=5, filter={"loan_type": {"$in": ["Home Loan", "Unknown"]}})] == ["p"]
    assert {d.id for d, _ in vs.similarity_search_with_score("loan", k=5, filter={"bank": {"$nin": ["HDFC Bank"]}})} == {"a", "p"}
    assert [d.id for d, _ in vs.similarity_search_with_score("loan", k=5, filter=lambda d: d.metadata.get("corpus") == "policy")] == ["p"]


def test_upsert_replaces_delete_removes_and_search_results_are_copies(tmp_path):
    vs = make(tmp_path / "v.npz")
    vs.add_documents(docs(("old text", {"v": 1}), ("other", {})), ids=["x", "y"])
    vs.add_documents(docs(("new text", {"v": 2})), ids=["x"])
    assert len(vs) == 2
    d, _ = vs.similarity_search_with_score("new text", k=1)[0]
    assert (d.id, d.page_content, d.metadata) == ("x", "new text", {"v": 2})
    d.metadata["v"] = 99                                              # a caller changing a result changes nothing
    assert vs.similarity_search_with_score("new text", k=1)[0][0].metadata == {"v": 2}
    vs.delete(ids=["x", "missing"])
    assert len(vs) == 1 and vs.has_all(["y"]) and not vs.has_all(["x", "y"])


def test_saved_file_reloads_and_another_embedding_model_is_not_used(tmp_path):
    path = tmp_path / "v.npz"
    vs = make(path)
    vs.add_documents(docs(("kotak lap code 4411", {"bank": "Kotak"})), ids=["k"])
    assert not path.exists()                                      # nothing written before flush
    assert vs.flush() and not vs.flush()                          # second flush: nothing changed
    assert [p.name for p in tmp_path.iterdir()] == ["v.npz"]      # no temporary file left behind
    again = make(path)
    assert len(again) == 1 and again.info["count"] == 1
    assert again.similarity_search_with_score("kotak code", k=1)[0][0].metadata == {"bank": "Kotak"}
    assert len(make(path, model="another-model")) == 0            # vectors from another model: rebuilt by sync
    path.write_bytes(b"not a numpy file")
    assert len(make(path)) == 0                                   # unreadable: start empty, the sync repairs it


def test_running_reader_sees_external_import_and_replacement_on_next_search(tmp_path):
    path = tmp_path / "vectors.npz"
    reader = make(path)  # app starts before the first import
    writer = make(path)
    writer.add_documents(docs(("old loan rule", {"source": "old.md"})), ids=["old"])
    writer.flush()
    assert reader.similarity_search("loan")[0].id == "old"
    writer.delete(ids=["old"])
    writer.add_documents(docs(("new loan rule", {"source": "Drive Imports/new.md", "approval_status": "pending"})),
                         ids=["new"])
    writer.flush()
    hits = reader.similarity_search("loan")
    assert [d.id for d in hits] == ["new"]
    assert hits[0].metadata["approval_status"] == "pending"
    assert not reader.refresh_if_changed()  # unchanged file is not loaded repeatedly


def test_external_refresh_preserves_unsaved_in_process_documents(tmp_path):
    path = tmp_path / "vectors.npz"
    writer = make(path)
    writer.add_documents(docs(("base loan rule", {})), ids=["base"])
    writer.flush()
    reader = make(path)
    reader.add_documents(docs(("local unsaved loan rule", {})), ids=["local"])
    writer.add_documents(docs(("external loan rule", {})), ids=["external"])
    writer.flush()
    assert not reader.refresh_if_changed()
    assert {d.id for d in reader.similarity_search("loan", k=10)} == {"base", "local"}


def test_bad_external_index_keeps_last_good_search_then_recovers(tmp_path):
    path = tmp_path / "vectors.npz"
    writer = make(path)
    writer.add_documents(docs(("existing loan rule", {})), ids=["base"])
    writer.flush()
    reader = make(path)
    path.write_bytes(b"incomplete index")
    assert reader.similarity_search("loan")[0].id == "base"
    assert not reader.refresh_if_changed()
    writer.add_documents(docs(("repaired loan rule", {})), ids=["repair"])
    writer.flush()
    assert reader.has_all(["base", "repair"])


def test_external_snapshot_is_loaded_before_local_update(tmp_path):
    path = tmp_path / "vectors.npz"
    writer, reader = make(path), make(path)
    writer.add_documents(docs(("imported loan rule", {})), ids=["imported"])
    writer.flush()
    reader.add_documents(docs(("uploaded loan rule", {})), ids=["uploaded"])
    reader.flush()
    assert make(path).has_all(["imported", "uploaded"])


@pytest.fixture
def local_kb(monkeypatch, tmp_path):
    root = tmp_path / "Urban Money"
    root.mkdir()
    s = get_settings()
    monkeypatch.setattr(s, "urban_money_dir", root)
    monkeypatch.setattr(s, "kb_index_db", tmp_path / "kb.db")
    monkeypatch.setattr(s, "kb_cache_dir", tmp_path / "cache")
    monkeypatch.setattr(s, "vector_store", "local")
    monkeypatch.setattr(s, "pinecone_api_key", "")
    path = tmp_path / "vectors.npz"
    box = {"vs": make(path)}
    monkeypatch.setattr(vectorstore, "get_vectorstore", lambda: box["vs"])
    return root, path, box


def test_sync_indexes_into_the_local_file_incrementally(local_kb):
    root, path, box = local_kb
    (root / "HDFC policy.md").write_text("# HDFC home loan\nMinimum CIBIL 700. FOIR 60%.", encoding="utf-8")
    (root / "Axis codes.txt").write_text("Axis Bank home loan code 6159MUM", encoding="utf-8")
    assert vectorstore.is_persistent() and kb._store_key() == "local"
    r = kb.sync()
    assert sorted(r["indexed"]) == ["Axis codes.txt", "HDFC policy.md"] and path.exists()
    n = len(box["vs"])
    box["vs"] = make(path)                                        # restart: the file is loaded, nothing re-indexed
    r = kb.sync()
    assert r["indexed"] == [] and r["unchanged"] == 2 and len(box["vs"]) == n and "repaired" not in r
    hits = box["vs"].similarity_search_with_score("axis code", k=1, filter={"corpus": kb.CORPUS})
    assert "6159MUM" in hits[0][0].page_content
    (root / "Axis codes.txt").unlink()
    r = kb.sync()
    assert r["removed"] == ["Axis codes.txt"]
    box["vs"] = make(path)
    assert all("Axis" not in t for t in box["vs"]._snap.texts)   # the removal was saved


def test_an_older_index_file_is_repaired_by_the_next_sync(local_kb):
    root, path, box = local_kb
    (root / "a.txt").write_text("Bajaj Finserv personal loan RM Pune", encoding="utf-8")
    kb.sync()
    backup = path.read_bytes()                                     # last night's backup: only a.txt
    (root / "b.txt").write_text("SBI home loan RM Mumbai", encoding="utf-8")
    kb.sync()
    path.write_bytes(backup)                                       # restore the older vector file
    box["vs"] = make(path)
    r = kb.sync()
    assert r["repaired"] == ["b.txt"] and r["indexed"] == ["b.txt"]
    assert "SBI" in box["vs"].similarity_search_with_score("sbi mumbai", k=1)[0][0].page_content


class FakePinecone:
    def __init__(self, items):
        self.items = items                                         # id -> (values, metadata incl. text)

    def list(self, namespace):
        ids = list(self.items)
        yield ids[:2]
        yield ids[2:]

    def fetch(self, ids, namespace, **_):
        return SimpleNamespace(vectors={i: SimpleNamespace(values=self.items[i][0], metadata=dict(self.items[i][1]))
                                        for i in ids})


def test_vectors_and_sync_records_move_from_pinecone_without_re_embedding(local_kb):
    root, path, box = local_kb
    (root / "a.txt").write_text("Bajaj Finserv personal loan RM Pune", encoding="utf-8")
    (root / "b.txt").write_text("SBI home loan RM Mumbai", encoding="utf-8")
    pine = make(path.with_name("pinecone-stand-in.npz"))           # what Pinecone holds today
    box["vs"] = pine
    kb.sync()
    with kb.closing(kb._db()) as db:                               # as recorded under the Pinecone store
        db.execute("UPDATE kb_files SET store='pinecone:idx/ns'")
        db.execute("UPDATE kb_meta SET key='pipeline:pinecone:idx/ns' WHERE key='pipeline:local'")
        db.commit()
    items = {i: (pine._snap.vectors[n].tolist(), {**pine._snap.metas[n], "text": pine._snap.texts[n]})
             for n, i in enumerate(pine._snap.ids)}
    missing = next(i for i in items if i.startswith(kb.chunk_ids("b.txt", "", 1)[0][:13]))
    del items[missing]                                             # one file's vectors did not all make it

    def no_embedding(texts):
        raise AssertionError("the import must not embed")
    local = LocalVectorStore(path, embed_query=embed, embed_documents=no_embedding, model="test-model", dim=DIM)
    assert import_from_pinecone(local, FakePinecone(items), "ns") == len(items)
    local.flush()
    done = kb.adopt_manifest("pinecone:idx/ns", "local", local)
    assert done == {"copied": 1, "left_for_sync": ["b.txt"]}
    box["vs"] = make(path)
    r = kb.sync()
    assert r["indexed"] == ["b.txt"] and r["unchanged"] == 1      # only the incomplete file is redone


def test_runs_record_the_vector_store_answers_use(monkeypatch):
    from app.services import rag_debug
    s = get_settings()
    monkeypatch.setattr(s, "pinecone_api_key", "pc-key")              # a key in .env does not mean Pinecone is used
    monkeypatch.setattr(s, "vector_store", "local")
    assert rag_debug.config()["vector_store"] == "local"
    monkeypatch.setattr(s, "vector_store", "auto")
    assert rag_debug.config()["vector_store"] == "pinecone"


def test_the_saved_index_is_encoded_row_by_row_and_reads_back(tmp_path):
    import json, zlib
    from app.rag.localvectors import _compressed_json
    rows = [("a", "text with \"quotes\" and ₹", {"bank": "HDFC", "n": 1}), ("b", "", {})]
    assert json.loads(zlib.decompress(_compressed_json(rows))) == [list(r[:2]) + [r[2]] for r in rows]
    assert json.loads(zlib.decompress(_compressed_json([]))) == []
