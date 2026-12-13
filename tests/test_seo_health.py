"""Admin > SEO stage 5: the health report (app/services/seo_health.py), site settings (verification codes, default
preview image, X cards) and the sitemap's lastmod."""
import json
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.core.config import get_settings
from app.services import accounts, seo_admin, seo_health
from tests.test_learn_articles import clean as clean_learn  # noqa: F401  (autouse)
from tests.test_seo_admin import INDEX, clean as clean_seo  # noqa: F401  (autouse)

GOOD = "Personal Loan rates, eligibility and documents | 9paisa"
PAGES = [
    {"path": "/", "title": "9paisa: loans, credit and money in one place", "description": "Home " * 20,
     "breadcrumbs": [], "faq": [], "h1": "Home", "words": 900},
    {"path": "/marketplace/personal-loan", "title": GOOD, "description": "Personal loan rates and documents " * 3,
     "breadcrumbs": [["Personal Loan", None]], "faq": [], "h1": "PL", "words": 400},
    {"path": "/marketplace/copy", "title": GOOD, "description": "Short.", "breadcrumbs": [["Copy", None]], "faq": [],
     "h1": "", "words": 10},
]
WORDS = " ".join(["word"] * 320)
BODIES = {
    "index.html": f'<main><h1 data-seo-h1="">Home</h1><p id="help">{WORDS}</p><a href="/marketplace/personal-loan">PL</a>'
                  '<a href="/sign-in?mode=register">Join</a><a href="https://example.com">out</a></main>',
    "marketplace__personal-loan.html": f'<main><h1 data-seo-h1="">PL</h1><p>{WORDS}</p><a href="/#help">Help</a>'
                                       '<a href="#nowhere">Jump</a><a href="/marketplace/gone">Gone</a>'
                                       '<a href="/icons/x.png">Icon</a></main>',
    "marketplace__copy.html": "<main><p>Just ten words here and nothing more to read now.</p></main>",
}


@pytest.fixture(autouse=True)
def no_settings():
    def wipe():
        with seo_admin.closing(seo_admin._conn()) as c:
            c.execute("DELETE FROM seo_settings")
            c.commit()
        seo_admin._settings_cache.update(at=0.0, data=None)
    wipe()
    yield
    wipe()


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text(INDEX, encoding="utf-8")
    (tmp_path / "seo-pages.json").write_text(json.dumps(PAGES), encoding="utf-8")
    (tmp_path / "prerender").mkdir()
    for name, body in BODIES.items():
        (tmp_path / "prerender" / name).write_text(body, encoding="utf-8")
    monkeypatch.setattr(main, "REACT_DIST", tmp_path)
    monkeypatch.setattr(get_settings(), "public_base_url", "https://9paisa.example")
    return tmp_path


def _admin():
    c = TestClient(main.app)
    r = c.post("/api/auth/register", json={"email": f"sh-{uuid.uuid4().hex[:8]}@example.com", "name": "H",
                                           "password": "correct-horse", "account_type": "customer"})
    accounts.update_user(r.json()["user"]["id"], -1, role="admin")
    return c


def _items(report, check):
    return {i["path"]: i["detail"] for c in report["checks"] if c["id"] == check for i in c["items"]}


def test_report_finds_each_problem(dist):
    report = _admin().get("/api/admin/seo/health").json()
    assert report["pages"] == 3
    broken = _items(report, "broken_links")
    assert list(broken) == ["/marketplace/personal-loan"]
    assert broken["/marketplace/personal-loan"] == "#nowhere, /marketplace/gone"     # /#help exists, /icons/ is a file
    assert "/marketplace/copy" in _items(report, "missing_h1")
    assert _items(report, "thin")["/marketplace/copy"] == "10 words"
    assert _items(report, "duplicate_title") == {"/marketplace/personal-loan": "also on /marketplace/copy",
                                                 "/marketplace/copy": "also on /marketplace/personal-loan"}
    assert "/marketplace/copy" in _items(report, "description_length")
    assert report["counts"]["error"] == 2
    assert all(i["editable"] for c in report["checks"] for i in c["items"])


