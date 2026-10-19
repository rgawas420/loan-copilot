"""Document Chat in the admin console: settings over the .env defaults, the on/off switches, the metrics dashboard
and the cleanup log (ids, counts and sizes only, never file names or text)."""
import io
import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, doc_chat_store as store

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
    monkeypatch.setattr(doc_chat_process, "enqueue", lambda fid: None)
    monkeypatch.setattr(store, "ensure_sweeper", lambda: None)
    return tmp_path


def _user(admin=False):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"dca-{uuid.uuid4().hex[:8]}@example.com", "name": "D",
                                           "password": "correct-horse"})
    u = r.json()["user"]
    if admin:
        accounts.update_user(u["id"], -1, role="admin")
    return c, u


def _upload(c, sid, name="policy.pdf", data=PDF):
    return c.post(f"/api/doc-chat/sessions/{sid}/files", files={"file": (name, io.BytesIO(data))})


def test_settings_override_the_env_defaults():
    a, _ = _user(admin=True)
    got = a.get("/api/doc-chat/admin/settings").json()
    assert got["settings"]["retention_hours"] == 24 and got["settings"]["max_files"] == 3
    assert got["limits"]["retention_hours"] == {"min": 1, "max": 720}
    r = a.put("/api/doc-chat/admin/settings", json={"retention_hours": 2, "max_files": 1})
    assert r.status_code == 200 and r.json()["settings"]["retention_hours"] == 2
    c, _ = _user()
    s = c.post("/api/doc-chat/sessions", json={}).json()
    assert s["retention_hours"] == 2 and abs(s["expires_at"] - (time.time() + 2 * 3600)) < 60
    assert c.get("/api/doc-chat/config").json()["max_files"] == 1
    assert _upload(c, s["id"]).status_code == 200
    assert _upload(c, s["id"], "b.txt", b"hello").status_code == 409            # the console's limit applies
    assert a.put("/api/doc-chat/admin/settings", json={"retention_hours": 0}).status_code == 400
    assert a.put("/api/doc-chat/admin/settings", json={"max_files": 51}).status_code == 400
    assert a.get("/api/doc-chat/admin/settings").json()["settings"]["retention_hours"] == 2   # refused: unchanged
    assert c.put("/api/doc-chat/admin/settings", json={"retention_hours": 5}).status_code == 403
    assert c.get("/api/doc-chat/admin/metrics").status_code == 403
    assert c.get("/api/doc-chat/admin/cleanup-log").status_code == 403


def test_the_console_switches():
    a, _ = _user(admin=True)
    c, _ = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    f = _upload(c, sid).json()
    store.set_status(f["id"], "ready")
    a.put("/api/doc-chat/admin/settings", json={"save_enabled": False})
    assert c.get("/api/doc-chat/config").json()["save_enabled"] is False
    assert c.post(f"/api/doc-chat/sessions/{sid}/files/{f['id']}/retain", json={"retain": True}).status_code == 403
    a.put("/api/doc-chat/admin/settings", json={"enabled": False})
    assert c.get("/api/doc-chat/sessions").status_code == 404
    assert a.get("/api/doc-chat/admin/metrics").status_code == 200              # admin and cleanup keep working
    assert a.post("/api/doc-chat/admin/cleanup").status_code == 200
    a.put("/api/doc-chat/admin/settings", json={"enabled": True})
    assert c.get("/api/doc-chat/sessions").status_code == 200


def test_metrics_and_cleanup_log_hold_no_names(isolated):
    a, _ = _user(admin=True)
    c, u = _user()
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    f = _upload(c, sid, "secret-customer.pdf").json()
    store.record("file_processed", u["id"], sid, f["id"], nbytes=500, detail=json.dumps(
        {"extract_s": 0.4, "index_s": 0.1, "chunks": 3, "embedded": False, "ocr_pages": 2, "rss_peak_mb": 310.5,
         "cpu_s": 0.3}))
    store.record("answer", u["id"], sid, detail=json.dumps({"seconds": 2.0, "search_s": 0.05, "first_token_s": 0.8,
                                                            "not_found": True, "unsupported": 0}))
    store.record("answer", u["id"], sid, detail=json.dumps({"seconds": 4.0, "search_s": 0.07, "unsupported": 1}))
    store.record("answer_cached", u["id"], sid)
    m = a.get("/api/doc-chat/admin/metrics?hours=24").json()
    assert m["sessions"]["created"] == 1 and m["uploads"]["files"] == 1 and m["uploads"]["bytes"] == len(PDF)
    assert m["processing"]["ready"] == 1 and m["processing"]["ocr_pages"] == 2 and m["processing"]["rss_peak_mb"] == 310.5
    assert m["processing"]["seconds_p50"] == 0.5
    a_ = m["answers"]
    assert a_["answered"] == 2 and a_["cached"] == 1 and a_["cache_hit_rate"] == round(1 / 3, 3)
    assert a_["not_found"] == 1 and a_["with_unsupported_figures"] == 1 and a_["first_token_s_p50"] == 0.8
    assert m["usage"]["requests"] == 0 and m["usage"]["cost_per_answer"] == 0
    assert m["storage"]["temporary_files"] == 1
    c.delete(f"/api/doc-chat/sessions/{sid}")
    a.post("/api/doc-chat/admin/cleanup")
    log = a.get("/api/doc-chat/admin/cleanup-log").json()["events"]
    kinds = [e["kind"] for e in log]
    assert kinds[0] == "cleanup_run" and "session_deleted" in kinds and "file_deleted" in kinds
    assert next(e for e in log if e["kind"] == "file_deleted")["bytes"] >= len(PDF)
    for body in (json.dumps(m), json.dumps(log)):
        assert "secret-customer" not in body


def test_processing_records_memory_and_cpu():
    from app.services.doc_chat_process import _Probe
    pytest.importorskip("psutil")
    p = _Probe()
    _ = [bytes(1024) for _ in range(1000)]
    got = p.stop()
    assert set(got) == {"rss_peak_mb", "rss_delta_mb", "cpu_s"} and got["rss_peak_mb"] > 0
    assert p.stop() == got or set(p.stop()) == set(got)                       # stopping twice is harmless
