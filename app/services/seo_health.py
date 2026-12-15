"""Admin > SEO > Health (SEO_ADMIN_PROMPT.md stage 5): what to fix on the public Marketplace pages.

Read from the HTML each page is served with (published edits and articles included), so it reports what search
engines see: titles and descriptions (missing, long, short, the same on two pages), a missing H1, thin pages, links
to pages or #anchors that do not exist, pages hidden from search, pages whose text was last changed long ago, the
canonical tag (missing, pointing elsewhere or at a missing page), more than one H1 and images without alt text.
"""
import html
import re
from datetime import datetime, timezone
from typing import Callable, Dict, Iterable, List, Optional
from urllib.parse import urlsplit

from app.services import seo_admin

STALE_DAYS = 90
# Paths that are not Marketplace pages but exist: the signed-in app and static files.
APP_PATHS = {"/sign-in", "/copilot", "/classic"}
STATIC_PREFIXES = ("/assets/", "/icons/", "/static/")
# #fragments the Marketplace app handles itself rather than as anchors: #talk-to-expert opens the "Talk to a loan
# expert" form (frontend/src/marketplace/EnquiryModal.jsx, ENQUIRY_HASH)
APP_FRAGMENTS = {"talk-to-expert"}
CHECKS = [  # id, label, severity (error: fix now; warning: should fix; info: to know)
    ("broken_links", "Links to pages that do not exist", "error"),
    ("missing_title", "No title", "error"),
    ("missing_h1", "No H1 heading", "error"),
    ("missing_canonical", "No canonical tag", "error"),
    ("canonical_broken", "Canonical points to a page that does not exist or is hidden", "error"),
    ("no_text", "No text in the page's HTML", "error"),
    ("title_length", "Title too long or too short", "warning"),
    ("description_length", "Description too long or too short", "warning"),
    ("duplicate_title", "Same title as another page", "warning"),
    ("duplicate_description", "Same description as another page", "warning"),
    ("multiple_h1", "More than one H1 heading", "warning"),
    ("img_alt", "Images without alt text", "warning"),
    ("thin", f"Fewer than {seo_admin.THIN_WORDS} words", "warning"),
    ("stale", f"Not changed in {STALE_DAYS} days", "info"),
    ("noindex", "Hidden from search (noindex)", "info"),
    ("canonical_elsewhere", "Canonical points to another address", "info"),
]


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<!--.*?-->", "", fragment, flags=re.S))).split())


def _head(page_html: str, pattern: str) -> Optional[str]:
    m = re.search(pattern, page_html, re.S)
    return html.unescape(m.group(1)) if m else None


def _body(page_html: str) -> str:
    """The pre-rendered page inside #root (empty when there is none)."""
    m = re.search(r'<div data-prerendered="" style="visibility:hidden">(.*)</div></div>', page_html, re.S)
    return m.group(1) if m else ""


def _ids(body: str) -> set:
    return set(re.findall(r'\bid="([^"]+)"', body))


