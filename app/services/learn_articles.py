"""Admin > Learn articles: guides written in the admin console (SEO_ADMIN_PROMPT.md stage 3).

One article per slug, served at /marketplace/learn/<slug>. A slug that is also an article in the code
(frontend/src/marketplace/articles.js, exported to dist/learn-articles.json at build) replaces that article while it is
published; unpublishing brings the code's article back. A new slug is a new page, listed in Learn, the sitemap and with
Article / FAQPage JSON-LD; the server writes its HTML from the stored text, so no rebuild is needed.

Fields: title, summary (also the search description), category, body (section text with `## Section` headings:
app/services/seo_blocks.py), FAQs, related links (tools and pages on this site), author and reviewer. An author or
reviewer is named only when the admin confirms they are real people who agreed to be named (no invented bylines).
Same model as Admin > SEO: draft, publish, unpublish, discard, versions with restore; every action in Activity.
"""
import html
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.services import db, seo_admin, seo_blocks

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LEARN = "/marketplace/learn"
TITLE_RANGE, SUMMARY_RANGE = (10, 110), (50, 300)
RELATED_MAX, NAME_MAX, CATEGORY_MAX = 8, 80, 30
WORDS_A_MINUTE = 200
DISCLAIMER = "General information only, not financial advice. Check the current terms with your lender before you decide."

_cache: Dict[str, object] = {"at": 0.0, "data": None}
_code_cache: Dict[str, tuple] = {}
CACHE_SECONDS = 5


class ArticleError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _conn():
    pg = db.postgres()
    if pg is not None:
        return pg
    c = sqlite3.connect(get_settings().audit_db, timeout=db.BUSY_TIMEOUT_S)
    c.row_factory = sqlite3.Row
    return db.tune(c)


