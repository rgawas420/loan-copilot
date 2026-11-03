"""The institution page monitor (Phase 2, app/services/site_monitor.py), on a fake network (no real request is ever
made): robots.txt obeyed, only public addresses on the official domains, conditional requests, versions kept only
when the text changed, temporary failures retried, loan pages found from sitemaps and links for an admin to add,
scheduled scans only when due, admins only."""
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, institutions as reg, site_monitor as mon
from tests.test_institutions import fresh_registry  # noqa: F401  (autouse: an empty registry each test)

PAGE = ("<html><head><title>Home Loan | HDFC Bank</title><script>var x = 1;</script></head><body>"
        "<h1>Home Loan</h1><p>Interest rate from 8.50% p.a. for salaried applicants. Loan amount up to Rs 10 crore. "
        "Tenure up to 30 years. Processing fee up to 0.50% of the loan amount.</p>"
        "<a href='/personal/borrow/popular-loans/loan-against-property'>LAP</a>"
        "<a href='/careers'>Careers</a><a href='https://www.evil.example/home-loan'>Offer</a>"
        "<a href='/content/dam/mitc-home-loan.pdf'>MITC</a></body></html>")


class Net:
    """url -> (status, headers, body); every request recorded."""

    def __init__(self):
        self.pages, self.calls = {}, []

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        if url not in self.pages:
            return 404, {}, b""
        got = self.pages[url]
        return got(headers) if callable(got) else got


@pytest.fixture
def net(monkeypatch, tmp_path):
    n = Net()
    monkeypatch.setattr(mon, "_get", n)
    monkeypatch.setattr(mon, "_resolve_public", lambda host: not host.startswith("intranet"))
    monkeypatch.setattr(get_settings(), "institution_monitor_delay_s", 0.0)
    monkeypatch.setattr(get_settings(), "institution_pages_dir", tmp_path / "pages")
    mon._robots.clear()
    mon.init_db()
    with closing(accounts._conn()) as c:
        for t in ("institution_snapshots", "institution_jobs", "institution_candidates"):
            c.execute(f"DELETE FROM {t}")
        c.commit()
    n.pages["https://www.hdfcbank.com/robots.txt"] = (200, {}, b"User-agent: *\nDisallow: /private/\n"
                                                      b"Sitemap: https://www.hdfcbank.com/sitemap.xml\n")
    return n


def _hdfc():
    return next(i for i in reg.listing() if i["name"] == "HDFC Bank")


def _source(url="https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan", **kw):
    inst = _hdfc()
    out = reg.add_source(inst["id"], {"url": url, **kw}, "test")
    return inst["id"], next(s["id"] for s in out["source_list"] if s["url"] == url)


HTML = {"content-type": "text/html; charset=utf-8", "etag": '"v1"'}


def test_a_page_is_read_once_and_a_new_version_kept_only_when_its_text_changes(net):
    iid, sid = _source()
    url = "https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"
    net.pages[url] = (200, HTML, PAGE.encode())
    first = mon.scan_source(sid)
    assert first["status"] == "new" and first["changed"]
    text = mon.snapshot_text(first["snapshot"])["text"]
    assert "Interest rate from 8.50% p.a." in text and "var x" not in text          # scripts are not text
    assert mon.snapshots(sid)[0]["title"] == "Home Loan | HDFC Bank"
    again = mon.scan_source(sid)
    assert again["status"] == "unchanged" and not again["changed"]
    assert net.calls[-1][1].get("If-None-Match") == '"v1"'                          # a conditional request
    net.pages[url] = (200, {**HTML, "etag": '"v2"'}, PAGE.replace("8.50%", "8.75%").encode())
    third = mon.scan_source(sid)
    assert third["status"] == "changed"
    assert "8.75%" in mon.snapshot_text(third["snapshot"])["text"]
    assert "8.50%" in mon.snapshot_text(first["snapshot"])["text"]                  # the old version stays
    files = list((get_settings().institution_pages_dir / iid / sid).glob("*.txt"))
    assert len(files) == 2
    events = [e["action"] for e in reg.get(iid)["events"]]
    assert events[:2] == ["page_changed", "page_first_read"]
    assert mon.snapshot_text(again["snapshot"])["text"] == mon.snapshot_text(first["snapshot"])["text"]


def test_not_modified_is_unchanged_without_downloading(net):
    iid, sid = _source()
    url = "https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"
    net.pages[url] = lambda h: (304, {}, b"") if h.get("If-None-Match") == '"v1"' else (200, HTML, PAGE.encode())
    mon.scan_source(sid)
    assert mon.scan_source(sid)["status"] == "unchanged"


