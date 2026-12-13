"""Admin > SEO stage 2: page sections and the intro paragraph (app/services/seo_blocks.py, the draft API, the served
HTML)."""
import json
import re
import html as htmllib
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.core.config import get_settings
from app.services import accounts, marketplace_seo, seo_admin, seo_blocks
from tests.test_seo_admin import INDEX, clean  # noqa: F401  (clean: empties the SEO tables around each test)

PATH = "/marketplace/personal-loan"
SECTION = ('<section data-seo-block="blp-documents" data-seo-label="Documents" class="pl-section" id="blp-documents">'
           '<h2>Documents</h2><p>Keep these ready.</p>'
           '<div class="blp-table" role="region" aria-label="Documents" tabindex="0"><table><thead><tr>'
           '<th scope="col">Requirement</th><th scope="col">Documents</th></tr></thead><tbody><tr><th scope="row">Identity</th>'
           '<td>PAN and Aadhaar</td></tr></tbody></table></div>'
           '<section class="inner"><p>Nested</p></section></section>')
BODY = ('<main><h1 data-seo-h1="">Personal Loan</h1><p data-seo-text="intro">The code&#x27;s intro.</p>'
        + SECTION + '<section class="pl-section"><h2>Types</h2><div class="blp-cards">cards</div></section></main>')
PAGES = [{"path": PATH, "title": "Personal Loan up to 40 lakh: rates and eligibility | 9paisa",
          "description": "Personal loan rates, eligibility and documents " * 2, "breadcrumbs": [["Home", "/"], ["Personal Loan", None]],
          "faq": [], "h1": "Personal Loan", "words": 2700, "blocks": [["blp-documents", "Documents"]], "intro": True}]


