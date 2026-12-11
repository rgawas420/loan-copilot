"""Search metadata for the public Marketplace pages (served as the React app's index.html).

The frontend build writes frontend/dist/seo-pages.json (frontend/scripts/seo-build.mjs): every public Marketplace
path with its title and description, from the same data the pages render. With it the server:

  - puts each page's own <title>, description, canonical link, robots and Open Graph tags into the HTML it sends,
    so crawlers and link previews see them without running JavaScript (the app sets the same tags in the browser);
  - answers a /marketplace path that is not a page with 404 (the app then shows "Page not found");
  - builds /sitemap.xml and /robots.txt.

The site address is PUBLIC_BASE_URL (e.g. https://9paisa.com) or, when that is empty, the address of the request.
Without the file (an older build) nothing changes: every path gets the plain index.html with 200.
"""
import html
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_cache: Dict[str, Tuple[float, Dict[str, dict], List[dict]]] = {}

# Paths that are the signed-in app or its API, never search results.
PRIVATE_PATHS = ("/api/", "/copilot", "/sign-in", "/classic", "/docs", "/redoc", "/openapi.json")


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


def render(index_html: str, page: Optional[dict], url: str) -> str:
    """index.html with the page's title and description, a canonical link, robots and Open Graph tags.
    page None = not a Marketplace page: same HTML, marked noindex."""
    e = lambda s: html.escape(s, quote=True)  # noqa: E731
    if page is None:
        return index_html.replace("</head>", '<meta name="robots" content="noindex">\n</head>', 1)
    title, description = page["title"], page["description"]
    start, end = index_html.find("<title>"), index_html.find("</title>")
    if start != -1 and end != -1:
        index_html = index_html[:start] + f"<title>{e(title)}</title>" + index_html[end + len("</title>"):]
    marker = '<meta name="description" content="'
    i = index_html.find(marker)
    if i != -1:
        j = index_html.find('">', i + len(marker))
        index_html = index_html[:i] + f'{marker}{e(description)}' + index_html[j:]
    og_type = "article" if page["path"].startswith("/marketplace/learn/") else "website"
    tags = "\n".join([
        f'<link rel="canonical" href="{e(url)}">',
        '<meta name="robots" content="index, follow">',
        f'<meta property="og:title" content="{e(title)}">',
        f'<meta property="og:description" content="{e(description)}">',
        f'<meta property="og:url" content="{e(url)}">',
        f'<meta property="og:type" content="{og_type}">',
        '<meta property="og:site_name" content="9paisa">',
    ])
    return index_html.replace("</head>", f"{tags}\n</head>", 1)


def sitemap_xml(pages: List[dict], origin: str) -> str:
    rows = "\n".join(f"  <url><loc>{html.escape(origin + p['path'])}</loc></url>" for p in pages)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' f"{rows}\n</urlset>\n")


def robots_txt(origin: str, has_sitemap: bool) -> str:
    lines = ["User-agent: *", "Allow: /"] + [f"Disallow: {p}" for p in PRIVATE_PATHS]
    if has_sitemap:
        lines += ["", f"Sitemap: {origin}/sitemap.xml"]
    return "\n".join(lines) + "\n"
