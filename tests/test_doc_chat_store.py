"""Document Chat storage and lifecycle: temporary by default, retained only by choice, ownership on every call,
uploads checked by content and size, expiry and cleanup from the database (restart-safe), nothing outside the
Document Chat folder ever deleted."""
import io
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import doc_chat_process as process, doc_chat_store as store

PDF = b"%PDF-1.4\n" + b"0" * 2000


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "doc_chat_dir", tmp_path / "doc_chat")
    monkeypatch.setattr(s, "doc_chat_db", tmp_path / "doc_chat.db")
    monkeypatch.setattr(s, "doc_chat_enabled", True)
    monkeypatch.setattr(s, "doc_chat_max_file_mb", 1)
    monkeypatch.setattr(s, "doc_chat_max_files", 3)
    monkeypatch.setattr(s, "doc_chat_retained_quota_mb", 1)
    from app.services import doc_chat_process
    monkeypatch.setattr(doc_chat_process, "enqueue", lambda fid: None)   # processing: tests/test_doc_chat_process.py
    return tmp_path


def _user():
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"dc-{uuid.uuid4().hex[:8]}@example.com", "name": "D",
                                           "password": "correct-horse"})
    return c, r.json()["user"]


def _upload(c, sid, name="policy.pdf", data=PDF):
    return c.post(f"/api/doc-chat/sessions/{sid}/files", files={"file": (name, io.BytesIO(data))})


def test_a_session_and_a_temporary_upload(isolated):
    c, u = _user()
    s = c.post("/api/doc-chat/sessions", json={"title": "HDFC LAP"}).json()
    assert s["retention_hours"] == 24 and abs(s["expires_at"] - (time.time() + 24 * 3600)) < 60
    f = _upload(c, s["id"]).json()
    assert f["mode"] == "temporary" and f["status"] == "uploaded" and f["size"] == len(PDF) and f["expires_at"]
    folder = isolated / "doc_chat" / "tmp" / str(u["id"]) / s["id"] / f["id"]
    assert (folder / "original.pdf").read_bytes() == PDF                  # named by ids, never by the file name
    got = c.get(f"/api/doc-chat/sessions/{s['id']}").json()
    assert [x["name"] for x in got["files"]] == ["policy.pdf"]
    assert c.get("/api/doc-chat/sessions").json()["sessions"][0]["title"] == "HDFC LAP"


def test_uploads_are_checked_by_content_size_and_count():
    c, _ = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    assert _upload(c, sid, "evil.pdf", b"MZ\x90\x00 not a pdf").status_code == 415      # renamed executable
    assert _upload(c, sid, "run.exe", b"MZ").status_code == 415
    assert _upload(c, sid, "notes.txt", b"bin\x00ary").status_code == 415
    assert _upload(c, sid, "big.pdf", b"%PDF-" + b"0" * (1024 * 1024 + 10)).status_code == 413
    assert _upload(c, sid, "empty.csv", b"").status_code == 400
    assert _upload(c, sid, "../../../etc/passwd.csv", b"a,b\n1,2").json()["name"] == "passwd.csv"
    assert _upload(c, sid, "rates.csv", b"a,b\n3,4").status_code == 200
    assert _upload(c, sid, "more.txt", b"hello").status_code == 200
    assert _upload(c, sid, "fourth.txt", b"again").status_code == 409                 # 3 files per chat here


def test_an_identical_file_is_stored_once():
    c, _ = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    a = _upload(c, sid).json()
    b = _upload(c, sid, "copy.pdf").json()
    assert a["id"] == b["id"] and len(c.get(f"/api/doc-chat/sessions/{sid}").json()["files"]) == 1


def test_a_reading_by_an_older_extractor_is_never_reused():
    """A saved PDF read by an older reader (in production: PyMuPDF 2.0, every number garbled) is read again when the
    same file is uploaded, not linked to its old reading."""
    c, _ = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    old = _upload(c, sid).json()
    c.post(f"/api/doc-chat/sessions/{sid}/files/{old['id']}/retain", json={"retain": True})
    with store.closing(store._conn()) as db:
        db.execute("UPDATE doc_files SET status='ready', extractor_version='3|doc-chunks-2|old' WHERE id=?", (old["id"],))
        db.commit()
    sid2 = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    new = _upload(c, sid2, "again.pdf").json()
    assert new["id"] != old["id"] and new["status"] == "uploaded"               # read again by the current reader
    with store.closing(store._conn()) as db:
        db.execute("UPDATE doc_files SET status='ready', extractor_version=? WHERE id=?",
                   (process.version(".pdf"), new["id"]))
        db.commit()
    assert _upload(c, sid2, "third.pdf").json()["id"] == new["id"]          # a current reading: reused


