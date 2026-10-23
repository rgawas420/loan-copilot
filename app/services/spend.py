"""The monthly hard budget on what the app spends on AI providers (Admin > Billing & usage > Settings).

What counts: every LLM call on the app's own API keys, whatever made it and whichever provider answered: partners'
answers, the follow-up rewrites, search wordings and checks around them, a fallback provider's answer, a call the
app retried, uploads read in the background (statement labels, financials, OCR second readings), fact extraction,
golden tests and the admin bench. A partner's own API key (BYOK) is their money and does not count. The cost is the
ledger's (provider tokens x the admin's model prices, USD) at the admin's USD to INR rate when recorded; a model
with no price is charged at the highest price on the list, so an unpriced model never makes spend look free.

Two locks, both in the database, so any number of web processes and workers share one budget:

  admission   usage.reserve() reserves the request's worst-case cost (its tokens at the highest price of the app's
              configured models) in the same transaction as the plan's quota, under the database's write lock:
              spent this month + still reserved + this estimate must stay within the budget, else the request is
              refused with "ai_budget_reached" before any model is called.
  every call  guard() runs before each model call (a LangChain callback on every app model). A call inside an
              admitted request may use its own reservation; any other call (background work, golden tests) starts
              only while spent + reserved is under the budget. Over it: SpendCapReached, never a fallback provider.

Spend is counted per calendar month in India time (IST): a new month starts at zero. The month's figure is kept in
spend_months, updated in the same transaction as each ledger row. Alerts at the admin's thresholds (70% and 90% by
default) are recorded once per month in spend_alerts, logged, shown in the admin console and, when
SPEND_ALERT_WEBHOOK_URL is set, posted there.

Limits of a hard cap: a call already running when the budget is reached is let finish (a stream is not cut off), so
the month can end slightly over by what the calls in flight at that moment cost. A provider's own internal retry of
a failed request (a 429 or a timeout inside its SDK) is one call to the app; providers do not bill a failed request."""
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from app.core.config import get_settings

log = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
SCHEMA = """
CREATE TABLE IF NOT EXISTS spend_months(month TEXT PRIMARY KEY, cost_inr REAL NOT NULL DEFAULT 0,
    calls INTEGER NOT NULL DEFAULT 0, updated TEXT);
CREATE TABLE IF NOT EXISTS spend_alerts(month TEXT NOT NULL, threshold INTEGER NOT NULL, at TEXT NOT NULL,
    spent_inr REAL NOT NULL, budget_inr REAL NOT NULL, PRIMARY KEY(month, threshold));
"""


class SpendCapReached(RuntimeError):
    """The month's AI budget is used up: no model is called. str() is the message shown to the user."""

    code = "ai_budget_reached"

    def __init__(self, message: Optional[str] = None):
        super().__init__(message or user_message())


def month(t: Optional[datetime] = None) -> str:
    return (t or datetime.now(timezone.utc)).astimezone(IST).strftime("%Y-%m")


def _next_month_label() -> str:
    t = datetime.now(timezone.utc).astimezone(IST)
    first = (t.replace(day=1) + timedelta(days=32)).replace(day=1)
    return f"{first:%d %b %Y}"


def user_message() -> str:
    return ("The AI service has reached this month's spending limit, so this answer could not be written. It is "
            f"available again from {_next_month_label()}, or sooner if an admin raises the limit.")


def config(c=None) -> dict:
    from app.services import billing
    cfg = billing.get_settings_all(c)
    return {"enabled": bool(cfg.get("llm_budget_enabled", True)), "budget_inr": float(cfg.get("llm_budget_monthly_inr") or 0),
            "alerts": sorted(int(x) for x in cfg.get("llm_budget_alerts") or []), "usd_to_inr": float(cfg["usd_to_inr"])}


def init_db():
    from app.services.db import read
    with read() as c:
        c.executescript(SCHEMA)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(ai_requests)")}
        for col in ("reserved_inr", "actual_inr"):
            if col not in cols:
                c.execute(f"ALTER TABLE ai_requests ADD COLUMN {col} REAL NOT NULL DEFAULT 0")