def test_robots_txt_is_obeyed(net):
    iid, sid = _source("https://www.hdfcbank.com/private/rates")
    net.pages["https://www.hdfcbank.com/private/rates"] = (200, HTML, PAGE.encode())
    r = mon.scan_source(sid)
    assert r["status"] == "robots_disallowed"
    assert all(not u.endswith("/private/rates") for u, _ in net.calls)               # never requested


def test_a_site_whose_robots_txt_fails_is_not_fetched(net):
    net.pages["https://www.hdfcbank.com/robots.txt"] = (503, {}, b"")
    iid, sid = _source()
    assert mon.scan_source(sid)["status"] == "robots_unreadable"


def test_redirects_must_stay_public_and_on_the_official_domains(net):
    iid, sid = _source("https://www.hdfcbank.com/personal/old-home-loan")
    net.pages["https://www.hdfcbank.com/personal/old-home-loan"] = (301, {"location": "https://www.evil.example/x"}, b"")
    assert mon.scan_source(sid)["status"] == "offsite_redirect"
    net.pages["https://www.hdfcbank.com/personal/old-home-loan"] = (302, {"location": "https://intranet.hdfcbank.com/x"}, b"")
    assert mon.scan_source(sid)["status"] == "unsafe_url"
    net.pages["https://www.hdfcbank.com/personal/old-home-loan"] = (301, {"location": "/personal/home-loan"}, b"")
    net.pages["https://www.hdfcbank.com/personal/home-loan"] = (200, HTML, PAGE.encode())
    r = mon.scan_source(sid)
    assert r["status"] == "new" and mon.snapshots(sid)[0]["final_url"] == "https://www.hdfcbank.com/personal/home-loan"


def test_unreadable_unsupported_too_large_and_blocked_pages_are_recorded_not_worked_around(net, monkeypatch):
    iid, sid = _source()
    url = "https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"
    net.pages[url] = (200, HTML, b"<html><body><div id='app'></div><script>render()</script></body></html>")
    r = mon.scan_source(sid)
    assert r["status"] == "unreadable" and "JavaScript" in r["error"]
    net.pages[url] = (200, {"content-type": "image/png"}, b"\x89PNG")
    assert mon.scan_source(sid)["status"] == "unsupported_type"
    net.pages[url] = (403, {}, b"")
    r = mon.scan_source(sid)
    assert r["status"] == "http_error" and "upload the document instead" in r["error"]
    monkeypatch.setattr(get_settings(), "institution_monitor_max_mb", 0)
    net.pages[url] = (200, HTML, PAGE.encode())
    assert mon.scan_source(sid)["status"] == "too_large"


def test_an_official_pdf_is_read_and_kept_as_published(net):
    import pymupdf
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Schedule of charges: processing fee 0.50% of the loan amount. "
                                         "Home loan interest rate 8.50% to 9.65% p.a. " * 4, fontsize=9)
    pdf = doc.tobytes()
    url = "https://www.hdfcbank.com/content/dam/charges-home-loan.pdf"
    iid, sid = _source(url, kind="policy_pdf", source_class="official_pdf")
    net.pages[url] = (200, {"content-type": "application/octet-stream"}, pdf)        # a generic type, a .pdf address
    r = mon.scan_source(sid)
    assert r["status"] == "new"
    snap = mon.snapshots(sid)[0]
    assert snap["original_file"].endswith(".pdf")
    assert (get_settings().institution_pages_dir / snap["original_file"]).read_bytes() == pdf
    assert "processing fee 0.50%" in mon.snapshot_text(r["snapshot"])["text"]


def test_temporary_failures_are_retried_then_marked_failed(net):
    iid, sid = _source()
    net.pages["https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"] = (503, {}, b"")
    jid = mon.enqueue("scan", iid, sid, "test")
    assert mon.enqueue("scan", iid, sid, "test") is None                             # not queued twice
    for attempt in range(mon.MAX_ATTEMPTS):
        with closing(accounts._conn()) as c:
            c.execute("UPDATE institution_jobs SET run_after=? WHERE id=?", (mon._iso(), jid))
            c.commit()
        mon.run_next()
    job = mon.jobs(iid)[0]
    assert job["status"] == "failed" and job["attempts"] == mon.MAX_ATTEMPTS and "503" in job["error"]
    assert mon.stats()["failed_7d"] == 1