def test_another_user_can_never_reach_my_chat_or_files():
    me, _ = _user()
    other, _ = _user()
    sid = me.post("/api/doc-chat/sessions", json={}).json()["id"]
    fid = _upload(me, sid).json()["id"]
    assert other.get(f"/api/doc-chat/sessions/{sid}").status_code == 404
    assert _upload(other, sid).status_code == 404
    assert other.delete(f"/api/doc-chat/sessions/{sid}/files/{fid}").status_code == 404
    assert other.post(f"/api/doc-chat/sessions/{sid}/files/{fid}/retain", json={"retain": True}).status_code == 404
    osid = other.post("/api/doc-chat/sessions", json={}).json()["id"]
    assert other.post(f"/api/doc-chat/sessions/{osid}/saved/{fid}").status_code == 404
    assert other.delete(f"/api/doc-chat/library/{fid}").status_code == 404
    assert other.delete(f"/api/doc-chat/sessions/{sid}").status_code == 404
    assert [s["id"] for s in other.get("/api/doc-chat/sessions").json()["sessions"]] == [osid]     # only their own
    assert me.get(f"/api/doc-chat/sessions/{sid}").json()["files"][0]["id"] == fid
    assert TestClient(app).get("/api/doc-chat/sessions").status_code == 401           # signed out
    assert me.get("/api/doc-chat/sessions/../../etc").status_code == 404


def test_removing_a_file_hides_it_at_once_and_the_cleanup_deletes_it(isolated):
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    fid = _upload(c, sid).json()["id"]
    assert c.delete(f"/api/doc-chat/sessions/{sid}/files/{fid}").json() == {"ok": True}
    assert c.get(f"/api/doc-chat/sessions/{sid}").json()["files"] == []
    assert store.session_files(u["id"], sid, only_ready=False) == []
    folder = isolated / "doc_chat" / "tmp" / str(u["id"]) / sid / fid
    assert folder.exists()
    report = store.sweep()
    assert report["files_deleted"] == 1 and not folder.exists()


def test_deleting_a_chat_deletes_its_temporary_files_now():
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    _upload(c, sid)
    folder = get_settings().doc_chat_dir / "tmp" / str(u["id"]) / sid
    assert c.delete(f"/api/doc-chat/sessions/{sid}").json() == {"ok": True}
    assert not folder.exists() and c.get(f"/api/doc-chat/sessions/{sid}").status_code == 404


def test_a_session_expires_and_the_cleanup_deletes_it():
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={"title": "secret customer"}).json()["id"]
    _upload(c, sid)
    folder = get_settings().doc_chat_dir / "tmp" / str(u["id"]) / sid
    later = time.time() + 25 * 3600
    assert c.get(f"/api/doc-chat/sessions/{sid}").status_code == 200
    report = store.sweep(now=later)
    assert report["sessions_expired"] == 1 and report["files_deleted"] == 1 and not folder.exists()
    with store.closing(store._conn()) as db:
        row = db.execute("SELECT status, title FROM doc_sessions WHERE id=?", (sid,)).fetchone()
        assert tuple(row) == ("deleted", "")                                # no content kept
        kinds = [r[0] for r in db.execute("SELECT kind FROM doc_events WHERE session_id=?", (sid,))]
        assert "session_expired" in kinds and "session_deleted" in kinds


def _read_into_memory(fid):
    """What reading a file leaves in this process: doc_calc's analysis and each reader's cached model reading."""
    from app.rag import doc_calc, doc_memory, financials, gst, statement

    def make():
        for cache in (financials._CACHE, gst._CACHE, statement._LABEL_CACHE):
            cache[f"k-{fid}"] = {"figure": "12,50,000"}
            doc_memory.remember(cache, f"k-{fid}")
        return "analysis"
    doc_calc._cached(("fin", fid, 1, True), make)
    assert doc_memory.held(fid) == 4
    return lambda: [k for k in [("fin", fid, 1, True)] if k in doc_calc._analyses] + [
        c for c in (financials._CACHE, gst._CACHE, statement._LABEL_CACHE) if f"k-{fid}" in c]


def test_removing_a_file_forgets_what_was_read_from_it_at_once():
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    fid = _upload(c, sid).json()["id"]
    left = _read_into_memory(fid)
    c.delete(f"/api/doc-chat/sessions/{sid}/files/{fid}")
    assert left() == []                                  # before the cleanup has even run


def test_deleting_or_expiring_a_chat_forgets_its_files_figures():
    c, u = _user()
    a = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    left_a = _read_into_memory(_upload(c, a).json()["id"])
    c.delete(f"/api/doc-chat/sessions/{a}")
    assert left_a() == []
    b = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    left_b = _read_into_memory(_upload(c, b, "itr.pdf", PDF + b"1").json()["id"])
    store.sweep(now=time.time() + 25 * 3600)
    assert left_b() == []


def test_a_saved_file_taken_out_of_a_chat_keeps_its_reading_until_deleted():
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    fid = _upload(c, sid).json()["id"]
    assert c.post(f"/api/doc-chat/sessions/{sid}/files/{fid}/retain", json={"retain": True}).status_code == 200
    left = _read_into_memory(fid)
    c.delete(f"/api/doc-chat/sessions/{sid}/files/{fid}")
    assert len(left()) == 4                              # still in the owner's library
    with store.closing(store._conn()) as db:
        db.execute("UPDATE doc_files SET status='deleting' WHERE id=?", (fid,))
        db.commit()
    store.sweep()
    assert left() == []


