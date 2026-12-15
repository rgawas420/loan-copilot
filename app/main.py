import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from urllib.parse import urlsplit

from app.api.accounts import router as accounts_router
from app.api.billing import router as billing_router
from app.api.byok import router as byok_router
from app.api.doc_chat import router as doc_chat_router
from app.api.chat_admin import router as chat_admin_router
from app.api.ads import router as ads_router
from app.api.ai_rules import router as ai_rules_router
from app.api.report_patterns import router as report_patterns_router
from app.api.kb_admin import router as kb_admin_router
from app.api.rag_admin import router as rag_admin_router
from app.api.routes import router
from app.api.support import router as support_router
from app.api.answer_quality import router as answer_quality_router
from app.api.institutions import router as institutions_router
from app.api.voice import router as voice_router
from app.api.multilingual import router as multilingual_router
from app.api.tools import admin_router as knowledge_admin_router
from app.api.lender_lists import router as lender_lists_router
from app.api.screening_admin import router as lender_rules_router
from app.api.tools import router as tools_router
from app.api.tools_admin import router as tools_admin_router
from app.api.banker import router as banker_router
from app.api.banker_admin import router as banker_admin_router
from app.api.banker_admin import updates_router as banker_updates_router
from app.api.partner_admin import router as partner_admin_router
from app.api.partner import router as partner_router
from app.api.cibil import admin_router as cibil_admin_router
from app.api.cibil import router as cibil_router
from app.core.config import BASE_DIR, get_settings
from app.core.logging import setup_logging
from app.intelligence import rule_store
from app.services import (accounts, ads, answer_log, billing, commercial, doc_checklist, feedback, invoices, loan_cases,
                          rag_debug, recommendations, spend, support, teams, usage)
from app.services import learn_articles, marketplace_seo, seo_admin
from app.services.audit import init_db

setup_logging()
init_db()
accounts.init_db()
billing.init_db()
teams.init_db()                       # organisations, seats, allowance adjustments
invoices.init_db()                    # GST invoices and credit notes
commercial.init_db()
doc_checklist.init_db()
from app.services import fact_programs  # noqa: E402  (lender rules from approved facts)
fact_programs.rebuild_quietly()
usage.init_db()
spend.init_db()                       # the monthly AI budget (after usage: it adds columns to ai_requests)
rag_debug.init_db()
feedback.init_db()
ads.init_db()
seo_admin.init_db()                   # Admin > SEO edits to the public Marketplace pages
learn_articles.init_db()              # Admin > Learn articles
from app.services import traffic  # noqa: E402
traffic.init_db()                     # Admin > Traffic: page views and the Google Analytics ID
from app.services import enquiries  # noqa: E402
enquiries.init_db()                   # Loan Health enquiries (Admin > Enquiries)
from app.services import leads  # noqa: E402
leads.init_db()                       # Leads CRM: General Users' loan requests (LEADS_CRM)
recommendations.init_db()
loan_cases.init_db()                  # New Chat loan case memory
from app.services import chat_settings  # noqa: E402
chat_settings.init_db()               # Admin > New Chat settings (the table only: values apply on the first answer)
from app.services import voice_prefs  # noqa: E402
voice_prefs.init_db()                 # each account's voice settings (VOICE_V2_PLAN.md stage 2)
from app.services import voice_history  # noqa: E402
voice_history.init_db()               # which chats were held by voice (stage 5)
from app.services import voice_admin  # noqa: E402
voice_admin.init_db()                 # Admin > Voice settings and the voice audit (stage 6; values apply on first use)
from app.services import question_templates  # noqa: E402
question_templates.init_db()          # customer input templates (9PAISA.pdf); seeds version 1 once
from app.services import case_documents  # noqa: E402
case_documents.init_db()              # loan case documents admins verify
case_documents.sweep()                # past their retention
from app.services import multilingual  # noqa: E402
multilingual.init_db()                # the account's language preference and each chat's language
from app.services import institutions  # noqa: E402
institutions.init_db()                # the financial institution registry (Admin > Institutions)
from app.services import site_monitor  # noqa: E402
site_monitor.init_db()                # its page versions, jobs and found pages
from app.services import page_extraction  # noqa: E402
page_extraction.init_db()             # what was read from each page version
from app.services import official_kb  # noqa: E402
official_kb.init_db()                 # official pages added to the knowledge base
support.init_db()                     # Help & Support conversations (after accounts and teams: it joins their tables)
from app.services import knowledge  # noqa: E402
knowledge.init_db()                   # Knowledge Series lessons; the starter drafts are added once
from app.services import lender_lists  # noqa: E402
from app.services import screening  # noqa: E402
lender_lists.init_db()                # lenders' company and PIN lists (Tools > Company Category Check, PIN Code List)
screening.init_db()                   # lender screening rules and lists (LENDER_RULES)
from app.services import cibil_check  # noqa: E402
from app.services import tool_settings  # noqa: E402
tool_settings.init_db()               # Admin > Tools settings (the table only; values are read per request)
from app.services import banker_applications  # noqa: E402
banker_applications.init_db()         # Banking Partner applications (BANKING_PARTNER)
from app.services import partner_review  # noqa: E402
partner_review.init_db()              # Channel Partner applicants' details (PARTNER_APPROVAL)
from app.services import otp_auth  # noqa: E402
otp_auth.init_db()                    # sign-up proofs that an email / mobile was checked (OTP_AUTH)
otp_auth.sweep()
from app.services import verification  # noqa: E402
verification.init_db()                # verification codes (hashed) for the banker's mobile and email
from app.services import banker_portal  # noqa: E402
banker_portal.init_db()               # approved bankers' newer policies, waiting for an admin (stage 5)
verification.sweep()                  # codes older than 2 days (only the last hour matters for the limits)
cibil_check.init_db()                 # Tools > CIBIL Check pulls (TOOL_CIBIL; personal data encrypted at rest)
answer_log.init_db()                  # answer monitoring (off until an admin approves the partner notice)
from app.services import knowledge_gaps  # noqa: E402
knowledge_gaps.init_db()              # knowledge gap records (KNOWLEDGE_GAPS; hits purged with the answer log)
from app.services import byok  # noqa: E402  (own API keys: refuses to start in production without a master key)
byok.init_db()
rule_store.init_db()                  # admin AI rules (app/intelligence)
byok.check_startup()
# after every table exists: a rejected banker's account is deleted with everything it holds (accounts.delete_user)
banker_applications.sweep()           # rejected Banking Partner applications and old drafts past BANKER_RETENTION_DAYS
partner_review.sweep()                # rejected Channel Partner applicants past PARTNER_RETENTION_DAYS (decision D11)
log = logging.getLogger(__name__)