# ------------------------------------------------------------------ figures
def spent(c, m: Optional[str] = None) -> float:
    r = c.execute("SELECT cost_inr FROM spend_months WHERE month=?", (m or month(),)).fetchone()
    return float(r[0]) if r else 0.0


def held(c) -> float:
    """Rupees still reserved by open requests (reserved minus what their calls have recorded)."""
    return float(c.execute("SELECT COALESCE(SUM(CASE WHEN reserved_inr > actual_inr THEN reserved_inr - actual_inr "
                           "ELSE 0 END), 0) FROM ai_requests WHERE status='reserved'").fetchone()[0])


def _app_models() -> List[str]:
    """The models the app's own keys can call: answers, fast tasks, the fallback provider, images, the judge."""
    from app.rag import llm
    s = get_settings()
    names = {llm.model_for(k, p) for k in ("fast", "smart", "rag") for p in filter(None, (llm.provider(), llm.fallback_provider()))}
    names |= {s.vision_model, s.ocr_second_reader_model or "", llm.judge_model()}
    return [n for n in names if n]


def worst_price(c) -> tuple:
    """(input, output) USD per 1M tokens: the highest of the app's configured models that have a price, else the
    highest on the list (the reservation is a ceiling, never an average)."""
    rows = c.execute("SELECT model, input_per_1m, output_per_1m FROM model_prices WHERE effective_to IS NULL").fetchall()
    mine = [r for r in rows if r["model"] in set(_app_models())] or rows
    if not mine:
        return 0.0, 0.0
    return max(r["input_per_1m"] for r in mine), max(r["output_per_1m"] for r in mine)


def estimate_inr(c, input_tokens: int, output_tokens: int) -> float:
    i, o = worst_price(c)
    return (input_tokens * i + output_tokens * o) / 1_000_000 * config(c)["usd_to_inr"]


def unpriced_cost_usd(c, input_tokens: int, output_tokens: int) -> float:
    """A call on a model with no price: charged at the highest price on the list."""
    rows = c.execute("SELECT MAX(input_per_1m), MAX(output_per_1m) FROM model_prices").fetchone()
    i, o = (rows[0] or 0.0), (rows[1] or 0.0)
    return (input_tokens * i + output_tokens * o) / 1_000_000


# ------------------------------------------------------------------ admission (inside usage.reserve's transaction)
def admit(c, estimate: float) -> float:
    """Check the request's worst-case cost against the month's budget (the caller holds the write lock). Returns
    the rupees to reserve; raises usage.QuotaError when they do not fit."""
    cfg = config(c)
    if not cfg["enabled"] or cfg["budget_inr"] <= 0:
        return 0.0
    used, out = spent(c), held(c)
    if used + out + estimate > cfg["budget_inr"]:
        from app.services.usage import QuotaError
        log.warning("AI budget: request refused (spent %.0f + reserved %.0f + this %.0f > budget %.0f INR)",
                    used, out, estimate, cfg["budget_inr"])
        raise QuotaError(503, SpendCapReached.code, user_message(), budget_inr=cfg["budget_inr"],
                         resets=_next_month_label())
    return estimate