def report(paths: Iterable[str], html_for: Callable[[str], str], last_changed: Dict[str, str],
           build_time: Optional[str], now: Optional[datetime] = None, origin: str = "") -> dict:
    """paths: every public page; html_for(path): the HTML served for it; last_changed: {path: ISO time} of its last
    published edit; build_time: when the build was made (the date of pages never edited here); origin: the site's
    address (a canonical on another host is not checked against this site's pages)."""
    now = now or datetime.now(timezone.utc)
    pages: Dict[str, dict] = {}
    for path in paths:
        served = html_for(path)
        body = _body(served)
        main = re.search(r"<main>(.*)</main>", body, re.S)
        pages[path] = {
            "title": _head(served, r"<title>(.*?)</title>") or "",
            "description": _head(served, r'<meta name="description" content="([^"]*)"') or "",
            "noindex": "noindex" in (_head(served, r'<meta name="robots" content="([^"]*)"') or ""),
            "body": body, "ids": _ids(body),
            "words": len(_text(main.group(1)).split()) if main else 0,
            "h1": bool(re.search(r"<h1\b", body)),
            "h1_count": len(re.findall(r"<h1\b", body)),
            "no_alt": len([t for t in re.findall(r"<img\b[^>]*>", body) if not re.search(r"\balt=", t)]),
            "canonical": _head(served, r'<link rel="canonical" href="([^"]*)"'),
            "links": list(dict.fromkeys(re.findall(r'<a\b[^>]*\bhref="([^"]*)"', body))),
        }
    # this site's host: from origin, else the host most pages' canonical tags use
    hosts = [urlsplit(p["canonical"]).netloc.lower() for p in pages.values() if p["canonical"]]
    site = urlsplit(origin).netloc.lower() or (max(set(hosts), key=hosts.count) if hosts else "")
    found: Dict[str, List[dict]] = {cid: [] for cid, _, _ in CHECKS}
    add = lambda check, path, detail="": found[check].append({"path": path, "detail": detail})  # noqa: E731
    by_title: Dict[str, List[str]] = {}
    by_description: Dict[str, List[str]] = {}
    for path, p in pages.items():
        if not p["noindex"]:
            by_title.setdefault(p["title"].lower(), []).append(path)
            by_description.setdefault(p["description"].lower(), []).append(path)
    for path, p in pages.items():
        title, description = p["title"], p["description"]
        if not title:
            add("missing_title", path)
        elif not seo_admin.TITLE_RANGE[0] <= len(title) <= seo_admin.TITLE_RANGE[1]:
            add("title_length", path, f"{len(title)} characters (aim for {seo_admin.TITLE_RANGE[0]}–{seo_admin.TITLE_RANGE[1]})")
        if not seo_admin.DESCRIPTION_RANGE[0] <= len(description) <= seo_admin.DESCRIPTION_RANGE[1]:
            add("description_length", path, f"{len(description)} characters (aim for "
                                            f"{seo_admin.DESCRIPTION_RANGE[0]}–{seo_admin.DESCRIPTION_RANGE[1]})")
        same = [x for x in by_title.get(title.lower(), []) if x != path]
        if title and same and not p["noindex"]:
            add("duplicate_title", path, f"also on {same[0]}")
        same = [x for x in by_description.get(description.lower(), []) if x != path]
        if description and same and not p["noindex"]:
            add("duplicate_description", path, f"also on {same[0]}")
        if not p["body"]:
            add("no_text", path, "search engines must run JavaScript to read it")
        else:
            if not p["h1"]:
                add("missing_h1", path)
            if p["words"] < seo_admin.THIN_WORDS:
                add("thin", path, f"{p['words']} words")
        if p["noindex"]:
            add("noindex", path)
        if p["body"] and p["h1_count"] > 1:
            add("multiple_h1", path, f"{p['h1_count']} H1 headings; keep one per page")
        if p["no_alt"]:
            add("img_alt", path, f"{p['no_alt']} image{'s' if p['no_alt'] > 1 else ''} without alt=\"…\"")
        if not p["canonical"]:
            add("missing_canonical", path)
        else:
            target = urlsplit(p["canonical"])
            ours = target.netloc.lower() == site
            target_path = (target.path.rstrip("/") or "/") if ours else None
            if target_path != path:
                add("canonical_elsewhere", path, p["canonical"])
                if ours and (target_path not in pages or pages[target_path]["noindex"]):
                    add("canonical_broken", path, p["canonical"])
        broken = [href for href in p["links"] if not _link_ok(href, path, pages)]
        if broken:
            add("broken_links", path, ", ".join(broken[:8]) + (f" and {len(broken) - 8} more" if len(broken) > 8 else ""))
        changed = last_changed.get(path) or build_time
        if changed:
            try:
                days = (now - datetime.fromisoformat(changed).astimezone(timezone.utc)).days
            except ValueError:
                days = 0
            if days > STALE_DAYS:
                add("stale", path, f"{days} days ({'last published here' if path in last_changed else 'build date'})")
    checks = [{"id": cid, "label": label, "severity": severity, "items": found[cid]} for cid, label, severity in CHECKS]
    return {"generated": now.isoformat(timespec="seconds"), "pages": len(pages), "build": build_time,
            "counts": {sev: sum(len(c["items"]) for c in checks if c["severity"] == sev) for sev in ("error", "warning", "info")},
            "checks": checks}


def _link_ok(href: str, page: str, pages: Dict[str, dict]) -> bool:
    """An internal link that leads somewhere: a public page, the app, a static file; an #anchor that exists there.
    Links to other sites, mail and phone links are not checked."""
    if not href or href.startswith(("http://", "https://", "mailto:", "tel:", "//")):
        return True
    parts = urlsplit(href)
    target = (parts.path.rstrip("/") or "/") if parts.path else page
    if parts.path and target not in pages:
        return target in APP_PATHS or target.startswith(STATIC_PREFIXES)
    if parts.fragment:
        return parts.fragment in pages[target]["ids"] or parts.fragment in APP_FRAGMENTS
    return True
