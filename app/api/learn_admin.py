"""Admin > Learn articles: list, write, publish and restore guide articles (app/services/learn_articles.py)."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.services import accounts, learn_articles, seo_blocks

router = APIRouter(prefix="/api/admin/learn")


class SlugIn(BaseModel):
    slug: str = Field(min_length=1, max_length=100)


class ArticleIn(SlugIn):
    title: str = Field(default="", max_length=300)
    summary: str = Field(default="", max_length=800)
    category: str = Field(default="", max_length=100)
    body: str = Field(default="", max_length=seo_blocks.MAX_ARTICLE + 1)
    faq: List[List[str]] = Field(default_factory=list, max_length=60)
    related: List[List[str]] = Field(default_factory=list, max_length=20)
    author: str = Field(default="", max_length=200)
    reviewer: str = Field(default="", max_length=200)
    named_ok: bool = False


class RestoreIn(SlugIn):
    version_id: int


class PreviewIn(BaseModel):
    title: str = Field(default="Article", max_length=300)
    body: str = Field(default="", max_length=seo_blocks.MAX_ARTICLE + 1)


def _dist():
    from app import main      # the build folder lives there (tests point it at their own)
    return main.REACT_DIST


def _call(fn, *args):
    try:
        return fn(*args)
    except learn_articles.ArticleError as e:
        raise HTTPException(e.code, str(e))


def _slug(slug: str) -> str:
    return _call(learn_articles.check_slug, slug)


def _detail(slug: str) -> dict:
    st = learn_articles.state(slug)
    code = learn_articles.code_article(_dist(), slug)
    if st["draft"] is None and st["published"] is None and st["first_published"] is None and not code:
        raise HTTPException(404, "No such article.")
    return {"slug": slug, "path": learn_articles.path_of(slug), **st, "versions": learn_articles.versions(slug),
            "code": learn_articles.from_code(code) if code else None,
            "limits": {"title": list(learn_articles.TITLE_RANGE), "summary": list(learn_articles.SUMMARY_RANGE)}}


@router.get("/articles")
def articles(_=Depends(admin_user)):
    """The code's articles and the ones written here, newest change first."""
    rows = {r["slug"]: r for r in learn_articles.all_rows()}
    out = []
    for a in learn_articles.code_articles(_dist()):
        r = rows.pop(a["slug"], None)
        out.append(_row(a["slug"], r, a))
    out += [_row(slug, r, None) for slug, r in rows.items()]
    categories = sorted({a["category"] for a in learn_articles.code_articles(_dist())}
                        | {(r.get("published") or r.get("draft") or {}).get("category", "") for r in learn_articles.all_rows()} - {""})
    return {"articles": out, "categories": categories}


def _row(slug, r, code):
    current = (r or {}).get("published") or (r or {}).get("draft") or code or {}
    if r and r["published"]:
        status = "published + draft" if r["draft"] else "published"
    elif r and r["draft"]:
        status = "draft"
    else:
        status = "code"
    return {"slug": slug, "path": learn_articles.path_of(slug), "title": current.get("title", ""),
            "category": current.get("category", ""), "in_code": bool(code), "status": status,
            "updated": (r or {}).get("published_at") or (r or {}).get("draft_updated")}


@router.get("/article")
def article(slug: str, _=Depends(admin_user)):
    return _detail(_slug(slug))


@router.put("/draft")
def save_draft(body: ArticleIn, admin=Depends(admin_user)):
    slug = _slug(body.slug)          # under /marketplace/learn/ the only pages are code articles, which may be replaced
    _call(learn_articles.save_draft, slug, body.model_dump(exclude={"slug"}), admin["id"])
    accounts.log(admin["id"], "learn_draft_saved", slug)
    return _detail(slug)


@router.post("/publish")
def publish(body: SlugIn, admin=Depends(admin_user)):
    slug = _slug(body.slug)
    _call(learn_articles.publish, slug, admin["id"])
    accounts.log(admin["id"], "learn_published", slug)
    return _detail(slug)


@router.post("/unpublish")
def unpublish(body: SlugIn, admin=Depends(admin_user)):
    slug = _slug(body.slug)
    _call(learn_articles.unpublish, slug, admin["id"])
    accounts.log(admin["id"], "learn_unpublished", slug)
    return _detail(slug)


@router.post("/discard")
def discard(body: SlugIn, admin=Depends(admin_user)):
    slug = _slug(body.slug)
    learn_articles.discard(slug)
    accounts.log(admin["id"], "learn_draft_discarded", slug)
    try:
        return _detail(slug)
    except HTTPException:
        return {"slug": slug, "deleted": True}           # a new article that was never published is gone


@router.post("/restore")
def restore(body: RestoreIn, admin=Depends(admin_user)):
    slug = _slug(body.slug)
    _call(learn_articles.restore, slug, body.version_id, admin["id"])
    accounts.log(admin["id"], "learn_version_restored", f"{slug} #{body.version_id}")
    return _detail(slug)


@router.post("/preview")
def preview(body: PreviewIn, _=Depends(admin_user)):
    try:
        return {"html": seo_blocks.article_html(body.body, body.title)}
    except seo_blocks.BlockError as e:
        raise HTTPException(400, str(e))
