import json
from pathlib import Path

from app.core.config import get_settings
from app.services import delivery_import as intake


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def setup(monkeypatch, tmp_path, sources):
    base = tmp_path / "package"
    base.mkdir()
    root = tmp_path / "policies"
    root.mkdir()
    monkeypatch.setattr(get_settings(), "structured_data_dir", base)
    monkeypatch.setattr(get_settings(), "urban_money_dir", root)
    (base / "delivery_sources.json").write_text(json.dumps({"sources": sources}), encoding="utf-8")
    return base, root


def test_new_ids_import_once_changed_ids_are_preserved_for_review(monkeypatch, tmp_path):
    source = tmp_path / "incoming"
    base, _ = setup(monkeypatch, tmp_path, [{"name": "delivery", "path": str(source), "destination": "batches/old"}])
    old = {"record_id": "existing", "lender_name": "HDFC", "code_value": "0001"}
    existing = base / "data/urban_money_codes.jsonl"
    write_rows(existing, [old])
    fresh = {"record_id": "new", "lender_name": "HDFC", "code_value": "0002", "conditions": ["review"]}
    incoming = source / "data/urban_money_codes.jsonl"
    write_rows(incoming, [old, fresh, fresh, {**old, "code_value": "9999"}])
    first = intake.sync()
    stats = first["deliveries"][0]["datasets"]["urban_money_codes"]
    assert (stats["found"], stats["new"], stats["duplicates"], stats["conflicts"]) == (4, 1, 2, 1)
    assert not first["failures"]
    outputs = list((base / "batches").glob("*/data/urban_money_codes.jsonl"))
    assert len(outputs) == 1
    assert list(intake.records(outputs[0])) == [fresh]
    assert outputs[0].with_suffix(".csv").exists()
    assert list(intake.records(existing)) == [old]
    second = intake.sync()
    assert second["deliveries"][0]["datasets"]["urban_money_codes"]["new"] == 0
    assert len(list((base / "batches").glob("*/data/urban_money_codes.jsonl"))) == 1


def test_evidence_identity_uses_evidence_id_not_contact_id():
    assert intake.identity("contact_evidence", {"evidence_id": "a", "contact_id": "p"}) != intake.identity(
        "contact_evidence", {"evidence_id": "b", "contact_id": "p"})


def test_policy_publication_is_content_deduplicated_and_staging_is_archived(monkeypatch, tmp_path):
    source = tmp_path / "incoming"
    wrapper = tmp_path / "source_rows.jsonl"
    raw = wrapper / "source_rows.jsonl"
    write_rows(raw, [{"row_id": "r1", "access_scope": "internal_staging", "cells": {"A": "private staging"}}])
    base, root = setup(monkeypatch, tmp_path, [
        {"name": "delivery", "path": str(source), "destination": "batches/old"},
        {"name": "raw", "kind": "staging", "path": str(wrapper), "destination": "batches/old/data/source_rows.jsonl"}])
    policy = source / "policies/policy.md"
    policy.parent.mkdir(parents=True)
    policy.write_text("Pending lender policy with citations", encoding="utf-8")
    first = intake.sync()
    assert not first["failures"]
    assert first["deliveries"][0]["policy_files_published"] == 1
    assert first["deliveries"][1]["datasets"]["source_rows"]["indexed"] == 0
    assert len(list(root.rglob("*.md"))) == 1
    second = intake.sync()
    assert second["deliveries"][0]["policy_files_already_present"] == 1
    assert second["deliveries"][1]["datasets"]["source_rows"]["duplicates"] == 1
    assert len(list(root.rglob("*.md"))) == 1


def test_destinations_cannot_escape_package(tmp_path):
    try:
        intake.within(tmp_path, "../escape")
    except ValueError:
        pass
    else:
        raise AssertionError("Unsafe destination accepted")


def test_kb_sync_automatically_imports_and_retrieves_new_delivery(monkeypatch, tmp_path):
    from app.services import knowledge_base as kb, kb_versions
    source = tmp_path / "incoming"
    base, _ = setup(monkeypatch, tmp_path, [{"name": "fresh", "path": str(source), "destination": "batches/archive"}])
    monkeypatch.setattr(get_settings(), "kb_index_db", tmp_path / "kb.db")
    monkeypatch.setattr(get_settings(), "kb_cache_dir", tmp_path / "cache")
    kb_versions._invalidate()
    write_rows(source / "data/faqs.jsonl", [{"faq_id": "q1", "question": "Zephyr equipment loan documents",
                                            "answer": "Solar invoice required", "approval_status": "pending"}])

    class Store:
        def add_documents(self, docs, ids=None):
            pass

        def delete(self, ids=None):
            pass

    report = kb.sync(vs=Store())
    assert not report["delivery_import"]["failures"]
    hits = kb.lexical_search("Zephyr equipment", 5)
    assert any("Solar invoice required" in hit.page_content for hit in hits)
    report = kb.sync(vs=Store())
    assert report["delivery_import"]["deliveries"][0]["datasets"]["faqs"]["new"] == 0
    assert len(list((base / "batches").glob("*/data/faqs.jsonl"))) == 1
