"""Admin > SEO (app/services/seo_admin.py, app/api/seo_admin.py) and how published edits reach the served HTML:
pre-rendered body, H1 / FAQ swap, JSON-LD, noindex, sitemap, and the canonical-host redirect."""
import json
import uuid

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.core.config import get_settings
from app.services import accounts, marketplace_seo, seo_admin

INDEX = ('<!doctype html><html><head><title>9paisa Loan Copilot</title>\n'
         '<meta name="description" content="Match loan cases to lenders.">\n</head>'
         '<body><div id="root"></div></body></html>')
FAQ = [["What is a loan?", "Money you borrow."]]
PAGES = [
    {"path": "/", "title": "9paisa: loans, credit and money in one place", "description": "Home " * 20,
     "breadcrumbs": [], "faq": FAQ, "h1": "Your one place", "words": 900},
    {"path": "/marketplace/personal-loan", "title": "Personal Loan up to 40 lakh: rates and eligibility | 9paisa",
     "description": "Personal loan rates, eligibility and documents " * 2,
     "breadcrumbs": [["Home", "/"], ["Personal Loan", None]], "faq": FAQ, "h1": "Personal Loan", "words": 2700},
    {"path": "/marketplace/thin", "title": "Thin", "description": "Short.", "breadcrumbs": [["Home", "/"], ["Thin", None]],
     "faq": [], "h1": "Thin", "words": 40},
]
BODY = ('<main><h1 data-seo-h1="" class="x">Personal Loan</h1><p>Rates</p>'
        '<div class="mp-faq-items" data-seo-faq=""><details><summary>What is a loan?</summary><p>Money you borrow.</p>'
        '</details></div></main>')
PATH = "/marketplace/personal-loan"


@pytest.fixture(autouse=True)
def clean():
    with seo_admin.closing(seo_admin._conn()) as c:
        c.executescript("DELETE FROM seo_pages; DELETE FROM seo_versions;")
        c.commit()
    seo_admin._forget()
    yield
    with seo_admin.closing(seo_admin._conn()) as c:
        c.executescript("DELETE FROM seo_pages; DELETE FROM seo_versions;")
        c.commit()
    seo_admin._forget()


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text(INDEX, encoding="utf-8")
    (tmp_path / "seo-pages.json").write_text(json.dumps(PAGES), encoding="utf-8")
    (tmp_path / "prerender").mkdir()
    (tmp_path / "prerender" / "marketplace__personal-loan.html").write_text(BODY, encoding="utf-8")
    monkeypatch.setattr(main, "REACT_DIST", tmp_path)
    monkeypatch.setattr(get_settings(), "public_base_url", "https://9paisa.example")
    return tmp_path


def _client(admin=True):
    c = TestClient(main.app)
    r = c.post("/api/auth/register", json={"email": f"seo-{uuid.uuid4().hex[:8]}@example.com", "name": "S",
                                           "password": "correct-horse", "account_type": "customer"})
    u = r.json()["user"]
    if admin:
        accounts.update_user(u["id"], -1, role="admin")
    return c


# ------------------------------------------------------------------ the store
def test_clean_keeps_only_filled_fields_and_checks_them():
    assert seo_admin.clean({"title": "  A   title ", "description": "", "faq": [["", ""]], "noindex": False}) == {"title": "A title"}
    out = seo_admin.clean({"faq": [["Q?", "A."]], "faq_mode": "replace", "noindex": True, "og_image": "/icons/x.png"})
    assert out == {"faq": [["Q?", "A."]], "faq_mode": "replace", "noindex": True, "og_image": "/icons/x.png"}
    for bad in ({"title": "x" * 121}, {"faq": [["Q?", ""]]}, {"faq": [["Q", "a"], ["q", "b"]]},
                {"og_image": "http://insecure.example/x.png"}, {"og_image": "javascript:alert(1)"}):
        with pytest.raises(seo_admin.SeoError):
            seo_admin.clean(bad)


def test_merge_matches_the_browser_rules():
    page = PAGES[1]
    assert seo_admin.merged(page, None)["title"] == page["title"]
    appended = seo_admin.merged(page, {"faq": [["New?", "Yes."]]})
    assert appended["faq"] == FAQ + [["New?", "Yes."]]
    replaced = seo_admin.merged(page, {"faq": [["New?", "Yes."]], "faq_mode": "replace", "title": "T", "noindex": True})
    assert replaced["faq"] == [["New?", "Yes."]] and replaced["title"] == "T" and replaced["noindex"]
    assert replaced["description"] == page["description"]


def test_draft_publish_discard_reset_restore():
    seo_admin.save_draft(PATH, {"title": "First"}, 1)
    assert seo_admin.published(PATH) is None                       # a draft changes nothing
    seo_admin.publish(PATH, 1)
    assert seo_admin.published(PATH) == {"title": "First"}
    with pytest.raises(seo_admin.SeoError):
        seo_admin.publish(PATH, 1)                                  # no draft left
    seo_admin.save_draft(PATH, {"title": "Second"}, 1)
    seo_admin.discard(PATH)
    assert seo_admin.state(PATH)["draft"] is None and seo_admin.published(PATH) == {"title": "First"}
    seo_admin.reset(PATH, 1)
    assert seo_admin.published(PATH) is None and seo_admin.state(PATH)["published"] is None
    history = seo_admin.versions(PATH)
    assert [v["note"] for v in history] == ["reset to the page's own text", "published"]
    seo_admin.restore(PATH, history[1]["id"], 1)
    assert seo_admin.state(PATH)["draft"] == {"title": "First"} and seo_admin.published(PATH) is None


