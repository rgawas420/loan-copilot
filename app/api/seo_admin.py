"""Admin > SEO: list the public Marketplace pages and edit, publish and restore their search text
(app/services/seo_admin.py). Only pages in the build's seo-pages.json can be edited."""
from typing import Dict, List, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.services import accounts, marketplace_seo, seo_admin, seo_blocks, seo_health

router = APIRouter(prefix="/api/admin/seo")


class PathIn(BaseModel):
    path: str = Field(min_length=1, max_length=300)


class BlockIn(BaseModel):
    title: str = Field(default="", max_length=400)
    text: str = Field(default="", max_length=seo_blocks.MAX_TEXT + 1)


class PreviewIn(BlockIn):
    pass


class DraftIn(PathIn):
    title: str = Field(default="", max_length=400)
    description: str = Field(default="", max_length=800)
    h1: str = Field(default="", max_length=400)
    faq: List[List[str]] = Field(default_factory=list, max_length=60)
    faq_mode: Literal["append", "replace"] = "append"
    noindex: bool = False
    og_image: str = Field(default="", max_length=800)
    canonical: str = Field(default="", max_length=800)
    blocks: Dict[str, BlockIn] = Field(default_factory=dict)
    texts: Dict[str, str] = Field(default_factory=dict)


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


def _sections(page: dict) -> dict:
    """The page's editable sections and intro, with the code's text the editor starts from."""
    from app import main
    body = marketplace_seo.prerendered_html(main.REACT_DIST, page["path"]) or ""
    found = seo_blocks.find_blocks(body)
    sections = []
    for name, label in page.get("blocks") or []:
        title, text = seo_blocks.to_text(found.get(name, ""))
        sections.append({"name": name, "label": label, "title": title, "text": text})
    return {"sections": sections, "intro": seo_blocks.find_intro(body) if page.get("intro") else None}


def _check_parts(page: dict, body: DraftIn):
    names = {name for name, _ in page.get("blocks") or []}
    unknown = [name for name in body.blocks if name not in names]
    if unknown:
        raise HTTPException(400, f"This page has no editable section \"{unknown[0]}\".")
    if any(key != "intro" for key in body.texts) or (body.texts.get("intro") and not page.get("intro")):
        raise HTTPException(400, "This page has no intro paragraph to edit.")


def _detail(path: str) -> dict:
    page = _page(path)
    st = seo_admin.state(path)
    live = seo_admin.merged(page, st["published"])
    others = [seo_admin.merged(p, seo_admin.published(p["path"])) for p in _pages()]
    preview = seo_admin.merged(page, st["draft"]) if st["draft"] is not None else live
    return {"page": {k: page.get(k) for k in ("path", "title", "description", "h1", "faq", "words")},
            **st, "live": live, "warnings": seo_admin.warnings(preview, others),
            "versions": seo_admin.versions(path), **_sections(page)}


@router.get("/pages")
def pages(_=Depends(admin_user)):
    return {"pages": seo_admin.page_list(_pages()),
            "limits": {"title": list(seo_admin.TITLE_RANGE), "description": list(seo_admin.DESCRIPTION_RANGE)}}


@router.get("/page")
def page(path: str, _=Depends(admin_user)):
    return _detail(path)


@router.put("/draft")
def save_draft(body: DraftIn, admin=Depends(admin_user)):
    _check_parts(_page(body.path), body)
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



@router.post("/preview")
def preview(body: PreviewIn, _=Depends(admin_user)):
    """A section's HTML as the page will show it (nothing is saved)."""
    try:
        return {"html": seo_blocks.to_html(body.title, body.text)}
    except seo_blocks.BlockError as e:
        raise HTTPException(400, str(e))


# ------------------------------------------------------------------ stage 5: health and site settings
class SettingsIn(BaseModel):
    google_verification: str = Field(default="", max_length=400)
    bing_verification: str = Field(default="", max_length=400)
    default_og_image: str = Field(default="", max_length=800)
    twitter_card: Literal["summary_large_image", "summary"] = "summary_large_image"
    twitter_site: str = Field(default="", max_length=40)


@router.get("/health")
def health(_=Depends(admin_user)):
    """The health report, read from the HTML each public page is served with."""
    from datetime import datetime, timezone
    from app import main
    _pages()                                             # 409 for a build without a page list
    origin = marketplace_seo.site_origin(main.get_settings().public_base_url, "https://9paisa.com")
    built = (main.REACT_DIST / "seo-pages.json").stat().st_mtime
    result = seo_health.report(main.public_paths(), lambda path: main.marketplace_html(path, origin), main.last_published(),
                               datetime.fromtimestamp(built, timezone.utc).isoformat(timespec="seconds"), origin=origin)
    in_seo = {p["path"] for p in _pages()}              # editable here; other pages are Admin > Learn articles
    for check in result["checks"]:
        for item in check["items"]:
            item["editable"] = item["path"] in in_seo
    # site-wide facts for the Best practices tab
    cfg, site = main.get_settings(), seo_admin.settings()
    result["site"] = {"sitemap": bool((cfg.public_base_url or "").strip()), "public_base_url": cfg.public_base_url or "",
                      "canonical_redirect": bool(cfg.seo_canonical_redirect), "https": origin.startswith("https://"),
                      "google_verification": bool(site.get("google_verification")),
                      "bing_verification": bool(site.get("bing_verification")),
                      "default_og_image": bool(site.get("default_og_image"))}
    return result


@router.get("/settings")
def get_settings_(_=Depends(admin_user)):
    return seo_admin.settings()


@router.put("/settings")
def put_settings(body: SettingsIn, admin=Depends(admin_user)):
    try:
        saved = seo_admin.save_settings(body.model_dump(), admin["id"])
    except seo_admin.SeoError as e:
        raise HTTPException(e.code, str(e))
    accounts.log(admin["id"], "seo_settings_saved", ", ".join(k for k, v in saved.items() if v and k != "twitter_card") or "cleared")
    return saved
