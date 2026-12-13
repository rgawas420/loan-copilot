"""Admin > SEO: list the public Marketplace pages and edit, publish and restore their search text
(app/services/seo_admin.py). Only pages in the build's seo-pages.json can be edited."""
from typing import List, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.services import accounts, marketplace_seo, seo_admin

router = APIRouter(prefix="/api/admin/seo")


class PathIn(BaseModel):
    path: str = Field(min_length=1, max_length=300)


class DraftIn(PathIn):
    title: str = Field(default="", max_length=400)
    description: str = Field(default="", max_length=800)
    h1: str = Field(default="", max_length=400)
    faq: List[List[str]] = Field(default_factory=list, max_length=60)
    faq_mode: Literal["append", "replace"] = "append"
    noindex: bool = False
    og_image: str = Field(default="", max_length=800)


class RestoreIn(PathIn):
    version_id: int


def _pages() -> List[dict]:
    from app import main      # the build folder lives there (tests point it at their own)
    pages = marketplace_seo.load_pages(main.REACT_DIST)
    if pages is None:
        raise HTTPException(409, "This build has no page list (frontend/dist/seo-pages.json). Run npm run build.")
    return pages


def _page(path: str) -> dict:
    page = next((p for p in _pages() if p["path"] == path), None)
    if page is None:
        raise HTTPException(404, "Not a public Marketplace page.")
    return page


def _call(fn, *args):
    try:
        return fn(*args)
    except seo_admin.SeoError as e:
        raise HTTPException(e.code, str(e))


def _detail(path: str) -> dict:
    page = _page(path)
    st = seo_admin.state(path)
    live = seo_admin.merged(page, st["published"])
    others = [seo_admin.merged(p, seo_admin.published(p["path"])) for p in _pages()]
    preview = seo_admin.merged(page, st["draft"]) if st["draft"] is not None else live
    return {"page": {k: page.get(k) for k in ("path", "title", "description", "h1", "faq", "words")},
            **st, "live": live, "warnings": seo_admin.warnings(preview, others),
            "versions": seo_admin.versions(path)}


@router.get("/pages")
def pages(_=Depends(admin_user)):
    return {"pages": seo_admin.page_list(_pages()),
            "limits": {"title": list(seo_admin.TITLE_RANGE), "description": list(seo_admin.DESCRIPTION_RANGE)}}


@router.get("/page")
def page(path: str, _=Depends(admin_user)):
    return _detail(path)


@router.put("/draft")
def save_draft(body: DraftIn, admin=Depends(admin_user)):
    _page(body.path)
    _call(seo_admin.save_draft, body.path, body.model_dump(exclude={"path"}), admin["id"])
    accounts.log(admin["id"], "seo_draft_saved", body.path)
    return _detail(body.path)


@router.post("/publish")
def publish(body: PathIn, admin=Depends(admin_user)):
    _page(body.path)
    _call(seo_admin.publish, body.path, admin["id"])
    accounts.log(admin["id"], "seo_published", body.path)
    return _detail(body.path)


@router.post("/discard")
def discard(body: PathIn, admin=Depends(admin_user)):
    _page(body.path)
    seo_admin.discard(body.path)
    accounts.log(admin["id"], "seo_draft_discarded", body.path)
    return _detail(body.path)


@router.post("/reset")
def reset(body: PathIn, admin=Depends(admin_user)):
    _page(body.path)
    _call(seo_admin.reset, body.path, admin["id"])
    accounts.log(admin["id"], "seo_reset", body.path)
    return _detail(body.path)


@router.post("/restore")
def restore(body: RestoreIn, admin=Depends(admin_user)):
    _page(body.path)
    _call(seo_admin.restore, body.path, body.version_id, admin["id"])
    accounts.log(admin["id"], "seo_version_restored", f"{body.path} #{body.version_id}")
    return _detail(body.path)