def test_warnings_length_duplicates_thin():
    pages = [seo_admin.merged(p, None) for p in PAGES]
    thin = seo_admin.warnings(pages[2], pages)
    assert any("Title is 4" in w for w in thin) and any("Only 40 words" in w for w in thin)
    copy = {**pages[0], "path": "/other"}
    assert any("Same title as /" in w for w in seo_admin.warnings(copy, pages))
    assert seo_admin.warnings(pages[1], pages) == []


# ------------------------------------------------------------------ the API
def test_api_is_admin_only(dist):
    _client()                                                        # the first account of a fresh database is an admin
    assert _client(admin=False).get("/api/admin/seo/pages").status_code == 403
    assert TestClient(main.app).get("/api/admin/seo/pages").status_code == 401


def test_api_workflow_and_unknown_page(dist):
    c = _client()
    listed = c.get("/api/admin/seo/pages").json()
    assert [p["path"] for p in listed["pages"]] == [p["path"] for p in PAGES]
    assert listed["pages"][1]["status"] == "default"
    r = c.put("/api/admin/seo/draft", json={"path": PATH, "title": "Edited title for personal loans | 9paisa",
                                            "faq": [["Is it fast?", "Often within days."]]})
    assert r.status_code == 200 and r.json()["draft"]["title"].startswith("Edited")
    assert c.get("/api/admin/seo/pages").json()["pages"][1]["status"] == "draft"
    r = c.post("/api/admin/seo/publish", json={"path": PATH})
    assert r.status_code == 200 and r.json()["live"]["title"].startswith("Edited")
    assert len(r.json()["versions"]) == 1
    assert c.post("/api/admin/seo/publish", json={"path": PATH}).status_code == 409
    assert c.put("/api/admin/seo/draft", json={"path": "/marketplace/nope", "title": "x"}).status_code == 404
    assert c.put("/api/admin/seo/draft", json={"path": PATH, "og_image": "ftp://x"}).status_code == 400
    acts = [a["action"] for a in accounts.recent_activity(20)]
    assert "seo_published" in acts and "seo_draft_saved" in acts


# ------------------------------------------------------------------ the served page
def test_page_has_prerendered_body_and_json_ld(dist):
    html = TestClient(main.app).get(PATH).text
    assert '<div id="root"><div data-prerendered="" style="visibility:hidden"><main><h1 data-seo-h1=""' in html
    ld = json.loads(html.split('<script type="application/ld+json" data-mp="">')[1].split("</script>")[0])
    assert [x["@type"] for x in ld] == ["BreadcrumbList", "FAQPage"]
    assert ld[0]["itemListElement"][0]["item"] == "https://9paisa.example/"
    assert 'id="mp-seo"' not in html                               # no edits, nothing for the browser app
    home = TestClient(main.app).get("/").text                      # no pre-rendered file: the empty root
    assert '<div id="root"></div>' in home and '"@type": "WebSite"' in home


def test_published_edits_reach_the_html(dist):
    seo_admin.save_draft(PATH, {"title": "New <title>", "h1": "Fresh & clear H1", "faq": [["Q2?", "A2."]],
                                "og_image": "/icons/pl.png"}, 1)
    seo_admin.publish(PATH, 1)
    html = TestClient(main.app).get(PATH).text
    assert "<title>New &lt;title&gt;</title>" in html
    assert '<h1 data-seo-h1="" class="x">Fresh &amp; clear H1</h1>' in html
    assert "<summary>What is a loan?</summary>" in html and "<summary>Q2?</summary>" in html   # appended
    assert '<meta property="og:image" content="https://9paisa.example/icons/pl.png">' in html
    embedded = html.split('<script id="mp-seo" type="application/json">')[1].split("</script>")[0]
    assert "<" not in embedded and json.loads(embedded)["h1"] == "Fresh & clear H1"
    ld = json.loads(html.split('data-mp="">')[1].split("</script>")[0])
    assert [q["name"] for q in ld[1]["mainEntity"]] == ["What is a loan?", "Q2?"]


def test_replace_faq_and_noindex_leave_sitemap(dist):
    seo_admin.save_draft(PATH, {"faq": [["Only?", "Yes."]], "faq_mode": "replace", "noindex": True}, 1)
    seo_admin.publish(PATH, 1)
    c = TestClient(main.app)
    html = c.get(PATH).text
    assert "<summary>What is a loan?</summary>" not in html and "<summary>Only?</summary>" in html
    assert 'name="robots" content="noindex, follow"' in html
    sitemap = c.get("/sitemap.xml").text
    assert PATH not in sitemap and "https://9paisa.example/marketplace/thin" in sitemap


def test_apply_edits_without_markers_changes_nothing():
    assert marketplace_seo.apply_edits("<main><h1>x</h1></main>", {"h1": "y", "faq": FAQ}) == "<main><h1>x</h1></main>"


def test_canonical_redirect_switch(dist, monkeypatch):
    c = TestClient(main.app)                                         # host "testserver"
    assert c.get(PATH, follow_redirects=False).status_code == 200    # off by default
    monkeypatch.setattr(get_settings(), "seo_canonical_redirect", True)
    r = c.get(PATH + "?a=1", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "https://9paisa.example" + PATH + "?a=1"
    assert c.get("/", follow_redirects=False).status_code == 200      # partners' signed-in app stays put
    assert c.get("/marketplace/nothing", follow_redirects=False).status_code == 404
    on_host = c.get(PATH, headers={"host": "9paisa.example"}, follow_redirects=False)
    assert on_host.status_code == 200
