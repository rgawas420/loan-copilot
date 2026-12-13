"""Admin > Learn articles (app/services/learn_articles.py, app/api/learn_admin.py) and how published articles reach
the site: their page, the Learn list, the sitemap, JSON-LD, and replacing / restoring a code article."""
import json
import uuid

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.core.config import get_settings
from app.services import accounts, learn_articles, seo_blocks
from tests.test_seo_admin import INDEX

LEARN = "/marketplace/learn"
CODE = {"slug": "how-emi-is-calculated", "title": "How your EMI is calculated", "category": "Loans", "minutes": 4,
        "summary": "Why early EMIs are mostly interest.", "sections": [["The formula", ["Para one.", "Para two."]]],
        "related": [["EMI Calculator", "/marketplace/emi-calculator"]]}
PAGES = [
    {"path": LEARN, "title": "Learn & Resources: guides on loans and credit", "description": "Short guides " * 6,
     "breadcrumbs": [["Learn & Resources", LEARN]], "faq": [], "h1": "Learn & Resources", "words": 400},
    {"path": f"{LEARN}/{CODE['slug']}", "title": "How your EMI is calculated | 9paisa", "description": CODE["summary"],
     "breadcrumbs": [["Learn & Resources", LEARN], [CODE["title"], None]], "faq": [], "h1": CODE["title"], "words": 300},
]
HUB = ('<div class="mp"><header>H</header><main><section class="mp-wrap bp"><h1 data-seo-h1="">Learn &amp; Resources</h1>'
       '<div class="lr-grid lr-grid-hub" aria-live="polite"><a class="lr-card lr-cat-loans" href="/marketplace/learn/how-emi-is-calculated">'
       'EMI</a></div></section></main><footer>F</footer></div>')
BODY = ("Most people pay a fixed EMI every month. " * 8 + "\n\n## What changes it\n\n- A higher **rate**\n- A longer tenure\n\n"
        "## Before you sign\n\n| Check | Why |\n|---|---|\n| Total cost | Fees add up |\n\n> Ask for the Key Facts Statement.")
ARTICLE = {"title": "Home loan tax benefits explained", "category": "Tax",
           "summary": "Which home loan payments reduce your income tax, and the limits that apply each year.",
           "body": BODY, "faq": [["Can both co-owners claim?", "Yes, each on their own share."]],
           "related": [["Home Loan", "/marketplace/home-loan"]]}


@pytest.fixture(autouse=True)
def clean():
    def wipe():
        with learn_articles.closing(learn_articles._conn()) as c:
            c.executescript("DELETE FROM learn_articles; DELETE FROM learn_article_versions;")
            c.commit()
        learn_articles._forget()
    wipe()
    yield
    wipe()


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text(INDEX, encoding="utf-8")
    (tmp_path / "seo-pages.json").write_text(json.dumps(PAGES), encoding="utf-8")
    (tmp_path / "learn-articles.json").write_text(json.dumps([CODE]), encoding="utf-8")
    (tmp_path / "prerender").mkdir()
    (tmp_path / "prerender" / "marketplace__learn.html").write_text(HUB, encoding="utf-8")
    monkeypatch.setattr(main, "REACT_DIST", tmp_path)
    monkeypatch.setattr(get_settings(), "public_base_url", "https://9paisa.example")
    return tmp_path


def _admin():
    c = TestClient(main.app)
    r = c.post("/api/auth/register", json={"email": f"la-{uuid.uuid4().hex[:8]}@example.com", "name": "L",
                                           "password": "correct-horse", "account_type": "customer"})
    accounts.update_user(r.json()["user"]["id"], -1, role="admin")
    return c


# ------------------------------------------------------------------ the article text
def test_article_html_makes_sections():
    out = seo_blocks.article_html("Lead.\n\n## One\n\nText.\n\n## Two\n\n- a", "Cap")
    assert out == "<section><p>Lead.</p></section><section><h2>One</h2><p>Text.</p></section><section><h2>Two</h2><ul><li>a</li></ul></section>"
    assert seo_blocks.to_html("T", "## stays text") == "<h2>T</h2><p>## stays text</p>"   # not a heading in a section


def test_clean_checks_fields_and_bylines():
    a = learn_articles.clean(ARTICLE)
    assert a["minutes"] >= 1 and a["html"].startswith("<section><p>Most people") and a["author"] == ""
    for change, words in [({"title": "Short"}, "title"), ({"summary": "Too short."}, "summary"), ({"category": ""}, "category"),
                          ({"body": "Too short."}, "50 words"), ({"related": [["X", "https://other.example"]]}, "path"),
                          ({"author": "A. Writer"}, "real people"), ({"body": BODY + "\n\n[x](javascript:1)"}, "link")]:
        with pytest.raises(learn_articles.ArticleError) as e:
            learn_articles.clean({**ARTICLE, **change})
        assert words in str(e.value)
    named = learn_articles.clean({**ARTICLE, "author": "A. Writer", "named_ok": True})
    assert named["author"] == "A. Writer" and named["named_ok"]


def test_slug_rules():
    assert learn_articles.check_slug(" Home-Loan-Tax ") == "home-loan-tax"
    for bad in ("", "a b", "-x", "x--y", "a/b", "x" * 81):
        with pytest.raises(learn_articles.ArticleError):
            learn_articles.check_slug(bad)