def init_db():
    with closing(_conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS learn_articles(slug TEXT PRIMARY KEY, draft TEXT, published TEXT, draft_updated TEXT,
            draft_by INTEGER, published_at TEXT, published_by INTEGER, first_published TEXT);
        CREATE TABLE IF NOT EXISTS learn_article_versions(id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL, ts TEXT,
            user_id INTEGER, data TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS learn_article_versions_slug ON learn_article_versions(slug, id);
        """)
        c.commit()


# ------------------------------------------------------------------ the articles in code
def code_articles(dist: Path) -> List[dict]:
    """The build's articles from articles.js (dist/learn-articles.json), or [] for an older build."""
    path = dist / "learn-articles.json"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return []
    hit = _code_cache.get(str(path))
    if not hit or hit[0] != mtime:
        hit = (mtime, json.loads(path.read_text(encoding="utf-8")))
        _code_cache[str(path)] = hit
    return hit[1]


def code_article(dist: Path, slug: str) -> Optional[dict]:
    return next((a for a in code_articles(dist) if a["slug"] == slug), None)


def from_code(article: dict) -> dict:
    """A code article as the editor's fields."""
    body = "\n\n".join(f"## {heading}\n\n" + "\n\n".join(paragraphs) for heading, paragraphs in article["sections"])
    return {"title": article["title"], "summary": article["summary"], "category": article["category"], "body": body,
            "faq": [], "related": [list(r) for r in article.get("related", [])], "author": "", "reviewer": "",
            "named_ok": False}


# ------------------------------------------------------------------ checking an article
def _words(text: str) -> int:
    return len(re.sub(r"[#>*|\[\]()-]", " ", text).split())


def check_slug(slug: str) -> str:
    slug = (slug or "").strip().lower()
    if not SLUG.fullmatch(slug) or len(slug) > 80:
        raise ArticleError("The address must be lower-case words joined by dashes, e.g. home-loan-tax-benefits.")
    return slug


def clean(data: dict) -> dict:
    """The article checked and with its HTML made here. Raises ArticleError."""
    one = lambda key: " ".join(str(data.get(key) or "").split())  # noqa: E731
    title, summary, category = one("title"), one("summary"), one("category")
    if not TITLE_RANGE[0] <= len(title) <= TITLE_RANGE[1]:
        raise ArticleError(f"The title needs {TITLE_RANGE[0]} to {TITLE_RANGE[1]} characters.")
    if not SUMMARY_RANGE[0] <= len(summary) <= SUMMARY_RANGE[1]:
        raise ArticleError(f"The summary needs {SUMMARY_RANGE[0]} to {SUMMARY_RANGE[1]} characters: it is also the "
                           "description search results show.")
    if not 2 <= len(category) <= CATEGORY_MAX:
        raise ArticleError(f"Choose a category (up to {CATEGORY_MAX} characters).")
    body = str(data.get("body") or "").strip()
    if _words(body) < 50:
        raise ArticleError("The article needs at least 50 words.")
    try:
        body_html = seo_blocks.article_html(body, title)
    except seo_blocks.BlockError as e:
        raise ArticleError(str(e))
    try:
        faq = seo_admin.clean({"faq": data.get("faq") or []}).get("faq", [])
    except seo_admin.SeoError as e:
        raise ArticleError(str(e))
    related = []
    for item in data.get("related") or []:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ArticleError("Each related link needs a name and a link.")
        name, href = (" ".join(str(x or "").split()) for x in item)
        if not name and not href:
            continue
        if not name or len(name) > NAME_MAX or not re.fullmatch(r"/(?!/)[^\s\"'<>]*", href):
            raise ArticleError("Related links need a name and a path on this site, e.g. /marketplace/emi-calculator.")
        related.append([name, href])
    if len(related) > RELATED_MAX:
        raise ArticleError(f"At most {RELATED_MAX} related links.")
    author, reviewer = one("author"), one("reviewer")
    if len(author) > NAME_MAX or len(reviewer) > NAME_MAX:
        raise ArticleError(f"Names can have {NAME_MAX} characters.")
    if (author or reviewer) and not data.get("named_ok"):
        raise ArticleError("Name an author or reviewer only if they are real people who agreed to be named: tick the "
                           "box to confirm, or leave the names empty.")
    return {"title": title, "summary": summary, "category": category, "body": body, "html": body_html, "faq": faq,
            "related": related, "author": author, "reviewer": reviewer, "named_ok": bool(author or reviewer),
            "minutes": max(1, round(_words(body) / WORDS_A_MINUTE))}


# ------------------------------------------------------------------ the store
def _load(value):
    return json.loads(value) if value else None


def _row(c, slug):
    return c.execute("SELECT * FROM learn_articles WHERE slug=?", (slug,)).fetchone()


def _forget():
    _cache.update(at=0.0, data=None)


def published_all() -> Dict[str, dict]:
    """Every published article by slug, each with its dates (cached for a few seconds)."""
    now = time.monotonic()
    if _cache["data"] is None or now - float(_cache["at"]) > CACHE_SECONDS:
        with closing(_conn()) as c:
            rows = c.execute("SELECT slug, published, published_at, first_published FROM learn_articles "
                             "WHERE published IS NOT NULL").fetchall()
        _cache.update(at=now, data={r["slug"]: {**json.loads(r["published"]), "slug": r["slug"],
                                                "updated": r["published_at"], "first_published": r["first_published"]}
                                    for r in rows})
    return _cache["data"]          # type: ignore[return-value]


def published(slug: str) -> Optional[dict]:
    return published_all().get(slug)


def state(slug: str) -> dict:
    with closing(_conn()) as c:
        r = _row(c, slug)
    if not r:
        return {"draft": None, "published": None, "draft_updated": None, "published_at": None, "first_published": None}
    return {"draft": _load(r["draft"]), "published": _load(r["published"]), "draft_updated": r["draft_updated"],
            "published_at": r["published_at"], "first_published": r["first_published"]}


def all_rows() -> List[dict]:
    with closing(_conn()) as c:
        rows = c.execute("SELECT slug, draft, published, draft_updated, published_at FROM learn_articles").fetchall()
    return [{"slug": r["slug"], "draft": _load(r["draft"]), "published": _load(r["published"]),
             "draft_updated": r["draft_updated"], "published_at": r["published_at"]} for r in rows]


def versions(slug: str, limit: int = 30) -> List[dict]:
    with closing(_conn()) as c:
        rows = c.execute("""SELECT v.id, v.ts, v.note, v.data, u.email FROM learn_article_versions v
                            LEFT JOIN users u ON u.id = v.user_id WHERE v.slug=? ORDER BY v.id DESC LIMIT ?""",
                         (slug, limit)).fetchall()
    return [{"id": r["id"], "ts": r["ts"], "note": r["note"], "title": (json.loads(r["data"]) or {}).get("title", ""),
             "by": r["email"] or ""} for r in rows]


def save_draft(slug: str, data: dict, user_id: Optional[int]) -> dict:
    slug = check_slug(slug)
    article = clean(data)
    with closing(_conn()) as c:
        c.execute("""INSERT INTO learn_articles(slug, draft, draft_updated, draft_by) VALUES (?,?,?,?)
                     ON CONFLICT(slug) DO UPDATE SET draft=excluded.draft, draft_updated=excluded.draft_updated,
                     draft_by=excluded.draft_by""", (slug, json.dumps(article), _iso(), user_id))
        c.commit()
    return article


def publish(slug: str, user_id: Optional[int]) -> dict:
    with closing(_conn()) as c:
        r = _row(c, slug)
        if not r or r["draft"] is None:
            raise ArticleError("There is no draft to publish.", 409)
        now = _iso()
        c.execute("UPDATE learn_articles SET published=draft, draft=NULL, draft_updated=NULL, published_at=?, "
                  "published_by=?, first_published=COALESCE(first_published, ?) WHERE slug=?", (now, user_id, now, slug))
        c.execute("INSERT INTO learn_article_versions(slug, ts, user_id, data, note) VALUES (?,?,?,?,?)",
                  (slug, now, user_id, r["draft"], "published"))
        c.commit()
    _forget()
    return json.loads(r["draft"])


def unpublish(slug: str, user_id: Optional[int]) -> None:
    """Take the article off the site (a code article shows its code version again). Kept in the history."""
    with closing(_conn()) as c:
        r = _row(c, slug)
        if not r or r["published"] is None:
            raise ArticleError("This article is not published.", 409)
        c.execute("UPDATE learn_articles SET published=NULL, published_at=NULL WHERE slug=?", (slug,))
        c.execute("INSERT INTO learn_article_versions(slug, ts, user_id, data, note) VALUES (?,?,?,?,?)",
                  (slug, _iso(), user_id, r["published"], "unpublished"))
        c.commit()
    _forget()


def discard(slug: str) -> None:
    with closing(_conn()) as c:
        r = _row(c, slug)
        if r and r["published"] is None and r["first_published"] is None:
            c.execute("DELETE FROM learn_articles WHERE slug=?", (slug,))       # a new article never published
        else:
            c.execute("UPDATE learn_articles SET draft=NULL, draft_updated=NULL WHERE slug=?", (slug,))
        c.commit()


def restore(slug: str, version_id: int, user_id: Optional[int]) -> dict:
    with closing(_conn()) as c:
        r = c.execute("SELECT data FROM learn_article_versions WHERE id=? AND slug=?", (version_id, slug)).fetchone()
    if not r:
        raise ArticleError("Version not found.", 404)
    return save_draft(slug, json.loads(r["data"]), user_id)


# ------------------------------------------------------------------ on the site
def path_of(slug: str) -> str:
    return f"{LEARN}/{slug}"


def card(a: dict) -> dict:
    return {k: a[k] for k in ("slug", "title", "summary", "category", "minutes")}


def page_meta(a: dict) -> dict:
    """The page metadata the SEO render uses (as seo-pages.json has for the code's pages)."""
    return {"path": path_of(a["slug"]), "title": f"{a['title']} | 9paisa", "description": a["summary"],
            "breadcrumbs": [["Learn & Resources", LEARN], [a["title"], None]], "faq": a["faq"], "h1": a["title"],
            "words": _words(a["body"])}


def for_browser(a: dict) -> dict:
    """What the browser app needs to show the article (Learn.jsx)."""
    return {k: a.get(k) for k in ("slug", "title", "summary", "category", "minutes", "html", "faq", "related", "author",
                                  "reviewer", "updated")}


def payload(slug: Optional[str]) -> dict:
    """Embedded in every Learn page: the published articles' cards, and the article itself on its page."""
    articles = sorted(published_all().values(), key=lambda a: a.get("first_published") or "", reverse=True)
    out: dict = {"articles": [card(a) for a in articles]}
    if slug and slug in published_all():
        out["article"] = for_browser(published_all()[slug])
    return out


def structured(a: dict, origin: str) -> dict:
    """Article JSON-LD."""
    person = lambda name: {"@type": "Person", "name": name}  # noqa: E731
    org = {"@type": "Organization", "name": "9paisa", "url": origin + "/"}
    item = {"@context": "https://schema.org", "@type": "Article", "headline": a["title"], "description": a["summary"],
            "mainEntityOfPage": origin + path_of(a["slug"]), "datePublished": a.get("first_published") or a.get("updated"),
            "dateModified": a.get("updated"), "author": person(a["author"]) if a.get("author") else org, "publisher": org}
    if a.get("reviewer"):
        item["reviewedBy"] = person(a["reviewer"])
    return item


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _date(ts: Optional[str]) -> str:
    """"5 Sep 2026" in UTC, the same as Learn.jsx writes it (not the server's locale)."""
    try:
        d = datetime.fromisoformat(ts).astimezone(timezone.utc) if ts else None
    except ValueError:
        return ""
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}" if d else ""


def byline(a: dict) -> str:
    parts = [f"Written by {a['author']}" if a.get("author") else "By 9paisa"]
    if a.get("reviewer"):
        parts.append(f"Reviewed by {a['reviewer']}")
    if a.get("updated"):
        parts.append(f"Updated {_date(a['updated'])}")
    return " · ".join(parts)


def all_cards(dist: Path) -> List[dict]:
    """Every article's card in the order Learn shows them (useArticles() in Learn.jsx): new articles first, newest
    first, then the code's articles, an edited one with its published title and summary."""
    written = payload(None)["articles"]
    by_slug = {w["slug"]: w for w in written}
    code = code_articles(dist)
    code_slugs = {a["slug"] for a in code}
    return [w for w in written if w["slug"] not in code_slugs] + [{**card(a), **by_slug.get(a["slug"], {})} for a in code]


def _anchor(text: str) -> str:
    """A heading's id, as sectionId() in seoContent.jsx: lower case, every run of other characters one dash."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def _topic(category: str) -> str:
    """The class that gives a topic its cover (topicClass() in Learn.jsx)."""
    return f"lr-cat-{_anchor(category)}"


def _with_ids(body_html: str):
    """The article body with an id on every <h2>, and its contents [(id, text)] (withHeadingIds() in Learn.jsx)."""
    seen: Dict[str, int] = {}
    toc: List[tuple] = []

    def add_id(m):
        text = html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))
        base = _anchor(text) or "section"
        seen[base] = seen.get(base, 0) + 1
        anchor = f"{base}-{seen[base]}" if seen[base] > 1 else base
        toc.append((anchor, text))
        return f'<h2 id="{anchor}">{m.group(1)}</h2>'

    return re.sub(r"<h2>(.*?)</h2>", add_id, body_html or "", flags=re.S), toc


def _card_html(a: dict) -> str:
    """An article's card, as ArticleCard in Learn.jsx draws it."""
    e = lambda s: html.escape(str(s), quote=True)  # noqa: E731
    return (f'<a class="lr-card {_topic(a["category"])}" href="{path_of(a["slug"])}"><span class="lr-cover" aria-hidden="true"></span>'
            f'<span class="lr-card-body"><small>{e(a["category"])} · {a["minutes"]} min read</small><strong>{e(a["title"])}</strong>'
            f'<p>{e(a["summary"])}</p><em>Read guide <span aria-hidden="true">→</span></em></span></a>')


def _more(slug: str, category: str, dist: Path) -> List[dict]:
    """"More guides" under an article: three others, the same category first (a stable sort, as in Learn.jsx)."""
    return sorted([x for x in all_cards(dist) if x["slug"] != slug], key=lambda x: x["category"] != category)[:3]


def code_article_page(page_html: Optional[str], slug: str, dist: Path) -> Optional[str]:
    """A code article's pre-rendered page with "More guides" chosen again, once articles are published here."""
    article = code_article(dist, slug)
    if not page_html or not article or not published_all():
        return page_html
    marker = '<section class="lr-more"><h2>More guides</h2><div class="lr-grid">'
    i = page_html.find(marker)
    j = page_html.find("</div>", i + len(marker)) if i != -1 else -1
    if j == -1:
        return page_html
    return page_html[:i + len(marker)] + "".join(_card_html(x) for x in _more(slug, article["category"], dist)) + page_html[j:]


def _main_html(a: dict, dist: Path) -> str:
    """The article's part of the page, as Article in Learn.jsx lays it out."""
    e = lambda s: html.escape(s, quote=True)  # noqa: E731
    body, toc = _with_ids(a["html"])
    faq = ""
    if a["faq"]:
        faq = ('<section class="lr-faq"><h2>FAQs</h2><div class="mp-faq-items" data-seo-faq="">'
               + "".join(f"<details><summary>{e(q)}</summary><p>{e(ans)}</p></details>" for q, ans in a["faq"])
               + "</div></section>")
    related = ""
    if a["related"]:
        related = ('<section class="lr-tools"><h2>Tools for this topic</h2><div class="lr-tool-grid">'
                   + "".join(f'<a class="lr-tool" href="{e(href)}"><strong>{e(name)}</strong><em>Open <span aria-hidden="true">→</span></em></a>'
                             for name, href in a["related"]) + "</div></section>")
    contents = "".join(f'<li><a href="#{anchor}">{e(text)}</a></li>' for anchor, text in toc)
    aside = ('<aside class="lr-aside"><nav class="lr-toc" aria-label="On this page"><p class="lr-aside-title">On this page</p>'
             f'<ol>{contents}</ol></nav><div class="lr-aside-card"><p class="lr-aside-title">Plan with real numbers</p>'
             '<p>Try your own amount, rate and tenure before you talk to a lender.</p>'
             '<a class="mp-button" href="/marketplace/emi-calculator">Open EMI Calculator</a></div>'
             '<button type="button" class="lr-copy">Copy link</button></aside>')
    more = _more(a["slug"], a["category"], dist)
    more_html = ('<section class="lr-more"><h2>More guides</h2><div class="lr-grid">'
                 + "".join(_card_html(x) for x in more) + "</div></section>")
    return (f'<section class="mp-wrap lr lr-page"><div class="lr-progress" aria-hidden="true"><span></span></div>'
            f'<nav class="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / '
            f'<a href="{LEARN}">Learn &amp; Resources</a> / <span>{e(a["title"])}</span></nav>'
            f'<header class="lr-head {_topic(a["category"])}"><div class="lr-head-text"><p class="lr-kicker">'
            f'<span class="lr-pill">{e(a["category"])}</span><span>{a["minutes"]} min read</span></p>'
            f'<h1 data-seo-h1="">{e(a["title"])}</h1><p data-seo-text="intro" class="lr-lead">{e(a["summary"])}</p>'
            f'<p class="rs-byline lr-byline"><span class="lr-avatar" aria-hidden="true"></span>{e(byline(a))}</p></div>'
            f'<span class="lr-cover lr-cover-lg" aria-hidden="true"></span></header>'
            f'<div class="lr-layout">{aside}<div class="lr-main"><article class="rs-article lr-body">'
            f'<div class="rs-article-body">{body}</div>{faq}<p class="rs-disclaimer lr-disclaimer">{DISCLAIMER}</p></article>'
            f"{related}</div></div>{more_html}</section>")


def article_page(hub_html: Optional[str], a: dict, dist: Path) -> Optional[str]:
    """The pre-rendered page for an article: the Learn page's header and footer around the article."""
    if not hub_html:
        return None
    start, end = hub_html.find("<main>"), hub_html.rfind("</main>")
    if start == -1 or end == -1:
        return None
    return hub_html[:start + len("<main>")] + _main_html(a, dist) + hub_html[end:]


def hub_page(hub_html: Optional[str], dist: Path) -> Optional[str]:
    """The Learn page with every article as LearnHub draws it: the category filters and the cards from all_cards()
    (new articles first; an edited code article with its published title and summary)."""
    if not hub_html or not published_all():
        return hub_html
    cards = all_cards(dist)
    e = lambda s: html.escape(str(s), quote=True)  # noqa: E731
    categories = list(dict.fromkeys(c["category"] for c in cards))
    filters = ('<button type="button" aria-pressed="true">All</button>'
               + "".join(f'<button type="button" aria-pressed="false">{e(c)}</button>' for c in categories))
    for marker, inner in (('<div class="lr-filters" role="group" aria-label="Filter guides by topic">', filters),
                          ('<div class="lr-grid lr-grid-hub" aria-live="polite">', "".join(_card_html(c) for c in cards))):
        i = hub_html.find(marker)
        j = hub_html.find("</div>", i + len(marker)) if i != -1 else -1     # neither holds a nested <div>
        if j != -1:
            hub_html = hub_html[:i + len(marker)] + inner + hub_html[j:]
    return hub_html