@pytest.fixture
def dist(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text(INDEX, encoding="utf-8")
    (tmp_path / "seo-pages.json").write_text(json.dumps(PAGES), encoding="utf-8")
    (tmp_path / "prerender").mkdir()
    (tmp_path / "prerender" / "marketplace__personal-loan.html").write_text(BODY, encoding="utf-8")
    monkeypatch.setattr(main, "REACT_DIST", tmp_path)
    monkeypatch.setattr(get_settings(), "public_base_url", "https://9paisa.example")
    return tmp_path


def _admin():
    c = TestClient(main.app)
    r = c.post("/api/auth/register", json={"email": f"sb-{uuid.uuid4().hex[:8]}@example.com", "name": "S",
                                           "password": "correct-horse", "account_type": "customer"})
    accounts.update_user(r.json()["user"]["id"], -1, role="admin")
    return c


# ------------------------------------------------------------------ section text <-> HTML
def test_to_html_formats_and_escapes():
    text = ("Intro with **bold** and a [guide](/marketplace/learn/x) <script>alert(1)</script>.\n\n"
            "### Sub\n\n- one\n- two\n\n1. first\n2. second\n\n- **Rate:** 10% a year\n- **Fee:** up to 2%\n\n"
            "| Charge | Amount |\n|---|---|\n| Processing | 1% \\| min 500 |\n\n> A note")
    out = seo_blocks.to_html("Fees & <charges>", text)
    assert out.startswith("<h2>Fees &amp; &lt;charges&gt;</h2><p>Intro with <strong>bold</strong> and a "
                          '<a href="/marketplace/learn/x">guide</a> &lt;script&gt;alert(1)&lt;/script&gt;.</p>')
    assert "<h3>Sub</h3><ul><li>one</li><li>two</li></ul><ol><li>first</li><li>second</li></ol>" in out
    assert '<dl class="blp-terms"><div><dt>Rate</dt><dd>10% a year</dd></div>' in out
    assert '<div class="blp-table" role="region" aria-label="Fees &amp; &lt;charges&gt;" tabindex="0">' in out
    assert '<th scope="row">Processing</th><td>1% | min 500</td>' in out
    assert out.endswith('<p class="blp-note">A note</p>')
    assert "<script" not in out


@pytest.mark.parametrize("text", ["[x](javascript:alert(1))", "[x](http://plain.example)", "[x](//evil.example)",
                                  '[x](https://a.example/"onmouseover=1)', "| a | b |\n|---|---|\n| only one |",
                                  "| just a header |"])
def test_to_html_rejects_unsafe_links_and_broken_tables(text):
    with pytest.raises(seo_blocks.BlockError):
        seo_blocks.to_html("Title", text)


def test_to_html_needs_a_heading_and_a_size_limit():
    with pytest.raises(seo_blocks.BlockError):
        seo_blocks.to_html("  ", "text")
    with pytest.raises(seo_blocks.BlockError):
        seo_blocks.to_html("T", "x" * (seo_blocks.MAX_TEXT + 1))


def test_to_text_reads_the_code_html():
    title, text = seo_blocks.to_text(seo_blocks.find_blocks(BODY)["blp-documents"])
    assert title == "Documents"
    assert text.startswith("Keep these ready.\n\n| Requirement | Documents |\n|---|---|\n| Identity | PAN and Aadhaar |")
    terms = '<h2>T</h2><dl class="blp-terms"><div><dt>Rate</dt><dd>10%</dd></div></dl><ol><li>a</li><li>b</li></ol>'
    assert seo_blocks.to_text(terms) == ("T", "- **Rate:** 10%\n\n1. a\n2. b")
    link = '<h2>T</h2><p><a href="/x">See more <span aria-hidden="true">→</span></a></p><p class="blp-note"><strong>Example:</strong> y</p>'
    assert seo_blocks.to_text(link) == ("T", "[See more](/x)\n\n> **Example:** y")


def test_find_and_apply_respect_nesting():
    found = seo_blocks.find_blocks(BODY)
    assert list(found) == ["blp-documents"] and found["blp-documents"].endswith("<p>Nested</p></section>")
    out = seo_blocks.apply(BODY, {"blp-documents": {"html": "<h2>New</h2><p>Text</p>"}}, {"intro": "Fresh <intro>"})
    assert ('<section data-seo-block="blp-documents" data-seo-label="Documents" class="pl-section" id="blp-documents">'
            '<h2>New</h2><p>Text</p></section><section class="pl-section"><h2>Types</h2>') in out
    assert '<p data-seo-text="intro">Fresh &lt;intro&gt;</p>' in out
    assert seo_blocks.find_intro(BODY) == "The code's intro."


REAL_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@pytest.mark.skipif(not (REAL_DIST / "seo-pages.json").exists(), reason="needs npm run build")
def test_every_real_section_survives_a_round_trip():
    """The editor starts from the page's own words: for every editable section of the built site, the text made from
    the code's HTML gives back the same words and elements."""
    words = lambda h: " ".join(htmllib.unescape(re.sub(r'<span aria-hidden="true">.*?</span>|<[^>]+>', " ",  # noqa: E731
                                                       h.replace("<!-- -->", ""))).split())
    tags = lambda h: [t for t in re.findall(r"<(\w+)", h) if t != "span"]  # noqa: E731
    count = 0
    for page in json.loads((REAL_DIST / "seo-pages.json").read_text(encoding="utf-8")):
        body = marketplace_seo.prerendered_html(REAL_DIST, page["path"]) or ""
        found = seo_blocks.find_blocks(body)
        assert set(found) == {name for name, _ in page.get("blocks", [])}, page["path"]
        for name, inner in found.items():
            again = seo_blocks.to_html(*seo_blocks.to_text(inner))
            assert (words(again), tags(again)) == (words(inner), tags(inner)), f"{page['path']} {name}"
            count += 1
    assert count > 100


# ------------------------------------------------------------------ the API and the served page
def test_detail_lists_sections_with_the_code_text(dist):
    d = _admin().get("/api/admin/seo/page", params={"path": PATH}).json()
    assert d["intro"] == "The code's intro."
    assert d["sections"][0]["name"] == "blp-documents" and d["sections"][0]["title"] == "Documents"
    assert "| Identity | PAN and Aadhaar |" in d["sections"][0]["text"]


def test_draft_checks_section_names_and_makes_html_on_the_server(dist):
    c = _admin()
    bad = c.put("/api/admin/seo/draft", json={"path": PATH, "blocks": {"nope": {"title": "T", "text": "x"}}})
    assert bad.status_code == 400
    assert c.put("/api/admin/seo/draft", json={"path": PATH, "texts": {"other": "x"}}).status_code == 400
    unsafe = c.put("/api/admin/seo/draft", json={"path": PATH, "blocks": {"blp-documents": {"title": "T", "text": "[x](javascript:1)"}}})
    assert unsafe.status_code == 400 and "link" in unsafe.json()["detail"]
    ok = c.put("/api/admin/seo/draft", json={"path": PATH, "texts": {"intro": "New intro."},
                                             "blocks": {"blp-documents": {"title": "Papers", "text": "- PAN\n- Aadhaar",
                                                                          "html": "<script>ignored</script>"}}})
    assert ok.status_code == 200
    draft = ok.json()["draft"]
    assert draft["blocks"]["blp-documents"]["html"] == "<h2>Papers</h2><ul><li>PAN</li><li>Aadhaar</li></ul>"
    assert draft["texts"] == {"intro": "New intro."}


def test_preview_endpoint(dist):
    c = _admin()
    assert c.post("/api/admin/seo/preview", json={"title": "T", "text": "**b**"}).json()["html"] == "<h2>T</h2><p><strong>b</strong></p>"
    assert c.post("/api/admin/seo/preview", json={"title": "T", "text": "[x](ftp://y)"}).status_code == 400
    assert TestClient(main.app).post("/api/admin/seo/preview", json={"title": "T", "text": "x"}).status_code == 401


def test_published_sections_reach_the_page(dist):
    seo_admin.save_draft(PATH, {"texts": {"intro": "Admin intro & more"},
                                "blocks": {"blp-documents": {"title": "Papers", "text": "Bring **PAN**."}}}, 1)
    seo_admin.publish(PATH, 1)
    page = TestClient(main.app).get(PATH).text
    assert '<p data-seo-text="intro">Admin intro &amp; more</p>' in page
    assert 'id="blp-documents"><h2>Papers</h2><p>Bring <strong>PAN</strong>.</p></section>' in page
    assert "PAN and Aadhaar" not in page and "<h2>Types</h2>" in page               # other sections untouched
    embedded = json.loads(page.split('<script id="mp-seo" type="application/json">')[1].split("</script>")[0])
    assert embedded["blocks"]["blp-documents"]["html"] == "<h2>Papers</h2><p>Bring <strong>PAN</strong>.</p>"
