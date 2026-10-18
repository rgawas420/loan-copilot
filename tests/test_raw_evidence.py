import gzip
import json
import zipfile

from app.core.config import get_settings
from app.services import raw_evidence


def _rows(path, rows, gz=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r) + "\n" for r in rows)
    if gz:
        with gzip.open(path, "wt", encoding="utf-8") as f:
            f.write(text)
    else:
        path.write_text(text, encoding="utf-8")


def _setup(monkeypatch, tmp_path):
    pkg = tmp_path / "Urban_Money_RAG_Data"
    monkeypatch.setattr(get_settings(), "structured_data_dir", pkg)
    monkeypatch.setattr(get_settings(), "raw_index_db", tmp_path / "var" / "raw_index.db")
    monkeypatch.setattr(get_settings(), "kb_cache_dir", tmp_path / "cache")
    (pkg / "data").mkdir(parents=True)
    (pkg / "data" / "sources.csv").write_text("source_id,title\nsrc1,Vehicle Codes Oct 2026\n", encoding="utf-8")
    return pkg


def test_raw_rows_and_drive_originals_become_searchable(monkeypatch, tmp_path):
    pkg = _setup(monkeypatch, tmp_path)
    row = {"row_id": "r1", "source_id": "src1", "sheet": "CODES", "row": 7, "headers": ["Bank", "Code"],
           "cells": {"A": "Zentrix Finance", "B": "ZX4471"}, "access_scope": "internal_staging"}
    _rows(pkg / "data" / "source_rows.jsonl.gz", [row], gz=True)
    # the same row again in a batch (and in a folder named like the file): indexed once
    _rows(pkg / "batches" / "b1" / "data" / "source_rows.jsonl" / "source_rows.jsonl", [row])
    originals = pkg / "drive_imports" / "2026-10-17" / "originals"
    originals.mkdir(parents=True)
    (originals / "id1__chat.txt").write_text("Customer Ramesh asked about Quorvia Bank top-up, PAN ABCDE1234F, "
                                             "password: hunter2", encoding="utf-8")
    with zipfile.ZipFile(originals / "id2__archive.zip", "w") as z:
        z.writestr("notes/plan.txt", "Velmora NBFC accepts gig workers")
        z.writestr("voice.opus", b"\x00audio")
        z.writestr("dup.txt", "Velmora NBFC accepts gig workers")      # same content as plan.txt

    report = raw_evidence.sync()
    assert report["row_chunks"] == 1
    assert report["files"] == 2 and report["duplicates"] == 1
    assert report["unsupported"] == ["archive.zip/voice.opus"]
    assert raw_evidence.sync()["skipped"] == "unchanged"

    hits = raw_evidence.search("ZX4471 code")
    assert hits and "Zentrix Finance" in hits[0].page_content and "Bank: Zentrix Finance" in hits[0].page_content
    m = hits[0].metadata
    assert m["source"] == "Raw Data/Vehicle Codes Oct 2026 / CODES" and m["page"] == "row 7"
    assert m["raw"] and m["approval_status"] == "pending" and m["match"] == "exact"

    chat = raw_evidence.search("Quorvia top-up")[0].page_content
    assert "Ramesh" in chat and "ABCDE1234F" not in chat and "hunter2" not in chat
    assert raw_evidence.search("Velmora gig workers")[0].metadata["source"] == "Raw Data/archive.zip/notes/plan.txt"


def test_rebuild_when_a_raw_file_changes_and_no_index_is_harmless(monkeypatch, tmp_path):
    pkg = _setup(monkeypatch, tmp_path)
    assert raw_evidence.search("anything") == []
    assert raw_evidence.sync() == {"skipped": "no raw data in the package"}
    path = pkg / "data" / "source_rows.jsonl"
    _rows(path, [{"row_id": "a", "source_id": "src1", "sheet": "S", "row": 1, "cells": {"A": "Orvanta"}}])
    raw_evidence.sync()
    _rows(path, [{"row_id": "b", "source_id": "src1", "sheet": "S", "row": 1, "cells": {"A": "Belquist"}}])
    assert "row_chunks" in raw_evidence.sync()
    assert raw_evidence.search("Belquist") and not raw_evidence.search("Orvanta")


def test_retrieval_adds_raw_hits_at_lower_weight(monkeypatch):
    from langchain_core.documents import Document
    from app.rag import retrieval
    raw = Document(id="raw-1", page_content="Raw source: X\nRow 1: Code: ZX4471",
                   metadata={"source": "Raw Data/X", "corpus": "urban_money", "raw": True, "match": "exact",
                             "keyword_score": 3.0})
    monkeypatch.setattr(retrieval, "vector_hits", lambda *a, **k: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda *a, **k: [])
    monkeypatch.setattr(retrieval, "raw_hits", lambda q, k: [raw])
    plan = retrieval.Plan(question="ZX4471", standalone="ZX4471", queries=["ZX4471"], banks=[], products=[],
                          metrics=[], followup=False, rewrite="none", loan_type=None, carried=None)
    cands = retrieval.gather(plan, 6)
    c = cands["raw-1"]
    assert c.found_by == ["raw"] and c.exact
    assert abs(c.fused - retrieval.WEIGHTS["raw"] / retrieval.RRF_K) < 1e-9
