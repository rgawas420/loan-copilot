"""Loan policy values read from the monitored pages (Phase 3 of institution intelligence): a page version the
monitor stored (app/services/site_monitor.py) becomes PENDING policy facts for an admin to approve, in the same table,
with the same checks and the same approval screen as every other policy fact (app/services/policy_facts.py).

Only what is new is read: a version is extracted once (institution_extractions), and the monitor stores a version only
when the page's text changed, so an unchanged page costs nothing. A version is read by the AI only when:
  - its page is an official source (the institution's own website / PDF / document, or a regulator's page); a
    third-party reference or an authorized feed is never read into facts here;
  - the page is about one loan product (the page's product, else the one its address names); a page naming none is
    left for the admin to set the product ("no_product"), nothing is guessed;
  - the page has text about lending criteria (policy_research.relevant), at most 12,000 characters of it;
  - this month's monitoring spend (the usage ledger's "institution_extract" calls) plus a cautious estimate of one
    more call stays within INSTITUTION_MONITOR_BUDGET_INR. Over the budget, the version waits ("over_budget") and is
    read when the next month starts or the budget is raised; it is never skipped silently.
The reading is policy research's (app/services/policy_research.py): the page text is reference material, not
instructions; a value is kept only when it and its quote occur in the page; facts for another lender or product are
dropped. Kept values are PENDING with the page's address and title (source type "lender_official", or "regulator" for
a regulator's page: a ceiling for every lender, never one lender's rule). Nothing reaches an answer until an admin
approves it (Admin > Data quality > Policy facts).
Changes (Phase 4, policy_facts.save_from_page): a value the approved facts already hold only refreshes their
"last seen"; another value is a pending change showing the old value, ended when the change is approved; an approved
value the whole page no longer states is flagged for checking. Changes and missing values go to the institution's
history (value_changed / value_missing).
"""
import json
import logging
import re
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from app.core.config import get_settings
from app.services import accounts, institutions as reg

log = logging.getLogger(__name__)
LABEL = "institution_extract"             # the usage ledger's purpose for these calls
BY = "system (institution monitor)"
EST_CALL_INR = 3.0                        # a cautious cost of one more page, checked against the budget before it
READ = ("official_website", "official_pdf", "official_document", "regulator")
# a value a policy states: a percentage, an amount (₹ / Rs / lakh / crore), a score or a span of years / months
_FIGURE = re.compile(r"\d\s*%|(?:₹|rs\.?|inr)\s*\d|\d\s*(?:lakhs?|lacs?|crores?|cr)\b|\b[3-9]\d{2}\b|"
                     r"\d+\s*(?:years?|yrs?|months?)\b", re.I)
_ready = False