# ------------------------------------------------------------------ recording (inside usage.record's transaction)
def add(c, cost_inr: float, request_id: Optional[str]) -> List[dict]:
    """Count one call's cost; returns the alerts it set off (thresholds crossed for the first time this month)."""
    m, t = month(), datetime.now(timezone.utc).isoformat(timespec="seconds")
    before = spent(c, m)
    c.execute("INSERT INTO spend_months(month, cost_inr, calls, updated) VALUES (?,?,1,?) ON CONFLICT(month) DO UPDATE "
              "SET cost_inr=spend_months.cost_inr+excluded.cost_inr, calls=spend_months.calls+1, updated=excluded.updated",
              (m, cost_inr, t))
    if request_id:
        c.execute("UPDATE ai_requests SET actual_inr=actual_inr+? WHERE id=?", (cost_inr, request_id))
    cfg = config(c)
    after, budget = before + cost_inr, cfg["budget_inr"]
    fired = []
    if not cfg["enabled"] or budget <= 0:
        return fired
    for th in cfg["alerts"] + [100]:
        if before < budget * th / 100 <= after:
            if c.execute("INSERT INTO spend_alerts(month, threshold, at, spent_inr, budget_inr) VALUES (?,?,?,?,?) "
                         "ON CONFLICT DO NOTHING", (m, th, t, after, budget)).rowcount:
                fired.append({"month": m, "threshold": th, "spent_inr": round(after, 2), "budget_inr": budget})
    return fired


def announce(alerts: List[dict]):
    """After the transaction: log each alert and post it to SPEND_ALERT_WEBHOOK_URL (in the background)."""
    for a in alerts:
        text = (f"AI spend alert: {a['threshold']}% of the {a['month']} budget used "
                f"(₹{a['spent_inr']:,.0f} of ₹{a['budget_inr']:,.0f})"
                + ("; new AI requests are now refused" if a["threshold"] >= 100 else ""))
        (log.error if a["threshold"] >= 90 else log.warning)(text)
        url = (get_settings().spend_alert_webhook_url or "").strip()
        if url:
            threading.Thread(target=_post, args=(url, {"text": text, **a}), daemon=True).start()


def _post(url: str, payload: dict):
    try:
        import httpx
        httpx.post(url, json=payload, timeout=10)
    except Exception as e:
        log.warning("AI spend alert could not be posted: %s", type(e).__name__)


# ------------------------------------------------------------------ every call
def guard(reservation) -> None:
    """Before a model call on the app's keys: raise SpendCapReached when the budget does not allow it. A call of an
    admitted request may use what that request reserved; any other call needs room left."""
    from app.services.db import read
    with read() as c:
        cfg = config(c)
        if not cfg["enabled"] or cfg["budget_inr"] <= 0:
            return
        used, out = spent(c), held(c)
        own = 0.0
        if reservation is not None and getattr(reservation, "id", None):
            r = c.execute("SELECT reserved_inr, actual_inr, status FROM ai_requests WHERE id=?", (reservation.id,)).fetchone()
            if r and r["status"] == "reserved":
                own = max(0.0, r["reserved_inr"] - r["actual_inr"])
    # spent reaches the budget: nothing starts. Otherwise a request with reserved rupees left uses them; any other
    # call (or a request that used up its reservation) needs room beyond everything reserved.
    if used >= cfg["budget_inr"] or (not own and used + out >= cfg["budget_inr"]):
        log.warning("AI budget: model call refused (spent %.0f, reserved %.0f, budget %.0f INR)", used, out, cfg["budget_inr"])
        raise SpendCapReached()


# ------------------------------------------------------------------ admin
def status() -> dict:
    from app.services.db import read
    with read() as c:
        cfg = config(c)
        m = month()
        used, out = spent(c, m), held(c)
        alerts = [dict(r) for r in c.execute("SELECT threshold, at, spent_inr FROM spend_alerts WHERE month=? "
                                             "ORDER BY threshold", (m,))]
        priced = {r[0] for r in c.execute("SELECT model FROM model_prices")}
        calls = c.execute("SELECT calls FROM spend_months WHERE month=?", (m,)).fetchone()
    budget = cfg["budget_inr"]
    return {**cfg, "month": m, "spent_inr": round(used, 2), "reserved_inr": round(out, 2),
            "remaining_inr": round(max(budget - used - out, 0), 2) if budget else None,
            "percent": round(used / budget * 100, 1) if budget else None, "calls": calls[0] if calls else 0,
            "blocked": bool(cfg["enabled"] and budget and used + out >= budget), "alerts_sent": alerts,
            "unpriced_models": sorted(n for n in _app_models() if n not in priced), "resets": _next_month_label()}
