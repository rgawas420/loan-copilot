"""Marketplace SEO (app/services/marketplace_seo.py and the "/", /marketplace/*, /sitemap.xml, /robots.txt routes)."""
import json

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.core.config import get_settings
from app.services import marketplace_seo

INDEX = ('<!doctype html><html><head><title>9paisa Loan Copilot</title>\n'
         '<meta name="description" content="Match loan cases to lenders.">\n</head><body></body></html>')
PAGES = [
    {"path": "/", "title": "9paisa: compare loans", "description": "Home & more"},
    {"path": "/marketplace/credit-score", "title": "Credit Score | 9paisa", "description": "Ranges \"300\" to 900."},
    {"path": "/marketplace/learn/avoid-loan-fraud", "title": "How to spot a loan fraud | 9paisa", "description": "Signs."},
]


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text(INDEX, encoding="utf-8")
    (tmp_path / "seo-pages.json").write_text(json.dumps(PAGES), encoding="utf-8")
    monkeypatch.setattr(main, "REACT_DIST", tmp_path)
    return tmp_path


def test_render_replaces_title_and_description_and_escapes():
    html = marketplace_seo.render(INDEX, PAGES[1], "https://9paisa.example/marketplace/credit-score")
    assert "<title>Credit Score | 9paisa</title>" in html
    assert 'content="Ranges &quot;300&quot; to 900."' in html
    assert "Match loan cases" not in html
    assert '<link rel="canonical" href="https://9paisa.example/marketplace/credit-score">' in html
    assert html.count("<title>") == 1


def test_render_unknown_page_is_noindex():
    html = marketplace_seo.render(INDEX, None, "x")
    assert 'name="robots" content="noindex"' in html and "<title>9paisa Loan Copilot</title>" in html


def test_marketplace_pages_get_their_own_head(dist):
    c = TestClient(main.app)
    r = c.get("/marketplace/credit-score")
    assert r.status_code == 200 and "<title>Credit Score | 9paisa</title>" in r.text
    article = c.get("/marketplace/learn/avoid-loan-fraud").text
    assert 'property="og:type" content="article"' in article
    home = c.get("/")
    assert home.status_code == 200 and "<title>9paisa: compare loans</title>" in home.text
    assert "Home &amp; more" in home.text


def test_unknown_marketplace_path_is_404_but_still_the_app(dist):
    r = TestClient(main.app).get("/marketplace/nothing-here")
    assert r.status_code == 404 and "<body>" in r.text and "noindex" in r.text


def test_app_paths_are_unchanged(dist):
    r = TestClient(main.app).get("/sign-in")
    assert r.status_code == 200 and "<title>9paisa Loan Copilot</title>" in r.text and "canonical" not in r.text


def test_without_page_list_every_path_is_the_plain_app(dist):
    (dist / "seo-pages.json").unlink()
    r = TestClient(main.app).get("/marketplace/anything")
    assert r.status_code == 200 and "<title>9paisa Loan Copilot</title>" in r.text


def test_sitemap_needs_public_base_url(dist, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "public_base_url", "")
    assert TestClient(main.app).get("/sitemap.xml").status_code == 404
    monkeypatch.setattr(s, "public_base_url", "https://9paisa.example/")
    r = TestClient(main.app).get("/sitemap.xml")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert "<loc>https://9paisa.example/marketplace/credit-score</loc>" in r.text
    assert r.text.count("<url>") == len(PAGES)
    robots = TestClient(main.app).get("/robots.txt").text
    assert "Sitemap: https://9paisa.example/sitemap.xml" in robots and "Disallow: /copilot" in robots


def test_canonical_uses_public_base_url(dist, monkeypatch):
    monkeypatch.setattr(get_settings(), "public_base_url", "https://9paisa.example")
    r = TestClient(main.app).get("/marketplace/credit-score")
    assert '<link rel="canonical" href="https://9paisa.example/marketplace/credit-score">' in r.text


def test_real_build_lists_unique_pages():
    """When the frontend has been built, its page list has unique paths, titles and descriptions."""
    path = main.BASE_DIR / "frontend" / "dist" / "seo-pages.json"
    if not path.exists():
        pytest.skip("frontend not built")
    pages = json.loads(path.read_text(encoding="utf-8"))
    assert len(pages) > 100
    for key in ("path", "title", "description"):
        values = [p[key] for p in pages]
        assert len(values) == len(set(values)), key
    assert all(len(p["description"]) <= 160 for p in pages)