def _warmup():
    """Load the embedding model and build the KB in the background so the first search is not slow.
    With Pinecone or the local index file, also sync the Urban Money folder (new / changed / deleted files, and
    any file whose vectors are missing from the local file); the in-memory store loads that folder while it is built."""
    try:
        from app.services import aliases
        aliases.load()                                     # admin-added bank / product / city names
    except Exception:
        log.exception("Could not load name aliases")
    try:
        from app.services import attachments
        attachments.ensure_sweeper()                       # deletes expired chat uploads, now and hourly
    except Exception:
        log.exception("Could not start the attachment cleanup")
    try:
        support.ensure_sweeper()                           # unsent support uploads, and files past their retention
    except Exception:
        log.exception("Could not start the support file cleanup")
    try:
        answer_log.ensure_sweeper()                        # monitored answers past their retention period
    except Exception:
        log.exception("Could not start the answer log purge")
    try:
        cibil_check.ensure_sweeper()                       # CIBIL reports past their retention period (30 days)
    except Exception:
        log.exception("Could not start the CIBIL Check purge")
    if get_settings().doc_chat_enabled:
        try:
            from app.services import doc_chat_store
            doc_chat_store.ensure_sweeper()                # expired Document Chat sessions, now and periodically
            from app.services import doc_chat_process
            doc_chat_process.start()                       # files a restart left waiting to be read
        except Exception:
            log.exception("Could not start the Document Chat cleanup")
    try:
        from app.rag.vectorstore import get_vectorstore, is_persistent
        get_vectorstore()
        from app.rag import rerank
        rerank.warmup()                                    # before the sync, which can take minutes
        report = None
        if is_persistent() and get_settings().kb_sync_on_startup:
            from app.services import knowledge_base
            report = knowledge_base.sync()
        log.info("Knowledge base ready")
        from app.services import kb_admin, kb_staging
        if kb_staging.open_ids():                          # uploads whose check was cut short by a restart
            kb_admin.enqueue("stage", kb_staging.open_ids())
        # Golden tests: re-run when the configuration (models, prompt, reranker, chunking...) or documents changed.
        if report and (report.get("indexed") or report.get("removed")):
            rag_debug.autorun_after_documents_changed(report)
        else:
            rag_debug.autorun_if_config_changed()
    except Exception:
        log.exception("Warm-up failed; the KB will load on first use")


