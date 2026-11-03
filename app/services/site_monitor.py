"""Institution page monitor (Phase 2 of institution intelligence): the registry's official pages fetched, read and
kept as versions, and new loan pages found for an admin to add. No AI is used here: extraction of policy values
from the pages is the next phase, and it reads only pages whose content changed.

FETCHING (fetch), for every request:
  - only public https addresses: the host must resolve to public IP addresses (never a private, loopback or
    link-local one), and every redirect is checked the same way; an official page that redirects off the
    institution's official domains is not followed;
  - robots.txt is read and obeyed for our user agent (a site whose robots.txt cannot be read because of a server
    error is not fetched); requests to one site are spaced INSTITUTION_MONITOR_DELAY_S apart; one page at a time;
  - the request names itself (USER_AGENT), sends no cookies and never logs in; pages that need a login, a CAPTCHA or
    JavaScript are recorded as not readable, never worked around (the admin can upload the document instead);
  - a page is downloaded again only when it changed (ETag / Last-Modified), and only HTML, PDF, Word, Excel and plain
    text up to INSTITUTION_MONITOR_MAX_MB are accepted.
The page's text comes from the knowledge base's own readers (app/services/ingestion.py). Page text is untrusted
input: it is stored and shown as text, never executed or followed as instructions.

VERSIONS (scan_source): each scan is a row in institution_snapshots. A page whose text is unchanged (same SHA-256 of
its normalised text) is recorded as "unchanged" and nothing is stored again; a changed page stores its text (and a
PDF / Word / Excel file as published) under INSTITUTION_PAGES_DIR, so every version stays readable.

DISCOVERY (discover): an institution's sitemaps (from robots.txt and /sitemap.xml) and the links on its registered
pages, filtered to its official domains and to loan words (home loan, LAP, rates, charges, eligibility, MITC ...),
leaving out news, careers, investor and similar pages. What it finds are CANDIDATES: nothing is monitored until an
admin adds it.

JOBS: scans and discoveries are rows in institution_jobs, run one at a time by a background worker (never inside a
web request). Temporary failures (a timeout, a 5xx, a 429) are retried later, three times. Scheduled scans (each
page's frequency, else its institution's) are queued only when INSTITUTION_MONITOR is on; "Scan now" and "Find
pages" work either way.
"""
import gzip
import hashlib
import ipaddress
import json
import logging
import re
import socket
import tempfile
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib import robotparser
from urllib.parse import urljoin, urlparse, urlunparse

from app.core.config import get_settings
from app.services import accounts, institutions as reg

