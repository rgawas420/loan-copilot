"""Official pages into the knowledge base (Phase 5, app/services/official_kb.py): only an admin's action adds a
stored version of an official page; a newer version marks the copy out of date until it is updated; third-party
pages are refused. Indexing is not run here (kb_admin.enqueue is recorded instead)."""
from contextlib import closing

import pytest

from app.services import accounts, kb_admin, official_kb, site_monitor as mon
from tests.test_institutions import fresh_registry  # noqa: F401
from tests.test_site_monitor import HTML, PAGE, _source, net  # noqa: F401

URL = "https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"


@pytest.fixture
def queued(monkeypatch, net):
    jobs = []
    monkeypatch.setattr(kb_admin, "enqueue", lambda kind, paths=None, full=False, by="": jobs.append((kind, paths, by)))
    official_kb.init_db()
    with closing(accounts._conn()) as c:
        c.execute("DELETE FROM institution_kb")
        c.commit()
    net.pages[URL] = (200, HTML, PAGE.encode())
    return jobs


def _events(iid):
    with closing(accounts._conn()) as c:
        return [r["action"] for r in c.execute("SELECT action FROM institution_events WHERE institution_id=? "
                                               "ORDER BY at", (iid,))]


def test_an_admin_adds_the_latest_version_as_text_with_its_address_and_date(queued):
    iid, sid = _source(product="Home Loan")
    assert official_kb.status(sid) is None
    mon.scan_source(sid)
    r = official_kb.add(sid, None, "admin@example.com")
    assert r["kb_path"].startswith("Official Sites/HDFC Bank/home-loan-") and r["kb_path"].endswith(".md")
    text = kb_admin.resolve(r["kb_path"]).read_text(encoding="utf-8")
    assert "Official website of HDFC Bank · Home Loan" in text and f"Source: {URL}" in text
    assert "Interest rate from 8.50% p.a." in text and "var x" not in text
    assert queued == [("files", [r["kb_path"]], "admin@example.com")]
    s = official_kb.status(sid)
    assert s["snapshot_id"] == r["snapshot_id"] and not s["outdated"] and s["added_by"] == "admin@example.com"
    assert "kb_added" in _events(iid)


def test_a_newer_version_marks_the_copy_out_of_date_until_it_is_updated(queued):
    iid, sid = _source(product="Home Loan")
    mon.scan_source(sid)
    first = official_kb.add(sid, None, "admin@example.com")
    mon._get.pages[URL] = (200, {**HTML, "etag": '"v2"'}, PAGE.replace("8.50%", "8.75%").encode())
    mon.scan_source(sid)
    s = official_kb.status(sid)
    assert s["outdated"] and s["latest_snapshot_id"] != first["snapshot_id"]
    assert len(queued) == 1                                            # nothing was added by itself
    again = official_kb.add(sid, s["latest_snapshot_id"], "admin@example.com")
    assert again["kb_path"] == first["kb_path"]                        # the same file: the KB keeps the old version
    assert "8.75%" in kb_admin.resolve(again["kb_path"]).read_text(encoding="utf-8")
    assert not official_kb.status(sid)["outdated"] and "kb_updated" in _events(iid)


def test_an_official_pdf_goes_in_as_the_original_file(queued):
    iid, sid = _source(product="Home Loan")
    mon.scan_source(sid)
    snap = mon.snapshots(sid)[0]
    pdf = mon._pages_dir() / iid / sid / "mitc.pdf"
    pdf.write_bytes(b"%PDF-1.4 the lender's own document")
    with closing(accounts._conn()) as c:
        c.execute("UPDATE institution_snapshots SET original_file=? WHERE id=?",
                  (str(pdf.relative_to(mon._pages_dir())), snap["id"]))
        c.commit()
    r = official_kb.add(sid, snap["id"], "admin@example.com")
    assert r["kb_path"].endswith(".pdf")
    assert kb_admin.resolve(r["kb_path"]).read_bytes() == b"%PDF-1.4 the lender's own document"


def test_third_party_pages_and_unread_pages_are_refused(queued):
    from app.services import institutions as reg
    iid, sid = _source("https://www.loanaggregator.example/hdfc-home-loan", source_class="third_party")
    with pytest.raises(reg.RegistryError, match="Only an official page"):
        official_kb.add(sid, None, "admin@example.com")
    iid, sid2 = _source(product="Home Loan")
    with pytest.raises(reg.RegistryError, match="no stored version"):
        official_kb.add(sid2, None, "admin@example.com")
    assert queued == []


def test_admin_api(queued):
    from tests.test_kb_admin import _admin
    iid, sid = _source(product="Home Loan")
    mon.scan_source(sid)
    c = _admin()
    r = c.post(f"/api/admin/institutions/sources/{sid}/kb", json={})
    assert r.status_code == 200 and r.json()["kb_path"].startswith("Official Sites/")
    v = c.get(f"/api/admin/institutions/sources/{sid}/versions").json()
    assert v["kb"]["kb_path"] == r.json()["kb_path"]
    d = c.get(f"/api/admin/institutions/{iid}").json()
    assert next(s for s in d["source_list"] if s["id"] == sid)["kb"]["outdated"] is False
    assert c.post("/api/admin/institutions/sources/nope/kb", json={}).status_code == 404