@asynccontextmanager
async def lifespan(_app):
    import anyio.to_thread
    anyio.to_thread.current_default_thread_limiter().total_tokens = get_settings().threadpool_size
    ready = threading.Event()
    def warmup_ready():
        try:
            _warmup()
        finally:
            ready.set()
    if get_settings().warmup:
        threading.Thread(target=warmup_ready, daemon=True).start()
    else:
        ready.set()
    if get_settings().app_env != "test":      # institution page monitor: queued scans; scheduled only if switched on
        from app.services import site_monitor
        site_monitor.start_worker()
        from app.services import leads
        leads.ensure_reminders()          # Leads CRM: each morning's follow-ups due and overdue (LEADS_CRM)
        try:
            leads.backfill_enquiries()    # enquiries sent before LEADS_CRM was on, onto leads (once each)
        except Exception:
            log.exception("Enquiries into Leads failed")
    drive_stop = None
    if get_settings().drive_sync_enabled:
        from app.services.drive_sync import start_worker
        drive_stop = start_worker(ready)
    try:
        yield
    finally:
        if drive_stop is not None:
            drive_stop.set()


app = FastAPI(title="9paisa Loan Copilot", lifespan=lifespan)
from app.core.csrf import OriginCheck  # noqa: E402
app.add_middleware(OriginCheck)          # cross-site API writes are refused (AUTH_ROLES_AUDIT.md stage 3)


@app.exception_handler(spend.SpendCapReached)
async def _ai_budget_reached(request: Request, e: spend.SpendCapReached):
    """The month's AI budget stopped a model call in a request that is not streamed: say so, as the admission does."""
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": {"code": e.code, "message": str(e)}}, status_code=503)


