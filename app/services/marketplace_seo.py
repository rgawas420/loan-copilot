"""Search metadata for the public Marketplace pages (served as the React app's index.html).

The frontend build writes frontend/dist/seo-pages.json (frontend/scripts/seo-build.mjs): every public Marketplace
path with its title and description, from the same data the pages render. With it the server:

  - puts each page's own <title>, description, canonical link, robots and Open Graph tags into the HTML it sends,
    so crawlers and link previews see them without running JavaScript (the app sets the same tags in the browser);
  - puts the page's pre-rendered HTML (dist/prerender/) inside #root, its JSON-LD, and the published Admin > SEO
    edits (app/services/seo_admin.py) into the HTML, so the first response holds the page's text;
  - answers a /marketplace path that is not a page with 404 (the app then shows "Page not found");
  - builds /sitemap.xml and /robots.txt.

The site address is PUBLIC_BASE_URL (e.g. https://9paisa.com) or, when that is empty, the address of the request.
Without the file (an older build) nothing changes: every path gets the plain index.html with 200.
"""
import html
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

_cache: Dict[str, Tuple[float, Dict[str, dict], List[dict]]] = {}

# Paths that are the signed-in app or its API, never search results.
PRIVATE_PATHS = ("/api/", "/copilot", "/sign-in", "/classic", "/docs", "/redoc", "/openapi.json")
# never crawled: a visitor's private enquiry status link (app/services/enquiries.py status_link: ?enquiry=<token>)
PRIVATE_PATTERNS = ("/*?enquiry=", "/*&enquiry=")


def load_pages(dist: Path) -> Optional[List[dict]]:
    """The pages listed in dist/seo-pages.json (re-read when the file changes), or None when there is none."""
    path = dist / "seo-pages.json"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = _cache.get(str(path))
    if not hit or hit[0] != mtime:
        pages = json.loads(path.read_text(encoding="utf-8"))
        hit = (mtime, {p["path"]: p for p in pages}, pages)
        _cache[str(path)] = hit
    return hit[2]


def page_for(dist: Path, path: str) -> Tuple[Optional[dict], bool]:
    """(the page's metadata or None, whether the site has a page list at all)."""
    if load_pages(dist) is None:
        return None, False
    return _cache[str(dist / "seo-pages.json")][1].get(path), True


def site_origin(public_base_url: str, request_base: str) -> str:
    return ((public_base_url or "").strip() or request_base).rstrip("/")


def prerendered_html(dist: Path, path: str) -> Optional[str]:
    """The page's HTML from the build (dist/prerender/, written by scripts/seo-build.mjs), or None."""
    name = "index.html" if path == "/" else path.lstrip("/").replace("/", "__") + ".html"
    try:
        return (dist / "prerender" / name).read_text(encoding="utf-8")
    except OSError:
        return None


def structured_data(meta: dict, origin: str) -> List[dict]:
    """JSON-LD for a page, as structuredData() in frontend/src/marketplace/seo.js."""
    items: List[dict] = []
    if meta["path"] != "/":
        items.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, **({"item": origin + link} if link else {})}
            for i, (name, link) in enumerate(meta.get("breadcrumbs") or [])]})
    else:
        items.append({"@context": "https://schema.org", "@type": "WebSite", "name": "9paisa", "url": origin + "/"})
    if meta.get("faq"):
        items.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in meta["faq"]]})
    return items


def _script_json(value) -> str:
    """JSON safe inside a <script> element."""
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def apply_edits(body: str, overrides: Optional[dict]) -> str:
    """The pre-rendered page with an admin's H1 and FAQs in place of the code's (as <H1> and <FaqItems> do in the
    browser: seoContent.jsx)."""
    if not overrides:
        return body
    from app.services import seo_blocks                 # stage 2: sections and the intro paragraph
    body = seo_blocks.apply(body, overrides.get("blocks"), overrides.get("texts"))
    e = html.escape
    if overrides.get("h1"):
        i = body.find("<h1 data-seo-h1=")
        if i != -1:
            j, k = body.find(">", i), body.find("</h1>", i)
            if j != -1 and k != -1:
                body = body[:j + 1] + e(overrides["h1"]) + body[k:]
    if overrides.get("faq"):
        added = "".join(f"<details><summary>{e(q)}</summary><p>{e(a)}</p></details>" for q, a in overrides["faq"])
        marker = '<div class="mp-faq-items" data-seo-faq="">'
        i = body.find(marker)
        while i != -1:
            j = i + len(marker)
            k = body.find("</div>", j)
            if k == -1:
                break
            inner = added if overrides.get("faq_mode") == "replace" else body[j:k] + added
            body = body[:j] + inner + body[k:]
            i = body.find(marker, j + len(inner))
    return body