def test_loan_pages_are_found_from_sitemaps_and_links_and_wait_for_the_admin(net):
    iid, sid = _source()
    net.pages["https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"] = (200, HTML, PAGE.encode())
    net.pages["https://www.hdfcbank.com/sitemap.xml"] = (200, {"content-type": "application/xml"}, b"""<?xml version="1.0"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.hdfcbank.com/personal/borrow/popular-loans/personal-loan/eligibility</loc></url>
<url><loc>https://www.hdfcbank.com/personal/borrow/other-loans/gold-loan/interest-rates</loc></url>
<url><loc>https://www.hdfcbank.com/blogs/home-loan/tips</loc></url>
<url><loc>https://www.hdfcbank.com/about-us/careers</loc></url>
<url><loc>https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan</loc></url>
</urlset>""")
    r = mon.discover(iid)
    assert r["sitemaps"] == 1 and r["pages_read"] == 1
    got = {c["url"]: (c["kind"], c["product"]) for c in mon.candidates(iid)}
    assert got == {
        "https://www.hdfcbank.com/personal/borrow/popular-loans/personal-loan/eligibility": ("product_page", "Personal Loan"),
        "https://www.hdfcbank.com/personal/borrow/other-loans/gold-loan/interest-rates": ("rates_page", "Gold Loan"),
        "https://www.hdfcbank.com/personal/borrow/popular-loans/loan-against-property": ("product_page", "LAP"),
        "https://www.hdfcbank.com/content/dam/mitc-home-loan.pdf": ("policy_pdf", "Home Loan")}
    assert mon.discover(iid)["new"] == 0                                             # found once
    pdf = next(c for c in mon.candidates(iid) if c["kind"] == "policy_pdf")
    out = mon.decide_candidate(pdf["id"], True, "test")
    added = next(s for s in out["source_list"] if s["url"].endswith(".pdf"))
    assert added["source_class"] == "official_pdf" and added["product"] == "Home Loan"
    gold = next(c for c in mon.candidates(iid) if "gold" in c["url"])
    mon.decide_candidate(gold["id"], False, "test")
    assert len(mon.candidates(iid)) == 2 and len(mon.candidates(iid, "ignored")) == 1


def test_scans_are_scheduled_only_when_monitoring_is_on_and_due(net):
    iid, sid = _source()
    assert mon.schedule_due() == 0                                                   # monitoring paused
    reg.update(iid, {"monitoring": "active", "frequency": "weekly"}, "test")
    assert mon.schedule_due() == 1 and mon.schedule_due() == 0                       # once
    with closing(accounts._conn()) as c:
        c.execute("DELETE FROM institution_jobs")
        c.execute("UPDATE institution_sources SET last_scanned_at=? WHERE id=?",
                  ((datetime.now(timezone.utc) - timedelta(days=3)).isoformat(), sid))
        c.commit()
    assert mon.schedule_due() == 0                                                   # scanned 3 days ago: not due
    assert mon.schedule_due(datetime.now(timezone.utc) + timedelta(days=5)) == 1     # due after 7 days
    reg.update_source(sid, {"frequency": "manual"}, "test")
    with closing(accounts._conn()) as c:
        c.execute("DELETE FROM institution_jobs")
        c.commit()
    assert mon.schedule_due(datetime.now(timezone.utc) + timedelta(days=60)) == 0    # manual only


def _client(admin=True):
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"mon-{uuid.uuid4().hex[:8]}@example.com", "name": "M",
                                           "password": "correct-horse"}).json()["user"]
    if admin:
        accounts.update_user(u["id"], -1, role="admin")
    return c


def test_the_admin_api_queues_scans_and_shows_versions(net):
    c = _client()
    iid, sid = _source()
    net.pages["https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"] = (200, HTML, PAGE.encode())
    assert c.post(f"/api/admin/institutions/{iid}/scan").json() == {"queued": 1}
    assert c.post(f"/api/admin/institutions/sources/{sid}/scan").json() == {"queued": 0}      # already queued
    assert mon.run_pending() == 2                                            # the scan, then reading the new version
    v = c.get(f"/api/admin/institutions/sources/{sid}/versions").json()["versions"]
    assert v[0]["status"] == "new"
    assert "8.50%" in c.get(f"/api/admin/institutions/versions/{v[0]['id']}/text").json()["text"]
    body = c.get("/api/admin/institutions/jobs").json()
    assert body["jobs"][0]["status"] == "done" and body["stats"]["last_success"]
    assert c.get("/api/admin/institutions").json()["monitor"]["queued"] == 0
    assert c.post(f"/api/admin/institutions/{iid}/discover").json() == {"queued": 1}
    user = _client(admin=False)
    for path in (f"/api/admin/institutions/{iid}/scan", f"/api/admin/institutions/{iid}/discover"):
        assert user.post(path).status_code in (401, 403)
    assert user.get(f"/api/admin/institutions/versions/{v[0]['id']}/text").status_code in (401, 403)