def test_activity_pushes_the_expiry_forward():
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    with store.closing(store._conn()) as db:
        db.execute("UPDATE doc_sessions SET expires_at=? WHERE id=?", (time.time() + 60, sid))
        db.commit()
    store.touch(u["id"], sid)
    assert c.get(f"/api/doc-chat/sessions/{sid}").json()["expires_at"] > time.time() + 23 * 3600


def test_a_saved_document_outlives_its_chat_and_is_reused(isolated):
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    fid = _upload(c, sid).json()["id"]
    f = c.post(f"/api/doc-chat/sessions/{sid}/files/{fid}/retain", json={"retain": True}).json()
    assert f["mode"] == "retained" and f["expires_at"] is None
    saved = isolated / "doc_chat" / "retained" / str(u["id"]) / fid
    assert (saved / "original.pdf").exists()
    c.delete(f"/api/doc-chat/sessions/{sid}")
    store.sweep(now=time.time() + 30 * 3600)
    assert saved.exists() and c.get("/api/doc-chat/library").json()["files"][0]["id"] == fid
    with store.closing(store._conn()) as db:                 # read by the current reader (tests do not process)
        db.execute("UPDATE doc_files SET status='ready', extractor_version=? WHERE id=?", (process.version(".pdf"), fid))
        db.commit()
    sid2 = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    assert _upload(c, sid2, "again.pdf").json()["id"] == fid                      # the same bytes: not stored twice
    assert c.delete(f"/api/doc-chat/library/{fid}").json() == {"ok": True}
    assert not saved.exists() and c.get(f"/api/doc-chat/sessions/{sid2}").json()["files"] == []


def test_the_saved_quota():
    c, _ = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    a = _upload(c, sid, "a.pdf", b"%PDF-" + b"1" * 700_000).json()["id"]
    b = _upload(c, sid, "b.pdf", b"%PDF-" + b"2" * 700_000).json()["id"]
    assert c.post(f"/api/doc-chat/sessions/{sid}/files/{a}/retain", json={"retain": True}).status_code == 200
    r = c.post(f"/api/doc-chat/sessions/{sid}/files/{b}/retain", json={"retain": True})
    assert r.status_code == 409 and "1 MB" in r.json()["detail"]


def test_the_cleanup_removes_orphans_and_never_touches_anything_else(isolated):
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    keep = _upload(c, sid).json()["id"]
    base = isolated / "doc_chat" / "tmp" / str(u["id"])
    orphan = base / sid / ("a" * 24)                                               # an upload cut off by a restart
    orphan.mkdir(parents=True)
    (orphan / "original.pdf").write_bytes(b"x")
    old = time.time() - 7200
    os.utime(orphan, (old, old))
    stray = base / "not-an-id"
    stray.mkdir()
    kb = isolated / "kb_file.pdf"
    kb.write_bytes(b"knowledge base")
    assert store.sweep()["orphans"] == 1
    assert not orphan.exists() and (base / sid / keep).exists() and stray.exists() and kb.exists()


def test_processing_cut_short_by_a_restart_is_marked_failed():
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    fid = _upload(c, sid).json()["id"]
    store.sweep(now=time.time() + 2 * 3600)
    f = c.get(f"/api/doc-chat/sessions/{sid}").json()["files"]
    assert [x["status"] for x in f] == ["failed"]                                   # shown, with a retry
    files = store.session_files(u["id"], sid, only_ready=False)
    assert files[0]["id"] == fid and files[0]["status"] == "failed" and "retry" in files[0]["error"]


def test_the_feature_switch(monkeypatch):
    c, _ = _user()
    monkeypatch.setattr(get_settings(), "doc_chat_enabled", False)
    assert c.get("/api/doc-chat/sessions").status_code == 404


def test_admin_storage_and_cleanup():
    c, u = _user()
    from app.services import accounts
    accounts.update_user(u["id"], -1, role="admin")
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    _upload(c, sid)
    rep = c.get("/api/doc-chat/admin/storage").json()
    assert rep["temporary_files"] == 1 and rep["temporary_upload_bytes"] == len(PDF) and rep["disk_bytes"]["tmp"] >= len(PDF)
    assert "sessions_expired" in c.post("/api/doc-chat/admin/cleanup").json()
    plain, _ = _user()
    assert plain.get("/api/doc-chat/admin/storage").status_code == 403


def test_settings_are_kept_in_memory_and_a_change_applies_at_once(monkeypatch):
    assert store.conf()["context_chars"] == store.defaults()["context_chars"]
    assert store.update_conf({"context_chars": 5000})["context_chars"] == 5000     # this process: at once
    with store.closing(store._conn()) as db:                              # another process's change ...
        db.execute("UPDATE doc_settings SET value='6000' WHERE key='context_chars'")
        db.commit()
    assert store.conf()["context_chars"] == 5000                          # ... within CONF_TTL_S: not yet
    monkeypatch.setattr(store, "CONF_TTL_S", -1)
    assert store.conf()["context_chars"] == 6000                          # ... after it: read again
