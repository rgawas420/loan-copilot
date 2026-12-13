"""Stage 4 render check: what crawlers get equals what visitors see.

The server patches published Admin > SEO edits and Admin > Learn articles into the build's pre-rendered HTML
(marketplace_seo.render, seo_blocks.apply, learn_articles). Visitors see what React draws from the same data. For pages
with every kind of edit, this compares the two: the same text, headings and links inside <main>.
Needs Node and a build (npm run build: dist/ and dist-ssr/); skipped without them.
"""
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.services import learn_articles, seo_admin
from tests.test_learn_articles import ARTICLE, clean as clean_learn  # noqa: F401  (autouse: empties the article tables)
from tests.test_seo_admin import clean as clean_seo  # noqa: F401  (autouse: empties the SEO tables)

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
CHECK = FRONTEND / "scripts" / "render-check.mjs"
pytestmark = pytest.mark.skipif(not shutil.which("node") or not (FRONTEND / "dist-ssr" / "prerender.js").exists()
                                or not (FRONTEND / "dist" / "seo-pages.json").exists(), reason="needs node and npm run build")


@pytest.fixture(autouse=True)
def real_build(monkeypatch):
    monkeypatch.setattr(main, "REACT_DIST", FRONTEND / "dist")


def _react(pages):
    out = subprocess.run(["node", str(CHECK)], input=json.dumps(pages), capture_output=True, text=True, encoding="utf-8",
                         cwd=FRONTEND, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout)


def _embedded(page_html, element_id):
    m = re.search(rf'<script id="{element_id}" type="application/json">(.*?)</script>', page_html, re.S)
    return json.loads(m.group(1)) if m else None


def _main(fragment):
    m = re.search(r"<main>(.*)</main>", fragment, re.S)
    assert m, "no <main>"
    return m.group(1)


def _summary(fragment):
    """Text, headings and links of a piece of HTML, without React's markers and decorative arrows."""
    f = re.sub(r"<!--.*?-->", "", fragment, flags=re.S)
    f = re.sub(r'<span aria-hidden="true">.*?</span>', "", f, flags=re.S)
    f = re.sub(r"<(script|style|template)\b.*?</\1>", "", f, flags=re.S)
    text = lambda s: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())  # noqa: E731
    return {
        "headings": [(tag, text(inner)) for tag, inner in re.findall(r"<(h[1-3])\b[^>]*>(.*?)</\1>", f, re.S)],
        "links": re.findall(r'<a\b[^>]*\bhref="([^"]*)"', f),
        "text": text(f),
    }


def _compare(paths):
    """Server HTML (as crawlers get it) against React's, for each path, with the data the server embedded."""
    c = TestClient(main.app)
    served = {path: c.get(path) for path in paths}
    for path, r in served.items():
        assert r.status_code == 200, path
    react = _react([{"path": path, "seo": _embedded(r.text, "mp-seo"), "learn": _embedded(r.text, "mp-learn")}
                    for path, r in served.items()])
    for (path, r), drawn in zip(served.items(), react):
        crawler = re.search(r'<div data-prerendered="" style="visibility:hidden">(.*)</div></div>', r.text, re.S).group(1)
        got, want = _summary(_main(crawler)), _summary(_main(drawn))
        assert got["headings"] == want["headings"], path
        assert got["links"] == want["links"], path
        assert got["text"] == want["text"], path


def test_seo_edits_render_the_same():
    seo_admin.save_draft("/marketplace/personal-loan", {
        "h1": "Personal loans compared & explained", "faq": [["Is a co-applicant needed?", "Not usually."]],
        "texts": {"intro": "Compare personal loans and check eligibility <free>."},
        "blocks": {
            "blp-documents": {"title": "Papers you need", "text": "Keep these ready.\n\n| Who | Papers |\n|---|---|\n"
                                                                  "| Salaried | Slips \\| Form 16 |\n\n> Lenders may ask for more."},
            "things-to-know-before-applying": {"title": "Before you apply", "text": "- **Fees:** ask in writing\n"
                                                                                    "- **Insurance:** optional\n\n### Also\n\nSee [the EMI calculator](/marketplace/emi-calculator)."},
        }}, 1)
    seo_admin.publish("/marketplace/personal-loan", 1)
    seo_admin.save_draft("/marketplace/calculators/sip", {
        "faq": [["Only question?", "Only answer."]], "faq_mode": "replace",
        "blocks": {"how-to-use": {"title": "Using it", "text": "1. Enter the amount\n2. Pick years"}}}, 1)
    seo_admin.publish("/marketplace/calculators/sip", 1)
    seo_admin.save_draft("/", {"h1": "Loans, credit and money in one place", "texts": {"intro": "Plan before you borrow."}}, 1)
    seo_admin.publish("/", 1)
    _compare(["/marketplace/personal-loan", "/marketplace/calculators/sip", "/"])


def test_learn_articles_render_the_same():
    learn_articles.save_draft("home-loan-tax-benefits", {**ARTICLE, "author": "A. Writer", "reviewer": "B. Checker",
                                                         "named_ok": True}, 1)
    learn_articles.publish("home-loan-tax-benefits", 1)
    with learn_articles.closing(learn_articles._conn()) as c:     # a month browsers abbreviate differently, late UTC
        c.execute("UPDATE learn_articles SET published_at=? WHERE slug=?", ("2026-09-05T23:30:00+00:00", "home-loan-tax-benefits"))
        c.commit()
    learn_articles._forget()
    learn_articles.save_draft("how-emi-is-calculated", {**ARTICLE, "title": "How your EMI is worked out", "category": "Loans",
                                                        "faq": [], "related": []}, 1)
    learn_articles.publish("how-emi-is-calculated", 1)
    _compare(["/marketplace/learn/home-loan-tax-benefits", "/marketplace/learn/how-emi-is-calculated",
              "/marketplace/learn", "/marketplace/learn/avoid-loan-fraud"])


def test_pages_without_edits_render_the_same():
    _compare(["/marketplace/home-loan", "/marketplace/calculators/fixed-deposit", "/marketplace/learn"])