def test_noindex_and_stale_pages(dist):
    seo_admin.save_draft("/marketplace/copy", {"noindex": True}, 1)
    seo_admin.publish("/marketplace/copy", 1)
    later = datetime(2027, 6, 1, tzinfo=timezone.utc)
    report = seo_health.report(main.public_paths(), lambda p: main.marketplace_html(p, "https://9paisa.example"),
                               main.last_published(), "2026-12-01T00:00:00+00:00", now=later)
    assert "/marketplace/copy" in _items(report, "noindex")
    assert "/marketplace/copy" not in _items(report, "duplicate_title")             # hidden pages are not duplicates
    stale = _items(report, "stale")
    assert stale["/"] == "182 days (build date)" and "/marketplace/copy" in stale
    assert "last published here" in stale["/marketplace/copy"]


def test_report_is_admin_only(dist):
    _admin()
    c = TestClient(main.app)
    c.post("/api/auth/register", json={"email": f"su-{uuid.uuid4().hex[:8]}@example.com", "name": "U",
                                       "password": "correct-horse", "account_type": "customer"})
    assert c.get("/api/admin/seo/health").status_code == 403
    assert c.put("/api/admin/seo/settings", json={}).status_code == 403


def test_settings_validate_and_reach_every_page(dist):
    c = _admin()
    bad = [{"google_verification": "<script>"}, {"default_og_image": "http://x.example/a.png"}, {"twitter_site": "nohandle"}]
    for body in bad:
        assert c.put("/api/admin/seo/settings", json=body).status_code == 400
    saved = c.put("/api/admin/seo/settings", json={
        "google_verification": '<meta name="google-site-verification" content="abcDEF123_-xyz" />',
        "bing_verification": "0123456789ABCDEF", "default_og_image": "/icons/share.png", "twitter_site": "@ninepaisa"}).json()
    assert saved["google_verification"] == "abcDEF123_-xyz" and saved["twitter_card"] == "summary_large_image"
    page = TestClient(main.app).get("/marketplace/personal-loan").text
    assert '<meta name="google-site-verification" content="abcDEF123_-xyz">' in page
    assert '<meta name="msvalidate.01" content="0123456789ABCDEF">' in page
    assert '<meta property="og:image" content="https://9paisa.example/icons/share.png">' in page
    assert '<meta name="twitter:card" content="summary_large_image">' in page
    assert '<meta name="twitter:image" content="https://9paisa.example/icons/share.png">' in page
    assert '<meta name="twitter:site" content="@ninepaisa">' in page
    assert "seo_settings_saved" in [a["action"] for a in accounts.recent_activity(10)]


def test_own_image_wins_and_no_image_means_small_card(dist):
    seo_admin.save_settings({"default_og_image": "/icons/share.png"}, 1)
    seo_admin.save_draft("/marketplace/personal-loan", {"og_image": "https://cdn.example/pl.png"}, 1)
    seo_admin.publish("/marketplace/personal-loan", 1)
    c = TestClient(main.app)
    assert '<meta property="og:image" content="https://cdn.example/pl.png">' in c.get("/marketplace/personal-loan").text
    seo_admin.save_settings({}, 1)
    home = c.get("/").text
    assert 'og:image' not in home and '<meta name="twitter:card" content="summary">' in home
    assert 'google-site-verification' not in home


def test_sitemap_lastmod_only_for_published_changes(dist):
    seo_admin.save_draft("/marketplace/personal-loan", {"title": "Personal Loan: rates, eligibility, documents | 9paisa"}, 1)
    seo_admin.publish("/marketplace/personal-loan", 1)
    xml = TestClient(main.app).get("/sitemap.xml").text
    today = datetime.now(timezone.utc).date().isoformat()
    assert f"<loc>https://9paisa.example/marketplace/personal-loan</loc><lastmod>{today}</lastmod>" in xml
    assert "<loc>https://9paisa.example/</loc></url>" in xml                        # never edited: no lastmod
