"""Customer input templates, stage 6: a case's documents. Partners upload per document row; the type is checked by
content; only the uploader and admins can open a file; only admins verify or reject (decision 5) and a rejection
needs a reason; an upload is never treated as verified; documents go with the account and after the retention."""
import io
import uuid
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.services import accounts, case_documents
from app.services.db import iso, now, transaction
from tests.test_chat_stream import _user

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
REF = lambda: uuid.uuid4().hex                                                        # noqa: E731


def _up(c, ref, key="doc_pan", data=PDF, name="pan.pdf"):
    return c.post("/api/case-documents", data={"case_ref": ref, "doc_key": key},
                  files={"file": (name, io.BytesIO(data), "application/pdf")})


@pytest.fixture
def admin():
    c, u = _user()
    accounts.update_user(u["id"], -1, role="admin")
    return c


def test_upload_list_open_and_remove(admin):
    c, u = _user()
    ref = REF()
    r = _up(c, ref)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "pending" and d["status_label"] == "Waiting for verification" and d["doc_label"] == "PAN"
    assert [x["id"] for x in c.get(f"/api/case-documents?case_ref={ref}").json()["documents"]] == [d["id"]]
    f = c.get(f"/api/case-documents/{d['id']}/file")
    assert f.status_code == 200 and f.content == PDF and "no-store" in f.headers["cache-control"]
    other, _ = _user()
    assert other.get(f"/api/case-documents/{d['id']}/file").status_code == 404           # not theirs
    assert other.get(f"/api/case-documents?case_ref={ref}").json()["documents"] == []
    assert admin.get(f"/api/case-documents/{d['id']}/file").status_code == 200           # an admin can open it
    assert c.delete(f"/api/case-documents/{d['id']}").status_code == 200
    assert c.get(f"/api/case-documents?case_ref={ref}").json()["documents"] == []
    assert c.get(f"/api/case-documents/{d['id']}/file").status_code == 404


def test_uploads_are_checked(admin):
    c, _ = _user()
    ref = REF()
    assert _up(c, ref, data=b"MZ\x90\x00 not a pdf", name="pan.pdf").status_code == 415       # content, not name
    assert _up(c, ref, name="pan.exe").status_code == 415
    assert _up(c, ref, data=b"", name="pan.pdf").status_code == 400
    assert _up(c, ref, key="net_salary").status_code == 400                                     # not a document row
    assert _up(c, "", key="doc_pan").status_code in (400, 422)
    assert _up(c, "bad/ref").status_code == 400
    for _ in range(case_documents.MAX_PER_ROW):
        assert _up(c, ref).status_code == 200
    assert _up(c, ref).status_code == 409                                                       # per-row limit
    anon = _user()[0]
    anon.post("/api/auth/logout")
    assert _up(anon, ref).status_code == 401


def test_only_admins_verify_and_a_rejection_needs_a_reason(admin):
    c, u = _user()
    ref = REF()
    did = _up(c, ref, key="doc_bank_statement", name="statement.pdf").json()["id"]
    sm, su = _user()
    accounts.update_user(su["id"], -1, role="support_manager")
    for who in (c, sm):
        assert who.get("/api/admin/case-documents").status_code == 403
        assert who.post(f"/api/admin/case-documents/{did}/review", json={"status": "verified"}).status_code == 403
    q = admin.get("/api/admin/case-documents").json()
    row = next(x for x in q["documents"] if x["id"] == did)
    assert row["email"] == u["email"] and q["counts"]["pending"] >= 1
    assert admin.post(f"/api/admin/case-documents/{did}/review", json={"status": "rejected"}).status_code == 400
    r = admin.post(f"/api/admin/case-documents/{did}/review", json={"status": "rejected", "reason": "Last page missing"})
    assert r.status_code == 200 and r.json()["rejection_reason"] == "Last page missing" and r.json()["reviewer"] == "S"
    mine = c.get(f"/api/case-documents?case_ref={ref}").json()["documents"][0]
    assert mine["status"] == "rejected" and mine["rejection_reason"] == "Last page missing"    # the partner sees why
    assert admin.post(f"/api/admin/case-documents/{did}/review", json={"status": "verified"}).json()["status"] == "verified"
    assert c.delete(f"/api/case-documents/{did}").status_code == 409                          # verified: kept
    assert did not in [x["id"] for x in admin.get("/api/admin/case-documents").json()["documents"]]    # not pending
    assert did in [x["id"] for x in admin.get("/api/admin/case-documents?status=verified").json()["documents"]]
    assert admin.post("/api/admin/case-documents/nope/review", json={"status": "verified"}).status_code == 404


def test_documents_go_with_the_account_and_after_the_retention(admin, monkeypatch):
    c, u = _user()
    ref = REF()
    old = _up(c, ref).json()["id"]
    keep = _up(c, ref, key="doc_kyc").json()["id"]
    with transaction() as db:
        db.execute("UPDATE qt_case_documents SET uploaded=? WHERE id=?", (iso(now() - timedelta(days=400)), old))
    monkeypatch.setattr(get_settings(), "case_documents_retention_days", 180)
    assert case_documents.sweep() >= 1
    ids = [x["id"] for x in c.get(f"/api/case-documents?case_ref={ref}").json()["documents"]]
    assert ids == [keep]
    folder = get_settings().case_documents_dir / str(u["id"])
    assert folder.exists()
    case_documents.forget_user(u["id"])
    assert not folder.exists() and c.get(f"/api/case-documents?case_ref={ref}").json()["documents"] == []