def render(index_html: str, page: Optional[dict], url: str, origin: str = "", overrides: Optional[dict] = None,
           prerendered: Optional[str] = None, extra_ld: Optional[List[dict]] = None,
           embeds: Optional[Dict[str, object]] = None, site_settings: Optional[dict] = None) -> str:
    """index.html with the page's title and description, a canonical link, robots and Open Graph tags, its JSON-LD,
    the published Admin > SEO edits (overrides) and the pre-rendered page inside #root. extra_ld: more JSON-LD (an
    Article); embeds: {element id: data} JSON the browser app reads (the Learn articles); site_settings: Admin > SEO
    settings (verification codes, default preview image, X card).
    page None = not a Marketplace page: same HTML, marked noindex."""
    e = lambda s: html.escape(s, quote=True)  # noqa: E731
    if page is None:
        return index_html.replace("</head>", '<meta name="robots" content="noindex">\n</head>', 1)
    from app.services.seo_admin import merged          # the same merge as the browser's withOverrides()
    meta = merged(page, overrides)
    title, description = meta["title"], meta["description"]
    start, end = index_html.find("<title>"), index_html.find("</title>")
    if start != -1 and end != -1:
        index_html = index_html[:start] + f"<title>{e(title)}</title>" + index_html[end + len("</title>"):]
    marker = '<meta name="description" content="'
    i = index_html.find(marker)
    if i != -1:
        j = index_html.find('">', i + len(marker))
        index_html = index_html[:i] + f'{marker}{e(description)}' + index_html[j:]
    og_type = "article" if page["path"].startswith("/marketplace/learn/") else "website"
    if not origin:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
    # Admin > SEO can point the canonical elsewhere; otherwise it is the page's own address
    canonical = meta.get("canonical") or ""
    url = (origin + canonical if canonical.startswith("/") else canonical) if canonical else url
    tags = [
        f'<link rel="canonical" href="{e(url)}">',
        f'<meta name="robots" content="{"noindex, follow" if meta["noindex"] else "index, follow"}">',
        f'<meta property="og:title" content="{e(title)}">',
        f'<meta property="og:description" content="{e(description)}">',
        f'<meta property="og:url" content="{e(url)}">',
        f'<meta property="og:type" content="{og_type}">',
        '<meta property="og:site_name" content="9paisa">',
    ]
    site = site_settings or {}
    picture = meta["og_image"] or site.get("default_og_image") or ""
    image = (picture if picture.startswith("https://") else origin + picture) if picture else ""
    if image:
        tags.append(f'<meta property="og:image" content="{e(image)}">')
    # X (Twitter) cards; a large picture only when there is one
    card = site.get("twitter_card") or "summary_large_image"
    tags.append(f'<meta name="twitter:card" content="{e(card if image else "summary")}">')
    tags += [f'<meta name="twitter:title" content="{e(title)}">', f'<meta name="twitter:description" content="{e(description)}">']
    if image:
        tags.append(f'<meta name="twitter:image" content="{e(image)}">')
    if site.get("twitter_site"):
        tags.append(f'<meta name="twitter:site" content="{e(site["twitter_site"])}">')
    # Search Console / Bing Webmaster Tools ownership checks (the "HTML tag" method)
    if site.get("google_verification"):
        tags.append(f'<meta name="google-site-verification" content="{e(site["google_verification"])}">')
    if site.get("bing_verification"):
        tags.append(f'<meta name="msvalidate.01" content="{e(site["bing_verification"])}">')
    if "breadcrumbs" in page:                          # builds from before JSON-LD moved to the server have none
        tags.append(f'<script type="application/ld+json" data-mp="">{_script_json(structured_data(meta, origin) + list(extra_ld or []))}</script>')
    if overrides:
        tags.append(f'<script id="mp-seo" type="application/json">{_script_json(overrides)}</script>')
    for element_id, data in (embeds or {}).items():
        tags.append(f'<script id="{e(element_id)}" type="application/json">{_script_json(data)}</script>')
    index_html = index_html.replace("</head>", "\n".join(tags) + "\n</head>", 1)
    if prerendered:
        # Kept hidden until the app mounts (createRoot replaces it): its styles load with the app, so showing it
        # earlier would flash an unstyled page. Crawlers read the text in the HTML.
        body = f'<div id="root"><div data-prerendered="" style="visibility:hidden">{apply_edits(prerendered, overrides)}</div></div>'
        index_html = index_html.replace('<div id="root"></div>', body, 1)
    return index_html


def sitemap_xml(pages: List[dict], origin: str, hidden: frozenset = frozenset(),
                lastmod: Optional[Dict[str, str]] = None) -> str:
    """Every page but those an admin hid from search (hidden: their paths). lastmod: {path: ISO time} of the last
    published change; pages without one get no lastmod (a deploy is not a content change)."""
    pages = [p for p in pages if p["path"] not in hidden]
    dates = lastmod or {}

    def row(p):
        when = dates.get(p["path"])
        extra = f"<lastmod>{html.escape(when[:10])}</lastmod>" if when else ""
        return f"  <url><loc>{html.escape(origin + p['path'])}</loc>{extra}</url>"
    rows = "\n".join(row(p) for p in pages)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' f"{rows}\n</urlset>\n")


def robots_txt(origin: str, has_sitemap: bool) -> str:
    lines = ["User-agent: *", "Allow: /"] + [f"Disallow: {p}" for p in PRIVATE_PATHS + PRIVATE_PATTERNS]
    if has_sitemap:
        lines += ["", f"Sitemap: {origin}/sitemap.xml"]
    return "\n".join(lines) + "\n"
