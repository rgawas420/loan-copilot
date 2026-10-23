"""Imported documents (Drive imports, the data package) are "pending approval" until an admin approves their
current version; new content from the Drive sync is pending again."""
import pytest

import app.rag.vectorstore as vectorstore
from app.core.config import get_settings
from app.services import knowledge_base as kb
from app.services import kb_versions

DRIVE = "Drive Imports/Automatic/1QGfeKzbgooTancGGic.md"
OWN = "Policies/Axis Home Loan Policy.md"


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
    kb_versions._invalidate()
    for rel, text in ((DRIVE, "# Car loan RM list\nHDFC Bank car loan RM Pune 9326099370"),
                      (OWN, "# Axis home loan policy\nMinimum CIBIL 700")):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    kb.sync()
    return root


def test_an_approved_import_is_no_longer_pending_until_its_content_changes(folder):
    a = kb_versions.authority_map()
    assert a[DRIVE]["approval"] == "pending" and "Drive import, pending approval" in a[DRIVE]["notes"]
    assert a[OWN]["approval"] == "" and a[OWN]["notes"] == []

    res = kb_versions.approve([DRIVE, OWN], "admin@example.com")
    assert res["approved"] == [DRIVE] and res["errors"][0]["path"] == OWN      # only imports need approval
    a = kb_versions.authority_map()[DRIVE]
    assert a["approval"] == "approved" and a["notes"] == [] and a["approved_by"] == "admin@example.com"

    (folder / DRIVE).write_text("# Car loan RM list\nHDFC Bank car loan RM Pune 9326099371", encoding="utf-8")
    kb.sync()                                       # the Drive sync's next download: a new version, not approved
    assert kb_versions.authority_map()[DRIVE]["approval"] == "pending"


def test_approval_can_be_revoked(folder):
    kb_versions.approve([DRIVE], "admin@example.com")
    assert kb_versions.approve([DRIVE], "admin@example.com", revoke=True)["approved"] == [DRIVE]
    a = kb_versions.authority_map()[DRIVE]
    assert a["approval"] == "pending" and a["approved_by"] == ""


def test_an_unprocessed_document_cannot_be_approved(folder):
    res = kb_versions.approve(["Drive Imports/Automatic/new.md"], "admin@example.com")
    assert res["approved"] == [] and "not been processed" in res["errors"][0]["error"]