def test_a_redirected_robots_txt_is_followed_and_obeyed(net):
    net.pages["https://www.hdfcbank.com/robots.txt"] = (301, {"location": "https://hdfc.bank.in/robots.txt"}, b"")
    net.pages["https://hdfc.bank.in/robots.txt"] = (200, {}, b"User-agent: *\nDisallow: /personal/\n")
    iid, sid = _source()
    net.pages["https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"] = (200, HTML, PAGE.encode())
    assert mon.scan_source(sid)["status"] == "robots_disallowed"                   # not "no robots.txt"
    mon._robots.clear()
    net.pages["https://www.hdfcbank.com/robots.txt"] = (301, {"location": "https://intranet.hdfcbank.com/robots.txt"}, b"")
    assert mon.scan_source(sid)["status"] == "robots_unreadable"                   # redirected somewhere private


def test_only_the_pages_main_content_is_read_not_its_menus_and_teasers():
    html = """<html><body>
    <div id="portlet_INSTANCE_SBICOIN_HEADER"><div class="rate-content">SEE PRODUCTS Start From 10.00% p.a.*</div></div>
    <nav><a href="/x">Personal Loan from 11.60%</a></nav>
    <div class="mega-menu">Fixed deposit 6.90% for 2 years to less than 3 years</div>
    <main><h1>Home Loan Interest Rates</h1>
      <table class="table-header sticky"><tr class="table-header"><th>Scheme</th><th>EBLR spread</th></tr>
        <tr><td>Regular Home Loan</td><td>8.50% to 9.65%</td></tr></table>
      <p>Repeated note about eligibility and the loan amount for salaried applicants in every branch.</p>
      <p>Repeated note about eligibility and the loan amount for salaried applicants in every branch.</p>
    </main>
    <footer>Savings account 2.50% p.a.</footer><div class="cookie-banner">We use cookies</div>
    <script>var rate = '12%';</script></body></html>"""
    t = mon.main_text(html)
    assert "Regular Home Loan | 8.50% to 9.65%" in t and "Scheme | EBLR spread" in t      # a table's own header kept
    for teaser in ("10.00%", "11.60%", "6.90%", "2.50%", "cookies", "12%"):
        assert teaser not in t, teaser
    assert t.count("Repeated note") == 1                                                # a repeated block once


def test_broken_markup_still_gives_the_text_read_so_far():
    assert "Home loan up to 30 years" in mon.main_text("<div><p>Home loan up to 30 years</span></div></td><p>")


def test_only_abandoned_running_jobs_are_queued_again(net):
    from datetime import timedelta
    iid, sid = _source()
    old, fresh = mon.enqueue("scan", iid, sid, "test"), mon.enqueue("discover", iid, None, "test")
    now = mon._now()
    with closing(accounts._conn()) as c:
        c.execute("UPDATE institution_jobs SET status='running', started=? WHERE id=?",
                  (mon._iso(now - timedelta(hours=2)), old))                  # its process stopped
        c.execute("UPDATE institution_jobs SET status='running', started=? WHERE id=?",
                  (mon._iso(now - timedelta(minutes=2)), fresh))              # another process is running it
        c.commit()
    assert mon.requeue_stale(now) == 1
    status = {j["id"]: j["status"] for j in mon.jobs(iid)}
    assert status == {old: "queued", fresh: "running"}


def test_failing_pages_are_listed_with_when_they_were_last_read_well(net):
    iid, sid = _source()
    net.pages["https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"] = (200, HTML, PAGE.encode())
    mon.scan_source(sid)
    assert mon.failing_pages() == [] and mon.stats()["failing_pages"] == 0
    net.pages["https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"] = (404, {}, b"")
    mon.scan_source(sid)
    [f] = mon.failing_pages()
    assert f["id"] == sid and f["institution"] == "HDFC Bank" and f["last_status"] != "changed" and f["last_ok"]
    assert mon.stats()["failing_pages"] == 1 and mon.stats()["storage_mb"] >= 0