app.include_router(router)
app.include_router(accounts_router)
from app.api.traffic import router as traffic_router  # noqa: E402
app.include_router(traffic_router)                  # Admin > Traffic and the page-view beacon
from app.api.enquiries import router as enquiries_router  # noqa: E402
app.include_router(enquiries_router)                # Loan Health enquiry form and Admin > Enquiries
from app.api.leads import router as leads_router  # noqa: E402
app.include_router(leads_router)                    # Leads CRM: "Yes, contact me" (LEADS_CRM)
app.include_router(billing_router)
app.include_router(kb_admin_router)
app.include_router(rag_admin_router)
from app.api.qtemplates_admin import router as qtemplates_admin_router  # noqa: E402
app.include_router(qtemplates_admin_router)        # Admin > Customer input templates
from app.api.qtemplates_form import router as qtemplates_form_router  # noqa: E402
app.include_router(qtemplates_form_router)         # New Chat: "Fill the form"
from app.api.case_documents_api import router as case_documents_router  # noqa: E402
app.include_router(case_documents_router)          # a case's documents: upload, admin verification
app.include_router(ads_router)
app.include_router(byok_router)
app.include_router(doc_chat_router)
app.include_router(chat_admin_router)                 # Admin > New Chat settings and metrics
from app.api.voice_admin import router as voice_admin_router  # noqa: E402
app.include_router(voice_admin_router)                # Admin > AI Intelligence > Voice (VOICE_V2_PLAN.md stage 6)
app.include_router(support_router)
app.include_router(answer_quality_router)
app.include_router(institutions_router)
app.include_router(ai_rules_router)
app.include_router(report_patterns_router)
app.include_router(voice_router)                      # 404 on every route unless VOICE_ASSISTANT=on (app/api/voice.py)
app.include_router(multilingual_router)               # the account's language and the chat's (MULTILINGUAL)
app.include_router(cibil_router)                      # Tools > CIBIL Check (before the Tools router; 404 unless TOOL_CIBIL)
app.include_router(cibil_admin_router)                # Admin > CIBIL checks
app.include_router(tools_router)                      # Tools page and calculators (404 unless TOOLS_PAGE=on)
app.include_router(tools_admin_router)                # Admin > Tools: switches, FOIR default, who sees each tool
app.include_router(knowledge_admin_router)            # Admin > Knowledge Series (404 unless TOOL_KNOWLEDGE is admin / on)
app.include_router(lender_lists_router)               # Admin > Lender lists (404 unless TOOL_COMPANY_CATEGORY or TOOL_PINCODE is admin / on)
app.include_router(lender_rules_router)               # Admin > Lender rules (404 unless LENDER_RULES is shadow / admin / on)
app.include_router(banker_router)                     # Banking Partner registration (404 unless BANKING_PARTNER is admin / on)
app.include_router(banker_admin_router)               # Admin > Banking Partners: the review queue and decisions
app.include_router(partner_admin_router)              # Admin > Channel Partners: the applicants and decisions
app.include_router(partner_router)                    # a Channel Partner applicant's status page; an account's mobile
from app.api.otp import router as otp_router  # noqa: E402
app.include_router(otp_router)                        # OTP sign-up proofs and OTP sign-in (OTP_AUTH)
app.include_router(banker_updates_router)             # ... and approved bankers' newer policies (stage 5)
from app.api.kg_admin import router as kg_admin_router  # noqa: E402
app.include_router(kg_admin_router)                   # Admin > Knowledge gaps: verification requests (404 unless KNOWLEDGE_GAPS)
from app.api.seo_admin import router as seo_admin_router  # noqa: E402
app.include_router(seo_admin_router)                  # Admin > SEO (SEO_ADMIN_PROMPT.md)
from app.api.learn_admin import router as learn_admin_router  # noqa: E402
app.include_router(learn_admin_router)                # Admin > Learn articles (stage 3)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# React app (frontend/, built with `npm run build`) is served at / when its build exists.
# The original HTML/JS page stays available at /classic and is the fallback when there is no build.
REACT_DIST = BASE_DIR / "frontend" / "dist"
if (REACT_DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=REACT_DIST / "assets"), name="react-assets")
if (REACT_DIST / "icons").is_dir():
    app.mount("/icons", StaticFiles(directory=REACT_DIST / "icons"), name="react-icons")

# Progressive web app files (frontend/public, copied into the build). The service worker must be served from the
# root to control the whole app, and never from a stale HTTP cache, or a deploy would not reach installed apps.
NO_CACHE = {"Cache-Control": "no-cache"}
PWA_FILES = {"sw.js": "text/javascript", "manifest.webmanifest": "application/manifest+json",
             "offline.html": "text/html", "favicon.ico": "image/x-icon"}