log = logging.getLogger(__name__)
USER_AGENT = "9paisaLoanCopilotMonitor/1.0 (+https://9paisa.com; reads public loan pages of registered lenders)"
_TYPES = {"text/html": ".html", "application/xhtml+xml": ".html", "application/pdf": ".pdf", "text/plain": ".txt",
          "application/msword": ".doc", "application/vnd.ms-excel": ".xls",
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx"}
_XML = {"application/xml", "text/xml", "application/x-gzip", "application/gzip"}
_KEEP_ORIGINAL = {".pdf", ".doc", ".docx", ".xls", ".xlsx"}
TEMPORARY = ("network_error", "server_error", "rate_limited")
MAX_ATTEMPTS = 3
PERIOD = {"daily": timedelta(days=1), "weekly": timedelta(days=7), "monthly": timedelta(days=30)}
MAX_SITEMAPS, MAX_SITEMAP_URLS, MAX_CANDIDATES = 8, 5000, 300
_LOAN = re.compile(r"home[-_ ]?loan|housing[-_ ]?loan|loan[-_ ]?against[-_ ]?property|\blap\b|mortgage|personal[-_ ]?loan|"
                   r"business[-_ ]?loan|msme|sme|working[-_ ]?capital|cash[-_ ]?credit|overdraft|machinery|equipment|"
                   r"commercial[-_ ]?vehicle|car[-_ ]?loan|auto[-_ ]?loan|vehicle[-_ ]?loan|education[-_ ]?loan|gold[-_ ]?loan|"
                   r"loan[-_ ]?against[-_ ]?securit|balance[-_ ]?transfer|top[-_ ]?up|project[-_ ]?financ|"
                   r"construction[-_ ]?financ|interest[-_ ]?rate|rates?[-_ ]?of[-_ ]?interest|\broi\b|charges|fees|tariff|"
                   r"eligibility|documents?[-_ ]?required|mitc|most[-_ ]?important[-_ ]?terms|key[-_ ]?fact|\bkfs\b|lending[-_ ]?rate|"
                   r"\bmclr\b|\brllr\b|\bebr\b|\bplr\b", re.I)
_SKIP = re.compile(r"/(blogs?|news|press|media|careers?|jobs|investors?|csr|events?|awards?|stories|articles?|"
                   r"podcasts?|videos?|gallery|login|signin|sign-in|register|apply-now|track|calculators?)(/|$)|"
                   r"\.(jpe?g|png|gif|svg|webp|bmp|ico|mp4|mp3|zip|css|js)(/|\?|$)", re.I)       # "x.jpg/<id>?version=1" too

_last_request: Dict[str, float] = {}
_robots: Dict[str, Tuple[float, Optional[robotparser.RobotFileParser], str]] = {}
_net_lock = threading.Lock()
_ready = False


def init_db():
    global _ready
    reg.init_db()
    with closing(accounts._conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS institution_snapshots(id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
            institution_id TEXT NOT NULL, fetched_at TEXT NOT NULL, status TEXT NOT NULL, http_status INTEGER,
            content_type TEXT NOT NULL DEFAULT '', final_url TEXT NOT NULL DEFAULT '', etag TEXT NOT NULL DEFAULT '',
            last_modified TEXT NOT NULL DEFAULT '', content_hash TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '',
            chars INTEGER NOT NULL DEFAULT 0, text_file TEXT NOT NULL DEFAULT '', original_file TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS institution_snapshots_source ON institution_snapshots(source_id, fetched_at);
        CREATE TABLE IF NOT EXISTS institution_jobs(id TEXT PRIMARY KEY, kind TEXT NOT NULL,
            institution_id TEXT NOT NULL, source_id TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            run_after TEXT NOT NULL, created TEXT NOT NULL, started TEXT, finished TEXT,
            result TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', by TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS institution_jobs_status ON institution_jobs(status, run_after);
        CREATE TABLE IF NOT EXISTS institution_candidates(id TEXT PRIMARY KEY, institution_id TEXT NOT NULL,
            url TEXT NOT NULL, kind TEXT NOT NULL, product TEXT NOT NULL DEFAULT '', found_via TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'new', created TEXT NOT NULL, decided_by TEXT, decided_at TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS institution_candidates_url ON institution_candidates(institution_id, url);
        """)
        c.commit()
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: Optional[datetime] = None) -> str:
    return (d or _now()).isoformat(timespec="microseconds")


# ------------------------------------------------------------------ fetching
@dataclass
class Fetched:
    status: str                     # ok | not_modified | robots_disallowed | robots_unreadable | unsafe_url |
                                    # offsite_redirect | http_error | server_error | rate_limited | unsupported_type |
                                    # too_large | network_error
    url: str
    final_url: str = ""
    http_status: Optional[int] = None
    content_type: str = ""
    body: bytes = b""
    etag: str = ""
    last_modified: str = ""
    error: str = ""


def _resolve_public(host: str) -> bool:
    """Every address the host resolves to is public (no private, loopback, link-local or reserved address)."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    addrs = {i[4][0] for i in infos}
    return bool(addrs) and all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addrs)


def _safe(url: str) -> bool:
    from app.rag import sources
    return sources.public_url(url) and _resolve_public(sources.host(url))


def _on(host: str, allowed: Optional[List[str]]) -> bool:
    from app.rag import sources
    return allowed is None or any(sources._matches(host, d) for d in allowed)


def _wait(host: str):
    """Space requests to one site at least INSTITUTION_MONITOR_DELAY_S apart."""
    delay = get_settings().institution_monitor_delay_s
    with _net_lock:
        last = _last_request.get(host, 0.0)
        pause = last + delay - time.monotonic()
        _last_request[host] = max(time.monotonic(), last + delay)
    if pause > 0:
        time.sleep(pause)


def _get(url: str, headers: Dict[str, str]) -> Tuple[int, Dict[str, str], bytes]:
    """One GET (no redirects followed, no cookies), the body cut off past the size limit (marked by one extra byte)."""
    import httpx
    limit = get_settings().institution_monitor_max_mb * 1024 * 1024
    with httpx.Client(follow_redirects=False, timeout=30.0, headers={"User-Agent": USER_AGENT}) as client:
        with client.stream("GET", url, headers=headers) as r:
            body = bytearray()
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > limit:
                    break
            return r.status_code, {k.lower(): v for k, v in r.headers.items()}, bytes(body)


def _robots_for(url: str) -> Tuple[Optional[robotparser.RobotFileParser], str]:
    """The site's robots.txt (cached for a day): (parser or None when there is none, '' or why it is unreadable)."""
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    hit = _robots.get(base)
    if hit and time.monotonic() - hit[0] < 86400:
        return hit[1], hit[2]
    rp, why = None, ""
    try:
        target = base + "/robots.txt"
        for _ in range(5):                     # a redirected robots.txt is followed (RFC 9309), on public hosts only
            _wait(urlparse(target).hostname or "")
            status, h, body = _get(target, {})
            if status in (301, 302, 303, 307, 308) and h.get("location"):
                nxt = urljoin(target, h["location"])
                if not _safe(nxt):
                    status, body = 403, b""    # nowhere safe to read it: treated as unreadable below
                    break
                target = nxt
                continue
            break
        else:
            status, body = 500, b""            # too many redirects: unreadable
        if status in (401, 403):
            why = f"robots.txt answered {status}"
        elif status >= 500:
            why = f"robots.txt answered {status}"
        elif status == 200:
            rp = robotparser.RobotFileParser()
            rp.parse(body.decode("utf-8", "replace").splitlines())
        # 404 and other 4xx: no robots.txt, nothing disallowed
    except Exception as e:
        why = f"robots.txt could not be read: {type(e).__name__}"
    _robots[base] = (time.monotonic(), rp, why)
    return rp, why


def sitemaps_in_robots(url: str) -> List[str]:
    rp, _ = _robots_for(url)
    return list(rp.site_maps() or []) if rp else []


def fetch(url: str, allowed: Optional[List[str]] = None, etag: str = "", last_modified: str = "",
          accept_xml: bool = False) -> Fetched:
    """A page fetched under the rules in the module docstring. allowed: the domains the page (and its redirects)
    must stay on (None: any public host)."""
    from app.rag import sources
    if not _safe(url) or not _on(sources.host(url), allowed):
        return Fetched("unsafe_url", url, error="not a public https address on the allowed domains")
    headers = {k: v for k, v in (("If-None-Match", etag), ("If-Modified-Since", last_modified)) if v}
    current = url
    for _ in range(5):
        rp, why = _robots_for(current)
        if why:
            return Fetched("robots_unreadable", url, current, error=why)
        if rp is not None and not rp.can_fetch(USER_AGENT, current):
            return Fetched("robots_disallowed", url, current, error="robots.txt does not allow this page")
        _wait(sources.host(current))
        try:
            status, h, body = _get(current, headers)
        except Exception as e:
            return Fetched("network_error", url, current, error=f"{type(e).__name__}: {e}"[:300])
        if status in (301, 302, 303, 307, 308) and h.get("location"):
            nxt = urljoin(current, h["location"])
            if not _safe(nxt):
                return Fetched("unsafe_url", url, nxt, status, error="redirected to an address that is not public")
            if not _on(sources.host(nxt), allowed):
                return Fetched("offsite_redirect", url, nxt, status, error="redirected off the official domains")
            current = nxt
            continue
        out = Fetched("ok", url, current, status, h.get("content-type", "").split(";")[0].strip().lower(), body,
                      h.get("etag", ""), h.get("last-modified", ""))
        if status == 304:
            out.status = "not_modified"
        elif status == 429:
            out.status, out.error = "rate_limited", "the site asked us to slow down (429)"
        elif status >= 500:
            out.status, out.error = "server_error", f"the site answered {status}"
        elif status >= 400:
            out.status, out.error = "http_error", f"the site answered {status}" + (
                " (a login or bot check may be needed: upload the document instead)" if status in (401, 403) else "")
        elif len(body) > get_settings().institution_monitor_max_mb * 1024 * 1024:
            out.status, out.error, out.body = "too_large", "the file is larger than the limit", b""
        elif out.content_type not in _TYPES and not (accept_xml and out.content_type in _XML) and not (
                out.content_type in ("application/octet-stream", "binary/octet-stream", "")
                and urlparse(current).path.lower().endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx"))):
            out.status, out.error, out.body = "unsupported_type", f"content type {out.content_type or 'unknown'}", b""
        return out
    return Fetched("network_error", url, current, error="too many redirects")


# ------------------------------------------------------------------ reading a page
def _ext(f: Fetched) -> str:
    ext = _TYPES.get(f.content_type, "")
    path = urlparse(f.final_url or f.url).path.lower()
    if not ext and path.endswith((".pdf", ".docx", ".xlsx", ".xls", ".doc")):
        ext = "." + path.rsplit(".", 1)[1]
    return ext


_SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "template", "iframe",
              "button", "select"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
# blocks that are the site's furniture, not the page's content (menus, mega-menus, banners, cookie notices ...)
_FURNITURE = re.compile(r"(?i)(^|[\s_-])(header|footer|nav|navbar|navigation|menu|megamenu|mega-menu|dropdown|"
                        r"breadcrumbs?|cookies?|banner|sidebar|side-bar|topbar|top-bar|social|share|skip-link|"
                        r"modal|popup|sticky|login|search-box)([\s_-]|$)|SBICOIN_HEADER|SBICOIN_FOOTER")
_TABLE = {"table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "colgroup", "col"}
_BLOCK = {"p", "div", "section", "article", "main", "table", "tr", "ul", "ol", "dl", "dt", "dd", "br", "h1", "h2",
          "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "caption"}


class _MainText(HTMLParser):
    """A page's main content as text: the site's header, footer, navigation, menus and banners left out (they repeat on
    every page and carry other products' teaser rates). Headings and list items are kept as such, table cells
    separated by " | "."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: List[str] = []
        self.stack: List[Tuple[str, bool]] = []          # (tag, skipping because of this element)

    def _skipping(self) -> bool:
        return any(s for _, s in self.stack)

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            if tag == "br" and not self._skipping():
                self.out.append("\n")
            return
        a = dict(attrs)
        marks = f"{a.get('id') or ''} {a.get('class') or ''} {a.get('role') or ''}"
        # never by class inside a table: "table-header" / "sticky" cells are the rates themselves
        by_class = tag not in _TABLE and bool(_FURNITURE.search(marks))
        skip = tag in _SKIP_TAGS or by_class or (a.get("aria-hidden") == "true" and tag not in _TABLE)
        self.stack.append((tag, skip))
        if self._skipping():
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.out.append(f"\n{'#' * int(tag[1])} ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag in _BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in _VOID or not any(t == tag for t, _ in self.stack):
            return                                       # a stray end tag (broken markup): ignored
        while self.stack:
            t, _ = self.stack.pop()
            if t == tag:
                break
        if not self._skipping() and (tag in _BLOCK or re.fullmatch(r"h[1-6]", tag)):
            self.out.append("\n")

    def handle_data(self, data):
        if not self._skipping():
            self.out.append(data)


def main_text(html: str) -> str:
    """The main content of an HTML page as normalised text, with a block repeated on the page (a menu rendered twice
    for desktop and mobile) kept once."""
    p = _MainText()
    try:
        p.feed(html)
        p.close()
    except Exception:
        pass                                             # broken markup: what was read so far
    seen, out = set(), []
    for ln in "".join(p.out).splitlines():
        ln = " ".join(ln.split()).strip(" |")
        if not ln:
            continue
        if len(ln) > 30 and ln in seen:
            continue
        seen.add(ln)
        out.append(ln)
    return "\n".join(out)


def page_text(body: bytes, ext: str) -> str:
    """The page's text, whitespace normalised: an HTML page's main content (main_text), any other file through the
    knowledge base's own readers."""
    if ext == ".html":
        return main_text(body.decode("utf-8", "replace"))
    from app.services import ingestion
    with tempfile.TemporaryDirectory(prefix="umpage-") as d:
        p = Path(d) / f"page{ext}"
        p.write_bytes(body)
        text = ingestion.load_text(p)
    return "\n".join(" ".join(ln.split()) for ln in text.splitlines() if ln.strip())


def _title(body: bytes, ext: str, text: str) -> str:
    if ext == ".html":
        m = re.search(rb"<title[^>]*>(.*?)</title>", body[:200000], re.I | re.S)
        if m:
            return " ".join(m.group(1).decode("utf-8", "replace").split())[:200]
    return (text.splitlines() or [""])[0][:200]


def _pages_dir() -> Path:
    d = get_settings().institution_pages_dir
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------------ scanning one page
def _allowed(cls: str, inst_name: str, url: str) -> Optional[List[str]]:
    from app.rag import sources
    if cls in reg.OFFICIAL_CLASSES:
        return sources.lender_domains().get(inst_name, [])
    if cls == "regulator":
        return list(sources.REGULATOR_DOMAINS)
    return [sources.host(url)]


def scan_source(sid: str) -> dict:
    """Fetch one registered page and record the result as a snapshot. Returns {status, changed, snapshot}."""
    _ensure()
    with closing(accounts._conn()) as c:
        s = c.execute("SELECT * FROM institution_sources WHERE id=?", (sid,)).fetchone()
        if s is None:
            raise reg.RegistryError("Source not found.", 404)
        inst = c.execute("SELECT * FROM institutions WHERE id=?", (s["institution_id"],)).fetchone()
        prev = c.execute("SELECT * FROM institution_snapshots WHERE source_id=? AND content_hash != '' "
                         "ORDER BY fetched_at DESC LIMIT 1", (sid,)).fetchone()
    f = fetch(s["url"], _allowed(s["source_class"], inst["name"], s["url"]),
              etag=prev["etag"] if prev else "", last_modified=prev["last_modified"] if prev else "",
              accept_xml=s["kind"] == "sitemap")
    snap = {"id": uuid.uuid4().hex, "source_id": sid, "institution_id": s["institution_id"], "fetched_at": _iso(),
            "status": f.status, "http_status": f.http_status, "content_type": f.content_type,
            "final_url": f.final_url, "etag": f.etag, "last_modified": f.last_modified, "content_hash": "",
            "title": "", "chars": 0, "text_file": "", "original_file": "", "error": f.error}
    changed = False
    if f.status == "not_modified" and prev is not None:
        snap.update(status="unchanged", content_hash=prev["content_hash"], title=prev["title"], chars=prev["chars"],
                    etag=f.etag or prev["etag"], last_modified=f.last_modified or prev["last_modified"])
    elif f.status == "ok" and s["kind"] == "sitemap":
        snap.update(status="sitemap", content_hash=hashlib.sha256(f.body).hexdigest())
    elif f.status == "ok":
        ext = _ext(f)
        try:
            text = page_text(f.body, ext)
        except Exception as e:
            snap.update(status="unreadable", error=f"the page could not be read: {type(e).__name__}")
            text = ""
        if snap["status"] == "ok" and len(text) < 80:
            snap.update(status="unreadable", error="almost no text: the page may need JavaScript or a login; "
                                                    "upload the document instead")
        elif snap["status"] == "ok":
            h = hashlib.sha256(text.encode("utf-8")).hexdigest()
            snap.update(content_hash=h, title=_title(f.body, ext, text), chars=len(text))
            if prev is not None and prev["content_hash"] == h:
                snap["status"] = "unchanged"
            else:
                changed = True
                snap["status"] = "new" if prev is None else "changed"
                folder = _pages_dir() / s["institution_id"] / sid
                folder.mkdir(parents=True, exist_ok=True)
                stem = f"{_now():%Y%m%dT%H%M%S}-{h[:12]}"
                (folder / f"{stem}.txt").write_text(text, encoding="utf-8")
                snap["text_file"] = str((folder / f"{stem}.txt").relative_to(_pages_dir()))
                if ext in _KEEP_ORIGINAL:
                    (folder / f"{stem}{ext}").write_bytes(f.body)
                    snap["original_file"] = str((folder / f"{stem}{ext}").relative_to(_pages_dir()))
    with closing(accounts._conn()) as c:
        c.execute("INSERT INTO institution_snapshots(" + ", ".join(snap) + ") VALUES (" + ",".join("?" * len(snap)) + ")",
                  list(snap.values()))
        c.execute("UPDATE institution_sources SET last_scanned_at=?, last_status=?, content_hash=CASE WHEN ?='' "
                  "THEN content_hash ELSE ? END WHERE id=?",
                  (snap["fetched_at"], snap["status"], snap["content_hash"], snap["content_hash"], sid))
        c.execute("UPDATE institutions SET last_scanned_at=? WHERE id=?", (snap["fetched_at"], s["institution_id"]))
        if changed:
            reg._event(c, s["institution_id"], "page_changed" if snap["status"] == "changed" else "page_first_read",
                       "monitor", f"{s['url']} ({snap['chars']} characters)", sid)
        c.commit()
    return {"status": snap["status"], "changed": changed, "snapshot": snap["id"], "error": snap["error"]}


def snapshots(sid: str, limit: int = 50) -> List[dict]:
    _ensure()
    with closing(accounts._conn()) as c:
        rows = c.execute("SELECT * FROM institution_snapshots WHERE source_id=? ORDER BY fetched_at DESC LIMIT ?",
                         (sid, limit)).fetchall()
    return [{k: r[k] for k in r.keys()} for r in rows]


def snapshot_text(snap_id: str, max_chars: int = 50000) -> dict:
    """A stored version's text (admins read it as text; it is never rendered as HTML)."""
    _ensure()
    with closing(accounts._conn()) as c:
        r = c.execute("SELECT * FROM institution_snapshots WHERE id=?", (snap_id,)).fetchone()
    if r is None:
        raise reg.RegistryError("Version not found.", 404)
    if not r["text_file"]:                      # an unchanged scan points at the version it matched
        with closing(accounts._conn()) as c:
            r2 = c.execute("SELECT * FROM institution_snapshots WHERE source_id=? AND content_hash=? AND text_file != '' "
                           "ORDER BY fetched_at DESC LIMIT 1", (r["source_id"], r["content_hash"])).fetchone()
        r = r2 or r
    p = (_pages_dir() / r["text_file"]).resolve() if r["text_file"] else None
    if p is None or _pages_dir().resolve() not in p.parents or not p.exists():
        return {"id": snap_id, "text": "", "truncated": False}
    text = p.read_text(encoding="utf-8")
    return {"id": snap_id, "title": r["title"], "fetched_at": r["fetched_at"], "text": text[:max_chars],
            "truncated": len(text) > max_chars}


# ------------------------------------------------------------------ discovery
class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: List[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def _clean_url(u: str) -> str:
    p = urlparse(u.strip())
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path or "/", "", p.query, ""))


def _sitemap_urls(body: bytes) -> Tuple[List[str], List[str]]:
    """(pages, nested sitemaps) of a sitemap or sitemap index (gzip allowed)."""
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)[:50 * 1024 * 1024]
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return [], []
    locs = [e.text.strip() for e in root.iter() if e.tag.endswith("loc") and e.text]
    if root.tag.endswith("sitemapindex"):
        return [], locs
    return locs, []


def classify(url: str) -> Tuple[str, str]:
    """(kind, product) guessed from the address."""
    from app.rag import entities
    words = re.sub(r"[-_/.?=&]+", " ", urlparse(url).path.lower())
    words = re.sub(r"\bloans\b", "loan", words)          # "home-loans-interest-rates" names the home loan
    products = [p for p in entities.find_products(words) if p not in ("Balance Transfer",)] or entities.find_products(words)
    product = products[0] if len(products) == 1 else ""
    if urlparse(url).path.lower().endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx")):
        kind = "policy_pdf"
    elif re.search(r"interest|rate|roi|charges|fees|tariff|mclr|rllr|ebr|plr", words):
        kind = "rates_page"
    elif re.search(r"document|checklist", words):
        kind = "documents_page"
    else:
        kind = "product_page"
    return kind, product


def wanted(url: str) -> bool:
    path = urlparse(url).path + "?" + urlparse(url).query
    return bool(_LOAN.search(path)) and not _SKIP.search(path)


def discover(iid: str) -> dict:
    """Candidate loan pages of an institution from its sitemaps and its registered pages' links (see the module
    docstring). Returns {found, new, sitemaps, pages_read, notes}."""
    from app.rag import sources
    _ensure()
    with closing(accounts._conn()) as c:
        inst = c.execute("SELECT * FROM institutions WHERE id=?", (iid,)).fetchone()
        if inst is None:
            raise reg.RegistryError("Institution not found.", 404)
        srcs = c.execute("SELECT * FROM institution_sources WHERE institution_id=?", (iid,)).fetchall()
        known = {r["url"] for r in srcs} | {r["url"] for r in c.execute(
            "SELECT url FROM institution_candidates WHERE institution_id=?", (iid,)).fetchall()}
    domains = sources.lender_domains().get(inst["name"], [])
    if not domains:
        return {"found": 0, "new": 0, "sitemaps": 0, "pages_read": 0,
                "notes": ["No official domain: add one before looking for pages."]}
    hosts = list(dict.fromkeys([sources.host(r["url"]) for r in srcs if r["source_class"] in reg.OFFICIAL_CLASSES]
                               + [h for d in domains[:4] for h in (d, f"www.{d}")]))
    found: Dict[str, str] = {}
    notes: List[str] = []
    queue = []
    for h in hosts:
        queue += sitemaps_in_robots(f"https://{h}/") or [f"https://{h}/sitemap.xml"]
    seen_maps, read_maps = set(), 0
    while queue and read_maps < MAX_SITEMAPS and len(found) < MAX_SITEMAP_URLS:
        sm = queue.pop(0)
        if sm in seen_maps:
            continue
        seen_maps.add(sm)
        f = fetch(sm, domains, accept_xml=True)
        if f.status != "ok":
            notes.append(f"{sm}: {f.status}" + (f" ({f.error})" if f.error else ""))
            continue
        read_maps += 1
        pages, nested = _sitemap_urls(f.body)
        queue += [n for n in nested if wanted(n) or "sitemap" in n.lower()]
        for u in pages[:MAX_SITEMAP_URLS]:
            found.setdefault(_clean_url(u), "sitemap")
    pages_read = 0
    for r in srcs:
        if r["kind"] not in ("website", "product_page", "documents_page", "rates_page") or \
                r["source_class"] not in reg.OFFICIAL_CLASSES:
            continue
        f = fetch(r["url"], domains)
        if f.status != "ok" or _ext(f) != ".html":
            continue
        pages_read += 1
        p = _Links()
        try:
            p.feed(f.body.decode("utf-8", "replace"))
        except Exception:
            continue
        for href in p.links:
            found.setdefault(_clean_url(urljoin(f.final_url or r["url"], href)), f"link on {r['url']}")
    keep = [(u, via) for u, via in found.items()
            if u.startswith("https://") and _on(sources.host(u), domains) and wanted(u) and u not in known][:MAX_CANDIDATES]
    now = _iso()
    with closing(accounts._conn()) as c:
        for u, via in keep:
            kind, product = classify(u)
            c.execute("INSERT INTO institution_candidates(id, institution_id, url, kind, product, found_via, created) "
                      "VALUES (?,?,?,?,?,?,?)", (uuid.uuid4().hex, iid, u, kind, product, via[:300], now))
        if keep:
            reg._event(c, iid, "pages_found", "monitor", f"{len(keep)} new candidate page(s)")
        c.commit()
    return {"found": len(found), "new": len(keep), "sitemaps": read_maps, "pages_read": pages_read, "notes": notes[:10]}


def candidates(iid: str, status: str = "new") -> List[dict]:
    _ensure()
    with closing(accounts._conn()) as c:
        rows = c.execute("SELECT * FROM institution_candidates WHERE institution_id=? AND status=? ORDER BY kind, url",
                         (iid, status)).fetchall()
    return [dict(r) for r in rows]


def decide_candidate(cid: str, add: bool, by: str, data: Optional[dict] = None) -> dict:
    """Add a found page as a monitored source (through the registry's checks), or ignore it."""
    _ensure()
    with closing(accounts._conn()) as c:
        r = c.execute("SELECT * FROM institution_candidates WHERE id=?", (cid,)).fetchone()
    if r is None:
        raise reg.RegistryError("Candidate not found.", 404)
    if add:
        d = {"url": r["url"], "kind": r["kind"], "product": r["product"], "source_class":
             "official_pdf" if r["kind"] == "policy_pdf" else "official_website", **(data or {})}
        reg.add_source(r["institution_id"], d, by)
    with closing(accounts._conn()) as c:
        c.execute("UPDATE institution_candidates SET status=?, decided_by=?, decided_at=? WHERE id=?",
                  ("added" if add else "ignored", by, _iso(), cid))
        c.commit()
    return reg.get(r["institution_id"])


# ------------------------------------------------------------------ jobs
def enqueue(kind: str, iid: str, sid: Optional[str] = None, by: str = "admin") -> Optional[str]:
    """Queue a scan (of one page) or a discovery; None when the same job is already waiting or running."""
    _ensure()
    with closing(accounts._conn()) as c:
        busy = c.execute("SELECT 1 FROM institution_jobs WHERE kind=? AND institution_id=? AND "
                         "COALESCE(source_id, '')=? AND status IN ('queued', 'running')", (kind, iid, sid or "")).fetchone()
        if busy:
            return None
        jid = uuid.uuid4().hex
        c.execute("INSERT INTO institution_jobs(id, kind, institution_id, source_id, status, run_after, created, by) "
                  "VALUES (?,?,?,?,?,?,?,?)", (jid, kind, iid, sid, "queued", _iso(), _iso(), by))
        c.commit()
    _wake.set()
    return jid


def scan_institution(iid: str, by: str) -> int:
    """Queue a scan of every active page of an institution ("Scan now"); returns how many were queued."""
    _ensure()
    with closing(accounts._conn()) as c:
        if c.execute("SELECT 1 FROM institutions WHERE id=?", (iid,)).fetchone() is None:
            raise reg.RegistryError("Institution not found.", 404)
        sids = [r["id"] for r in c.execute("SELECT id FROM institution_sources WHERE institution_id=? AND status='active'",
                                           (iid,)).fetchall()]
    return sum(1 for s in sids if enqueue("scan", iid, s, by))


def schedule_due(now: Optional[datetime] = None) -> int:
    """Queue the pages whose scan is due (monitoring on for the institution and the page, not manual-only)."""
    _ensure()
    now = now or _now()
    n = 0
    with closing(accounts._conn()) as c:
        rows = c.execute("SELECT s.id, s.institution_id, s.frequency AS sf, s.last_scanned_at, i.frequency AS inf "
                         "FROM institution_sources s JOIN institutions i ON i.id = s.institution_id "
                         "WHERE s.status='active' AND i.monitoring='active'").fetchall()
    for r in rows:
        period = PERIOD.get(r["sf"] or r["inf"])
        if period is None:
            continue
        last = datetime.fromisoformat(r["last_scanned_at"]) if r["last_scanned_at"] else None
        if last is None or now - last >= period:
            n += bool(enqueue("scan", r["institution_id"], r["id"], "schedule"))
    return n


def run_next() -> Optional[dict]:
    """Run the oldest due job; None when there is none."""
    _ensure()
    with closing(accounts._conn()) as c:
        r = c.execute("SELECT * FROM institution_jobs WHERE status='queued' AND run_after <= ? ORDER BY run_after LIMIT 1",
                      (_iso(),)).fetchone()
        if r is None:
            return None
        if c.execute("UPDATE institution_jobs SET status='running', started=?, attempts=attempts+1 "
                     "WHERE id=? AND status='queued'", (_iso(), r["id"])).rowcount != 1:
            c.commit()
            return None                                   # another worker took it
        c.commit()
    status, result, error = "done", {}, ""
    try:
        if r["kind"] == "scan":
            result = scan_source(r["source_id"])
            if result.get("changed"):                # a new / changed version: read its policy values (next phase)
                enqueue("extract", r["institution_id"], r["source_id"], "monitor")
        elif r["kind"] == "extract":
            from app.services import page_extraction
            result = page_extraction.extract_source(r["source_id"])
        else:
            result = discover(r["institution_id"])
        if result.get("status") in TEMPORARY:
            status, error = "retry", result.get("error", "")
    except Exception as e:
        log.exception("Institution job %s failed", r["id"])
        status, error = "failed", f"{type(e).__name__}: {e}"[:300]
    attempts = r["attempts"] + 1
    with closing(accounts._conn()) as c:
        if status == "retry" and attempts < MAX_ATTEMPTS:
            c.execute("UPDATE institution_jobs SET status='queued', run_after=?, error=?, result=? WHERE id=?",
                      (_iso(_now() + timedelta(minutes=10 * attempts)), error, json.dumps(result), r["id"]))
        else:
            final = "failed" if status in ("retry", "failed") or (r["kind"] == "scan" and result.get("status") not in (
                None, "new", "changed", "unchanged", "sitemap")) else "done"
            c.execute("UPDATE institution_jobs SET status=?, finished=?, error=?, result=? WHERE id=?",
                      (final, _iso(), error or result.get("error", ""), json.dumps(result), r["id"]))
        c.commit()
    return {"job": r["id"], "kind": r["kind"], "status": status, **result}


def run_pending(limit: int = 100) -> int:
    n = 0
    while n < limit and run_next() is not None:
        n += 1
    return n


def jobs(iid: Optional[str] = None, status: Optional[str] = None, limit: int = 200) -> List[dict]:
    _ensure()
    q, args = "SELECT j.*, s.url FROM institution_jobs j LEFT JOIN institution_sources s ON s.id = j.source_id WHERE 1=1", []
    if iid:
        q, args = q + " AND j.institution_id=?", args + [iid]
    if status:
        q, args = q + " AND j.status=?", args + [status]
    with closing(accounts._conn()) as c:
        rows = c.execute(q + " ORDER BY j.created DESC LIMIT ?", args + [limit]).fetchall()
    return [dict(r) for r in rows]


def stats() -> dict:
    _ensure()
    week = _iso(_now() - timedelta(days=7))
    with closing(accounts._conn()) as c:
        q = lambda sql, *a: c.execute(sql, a).fetchone()["n"]
        last_ok = c.execute("SELECT MAX(fetched_at) AS t FROM institution_snapshots WHERE status IN "
                            "('new', 'changed', 'unchanged', 'sitemap')").fetchone()["t"]
        return {"queued": q("SELECT COUNT(*) AS n FROM institution_jobs WHERE status IN ('queued', 'running')"),
                "failed_7d": q("SELECT COUNT(*) AS n FROM institution_jobs WHERE status='failed' AND created >= ?", week),
                "changed_7d": q("SELECT COUNT(*) AS n FROM institution_snapshots WHERE status='changed' AND fetched_at >= ?",
                                week),
                "candidates": q("SELECT COUNT(*) AS n FROM institution_candidates WHERE status='new'"),
                "failing_pages": q("SELECT COUNT(*) AS n FROM institution_sources WHERE status='active' AND "
                                   f"COALESCE(last_status, '') NOT IN ('', {_OK_SQL})"),
                "storage_mb": storage_mb(),
                "last_success": last_ok, "scheduled": get_settings().institution_monitor}


OK_STATUSES = ("new", "changed", "unchanged", "sitemap")
_OK_SQL = ", ".join(f"'{s}'" for s in OK_STATUSES)


def failing_pages(limit: int = 100) -> List[dict]:
    """Active pages whose latest scan failed (refused, gone, blocked by robots.txt, unreadable ...), the longest
    failing first, with when each was last read well: a page that keeps failing needs an admin (a new address,
    pausing it, or uploading the document instead)."""
    _ensure()
    with closing(accounts._conn()) as c:
        rows = c.execute(
            "SELECT s.id, s.url, s.institution_id, i.name AS institution, s.last_status, s.last_scanned_at, "
            f"(SELECT MAX(fetched_at) FROM institution_snapshots n WHERE n.source_id=s.id AND n.status IN ({_OK_SQL})) "
            "AS last_ok, (SELECT error FROM institution_snapshots n WHERE n.source_id=s.id ORDER BY fetched_at DESC "
            "LIMIT 1) AS error FROM institution_sources s JOIN institutions i ON i.id=s.institution_id "
            f"WHERE s.status='active' AND COALESCE(s.last_status, '') NOT IN ('', {_OK_SQL}) "
            "ORDER BY COALESCE(last_ok, ''), s.last_scanned_at LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def storage_mb() -> float:
    """Disk used by the stored page versions (text and original documents)."""
    total = 0
    try:
        for p in _pages_dir().rglob("*"):
            if p.is_file():
                total += p.stat().st_size
    except OSError:
        log.exception("Could not measure the stored page versions")
    return round(total / 2 ** 20, 1)


# ------------------------------------------------------------------ worker
_wake = threading.Event()
_worker: Optional[threading.Thread] = None


_retried = {"at": 0.0}


def retry_waiting(every_s: float = 3600) -> int:
    """Queue again the versions held back by the budget or a provider failure (at most once an hour), so a new month's
    budget reads them; returns how many were queued."""
    from app.services import page_extraction
    if time.monotonic() - _retried["at"] < every_s:
        return 0
    _retried["at"] = time.monotonic()
    if page_extraction.budget()["left_inr"] < page_extraction.EST_CALL_INR:
        return 0
    return sum(bool(enqueue("extract", w["institution_id"], w["source_id"], "monitor"))
               for w in page_extraction.waiting())


def _loop(stop: threading.Event):
    while not stop.is_set():
        try:
            if get_settings().institution_monitor:
                schedule_due()
            requeue_stale()
            retry_waiting()
            run_pending()
        except Exception:
            log.exception("Institution monitor pass failed")
        _wake.wait(get_settings().institution_monitor_poll_s)
        _wake.clear()


STALE_RUNNING = timedelta(minutes=30)     # far longer than any job (a fetch times out; a reading is one model call)


def requeue_stale(now: Optional[datetime] = None) -> int:
    """Queue again the jobs left 'running' by a stopped process. Only those started over STALE_RUNNING ago: with
    several server processes, a job another process is running right now must not run twice (a page read and
    paid for twice)."""
    _ensure()
    now = now or _now()
    with closing(accounts._conn()) as c:
        n = c.execute("UPDATE institution_jobs SET status='queued', run_after=? WHERE status='running' "
                      "AND (started IS NULL OR started < ?)", (_iso(now), _iso(now - STALE_RUNNING))).rowcount
        c.commit()
    if n:
        log.warning("Institution monitor: %d abandoned job(s) queued again", n)
    return n


def start_worker() -> Optional[threading.Thread]:
    """The background worker (one per process). Jobs abandoned by a stopped process are queued again, now and on
    every pass (requeue_stale)."""
    global _worker
    if _worker is not None and _worker.is_alive():
        return _worker
    requeue_stale()
    _worker = threading.Thread(target=_loop, args=(threading.Event(),), name="institution-monitor", daemon=True)
    _worker.start()
    return _worker
