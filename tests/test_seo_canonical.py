"""Admin > SEO canonical URL (2026-12-15): every page has a self-referencing canonical; an admin can point one page's
canonical at another address. Checked in the served HTML, the sitemap, the page warnings and the health report
(with the new H1 and alt-text checks)."""
import re

import pytest

import app.main as main
from app.services import seo_admin, seo_health
from tests.test_seo_health import _admin, _items, dist, no_settings  # noqa: F401  (fixtures)
from tests.test_seo_health import clean_learn, clean_seo  # noqa: F401  (autouse)

ORIGIN = "https://9paisa.example"


def _canonical(path):
    html = main.marketplace_html(path, ORIGIN)
    return re.search(r'<link rel="canonical" href="([^"]*)"', html).group(1), \
        re.search(r'<meta property="og:url" content="([^"]*)"', html).group(1)


def _publish(path, data):
    seo_admin.save_draft(path, data, 1)
    seo_admin.publish(path, 1)


@pytest.mark.parametrize("value,stored", [
    ("/marketplace/personal-loan/", "/marketplace/personal-loan"),
    ("https://9paisa.example/marketplace/personal-loan", "https://9paisa.example/marketplace/personal-loan"),
    ("  ", None),
])
def test_canonical_is_cleaned(value, stored):
    assert seo_admin.clean({"canonical": value}).get("canonical") == stored


@pytest.mark.parametrize("value", ["//evil.example/x", "javascript:alert(1)", "http://9paisa.example/a",
                                   "/a b", "/a#part", "marketplace/x"])
def test_bad_canonicals_are_refused(value):
    with pytest.raises(seo_admin.SeoError):
        seo_admin.clean({"canonical": value})


def test_every_page_points_to_itself_by_default(dist):
    assert _canonical("/marketplace/copy") == (f"{ORIGIN}/marketplace/copy",) * 2
    report = seo_health.report(main.public_paths(), lambda p: main.marketplace_html(p, ORIGIN), {}, None, origin=ORIGIN)
    assert not _items(report, "missing_canonical") and not _items(report, "canonical_elsewhere")


def test_a_published_canonical_reaches_the_html_and_leaves_the_sitemap(dist):
    _publish("/marketplace/copy", {"canonical": "/marketplace/personal-loan"})
    assert _canonical("/marketplace/copy") == (f"{ORIGIN}/marketplace/personal-loan",) * 2
    assert _canonical("/marketplace/personal-loan")[0] == f"{ORIGIN}/marketplace/personal-loan"
    xml = _admin().get("/sitemap.xml").text
    assert "/marketplace/copy<" not in xml and "/marketplace/personal-loan<" in xml
    page = next(p for p in _admin().get("/api/admin/seo/pages").json()["pages"] if p["path"] == "/marketplace/copy")
    assert page["canonical"] == "/marketplace/personal-loan"
    assert any("Canonical points to" in w for w in page["warnings"])


def test_a_canonical_to_its_own_address_stays_in_the_sitemap(dist):
    _publish("/marketplace/copy", {"canonical": f"{ORIGIN}/marketplace/copy"})
    assert "/marketplace/copy<" in _admin().get("/sitemap.xml").text


def test_health_reports_canonicals_elsewhere_and_broken(dist):
    _publish("/marketplace/copy", {"canonical": "/marketplace/personal-loan"})
    _publish("/marketplace/personal-loan", {"canonical": "/marketplace/gone"})
    report = _admin().get("/api/admin/seo/health").json()
    assert set(_items(report, "canonical_elsewhere")) == {"/marketplace/copy", "/marketplace/personal-loan"}
    assert list(_items(report, "canonical_broken")) == ["/marketplace/personal-loan"]
    assert report["site"]["sitemap"] is True and report["site"]["google_verification"] is False


def test_another_sites_canonical_is_not_checked_against_ours(dist):
    _publish("/marketplace/copy", {"canonical": "https://partner.example/guide"})
    report = seo_health.report(main.public_paths(), lambda p: main.marketplace_html(p, ORIGIN), {}, None, origin=ORIGIN)
    assert "/marketplace/copy" in _items(report, "canonical_elsewhere")
    assert not _items(report, "canonical_broken")


def test_health_counts_h1s_and_images_without_alt(dist):
    (dist / "prerender" / "marketplace__copy.html").write_text(
        '<main><h1>One</h1><h1>Two</h1><img src="/a.png"><img src="/b.png" alt=""><p>text</p></main>', encoding="utf-8")
    report = seo_health.report(main.public_paths(), lambda p: main.marketplace_html(p, ORIGIN), {}, None, origin=ORIGIN)
    assert _items(report, "multiple_h1") == {"/marketplace/copy": "2 H1 headings; keep one per page"}
    assert _items(report, "img_alt") == {"/marketplace/copy": '1 image without alt="…"'}


def test_the_expert_form_link_is_not_a_broken_anchor(dist):
    (dist / "prerender" / "marketplace__copy.html").write_text(
        '<main><h1>Copy</h1><a href="#talk-to-expert">Talk to an expert</a><a href="#missing">x</a></main>', encoding="utf-8")
    report = seo_health.report(main.public_paths(), lambda p: main.marketplace_html(p, ORIGIN), {}, None, origin=ORIGIN)
    assert _items(report, "broken_links")["/marketplace/copy"] == "#missing"