@app.get("/classic")
def classic(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/sign-in", include_in_schema=False)
@app.get("/copilot", include_in_schema=False)
def index(request: Request, page: str = ""):
    if (REACT_DIST / "index.html").exists():
        return FileResponse(REACT_DIST / "index.html", headers=NO_CACHE)     # always the current build's assets
    return templates.TemplateResponse(request, "index.html")


def _article_for(path: str):
    """(is a Learn page, the published Admin > Learn article at this path or None)."""
    learn = path == learn_articles.LEARN or path.startswith(learn_articles.LEARN + "/")
    rest = path[len(learn_articles.LEARN) + 1:]
    return learn, (learn_articles.published(rest) if learn and rest and "/" not in rest else None)


def marketplace_meta(path: str):
    """(the page's metadata or None, whether the build has a page list). Also Admin > Learn articles' pages."""
    meta, listed = marketplace_seo.page_for(REACT_DIST, path)
    article = _article_for(path)[1]
    return (learn_articles.page_meta(article) if article else meta), listed


def marketplace_html(path: str, origin: str) -> str:
    """The HTML sent for a Marketplace page: index.html with its head tags, JSON-LD, embedded edits and the
    pre-rendered page with every published edit (the route below; Admin > SEO > Health reads the same)."""
    meta = marketplace_meta(path)[0]
    learn, article = _article_for(path)
    rest = path[len(learn_articles.LEARN) + 1:]
    overrides = seo_admin.published(path) if meta else None
    prerendered = marketplace_seo.prerendered_html(REACT_DIST, path) if meta else None
    if article:
        prerendered = learn_articles.article_page(marketplace_seo.prerendered_html(REACT_DIST, learn_articles.LEARN), article,
                                                  REACT_DIST)
    elif path == learn_articles.LEARN:
        prerendered = learn_articles.hub_page(prerendered, REACT_DIST)
    elif learn and rest:
        prerendered = learn_articles.code_article_page(prerendered, rest, REACT_DIST)
    return marketplace_seo.render((REACT_DIST / "index.html").read_text(encoding="utf-8"), meta, origin + path,
                                  origin=origin, overrides=overrides, prerendered=prerendered,
                                  extra_ld=[learn_articles.structured(article, origin)] if article else None,
                                  embeds={"mp-learn": learn_articles.payload(article["slug"] if article else None)}
                                  if learn and meta else None, site_settings=seo_admin.settings())


@app.get("/")
@app.get("/marketplace/{page:path}", include_in_schema=False)
def marketplace_page(request: Request, page: str = ""):
    """The public Marketplace: the same app, with this page's own title, description and canonical link in the HTML
    (see app/services/marketplace_seo.py). A /marketplace path that is not a page answers 404."""
    if not (REACT_DIST / "index.html").exists():
        return templates.TemplateResponse(request, "index.html")
    path = request.url.path.rstrip("/") or "/"
    meta, listed = marketplace_meta(path)
    if not listed:
        return FileResponse(REACT_DIST / "index.html", headers=NO_CACHE)     # a build without seo-pages.json
    settings = get_settings()
    base = (settings.public_base_url or "").strip().rstrip("/")
    if settings.seo_canonical_redirect and base and path != "/" and meta \
            and urlsplit(base).netloc.lower() != (request.headers.get("host") or "").lower():
        # One address per page for search engines. Never "/": partners open the signed-in app there on the old host.
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(base + path + query, status_code=301)
    origin = marketplace_seo.site_origin(settings.public_base_url, str(request.base_url))
    return HTMLResponse(marketplace_html(path, origin), status_code=200 if meta else 404, headers=NO_CACHE)


def public_paths() -> list:
    """Every public Marketplace path: the build's pages and new Admin > Learn articles."""
    pages = marketplace_seo.load_pages(REACT_DIST) or []
    listed = {p["path"] for p in pages}
    return [p["path"] for p in pages] + [learn_articles.path_of(slug) for slug in learn_articles.published_all()
                                         if learn_articles.path_of(slug) not in listed]


def last_published() -> dict:
    """{path: ISO time} of each page's last published change (Admin > SEO edits, Learn articles)."""
    dates = dict(seo_admin.published_dates())
    for slug, article in learn_articles.published_all().items():
        path = learn_articles.path_of(slug)
        dates[path] = max(filter(None, [dates.get(path), article.get("updated")]))
    return dates


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    if marketplace_seo.load_pages(REACT_DIST) is None:
        raise HTTPException(404)
    origin = marketplace_seo.site_origin(get_settings().public_base_url, "")
    if not origin:
        raise HTTPException(404, "Set PUBLIC_BASE_URL to publish a sitemap.")
    # left out: pages hidden from search, and pages whose canonical points to another address (only the canonical
    # address belongs in a sitemap)
    hosts = seo_admin.site_hosts()
    hidden = frozenset(p for p, o in seo_admin.published_all().items() if o.get("noindex")
                       or (o.get("canonical") and seo_admin.canonical_path(o["canonical"], hosts) != p))
    pages = [{"path": p} for p in public_paths()]
    return Response(marketplace_seo.sitemap_xml(pages, origin, hidden, last_published()), media_type="application/xml")


@app.get("/robots.txt", include_in_schema=False)
def robots(request: Request):
    origin = marketplace_seo.site_origin(get_settings().public_base_url, str(request.base_url))
    has_sitemap = bool((get_settings().public_base_url or "").strip()) and marketplace_seo.load_pages(REACT_DIST) is not None
    return PlainTextResponse(marketplace_seo.robots_txt(origin, has_sitemap))


# Last: a catch-all path segment must not shadow the routes above (/classic, /docs, ...).
@app.get("/{name}", include_in_schema=False)
def pwa_file(name: str):
    path = REACT_DIST / name
    if name not in PWA_FILES or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type=PWA_FILES[name], headers=NO_CACHE if name != "favicon.ico" else None)