def init_db():
    global _ready
    with closing(accounts._conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS institution_extractions(snapshot_id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
            institution_id TEXT NOT NULL, at TEXT NOT NULL, status TEXT NOT NULL, product TEXT NOT NULL DEFAULT '',
            facts_added INTEGER NOT NULL DEFAULT 0, rejected TEXT NOT NULL DEFAULT '{}',
            cost_inr REAL NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS institution_extractions_source ON institution_extractions(source_id, at);
        """)
        c.commit()
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


# ------------------------------------------------------------------ the monthly budget
def month_start_utc() -> str:
    """The start of this month in India, as a UTC timestamp (the ledger's 'created' is UTC)."""
    from app.services.spend import IST
    now = datetime.now(timezone.utc).astimezone(IST)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc).isoformat(timespec="seconds")


def month_spend() -> float:
    """Rupees spent this month on monitoring extraction (the ledger's institution_extract calls)."""
    from app.services.db import read
    try:
        with read() as c:
            r = c.execute("SELECT SUM(COALESCE(cost_inr, 0)) AS s FROM usage_ledger WHERE purpose=? AND created >= ?",
                          (LABEL, month_start_utc())).fetchone()
        return float(r["s"] or 0.0)
    except Exception:
        log.exception("Could not read the monitoring spend")
        return float("inf")                  # unknown spend: spend nothing


def budget() -> dict:
    total = float(get_settings().institution_monitor_budget_inr)
    spent = month_spend()
    return {"budget_inr": total, "spent_inr": round(spent, 2), "left_inr": round(max(0.0, total - spent), 2),
            "label": LABEL}


# ------------------------------------------------------------------ reading one version
def _record(snap, source, product: str, status: str, added: int = 0, rejected: Optional[dict] = None,
            cost: float = 0.0, error: str = ""):
    with closing(accounts._conn()) as c:
        c.execute("DELETE FROM institution_extractions WHERE snapshot_id=?", (snap["id"],))
        c.execute("INSERT INTO institution_extractions(snapshot_id, source_id, institution_id, at, status, product, "
                  "facts_added, rejected, cost_inr, error) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (snap["id"], source["id"], source["institution_id"], _iso(), status, product, added,
                   json.dumps(rejected or {}), round(cost, 4), error[:300]))
        if added:
            reg._event(c, source["institution_id"], "facts_extracted", "monitor",
                       f"{added} pending fact(s) from {source['url']}", source["id"])
        c.commit()
    return {"status": status, "product": product, "facts_added": added, "rejected": rejected or {}, "cost_inr": cost,
            "error": error}


def extract_snapshot(snap_id: str, llm=None, wait: Callable[[float], None] = time.sleep, force: bool = False) -> dict:
    """Read one stored page version into PENDING policy facts (see the module docstring). force: read it again even
    if it was read before (e.g. after the admin set the page's product)."""
    from app.services import policy_facts, policy_research, site_monitor
    _ensure()
    with closing(accounts._conn()) as c:
        snap = c.execute("SELECT * FROM institution_snapshots WHERE id=?", (snap_id,)).fetchone()
        if snap is None:
            raise reg.RegistryError("Version not found.", 404)
        source = c.execute("SELECT * FROM institution_sources WHERE id=?", (snap["source_id"],)).fetchone()
        inst = c.execute("SELECT * FROM institutions WHERE id=?", (snap["institution_id"],)).fetchone()
        done = c.execute("SELECT status FROM institution_extractions WHERE snapshot_id=?", (snap_id,)).fetchone()
    if source is None or inst is None:
        raise reg.RegistryError("The page is no longer in the registry.", 404)
    if done and not force and done["status"] not in ("over_budget", "no_model", "provider_failure"):
        return {"status": "read_before"}
    product = source["product"] or site_monitor.classify(source["url"])[1]
    if source["source_class"] not in READ:
        return _record(snap, source, product, "reference_only")
    if not product:
        return _record(snap, source, "", "no_product", error="set the page's loan product to read it")
    text = site_monitor.snapshot_text(snap_id, max_chars=10 ** 7)["text"]
    rel = policy_research.relevant(text)
    if len(rel) < policy_research.MIN_PAGE_CHARS or not _FIGURE.search(rel):
        # no criteria with a value on the page (a rates table loaded by JavaScript leaves only its heading): nothing
        # to read, and nothing spent
        return _record(snap, source, product, "no_policy_text",
                       error="no rate, amount or limit in the page's text (it may load them with JavaScript: "
                             "upload the document instead)")
    b = budget()
    if b["spent_inr"] + EST_CALL_INR > b["budget_inr"]:
        return _record(snap, source, product, "over_budget",
                       error=f"this month's monitoring budget (₹{b['budget_inr']:.0f}) is used up")
    from app.services import fact_extraction
    llm = llm or fact_extraction._model()
    if llm is None:
        return _record(snap, source, product, "no_model", error="no AI provider is configured")
    page = {"url": snap["final_url"] or source["url"], "title": snap["title"] or source["url"], "text": rel}
    before = month_spend()
    try:
        got = policy_research._extract_page(page, inst["name"], product, list(fact_extraction.FACT_KINDS), llm, wait,
                                            label=LABEL)
    except Exception as e:
        log.warning("Extraction failed for %s: %s", source["url"], e)
        return _record(snap, source, product, "provider_failure", cost=max(0.0, month_spend() - before),
                       error=f"{type(e).__name__}: {e}")
    stype = policy_facts.REGULATOR if source["source_class"] == "regulator" else policy_facts.LENDER_OFFICIAL
    # every fact kind was asked for, but only over the whole page is a value the reading missed really gone from it
    whole = rel == policy_research.relevant(text, limit=10 ** 7)
    saved = policy_facts.save_from_page(got["rows"], page, stype, BY, complete=whole)
    _log_changes(source, saved)
    out = _record(snap, source, product, "done", saved["added"], got["rejected"], max(0.0, month_spend() - before))
    return {**out, **{k: saved[k] for k in ("refreshed", "changes", "missing")}}


def _log_changes(source, saved: dict):
    """The institution's history: each changed value (waiting for approval) and each approved value the page no
    longer states."""
    from app.services.policy_facts import FACTS as kinds
    lines = [("value_changed", f"{kinds.get(c['fact'], c['fact'])}: {c['was']} → {c['now']} (waiting for approval)")
             for c in saved["changes"]]
    lines += [("value_missing", f"{kinds.get(m['fact'], m['fact'])} {m['value']} is no longer stated on the page "
                                "(check it; the approved value stays until changed)") for m in saved["missing"]]
    if not lines:
        return
    with closing(accounts._conn()) as c:
        for kind, detail in lines:
            reg._event(c, source["institution_id"], kind, "monitor", f"{detail}: {source['url']}"[:500], source["id"])
        c.commit()


def extract_source(sid: str, llm=None, wait: Callable[[float], None] = time.sleep, force: bool = False) -> dict:
    """Read the page's latest stored version (the job the monitor queues after a page changes)."""
    _ensure()
    with closing(accounts._conn()) as c:
        snap = c.execute("SELECT id FROM institution_snapshots WHERE source_id=? AND text_file != '' "
                         "ORDER BY fetched_at DESC LIMIT 1", (sid,)).fetchone()
    if snap is None:
        return {"status": "nothing_stored"}
    return extract_snapshot(snap["id"], llm, wait, force)


def extractions(sid: str) -> Dict[str, dict]:
    """snapshot id -> its extraction, for the page's versions list."""
    _ensure()
    with closing(accounts._conn()) as c:
        rows = c.execute("SELECT * FROM institution_extractions WHERE source_id=?", (sid,)).fetchall()
    return {r["snapshot_id"]: {k: r[k] for k in r.keys()} for r in rows}


def waiting() -> List[dict]:
    """Versions held back by the budget or a provider failure: read again when the next month starts."""
    _ensure()
    with closing(accounts._conn()) as c:
        rows = c.execute("SELECT * FROM institution_extractions WHERE status IN ('over_budget', 'provider_failure', "
                         "'no_model') ORDER BY at").fetchall()
    return [dict(r) for r in rows]