def test_store_publish_unpublish_restore():
    learn_articles.save_draft("tax-benefits", ARTICLE, 1)
    assert learn_articles.published("tax-benefits") is None
    learn_articles.publish("tax-benefits", 1)
    first = learn_articles.state("tax-benefits")["first_published"]
    assert learn_articles.published("tax-benefits")["title"] == ARTICLE["title"]
    learn_articles.save_draft("tax-benefits", {**ARTICLE, "title": "Home loan tax benefits in 2027"}, 1)
    learn_articles.publish("tax-benefits", 1)
    assert learn_articles.state("tax-benefits")["first_published"] == first                    # kept
    learn_articles.unpublish("tax-benefits", 1)
    assert learn_articles.published("tax-benefits") is None
    history = learn_articles.versions("tax-benefits")
    assert [v["note"] for v in history] == ["unpublished", "published", "published"]
    learn_articles.restore("tax-benefits", history[2]["id"], 1)
    assert learn_articles.state("tax-benefits")["draft"]["title"] == ARTICLE["title"]


def test_discard_removes_a_never_published_article():
    learn_articles.save_draft("draft-only", ARTICLE, 1)
    learn_articles.discard("draft-only")
    assert learn_articles.state("draft-only")["draft"] is None and not learn_articles.all_rows()


# ------------------------------------------------------------------ the API
def test_api_admin_only_and_list(dist):
    _admin()
    other = TestClient(main.app)
    other.post("/api/auth/register", json={"email": f"lu-{uuid.uuid4().hex[:8]}@example.com", "name": "U",
                                           "password": "correct-horse", "account_type": "customer"})
    assert other.get("/api/admin/learn/articles").status_code == 403
    listed = _admin().get("/api/admin/learn/articles").json()
    assert listed["articles"][0] == {"slug": CODE["slug"], "path": f"{LEARN}/{CODE['slug']}", "title": CODE["title"],
                                     "category": "Loans", "in_code": True, "status": "code", "updated": None}
    assert "Loans" in listed["categories"]


def test_api_code_article_starts_from_its_text(dist):
    d = _admin().get("/api/admin/learn/article", params={"slug": CODE["slug"]}).json()
    assert d["code"]["body"] == "## The formula\n\nPara one.\n\nPara two."
    assert d["code"]["related"] == [["EMI Calculator", "/marketplace/emi-calculator"]]
    assert _admin().get("/api/admin/learn/article", params={"slug": "nothing-here"}).status_code == 404


def test_api_workflow(dist):
    c = _admin()
    r = c.put("/api/admin/learn/draft", json={"slug": "tax-benefits", **ARTICLE, "html": "<script>x</script>"})
    assert r.status_code == 200 and "<script>" not in r.json()["draft"]["html"]
    assert c.put("/api/admin/learn/draft", json={"slug": "Bad Slug!", **ARTICLE}).status_code == 400
    assert c.post("/api/admin/learn/publish", json={"slug": "tax-benefits"}).json()["published"]["title"] == ARTICLE["title"]
    assert c.post("/api/admin/learn/publish", json={"slug": "tax-benefits"}).status_code == 409
    assert c.post("/api/admin/learn/preview", json={"title": "T", "body": "## H\n\nx"}).json()["html"] == "<section><h2>H</h2><p>x</p></section>"
    acts = [a["action"] for a in accounts.recent_activity(20)]
    assert "learn_published" in acts and "learn_draft_saved" in acts


# ------------------------------------------------------------------ on the site
def test_new_article_page_list_sitemap_and_json_ld(dist):
    c = TestClient(main.app)
    assert c.get(f"{LEARN}/tax-benefits").status_code == 404                     # not published yet
    learn_articles.save_draft("tax-benefits", {**ARTICLE, "author": "A. Writer", "named_ok": True}, 1)
    learn_articles.publish("tax-benefits", 1)
    page = c.get(f"{LEARN}/tax-benefits")
    assert page.status_code == 200
    html = page.text
    assert "<title>Home loan tax benefits explained | 9paisa</title>" in html
    assert '<header>H</header><main><section class="mp-wrap lr lr-page">' in html and "<footer>F</footer>" in html
    assert '<h1 data-seo-h1="">Home loan tax benefits explained</h1>' in html and '<h2 id="what-changes-it">What changes it</h2>' in html and '<a href="#what-changes-it">What changes it</a>' in html
    assert "Written by A. Writer" in html and '<summary>Can both co-owners claim?</summary>' in html
    ld = json.loads(html.split('<script type="application/ld+json" data-mp="">')[1].split("</script>")[0])
    assert [x["@type"] for x in ld] == ["BreadcrumbList", "FAQPage", "Article"]
    assert ld[2]["author"] == {"@type": "Person", "name": "A. Writer"} and ld[2]["headline"] == ARTICLE["title"]
    embedded = json.loads(html.split('<script id="mp-learn" type="application/json">')[1].split("</script>")[0])
    assert embedded["article"]["slug"] == "tax-benefits" and embedded["articles"][0]["title"] == ARTICLE["title"]
    hub = c.get(LEARN).text
    assert hub.index('href="/marketplace/learn/tax-benefits"') < hub.index('href="/marketplace/learn/how-emi-is-calculated"')
    assert "https://9paisa.example/marketplace/learn/tax-benefits" in c.get("/sitemap.xml").text
    assert c.get(f"{LEARN}/tax-benefits/extra").status_code == 404


def test_published_edit_replaces_a_code_article_until_unpublished(dist):
    c = TestClient(main.app)
    path = f"{LEARN}/{CODE['slug']}"
    assert "<title>How your EMI is calculated | 9paisa</title>" in c.get(path).text
    learn_articles.save_draft(CODE["slug"], {**ARTICLE, "title": "How your EMI is worked out"}, 1)
    learn_articles.publish(CODE["slug"], 1)
    html = c.get(path).text
    assert "<title>How your EMI is worked out | 9paisa</title>" in html and "By 9paisa" in html
    assert c.get("/sitemap.xml").text.count(path) == 1                           # listed once
    learn_articles.unpublish(CODE["slug"], 1)
    assert "<title>How your EMI is calculated | 9paisa</title>" in c.get(path).text
