"""Usage service: the token ledger, quota reservations, provider cost and usage reports.

Source of truth: usage_ledger, one immutable row per LLM call (database triggers refuse UPDATE and DELETE). Each
row stores the token counts the provider reported (usage_source='provider'); a row is estimated only when the
provider returned no usage, e.g. a stream the user stopped before the provider's final usage chunk. Rows keep
their billing period, so a new period starts at zero while every old row stays for reporting and audit.

usage_totals is a per-period counter updated in the same transaction as each ledger row (for fast quota checks);
rebuild_totals() recomputes it from the ledger.

Quota is enforced with reservations (ai_requests), not with "if used < limit":

    reserve()  BEGIN IMMEDIATE: rate limit, concurrency, request count, then
               used + still-reserved + this estimate <= limit -> insert a reservation
    (LLM calls record ledger rows, each one lowering the reservation still held)
    settle()   the request ends: the reservation is released and only actual usage remains

The write lock is taken before the checks, so two simultaneous requests cannot both see the same remaining
allowance. A reservation that is never settled (crash) expires after USAGE_RESERVATION_TTL_MIN.

Own API keys (BYOK, app/services/byok.py): a request on the partner's own provider key is still a reservation
(rate limit, concurrency, the BYOK daily request cap: they protect the servers), but it reserves no tokens, and
its ledger rows have billed_to='user_key': they are kept with their provider, model, tokens and an estimated cost
at that provider's price, and never count toward the plan (usage_totals, overage, the fallback budget, the app's
provider cost). Rows from before BYOK are billed_to='plan'.
"""
import math
import re
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Dict, List, Optional

from app.core.config import get_settings
from app.services import billing, spend, sqldb, teams
from app.services.db import iso, now, parse, read, transaction

CHARS_PER_TOKEN = 3.5          # only for reservations and for streams that ended before the provider's usage
COMPONENTS = ("system", "history", "context", "question", "other")

# Provider list prices on first run; admins update them in the console. Verify against the provider's current price
# list. (provider, model, input USD / 1M tokens, output USD / 1M, cached input USD / 1M or None, USD per call or None)
SEED_PRICES = [("groq", "openai/gpt-oss-20b", 0.075, 0.30, None, None), ("groq", "openai/gpt-oss-120b", 0.15, 0.60, None, None),
               ("openai", "gpt-5", 1.25, 10.00, 0.125, None), ("openai", "gpt-5-mini", 0.25, 2.00, 0.025, None),
               # web search: priced per call (Tavily credits; advanced search uses two)
               ("tavily", "search-basic", 0.0, 0.0, None, 0.008), ("tavily", "search-advanced", 0.0, 0.0, None, 0.016)]
UINR = 1_000_000                  # seat usage is counted in millionths of a rupee (integers: no rounding drift)
_DATED = re.compile(r"-\d{4}-\d{2}-\d{2}$")      # OpenAI reports "gpt-5-2025-08-07" for "gpt-5"


class QuotaError(Exception):
    """Request refused before calling the model. status is the HTTP status; code is machine-readable."""

    def __init__(self, status: int, code: str, message: str, **details):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details

    def detail(self) -> dict:
        return {"code": self.code, "message": self.message, **self.details}


@dataclass
class Reservation:
    id: str
    user_id: Optional[int]
    feature: str
    reserved: int
    subscription_id: Optional[int] = None
    plan: dict = field(default_factory=dict)
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    conversation_id: Optional[str] = None
    message_id: Optional[str] = None
    billed_to: str = "plan"                       # "user_key": the partner's own API key answers (no plan tokens)
    credentials: Any = field(default=None, repr=False, compare=False)   # that key, for this request only
    org_id: Optional[int] = None                  # the user's organisation (app/services/teams.py)
    ai_mode: bool = False                         # the plan's allowance is actual AI cost per seat (not tokens)
    allowance_uinr: int = 0                       # that seat's allowance for the period, when ai_mode
    overage_ok: bool = False                      # usage beyond it is billable (overage on, plan allows, seat opted in)


PLAN, USER_KEY = "plan", "user_key"


def estimate_tokens(chars: int) -> int:
    return max(0, math.ceil(chars / CHARS_PER_TOKEN))


# ------------------------------------------------------------------ schema
# The ledger is append-only: the database itself refuses to change or delete a row.
_APPEND_ONLY_SQLITE = """
CREATE TRIGGER IF NOT EXISTS usage_ledger_no_update BEFORE UPDATE ON usage_ledger
    BEGIN SELECT RAISE(ABORT, 'usage_ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS usage_ledger_no_delete BEFORE DELETE ON usage_ledger
    BEGIN SELECT RAISE(ABORT, 'usage_ledger is append-only'); END;
"""
_APPEND_ONLY_PG = """
CREATE OR REPLACE FUNCTION usage_ledger_append_only() RETURNS trigger LANGUAGE plpgsql AS
    $$ BEGIN RAISE EXCEPTION 'usage_ledger is append-only'; END $$;
CREATE OR REPLACE TRIGGER usage_ledger_no_change BEFORE UPDATE OR DELETE ON usage_ledger
    FOR EACH ROW EXECUTE FUNCTION usage_ledger_append_only();
"""


def init_db():
    with read() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS usage_ledger(id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT,
            user_id INTEGER, subscription_id INTEGER, plan_id INTEGER, conversation_id TEXT, message_id TEXT,
            feature TEXT NOT NULL, purpose TEXT, provider TEXT NOT NULL, model TEXT NOT NULL,
            input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, total_tokens INTEGER NOT NULL,
            system_tokens INTEGER, history_tokens INTEGER, context_tokens INTEGER, question_tokens INTEGER,
            other_tokens INTEGER, usage_source TEXT NOT NULL, input_cost REAL NOT NULL DEFAULT 0,
            output_cost REAL NOT NULL DEFAULT 0, total_cost REAL NOT NULL DEFAULT 0, cost_currency TEXT,
            price_id INTEGER, overage_tokens INTEGER NOT NULL DEFAULT 0, billing_period_start TEXT,
            billing_period_end TEXT, request_status TEXT NOT NULL, created TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS usage_ledger_user ON usage_ledger(user_id, created);
        CREATE INDEX IF NOT EXISTS usage_ledger_period ON usage_ledger(subscription_id, billing_period_start);
        CREATE INDEX IF NOT EXISTS usage_ledger_created ON usage_ledger(created);
        CREATE INDEX IF NOT EXISTS usage_ledger_request ON usage_ledger(request_id);   -- settle(), once per request
        CREATE INDEX IF NOT EXISTS usage_ledger_provider ON usage_ledger(provider, created);  -- fallback budget
        CREATE TABLE IF NOT EXISTS usage_totals(subscription_id INTEGER NOT NULL, period_start TEXT NOT NULL,
            user_id INTEGER, input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0, overage_tokens INTEGER NOT NULL DEFAULT 0,
            cost REAL NOT NULL DEFAULT 0, PRIMARY KEY(subscription_id, period_start));
        CREATE TABLE IF NOT EXISTS ai_requests(id TEXT PRIMARY KEY, user_id INTEGER, subscription_id INTEGER,
            plan_id INTEGER, conversation_id TEXT, message_id TEXT, feature TEXT NOT NULL, period_start TEXT,
            period_end TEXT, reserved_tokens INTEGER NOT NULL, actual_tokens INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL, created TEXT NOT NULL, finished TEXT, expires TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ai_requests_user ON ai_requests(user_id, created);
        CREATE INDEX IF NOT EXISTS ai_requests_open ON ai_requests(status, expires);
        CREATE INDEX IF NOT EXISTS ai_requests_period ON ai_requests(subscription_id, period_start);
        CREATE TABLE IF NOT EXISTS model_prices(id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL,
            model TEXT NOT NULL, input_per_1m REAL NOT NULL, output_per_1m REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD', effective_from TEXT NOT NULL, effective_to TEXT, created TEXT);
        """)
        c.executescript(_APPEND_ONLY_PG if isinstance(c, sqldb.PgConnection) else _APPEND_ONLY_SQLITE)
        for table in ("usage_ledger", "ai_requests"):   # existing rows were all paid for by the plan
            if "billed_to" not in {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN billed_to TEXT NOT NULL DEFAULT 'plan'")
        c.execute("CREATE INDEX IF NOT EXISTS ai_requests_billed ON ai_requests(user_id, billed_to, created)")
        # Added for seats and full cost accounting: the organisation, cached input tokens, the USD->INR rate used and
        # the cost in rupees (rows from before keep NULL: reports fall back to the current rate)
        _add_columns(c, "usage_ledger", {"org_id": "INTEGER", "cached_input_tokens": "INTEGER NOT NULL DEFAULT 0",
                                         "fx_rate": "REAL", "cost_inr": "REAL"})
        _add_columns(c, "model_prices", {"cached_input_per_1m": "REAL", "per_call": "REAL"})
        # Calls priced by quantity, not tokens (voice: audio seconds heard, characters spoken): how much, in what unit
        _add_columns(c, "usage_ledger", {"units": "REAL", "unit": "TEXT"})
        _add_columns(c, "ai_requests", {"org_id": "INTEGER"})
        # the language the request's answer was written in (MULTILINGUAL Stage 8: cost per language); NULL before
        _add_columns(c, "ai_requests", {"language": "TEXT"})
        c.execute("CREATE INDEX IF NOT EXISTS usage_ledger_org ON usage_ledger(org_id, created)")
        c.execute("""CREATE TABLE IF NOT EXISTS seat_usage(subscription_id INTEGER NOT NULL, period_start TEXT NOT NULL,
                     user_id INTEGER NOT NULL, cost_uinr INTEGER NOT NULL DEFAULT 0, overage_uinr INTEGER NOT NULL DEFAULT 0,
                     calls INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(subscription_id, period_start, user_id))""")
        c.execute("CREATE INDEX IF NOT EXISTS ai_requests_seat ON ai_requests(subscription_id, period_start, user_id, status)")
    with transaction() as c:
        for prov, model, i, o, cached, per_call in SEED_PRICES:   # a model with no price yet (later seeds reach old databases)
            row = c.execute("SELECT id, input_per_1m, cached_input_per_1m FROM model_prices WHERE provider=? AND model=? "
                            "AND effective_to IS NULL", (prov, model)).fetchone()
            if not c.execute("SELECT 1 FROM model_prices WHERE provider=? AND model=?", (prov, model)).fetchone():
                c.execute("""INSERT INTO model_prices(provider, model, input_per_1m, output_per_1m, currency,
                             effective_from, created, cached_input_per_1m, per_call) VALUES (?,?,?,?,?,?,?,?,?)""",
                          (prov, model, i, o, "USD", "2020-01-01T00:00:00+00:00", iso(now()), cached, per_call))
            elif row and cached is not None and row["cached_input_per_1m"] is None and row["input_per_1m"] == i:
                # the seed's cached price, only on a price row the admin has not changed
                c.execute("UPDATE model_prices SET cached_input_per_1m=? WHERE id=?", (cached, row["id"]))


def _add_columns(c, table: str, cols: Dict[str, str]):
    have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
    for name, sql in cols.items():
        if name not in have:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql}")


# ------------------------------------------------------------------ prices and cost
def price_for(c, provider: str, model: str, at: str):
    """The price in force at `at`; a dated snapshot ("gpt-5-2025-08-07") uses its model's price unless it has its own."""
    for name in dict.fromkeys([model, _DATED.sub("", model)]):
        row = c.execute("""SELECT * FROM model_prices WHERE provider=? AND model=? AND effective_from<=?
                           AND (effective_to IS NULL OR effective_to>?) ORDER BY effective_from DESC LIMIT 1""",
                        (provider, name, at, at)).fetchone()
        if row:
            return row
    return None


def cost(price, input_tokens: int, output_tokens: int, cached_tokens: int = 0):
    """(input, output, total) USD. Cached input tokens (part of input_tokens) are priced at the cached rate when the
    price has one; a call with no tokens on a per-call price (web search) costs that price."""
    if price is None:
        return 0.0, 0.0, 0.0
    p = dict(price)
    if p.get("per_call") and not input_tokens and not output_tokens:
        return 0.0, 0.0, round(p["per_call"], 8)
    cached = min(max(int(cached_tokens or 0), 0), input_tokens)
    cached_rate = p["cached_input_per_1m"] if p.get("cached_input_per_1m") is not None else p["input_per_1m"]
    i = ((input_tokens - cached) * p["input_per_1m"] + cached * cached_rate) / 1_000_000
    o = output_tokens / 1_000_000 * p["output_per_1m"]
    return round(i, 8), round(o, 8), round(i + o, 8)


def list_prices() -> List[dict]:
    with read() as c:
        return [dict(r) for r in c.execute("SELECT * FROM model_prices ORDER BY provider, model, effective_from DESC")]


def set_price(provider: str, model: str, input_per_1m: float, output_per_1m: float, currency: str = "USD",
              cached_input_per_1m: Optional[float] = None, per_call: Optional[float] = None,
              admin_id: Optional[int] = None) -> dict:
    """A new price applies from now; the previous one is closed, so old ledger rows keep the cost they had."""
    if min(input_per_1m, output_per_1m, cached_input_per_1m or 0, per_call or 0) < 0:
        raise billing.BillingError("Prices cannot be negative.")
    t = iso(now())
    with transaction() as c:
        before = c.execute("SELECT input_per_1m, output_per_1m, cached_input_per_1m, per_call FROM model_prices "
                           "WHERE provider=? AND model=? AND effective_to IS NULL", (provider, model)).fetchone()
        c.execute("UPDATE model_prices SET effective_to=? WHERE provider=? AND model=? AND effective_to IS NULL",
                  (t, provider, model))
        pid = c.execute("""INSERT INTO model_prices(provider, model, input_per_1m, output_per_1m, currency,
                           effective_from, created, cached_input_per_1m, per_call) VALUES (?,?,?,?,?,?,?,?,?) RETURNING id""",
                        (provider.strip(), model.strip(), input_per_1m, output_per_1m, currency.upper(), t, t,
                         cached_input_per_1m, per_call)).fetchone()[0]
        after = dict(c.execute("SELECT * FROM model_prices WHERE id=?", (pid,)).fetchone())
        billing.audit(c, admin_id, "price_set", f"{provider}/{model}", dict(before) if before else None,
                      {k: after[k] for k in ("input_per_1m", "output_per_1m", "cached_input_per_1m", "per_call")})
        return after


def provider_tokens_today(provider: str) -> int:
    """Tokens partners' requests used on one provider since midnight UTC (system calls, e.g. golden tests, excluded)."""
    start = iso(now().replace(hour=0, minute=0, second=0, microsecond=0))
    with read() as c:
        return c.execute("""SELECT COALESCE(SUM(total_tokens), 0) FROM usage_ledger
                            WHERE provider=? AND created>=? AND feature!='system' AND billed_to='plan'""",
                         (provider, start)).fetchone()[0]


# ------------------------------------------------------------------ reservations
def _period_used(c, sub_id: int, period_start: str) -> dict:
    r = c.execute("SELECT * FROM usage_totals WHERE subscription_id=? AND period_start=?", (sub_id, period_start)).fetchone()
    return dict(r) if r else {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "overage_tokens": 0, "cost": 0.0}


def _held(c, where: str, args: tuple) -> int:
    """Tokens still held by open reservations (reserved minus what their calls have already recorded)."""
    return c.execute(f"SELECT COALESCE(SUM(CASE WHEN reserved_tokens > actual_tokens THEN reserved_tokens - actual_tokens "
                     f"ELSE 0 END), 0) FROM ai_requests "
                     f"WHERE status='reserved' AND {where}", args).fetchone()[0]


def reserve(user: Optional[dict], feature: str, input_chars: int = 0, conversation_id: Optional[str] = None,
            message_id: Optional[str] = None, byok: bool = False) -> Reservation:
    """Atomically check limits and reserve the tokens this request may use. Raises QuotaError. byok: the request
    runs on the user's own API key (rate, concurrency and the BYOK daily cap only; no tokens reserved)."""
    s, t = get_settings(), now()
    overhead = {"chat": s.usage_estimate_chat, "recommend": s.usage_estimate_recommend,
                "intake": s.usage_estimate_intake}.get(feature, s.usage_estimate_chat)
    user_tokens = estimate_tokens(input_chars)
    rid = secrets.token_hex(12)
    with transaction() as c:
        c.execute("UPDATE ai_requests SET status='expired', finished=? WHERE status='reserved' AND expires<?",
                  (iso(t), iso(t)))
        if user is None:
            return _reserve_anonymous(c, rid, feature, overhead + user_tokens + 1200, t)
        sub = billing.current(c, user["id"])           # a team member's is the team owner's subscription
        plan = sub["plan"]
        limits = s.limits_on
        org_id = teams.ensure_org(c, user["id"])["org_id"]
        if byok:
            return _reserve_byok(c, rid, user, sub, feature, conversation_id, message_id, t, org_id)
        # The app's monthly AI budget (all plans, all providers), whether or not plan limits are on: the request's
        # worst-case cost must fit what is left (app/services/spend.py).
        worst_inr = spend.estimate_inr(c, overhead + user_tokens, _output_estimate(plan))
        reserved_inr = spend.admit(c, worst_inr)
        if limits and user_tokens > plan["max_context_tokens"]:
            raise QuotaError(413, "request_too_large", f"This request is too large for the {plan['name']} plan "
                             f"(about {user_tokens:,} tokens; the limit is {plan['max_context_tokens']:,}). "
                             "Shorten the question or attach fewer files.", plan=plan["name"])
        if limits:
            _check_rate(c, user, plan, t)
        if plan.get("ai_allowance_minor"):
            return _reserve_seat(c, rid, user, sub, feature, conversation_id, message_id, t, org_id, worst_inr,
                                 max(reserved_inr, worst_inr), limits)
        period = (sub["id"], sub["current_period_start"])
        if limits and plan["max_requests"] and c.execute(
                """SELECT COUNT(*) FROM ai_requests WHERE subscription_id=? AND period_start=? AND billed_to='plan'
                   AND status IN ('reserved','completed')""", period).fetchone()[0] >= plan["max_requests"]:
            raise QuotaError(402, "request_limit", f"You have used all {plan['max_requests']:,} AI requests in this "
                             f"billing period of the {plan['name']} plan.", **_limit_details(sub, None, c))
        estimate = overhead + user_tokens + plan["max_output_tokens"]
        used = _period_used(c, *period)["total_tokens"]
        held = _held(c, "subscription_id=? AND period_start=?", period)
        limit = plan["token_limit"]
        if limits and used + held + estimate > limit:
            cap = limit + plan["max_overage_tokens"] if plan["max_overage_tokens"] else None
            if plan["allow_overage"] and (cap is None or used + held + estimate <= cap):
                pass                                                   # billed as overage at the period's end
            elif used >= limit or (plan["allow_overage"] and cap is not None and used >= cap):
                raise QuotaError(402, "quota_exceeded", "You've reached your AI usage limit for this billing period.",
                                 **_limit_details(sub, used, c))
            elif billing.get_settings_all(c)["near_limit_policy"] == "block" or used + held >= limit:
                raise QuotaError(402, "insufficient_quota", f"This request may need about {estimate:,} tokens, more "
                                 f"than the {max(limit - used - held, 0):,} left in your allowance.",
                                 **_limit_details(sub, used, c))
        c.execute("""INSERT INTO ai_requests(id, user_id, subscription_id, plan_id, conversation_id, message_id, feature,
                     period_start, period_end, reserved_tokens, status, created, expires, reserved_inr, org_id)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (rid, user["id"], sub["id"], plan["id"], conversation_id, message_id, feature, sub["current_period_start"],
                   sub["current_period_end"], estimate, "reserved", iso(t),
                   iso(t + timedelta(minutes=s.usage_reservation_ttl_min)), reserved_inr, org_id))
    return Reservation(rid, user["id"], feature, estimate, sub["id"], plan, sub["current_period_start"],
                       sub["current_period_end"], conversation_id, message_id, org_id=org_id)


# ------------------------------------------------------------------ per-seat AI allowance (plans with ai_allowance_minor)
def seat_used_uinr(c, sub_id: int, period_start: str, user_id: int) -> int:
    r = c.execute("SELECT cost_uinr FROM seat_usage WHERE subscription_id=? AND period_start=? AND user_id=?",
                  (sub_id, period_start, user_id)).fetchone()
    return int(r[0]) if r else 0


def seat_held_uinr(c, sub_id: int, period_start: str, user_id: int) -> int:
    """Rupees (in millionths) still reserved by the seat's open requests (worst case minus what they recorded)."""
    v = c.execute("""SELECT COALESCE(SUM(CASE WHEN reserved_inr > actual_inr THEN reserved_inr - actual_inr ELSE 0 END), 0)
                     FROM ai_requests WHERE status='reserved' AND subscription_id=? AND period_start=? AND user_id=?
                     AND billed_to='plan'""", (sub_id, period_start, user_id)).fetchone()[0]
    return int(round(float(v) * UINR))


def seat_allowance_uinr(c, sub: dict, user_id: int) -> int:
    """The plan's allowance per seat plus the admin's adjustments for this seat and period."""
    minor = int(sub["plan"].get("ai_allowance_minor") or 0) + \
        teams.adjustment_minor(c, sub["id"], sub["current_period_start"], user_id)
    return max(minor, 0) * UINR // 100


def _overage_ok(c, sub: dict, user_id: int, projected_over_inr: float) -> bool:
    """Usage beyond the allowance may be billed: overage enabled by the admin, allowed by the plan, the seat opted in,
    and the charge would stay within the plan's cap per seat."""
    plan, cfg = sub["plan"], billing.get_settings_all(c)
    if not (cfg.get("overage_enabled") and plan.get("allow_overage") and teams.overage_opt_in(c, user_id)):
        return False
    cap = int(plan.get("max_overage_minor") or 0)
    if not cap:
        return False                                  # no cap configured: overage is never open-ended
    return billing.overage_charge_minor(projected_over_inr, float(cfg["overage_multiplier"]), 0) <= cap


def _reserve_seat(c, rid, user, sub, feature, conversation_id, message_id, t, org_id, worst_inr: float,
                  reserve_inr: float, limits: bool) -> Reservation:
    """A request on a plan whose allowance is actual AI cost per seat. Its worst-case cost (the highest configured
    model price, as for the app's budget) must fit the seat's allowance, minus what the seat used and still holds,
    under the write lock: concurrent requests, retries, other models or the fallback provider cannot overrun it."""
    plan, period = sub["plan"], (sub["id"], sub["current_period_start"])
    allowance = seat_allowance_uinr(c, sub, user["id"])
    used = seat_used_uinr(c, *period, user["id"])
    held = seat_held_uinr(c, *period, user["id"])
    est = int(round(worst_inr * UINR))
    over = max(0, used + held + est - allowance) / UINR
    overage_ok = _overage_ok(c, sub, user["id"], over)
    if limits and not teams.seat_covered(c, user["id"], plan["seats"]):
        raise QuotaError(402, "seat_not_covered", f"Your team's {plan['name']} plan has no free seat for you. Ask the "
                         "team owner to upgrade the plan or free a seat.", plan=plan["name"])
    if limits and plan["max_requests"] and c.execute(
            """SELECT COUNT(*) FROM ai_requests WHERE subscription_id=? AND period_start=? AND user_id=? AND
               billed_to='plan' AND status IN ('reserved','completed')""", (*period, user["id"])).fetchone()[0] >= plan["max_requests"]:
        raise QuotaError(402, "request_limit", f"You have used all {plan['max_requests']:,} AI requests in this "
                         f"billing period of the {plan['name']} plan.", **_seat_limit_details(c, sub, user["id"]))
    if limits and used + held + est > allowance and not overage_ok:
        if used >= allowance:
            raise QuotaError(402, "quota_exceeded", "You've used your full AI allowance for this billing period.",
                             **_seat_limit_details(c, sub, user["id"]))
        if billing.get_settings_all(c)["near_limit_policy"] == "block" or used + held >= allowance:
            raise QuotaError(402, "insufficient_quota", "Not enough of your AI allowance is left for this request. "
                             "Try a shorter question, or wait for answers in progress to finish.",
                             **_seat_limit_details(c, sub, user["id"]))
    c.execute("""INSERT INTO ai_requests(id, user_id, subscription_id, plan_id, conversation_id, message_id, feature,
                 period_start, period_end, reserved_tokens, status, created, expires, reserved_inr, org_id)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (rid, user["id"], sub["id"], plan["id"], conversation_id, message_id, feature, sub["current_period_start"],
               sub["current_period_end"], 0, "reserved", iso(t),
               iso(t + timedelta(minutes=get_settings().usage_reservation_ttl_min)), reserve_inr, org_id))
    return Reservation(rid, user["id"], feature, 0, sub["id"], plan, sub["current_period_start"], sub["current_period_end"],
                       conversation_id, message_id, org_id=org_id, ai_mode=True, allowance_uinr=allowance,
                       overage_ok=overage_ok)


def _seat_limit_details(c, sub: dict, user_id: int) -> dict:
    """What a refusal shows: a percentage, never rupees."""
    s = seat_summary(c, sub, user_id)
    return {"plan": sub["plan"]["name"], "unit": "percent", "limit": 100, "used": s["percentage"],
            "period_end": sub["current_period_end"], "billing_interval": sub["plan"]["billing_interval"]}


def _output_estimate(plan: dict) -> int:
    """Output tokens a request may produce, for the budget: the plan's cap, but at least what an OpenAI answer may
    use (its reasoning counts as output and the plan does not cap it)."""
    s = get_settings()
    return max(int(plan.get("max_output_tokens") or 0), s.openai_max_output_tokens if s.openai_api_key else 0, 4000)


def _check_rate(c, user: dict, plan: dict, t):
    """The plan's per-minute rate and concurrency limits (every request, on the plan or the user's own key)."""
    minute_ago = iso(t - timedelta(seconds=60))
    if c.execute("SELECT COUNT(*) FROM ai_requests WHERE user_id=? AND created>?",
                 (user["id"], minute_ago)).fetchone()[0] >= plan["requests_per_minute"]:
        raise QuotaError(429, "rate_limited", f"Too many requests. The {plan['name']} plan allows "
                         f"{plan['requests_per_minute']} AI requests a minute. Wait a moment and try again.")
    if c.execute("SELECT COUNT(*) FROM ai_requests WHERE user_id=? AND status='reserved'",
                 (user["id"],)).fetchone()[0] >= plan["max_concurrent"]:
        raise QuotaError(429, "too_many_concurrent", f"You already have {plan['max_concurrent']} AI request"
                         f"{'' if plan['max_concurrent'] == 1 else 's'} running. Wait for "
                         f"{'it' if plan['max_concurrent'] == 1 else 'one'} to finish.")


def _reserve_byok(c, rid: str, user: dict, sub: dict, feature: str, conversation_id, message_id, t,
                  org_id: Optional[int] = None) -> Reservation:
    """A request on the user's own key: the server-protecting limits, and no tokens from the plan."""
    plan = sub["plan"]
    if get_settings().limits_on:
        _check_rate(c, user, plan, t)
    cap = int(billing.get_settings_all(c).get("byok_daily_requests") or 0)
    day = iso(t.replace(hour=0, minute=0, second=0))
    if cap and c.execute("SELECT COUNT(*) FROM ai_requests WHERE user_id=? AND billed_to='user_key' AND created>=?",
                         (user["id"], day)).fetchone()[0] >= cap:
        raise QuotaError(429, "byok_daily_limit", f"You have made today's {cap:,} requests with your own API key. "
                         "Try again tomorrow, or switch to your 9paisa plan.")
    c.execute("""INSERT INTO ai_requests(id, user_id, subscription_id, plan_id, conversation_id, message_id, feature,
                 period_start, period_end, reserved_tokens, status, created, expires, billed_to, org_id)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (rid, user["id"], sub["id"], plan["id"], conversation_id, message_id, feature, sub["current_period_start"],
               sub["current_period_end"], 0, "reserved", iso(t),
               iso(t + timedelta(minutes=get_settings().usage_reservation_ttl_min)), USER_KEY, org_id))
    return Reservation(rid, user["id"], feature, 0, sub["id"], plan, sub["current_period_start"],
                       sub["current_period_end"], conversation_id, message_id, USER_KEY, org_id=org_id)


def _reserve_anonymous(c, rid: str, feature: str, estimate: int, t) -> Reservation:
    cfg = billing.get_settings_all(c)
    budget = int(cfg["anonymous_daily_tokens"])
    if budget <= 0:
        raise QuotaError(401, "login_required", "Log in to use AI features.")
    if c.execute("SELECT COUNT(*) FROM ai_requests WHERE user_id IS NULL AND status='reserved'").fetchone()[0] \
            >= int(cfg["anonymous_max_concurrent"]):
        raise QuotaError(429, "too_many_concurrent", "The service is busy. Try again in a moment.")
    day = iso(t.replace(hour=0, minute=0, second=0))
    used = c.execute("""SELECT COALESCE(SUM(total_tokens), 0) FROM usage_ledger WHERE user_id IS NULL
                        AND feature<>'system' AND created>=?""", (day,)).fetchone()[0]
    if used + _held(c, "user_id IS NULL", ()) + estimate > budget:
        raise QuotaError(402, "quota_exceeded", "Today's AI allowance for use without an account is used up. "
                         "Log in to continue.", limit=budget, used=used)
    reserved_inr = spend.admit(c, spend.estimate_inr(c, estimate, estimate))
    c.execute("""INSERT INTO ai_requests(id, user_id, feature, reserved_tokens, status, created, expires, reserved_inr)
                 VALUES (?,?,?,?,?,?,?,?)""",
              (rid, None, feature, estimate, "reserved", iso(t),
               iso(t + timedelta(minutes=get_settings().usage_reservation_ttl_min)), reserved_inr))
    return Reservation(rid, None, feature, estimate)


def settle(res: Reservation, status: str = "completed") -> dict:
    """Release the reservation: from now on only the recorded (actual) usage counts. Idempotent."""
    with transaction() as c:
        c.execute("UPDATE ai_requests SET status=?, finished=? WHERE id=? AND status='reserved'",
                  (status, iso(now()), res.id))
        r = c.execute("""SELECT COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o,
                         COALESCE(SUM(total_tokens),0) t, COUNT(*) n FROM usage_ledger WHERE request_id=?""",
                      (res.id,)).fetchone()
    return {"input_tokens": r["i"], "output_tokens": r["o"], "total_tokens": r["t"], "calls": r["n"]}


# ------------------------------------------------------------------ ledger
def split_input(input_tokens: int, chars: Optional[Dict[str, int]]) -> Dict[str, Optional[int]]:
    """Share the provider-reported input tokens between prompt components in proportion to their length.
    The total is exact; the split is an estimate (providers report one input count)."""
    if not chars or sum(chars.values()) <= 0:
        return {k: None for k in COMPONENTS}
    total = sum(chars.values())
    out = {k: int(input_tokens * chars.get(k, 0) / total) for k in COMPONENTS}
    biggest = max(COMPONENTS, key=lambda k: chars.get(k, 0))
    out[biggest] += input_tokens - sum(out.values())
    return out


def record(res: Optional[Reservation], *, provider: str, model: str, input_tokens: int, output_tokens: int,
           total_tokens: Optional[int] = None, source: str = "provider", purpose: str = "", status: str = "completed",
           breakdown: Optional[Dict[str, int]] = None, user_id: Optional[int] = None,
           billed_to: Optional[str] = None, cached_input_tokens: int = 0, cost_usd: Optional[float] = None,
           units: Optional[float] = None, unit: Optional[str] = None) -> dict:
    """Append one LLM call (or web search) to the ledger, with its cost in USD and in rupees at the rate used, and
    update the period and seat counters (one transaction). billed_to: who paid the provider ("plan", or "user_key" for
    the partner's own key: then the cost is only an estimate for them, and the plan's counters are left alone);
    default: the reservation's. cached_input_tokens: the part of input_tokens the provider served from its cache.
    cost_usd: a call priced by quantity rather than tokens (voice): this cost, with `units` of `unit` kept on the row;
    it counts in the AI budget and the seat allowance like any call, and adds no tokens."""
    billed = billed_to or (res.billed_to if res else PLAN)
    input_tokens, output_tokens = max(0, int(input_tokens)), max(0, int(output_tokens))
    cached_input_tokens = min(max(0, int(cached_input_tokens or 0)), input_tokens)
    total = int(total_tokens) if total_tokens is not None else input_tokens + output_tokens
    t = iso(now())
    parts = split_input(input_tokens, breakdown)
    alerts = []
    with transaction() as c:
        if cost_usd is not None:              # priced by quantity: no token price applies
            price, (ic, oc, tc) = None, (0.0, 0.0, round(max(0.0, float(cost_usd)), 8))
            usd = tc
        else:
            price = price_for(c, provider, model, t)
            ic, oc, tc = cost(price, input_tokens, output_tokens, cached_input_tokens)
            usd = tc if price is not None else spend.unpriced_cost_usd(c, input_tokens, output_tokens)
        fx = spend.config(c)["usd_to_inr"]
        cost_inr = round(usd * fx, 6)
        if billed == PLAN:                    # the app's money: counted against the monthly AI budget
            alerts = spend.add(c, cost_inr, res.id if res else None)
        overage = 0
        sub_id = res.subscription_id if res else None
        if res and sub_id and billed == PLAN and res.user_id:
            _add_seat_usage(c, res, int(round(cost_inr * UINR)))
        if res and sub_id and billed == PLAN:
            before = _period_used(c, sub_id, res.period_start)["total_tokens"]
            limit = res.plan["token_limit"]
            if not res.ai_mode:               # an AI-allowance plan's overage is counted per seat, in rupees
                overage = max(0, before + total - limit) - max(0, before - limit)
            c.execute("""INSERT INTO usage_totals(subscription_id, period_start, user_id, input_tokens, output_tokens,
                         total_tokens, overage_tokens, cost) VALUES (?,?,?,?,?,?,?,?)
                         ON CONFLICT(subscription_id, period_start) DO UPDATE SET
                         input_tokens=usage_totals.input_tokens+excluded.input_tokens,
                         output_tokens=usage_totals.output_tokens+excluded.output_tokens,
                         total_tokens=usage_totals.total_tokens+excluded.total_tokens,
                         overage_tokens=usage_totals.overage_tokens+excluded.overage_tokens,
                         cost=usage_totals.cost+excluded.cost""",
                      (sub_id, res.period_start, res.user_id, input_tokens, output_tokens, total, overage, tc))
        if res:
            c.execute("UPDATE ai_requests SET actual_tokens=actual_tokens+? WHERE id=?", (total, res.id))
        c.execute("""INSERT INTO usage_ledger(request_id, user_id, subscription_id, plan_id, conversation_id, message_id,
                     feature, purpose, provider, model, input_tokens, output_tokens, total_tokens, system_tokens,
                     history_tokens, context_tokens, question_tokens, other_tokens, usage_source, input_cost,
                     output_cost, total_cost, cost_currency, price_id, overage_tokens, billing_period_start,
                     billing_period_end, request_status, created, billed_to, org_id, cached_input_tokens, fx_rate, cost_inr,
                     units, unit)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (res.id if res else None, res.user_id if res else user_id, sub_id,
                   res.plan.get("id") if res and res.plan else None, res.conversation_id if res else None,
                   res.message_id if res else None, res.feature if res else "system", purpose, provider, model,
                   input_tokens, output_tokens, total, parts["system"], parts["history"], parts["context"],
                   parts["question"], parts["other"], source, ic, oc, tc, price["currency"] if price else None,
                   price["id"] if price else None, overage, res.period_start if res else None,
                   res.period_end if res else None, status, t, billed, res.org_id if res else None,
                   cached_input_tokens, fx, cost_inr, units, unit))
    spend.announce(alerts)
    return {"input_tokens": input_tokens, "output_tokens": output_tokens, "total_tokens": total, "cost": tc,
            "cost_inr": cost_inr, "cached_input_tokens": cached_input_tokens, "billed_to": billed}


def _add_seat_usage(c, res: Reservation, uinr: int):
    """Add one call's cost to the seat's period total. On an AI-allowance plan, the part beyond the seat's allowance
    is billable overage only when the request was admitted as such (res.overage_ok); otherwise the app absorbs it
    (a request admitted inside the allowance can end slightly above it), and the user is never charged for it."""
    over = 0
    if res.ai_mode and res.overage_ok:
        before = seat_used_uinr(c, res.subscription_id, res.period_start, res.user_id)
        a = res.allowance_uinr
        over = max(0, before + uinr - a) - max(0, before - a)
    c.execute("""INSERT INTO seat_usage(subscription_id, period_start, user_id, cost_uinr, overage_uinr, calls)
                 VALUES (?,?,?,?,?,1) ON CONFLICT(subscription_id, period_start, user_id) DO UPDATE SET
                 cost_uinr=seat_usage.cost_uinr+excluded.cost_uinr, overage_uinr=seat_usage.overage_uinr+excluded.overage_uinr,
                 calls=seat_usage.calls+1""", (res.subscription_id, res.period_start, res.user_id, uinr, over))


def tag_language(request_id: Optional[str], lang: Optional[str]):
    """Note the language a request's answer is written in ("en", "hi", "hi-latn", "mr", "mr-latn"), for the admin's
    usage and cost per language. Never raises: an answer is never affected."""
    if not request_id:
        return
    try:
        with transaction() as c:
            c.execute("UPDATE ai_requests SET language=? WHERE id=?", ((lang or "en")[:12], request_id))
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Could not note the request's language")


ANSWER_LANGUAGE_FEATURES = ("chat", "doc_chat")


def by_language(c, since: str, fx: float) -> List[dict]:
    """Answers (New Chat and Document Chat requests on the app's keys) per answer language since a time: how many,
    their tokens and cost, and the cost of an average answer. "" = not recorded (before 2026-11-28 or a reply made
    without a language step)."""
    rows = c.execute(f"""SELECT COALESCE(a.language, '') lang, COUNT(DISTINCT a.id) answers, SUM(l.total_tokens) t,
                         SUM(COALESCE(l.cost_inr, l.total_cost * ?)) cost, COUNT(*) calls
                         FROM usage_ledger l JOIN ai_requests a ON a.id=l.request_id
                         WHERE l.created>=? AND l.billed_to='plan'
                         AND a.feature IN ({','.join('?' * len(ANSWER_LANGUAGE_FEATURES))})
                         GROUP BY COALESCE(a.language, '') ORDER BY SUM(l.total_tokens) DESC""",
                     (fx, since, *ANSWER_LANGUAGE_FEATURES)).fetchall()
    return [{"language": r["lang"], "answers": r["answers"], "calls": r["calls"], "total_tokens": r["t"] or 0,
             "cost_inr": round(r["cost"] or 0, 2),
             "cost_per_answer_inr": round((r["cost"] or 0) / r["answers"], 3) if r["answers"] else 0}
            for r in rows]


def record_search(model: str = "search-basic") -> Optional[dict]:
    """One web search on the app's search key, priced per call, under the request in context (or as system usage).
    Never raises: a search that was made is recorded, and a recording failure must not break the answer."""
    try:
        from app.rag import metering
        res = getattr(metering.current(), "reservation", None)
        return record(res, provider="tavily", model=model, input_tokens=0, output_tokens=0, purpose="web_search",
                      billed_to=PLAN)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Could not record a web search")
        return None


def rebuild_totals() -> int:
    """Recompute every period counter from the ledger (the ledger is the source of truth)."""
    with transaction() as c:
        c.execute("DELETE FROM usage_totals")
        rows = c.execute("""SELECT l.subscription_id, l.billing_period_start, l.user_id, l.total_tokens, l.input_tokens,
                            l.output_tokens, l.total_cost, p.token_limit FROM usage_ledger l LEFT JOIN plans p ON p.id=l.plan_id
                            WHERE l.subscription_id IS NOT NULL AND l.billed_to='plan' ORDER BY l.id""").fetchall()
        acc: Dict[tuple, dict] = {}
        for r in rows:
            a = acc.setdefault((r["subscription_id"], r["billing_period_start"]),
                               {"user_id": r["user_id"], "i": 0, "o": 0, "t": 0, "ov": 0, "cost": 0.0})
            limit = r["token_limit"] or 0
            a["ov"] += max(0, a["t"] + r["total_tokens"] - limit) - max(0, a["t"] - limit)
            a["i"] += r["input_tokens"]; a["o"] += r["output_tokens"]; a["t"] += r["total_tokens"]; a["cost"] += r["total_cost"]
        for (sid, ps), a in acc.items():
            c.execute("""INSERT INTO usage_totals(subscription_id, period_start, user_id, input_tokens, output_tokens,
                         total_tokens, overage_tokens, cost) VALUES (?,?,?,?,?,?,?,?)""",
                      (sid, ps, a["user_id"], a["i"], a["o"], a["t"], a["ov"], a["cost"]))
        # Seat totals: cost and calls from the ledger; billable overage cannot be re-derived (it depended on the
        # seat's opt-in when each request was admitted), so it is kept as recorded.
        fx = float(billing.get_settings_all(c)["usd_to_inr"])
        kept = {(r["subscription_id"], r["period_start"], r["user_id"]): r["overage_uinr"]
                for r in c.execute("SELECT subscription_id, period_start, user_id, overage_uinr FROM seat_usage")}
        c.execute("DELETE FROM seat_usage")
        for r in c.execute("""SELECT subscription_id, billing_period_start ps, user_id, COUNT(*) n,
                              SUM(COALESCE(cost_inr, total_cost * ?)) cost FROM usage_ledger
                              WHERE subscription_id IS NOT NULL AND user_id IS NOT NULL AND billed_to='plan'
                              GROUP BY subscription_id, billing_period_start, user_id""", (fx,)).fetchall():
            key = (r["subscription_id"], r["ps"], r["user_id"])
            c.execute("INSERT INTO seat_usage(subscription_id, period_start, user_id, cost_uinr, overage_uinr, calls) "
                      "VALUES (?,?,?,?,?,?)", (*key, int(round((r["cost"] or 0) * UINR)), kept.get(key, 0), r["n"]))
        return len(acc)


# ------------------------------------------------------------------ what users see
def _warning(pct: float, cfg: dict, allow_overage: bool, unit: str = "AI token allowance") -> Optional[dict]:
    if pct >= 100:
        return {"level": "overage" if allow_overage else "blocked", "threshold": 100,
                "message": f"You've used your full {unit} for this billing period."
                           + (" Further usage is billed as overage." if allow_overage else "")}
    reached = [t for t in cfg["warn_thresholds"] if pct >= t]
    if not reached:
        return None
    top = max(reached)
    return {"level": "strong" if top == max(cfg["warn_thresholds"]) else "warning", "threshold": top,
            "message": f"You have used {top}% of your {unit} for this billing period."}


def _limit_details(sub: dict, used: Optional[int], c) -> dict:
    plan = sub["plan"]
    if used is None:
        used = _period_used(c, sub["id"], sub["current_period_start"])["total_tokens"]
    return {"plan": plan["name"], "limit": plan["token_limit"], "used": used,
            "period_end": sub["current_period_end"], "billing_interval": plan["billing_interval"]}


ANSWER_FEATURES = ("chat", "doc_chat", "recommend")


def avg_answer_cost_inr(c, user_id: Optional[int] = None) -> Optional[float]:
    """Average actual AI cost of one answer (all its model calls and searches): the user's own recent answers when
    there are enough of them, else everyone's recent answers; None when there is no history yet."""
    fx = float(billing.get_settings_all(c)["usd_to_inr"])
    sql = f"""SELECT SUM(COALESCE(l.cost_inr, l.total_cost * ?)) cost FROM usage_ledger l JOIN ai_requests a ON a.id=l.request_id
              WHERE a.billed_to='plan' AND a.feature IN ({','.join('?' * len(ANSWER_FEATURES))}) {{user}}
              GROUP BY l.request_id ORDER BY MAX(l.id) DESC LIMIT 50"""
    for uid in ([user_id] if user_id else []) + [None]:
        args = (fx, *ANSWER_FEATURES) + ((uid,) if uid else ())
        costs = [r["cost"] for r in c.execute(sql.format(user="AND a.user_id=?" if uid else ""), args) if r["cost"]]
        if len(costs) >= (5 if uid else 1):
            return sum(costs) / len(costs)
    return None


def answers_for(inr: float, per_answer: Optional[float]) -> Optional[int]:
    """About how many typical answers an amount buys (None without a cost history)."""
    return int(max(inr, 0) // per_answer) if per_answer and per_answer > 0 else None


def seat_summary(c, sub: dict, user_id: int) -> dict:
    """One seat's allowance on an AI-allowance plan, as the user sees it: a percentage used and roughly how many
    answers are left. No rupee cost, token count or provider is in it."""
    plan, period = sub["plan"], (sub["id"], sub["current_period_start"])
    allowance = seat_allowance_uinr(c, sub, user_id)
    used = seat_used_uinr(c, *period, user_id)
    held = seat_held_uinr(c, *period, user_id)
    pct = round(used / allowance * 100, 1) if allowance else 100.0
    cfg = billing.get_settings_all(c)
    over_ok = _overage_ok(c, sub, user_id, 0)
    row = c.execute("SELECT overage_uinr FROM seat_usage WHERE subscription_id=? AND period_start=? AND user_id=?",
                    (*period, user_id)).fetchone()
    over_inr = (row["overage_uinr"] if row else 0) / UINR
    requests = c.execute("""SELECT COUNT(*) FROM ai_requests WHERE subscription_id=? AND period_start=? AND user_id=?
                            AND billed_to='plan' AND status IN ('reserved','completed','stopped','failed')
                            AND actual_inr>0""", (*period, user_id)).fetchone()[0]
    remaining = max(allowance - used, 0) / UINR
    return {"mode": "ai", "plan": plan["name"], "plan_id": plan["id"], "plan_code": plan["code"], "status": sub["status"],
            "is_trial": bool(sub["is_trial"]), "is_free": plan["price_minor"] == 0,
            "period_start": sub["current_period_start"], "period_end": sub["current_period_end"],
            "renewal_date": sub["current_period_end"], "cancel_at_period_end": bool(sub["cancel_at_period_end"]),
            "percentage": pct, "remaining_percent": round(max(100 - pct, 0), 1),
            "in_progress_percent": round(held / allowance * 100, 1) if allowance else 0,
            "answers_left": answers_for(remaining, avg_answer_cost_inr(c, user_id)),
            "requests": requests, "max_requests": plan["max_requests"],
            "seat_covered": teams.seat_covered(c, user_id, plan["seats"]),
            "allow_overage": over_ok, "overage_multiplier": float(cfg["overage_multiplier"]) if over_ok else None,
            "overage_amount": billing.overage_charge_minor(over_inr, float(cfg["overage_multiplier"]),
                                                           int(plan.get("max_overage_minor") or 0)) / 100 if over_inr else 0,
            "overage_cap": int(plan.get("max_overage_minor") or 0) / 100 if over_ok else None,
            # paid usage beyond the allowance is offered (the seat may opt in): the rule shown before any charge
            "overage_offer": {"multiplier": float(cfg["overage_multiplier"]), "cap": int(plan["max_overage_minor"]) / 100,
                              "opted_in": teams.overage_opt_in(c, user_id)}
            if cfg.get("overage_enabled") and plan.get("allow_overage") and plan.get("max_overage_minor") else None,
            "currency": plan["currency"], "warning": _warning(pct, cfg, over_ok, unit="AI allowance"),
            "blocked": pct >= 100 and not over_ok, "thresholds": cfg["warn_thresholds"],
            "byok": own_key_usage(c, user_id, sub["current_period_start"])}


def summary(c, sub: dict, user_id: Optional[int] = None) -> dict:
    """The user's allowance for the current period: per seat on an AI-allowance plan, else the subscription's tokens."""
    if sub["plan"].get("ai_allowance_minor"):
        return seat_summary(c, sub, user_id or sub["user_id"])
    plan = sub["plan"]
    period = (sub["id"], sub["current_period_start"])
    tot = _period_used(c, *period)
    held = _held(c, "subscription_id=? AND period_start=?", period)
    requests = c.execute("""SELECT COUNT(*) FROM ai_requests WHERE subscription_id=? AND period_start=? AND billed_to='plan'
                            AND status IN ('reserved','completed','stopped','failed') AND actual_tokens>0""", period).fetchone()[0]
    limit, used = plan["token_limit"], tot["total_tokens"]
    pct = round(used / limit * 100, 2) if limit else 100.0
    cfg = billing.get_settings_all(c)
    overage_amount = -(-tot["overage_tokens"] * plan["overage_price_per_1k_minor"] // 1000) / 100 if plan["allow_overage"] else 0
    blocked = used >= limit and not (plan["allow_overage"] and (not plan["max_overage_tokens"] or used < limit + plan["max_overage_tokens"]))
    return {"plan": plan["name"], "plan_id": plan["id"], "plan_code": plan["code"], "status": sub["status"],
            "is_trial": bool(sub["is_trial"]), "is_free": plan["price_minor"] == 0,
            "period_start": sub["current_period_start"], "period_end": sub["current_period_end"],
            "renewal_date": sub["current_period_end"], "cancel_at_period_end": bool(sub["cancel_at_period_end"]),
            "limit": limit, "used": used, "in_progress": held, "remaining": max(limit - used, 0), "percentage": pct,
            "input_tokens": tot["input_tokens"], "output_tokens": tot["output_tokens"], "requests": requests,
            "max_requests": plan["max_requests"], "allow_overage": plan["allow_overage"],
            "overage_tokens": tot["overage_tokens"] if plan["allow_overage"] else 0,
            "overage_price_per_1k": plan["overage_price_per_1k"], "overage_amount": overage_amount,
            "currency": plan["currency"], "warning": _warning(pct, cfg, plan["allow_overage"]), "blocked": blocked,
            "thresholds": cfg["warn_thresholds"], "byok": own_key_usage(c, sub["user_id"], sub["current_period_start"])}


def own_key_usage(c, user_id: int, since: str) -> dict:
    """What the user's own API keys answered since a date: billed by their provider, not counted in the plan.
    The cost is an estimate at the provider's list price (when an admin has entered one)."""
    rows = c.execute("""SELECT provider, COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o,
                        COALESCE(SUM(total_tokens),0) t, COALESCE(SUM(total_cost),0) cost, COUNT(*) calls
                        FROM usage_ledger WHERE user_id=? AND billed_to='user_key' AND created>=?
                        GROUP BY provider ORDER BY t DESC""", (user_id, since)).fetchall()
    return {"total_tokens": sum(r["t"] for r in rows), "calls": sum(r["calls"] for r in rows),
            "estimated_cost_usd": round(sum(r["cost"] for r in rows), 4),
            "providers": [{"provider": r["provider"], "input_tokens": r["i"], "output_tokens": r["o"],
                           "total_tokens": r["t"], "calls": r["calls"], "estimated_cost_usd": round(r["cost"], 4)}
                          for r in rows]}


def current_usage(user_id: int) -> dict:
    with transaction() as c:
        return summary(c, billing.current(c, user_id), user_id)


def _range(c, user_id: int, rng: str):
    if rng == "period":
        sub = billing.current(c, user_id)
        return sub["current_period_start"], None
    days = {"7d": 7, "30d": 30, "90d": 90}.get(rng, 30)
    return iso(now().replace(hour=0, minute=0, second=0) - timedelta(days=days - 1)), None


def daily(user_id: Optional[int], rng: str = "30d") -> dict:
    with transaction() as c:
        start, _ = _range(c, user_id, rng) if user_id else (iso(now().replace(hour=0, minute=0, second=0) - timedelta(days=29)), None)
        where, args = ("user_id=? AND " if user_id else "") + "created>=?", ((user_id,) if user_id else ()) + (start,)
        rows = c.execute(f"""SELECT substr(created,1,10) AS day, SUM(input_tokens) i, SUM(output_tokens) o, SUM(total_tokens) t,
                             SUM(CASE WHEN billed_to='user_key' THEN total_tokens ELSE 0 END) b,
                             SUM(CASE WHEN billed_to='plan' THEN total_cost ELSE 0 END) cost
                             FROM usage_ledger WHERE {where} GROUP BY day ORDER BY day""", args).fetchall()
    by_day = {r["day"]: r for r in rows}
    out, d, end = [], parse(start).date(), now().date()
    while d <= end:
        r = by_day.get(d.isoformat())
        out.append({"date": d.isoformat(), "input_tokens": r["i"] if r else 0, "output_tokens": r["o"] if r else 0,
                    "total_tokens": r["t"] if r else 0, "own_key_tokens": r["b"] if r else 0, **({"cost": round(r["cost"], 6) if r else 0} if not user_id else {})})
        d += timedelta(days=1)
    return {"range": rng, "start": start, "days": out}


def by_model(user_id: int, rng: str = "period") -> dict:
    with transaction() as c:
        start, _ = _range(c, user_id, rng)
        rows = c.execute("""SELECT provider, model, billed_to, SUM(input_tokens) i, SUM(output_tokens) o, SUM(total_tokens) t,
                            COUNT(*) calls FROM usage_ledger WHERE user_id=? AND created>=?
                            GROUP BY provider, model, billed_to ORDER BY t DESC""", (user_id, start)).fetchall()
    return {"range": rng, "start": start, "models": [{"model": r["model"], "provider": r["provider"],
                                                      "billed_to": r["billed_to"], "input_tokens": r["i"],
                                                      "output_tokens": r["o"], "total_tokens": r["t"],
                                                      "calls": r["calls"]} for r in rows]}


def feature_summary(feature: str, since_epoch: float) -> dict:
    """Requests, tokens and estimated cost of one feature since a time, over all users (admin metrics)."""
    from datetime import datetime, timezone
    start = iso(datetime.fromtimestamp(since_epoch, timezone.utc))
    with read() as c:
        r = c.execute("""SELECT COUNT(DISTINCT request_id) requests, COUNT(*) calls, COALESCE(SUM(input_tokens), 0) i,
                         COALESCE(SUM(output_tokens), 0) o, COALESCE(SUM(total_tokens), 0) t,
                         COALESCE(SUM(total_cost), 0) cost FROM usage_ledger WHERE feature=? AND created>=?""",
                      (feature, start)).fetchone()
        own = c.execute("SELECT COUNT(DISTINCT request_id) FROM usage_ledger WHERE feature=? AND created>=? AND "
                        "billed_to=?", (feature, start, USER_KEY)).fetchone()[0]
    return {"requests": r["requests"], "calls": r["calls"], "input_tokens": r["i"], "output_tokens": r["o"],
            "total_tokens": r["t"], "cost": round(r["cost"], 6), "own_key_requests": own}


PURPOSES = {"answer": "Answer", "answer_check": "Checking an answer", "query_rewrite": "Search preparation", "intake": "Reading a case note",
            "statement_classify": "Reading a bank statement", "financials_extract": "Reading financial statements",
            "doc_chat_answer": "Document Chat answer",
            "explain": "Explaining a match", "grade_kb": "Checking evidence", "rewrite_query": "Search preparation",
            "recommend_from_text": "Recommendation from documents", "web_guidance": "General guidance",
            "key_test": "Checking your API key", "speech_to_text": "Listening (voice)",
            "text_to_speech": "Speaking (voice)", "": "AI call"}
FEATURES = {"chat": "Question", "recommend": "Lender match", "intake": "Case description", "doc_chat": "Document Chat",
            "voice": "Voice", "system": "System"}


def history(user_id: Optional[int] = None, *, admin: bool = False, limit: int = 50, offset: int = 0,
            date_from: Optional[str] = None, date_to: Optional[str] = None, model: Optional[str] = None,
            provider: Optional[str] = None, conversation_id: Optional[str] = None,
            subscription_id: Optional[int] = None, feature: Optional[str] = None,
            billed_to: Optional[str] = None) -> dict:
    """Ledger rows, newest first. Users get their own rows without cost or prompt breakdown."""
    where, args = [], []
    for col, val in (("l.user_id", user_id), ("l.model", model), ("l.provider", provider),
                     ("l.conversation_id", conversation_id), ("l.subscription_id", subscription_id), ("l.feature", feature),
                     ("l.billed_to", billed_to)):
        if val not in (None, ""):
            where.append(f"{col}=?")
            args.append(val)
    if date_from:
        where.append("l.created>=?"); args.append(date_from[:10] + "T00:00:00+00:00")
    if date_to:
        where.append("l.created<?"); args.append(iso(parse(date_to[:10] + "T00:00:00+00:00") + timedelta(days=1)))
    sql_where = (" WHERE " + " AND ".join(where)) if where else ""
    with read() as c:
        total = c.execute(f"""SELECT COUNT(*) n, COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o,
                              COALESCE(SUM(total_tokens),0) t, COALESCE(SUM(total_cost),0) cost
                              FROM usage_ledger l{sql_where}""", args).fetchone()
        rows = c.execute(f"""SELECT l.*, u.email, u.name AS user_name, p.name AS plan_name FROM usage_ledger l
                             LEFT JOIN users u ON u.id=l.user_id LEFT JOIN plans p ON p.id=l.plan_id{sql_where}
                             ORDER BY l.id DESC LIMIT ? OFFSET ?""", (*args, max(1, min(limit, 500)), max(0, offset))).fetchall()
    user_cols = ("id", "created", "feature", "purpose", "model", "input_tokens", "output_tokens", "total_tokens",
                 "conversation_id", "request_status", "usage_source", "provider", "billed_to")
    if not admin and user_id and is_ai_mode(user_id):    # an AI-allowance seat: what was done and when, nothing more
        user_cols = ("id", "created", "feature", "purpose", "conversation_id", "request_status", "billed_to")
        total = {"n": total["n"], "i": None, "o": None, "t": None, "cost": 0}
    items = []
    for r in rows:
        d = dict(r) if admin else {k: r[k] for k in user_cols}
        d["feature_label"] = FEATURES.get(r["feature"], r["feature"])
        d["purpose_label"] = PURPOSES.get(r["purpose"] or "", r["purpose"])
        items.append(d)
    totals = {"count": total["n"], "input_tokens": total["i"], "output_tokens": total["o"], "total_tokens": total["t"]}
    if admin:
        totals["cost"] = round(total["cost"], 6)
    return {"items": items, "totals": totals, "limit": limit, "offset": offset}


# ------------------------------------------------------------------ admin reports
def admin_overview() -> dict:
    t = now()
    month = iso(t.replace(day=1, hour=0, minute=0, second=0))
    with transaction() as c:
        cfg = billing.get_settings_all(c)
        fx = float(cfg["usd_to_inr"])
        users = c.execute("SELECT id FROM users").fetchall()
        for u in users:                                        # apply due renewals / expiries before counting
            billing.current(c, u["id"])
        one = lambda sql, *a: c.execute(sql, a).fetchone()[0]
        subs = c.execute("""SELECT s.status, s.is_trial, s.payment_provider, p.price_minor, p.billing_interval FROM subscriptions s
                            JOIN plans p ON p.id=s.plan_id WHERE s.status IN ('trialing','active','past_due')""").fetchall()
        paid = [s for s in subs if s["price_minor"] > 0 and not s["is_trial"]]
        mrr = sum(s["price_minor"] / (12 if s["billing_interval"] == "yearly" else 1) for s in paid
                  if s["payment_provider"] not in ("manual", "none"))
        led = c.execute("""SELECT COALESCE(SUM(total_tokens),0) t, COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o,
                           COALESCE(SUM(total_cost),0) cost, COUNT(*) calls, COUNT(DISTINCT user_id) users
                           FROM usage_ledger WHERE created>=? AND billed_to='plan'""", (month,)).fetchone()
        own = c.execute("""SELECT COALESCE(SUM(total_tokens),0) t, COALESCE(SUM(total_cost),0) cost, COUNT(*) calls,
                           COUNT(DISTINCT user_id) users FROM usage_ledger WHERE created>=? AND billed_to='user_key'""",
                        (month,)).fetchone()
        comp = c.execute("""SELECT COALESCE(SUM(system_tokens),0) system, COALESCE(SUM(history_tokens),0) history,
                            COALESCE(SUM(context_tokens),0) context, COALESCE(SUM(question_tokens),0) question,
                            COALESCE(SUM(other_tokens),0) other, COALESCE(SUM(output_tokens),0) output
                            FROM usage_ledger WHERE created>=? AND system_tokens IS NOT NULL AND billed_to='plan'""",
                         (month,)).fetchone()
        revenue = one("""SELECT COALESCE(SUM(amount_minor - refunded_minor),0) FROM payments WHERE status IN
                         ('captured','partially_refunded','refunded') AND created>=?""", month)
        overage_paid = one("SELECT COALESCE(SUM(amount_minor),0) FROM charges WHERE kind='overage' AND status='paid'")
        overage_due = one("SELECT COALESCE(SUM(amount_minor),0) FROM charges WHERE kind='overage' AND status='due'")
        accruing = one("""SELECT COALESCE(SUM(t.overage_tokens * p.overage_price_per_1k_minor / 1000.0),0) FROM usage_totals t
                          JOIN subscriptions s ON s.id=t.subscription_id AND s.current_period_start=t.period_start
                          JOIN plans p ON p.id=s.plan_id WHERE s.status IN ('trialing','active','past_due') AND p.allow_overage=1""")
        top = c.execute("""SELECT l.user_id, u.name, u.email, SUM(l.total_tokens) t, SUM(l.total_cost) cost, COUNT(*) calls
                           FROM usage_ledger l LEFT JOIN users u ON u.id=l.user_id WHERE l.created>=? AND l.billed_to='plan'
                           GROUP BY l.user_id, u.name, u.email ORDER BY t DESC LIMIT 10""", (month,)).fetchall()
        models = c.execute("""SELECT provider, model, billed_to, SUM(input_tokens) i, SUM(output_tokens) o,
                              SUM(total_tokens) t, SUM(total_cost) cost, COUNT(*) calls FROM usage_ledger WHERE created>=?
                              GROUP BY provider, model, billed_to ORDER BY t DESC""", (month,)).fetchall()
        features = c.execute("""SELECT feature, SUM(total_tokens) t, SUM(total_cost) cost, COUNT(*) calls FROM usage_ledger
                                WHERE created>=? AND billed_to='plan' GROUP BY feature ORDER BY t DESC""",
                             (month,)).fetchall()
        estimated = one("SELECT COUNT(*) FROM usage_ledger WHERE created>=? AND usage_source='estimated' AND billed_to='plan'", month)
        voice = c.execute("""SELECT COALESCE(SUM(CASE WHEN unit='audio_s' THEN units END), 0) heard,
                             COALESCE(SUM(CASE WHEN unit='chars' THEN units END), 0) spoken, COALESCE(SUM(total_cost), 0) cost,
                             COUNT(*) calls, COUNT(DISTINCT user_id) users FROM usage_ledger
                             WHERE created>=? AND feature='voice' AND billed_to='plan'""", (month,)).fetchone()
        languages = by_language(c, month, fx)
    user_count = len(users)
    from app.services.voice import TTS_CHARS_PER_SECOND      # minutes as plans count them: heard + paid voice spoken
    return {
        "month_start": month, "usd_to_inr": fx,
        "total_users": user_count, "active_subscribers": len(paid),
        "trialing": sum(1 for s in subs if s["is_trial"]), "past_due": sum(1 for s in subs if s["status"] == "past_due"),
        "free_users": user_count - len(paid),
        "monthly_revenue": revenue / 100, "mrr": round(mrr / 100, 2),
        "provider_cost_usd": round(led["cost"], 4), "provider_cost_inr": round(led["cost"] * fx, 2),
        "total_tokens": led["t"], "input_tokens": led["i"], "output_tokens": led["o"], "llm_calls": led["calls"],
        "avg_tokens_per_user": round(led["t"] / led["users"]) if led["users"] else 0,
        "overage_revenue": overage_paid / 100, "overage_due": overage_due / 100, "overage_accruing": round(accruing / 100, 2),
        "estimated_calls": estimated,
        "components": dict(comp) if comp else {},
        "top_users": [{"user_id": r["user_id"], "name": r["name"] or ("Anonymous / system" if r["user_id"] is None else "Deleted user"),
                       "email": r["email"], "total_tokens": r["t"], "cost_usd": round(r["cost"], 4),
                       "cost_inr": round(r["cost"] * fx, 2), "calls": r["calls"]} for r in top],
        "own_keys": {"total_tokens": own["t"], "calls": own["calls"], "users": own["users"],
                     "estimated_cost_usd": round(own["cost"], 4)},       # paid by the partners' own providers
        "models": [{"provider": r["provider"], "model": r["model"], "billed_to": r["billed_to"],
                    "input_tokens": r["i"], "output_tokens": r["o"],
                    "total_tokens": r["t"], "cost_usd": round(r["cost"], 4), "cost_inr": round(r["cost"] * fx, 2),
                    "calls": r["calls"]} for r in models],
        "features": [{"feature": r["feature"], "label": FEATURES.get(r["feature"], r["feature"]), "total_tokens": r["t"],
                      "cost_inr": round(r["cost"] * fx, 2), "calls": r["calls"]} for r in features],
        "ai_budget": spend.status(),                     # the month's hard budget (IST month), alerts, unpriced models
        "voice": {"heard_s": round(voice["heard"], 1), "spoken_chars": int(voice["spoken"]),
                  "minutes": round((voice["heard"] + voice["spoken"] / TTS_CHARS_PER_SECOND) / 60, 1),
                  "cost_inr": round(voice["cost"] * fx, 2), "calls": voice["calls"], "users": voice["users"]},
        "languages": languages,                          # answers per answer language (MULTILINGUAL Stage 8)
    }


def admin_users(q: str = "") -> List[dict]:
    """Every user with plan and current-period usage (search by name or email)."""
    like = f"%{q.strip().lower()}%"
    with transaction() as c:
        fx = float(billing.get_settings_all(c)["usd_to_inr"])
        rows = c.execute("""SELECT id, name, email, role, active FROM users WHERE lower(name) LIKE ? OR lower(email) LIKE ?
                            ORDER BY name LIMIT 200""", (like, like)).fetchall()
        out = []
        for u in rows:
            sub = billing.current(c, u["id"])
            s = summary(c, sub, u["id"])
            m = teams.membership(c, u["id"])
            if s.get("mode") == "ai":                  # the seat's own cost and allowance (admins see rupees)
                cost_inr = seat_used_uinr(c, sub["id"], sub["current_period_start"], u["id"]) / UINR
                extra = {"used": None, "limit": None, "allowance_inr": seat_allowance_uinr(c, sub, u["id"]) / UINR}
            else:
                cost_inr = _period_used(c, sub["id"], sub["current_period_start"])["cost"] * fx
                extra = {"used": s["used"], "limit": s["limit"]}
            out.append({"user_id": u["id"], "name": u["name"], "email": u["email"], "role": u["role"],
                        "active": bool(u["active"]), "plan": s["plan"], "status": s["status"], "is_trial": s["is_trial"],
                        "period_start": s["period_start"], "period_end": s["period_end"], "mode": s.get("mode", "tokens"),
                        "percentage": s["percentage"], "requests": s["requests"], "cost_inr": round(cost_inr, 2),
                        "org": m["org_name"] if m else None, "team_role": m["role"] if m else None, **extra})
    return out


def is_ai_mode(user_id: int) -> bool:
    """The user's plan counts an AI allowance (users then see percentages, never tokens, models or providers)."""
    with transaction() as c:
        return bool(billing.current(c, user_id)["plan"].get("ai_allowance_minor"))


def seat_daily(user_id: int, rng: str = "30d") -> dict:
    """An AI-allowance seat's usage by day, as a % of its allowance (no rupees, tokens or models)."""
    with transaction() as c:
        sub = billing.current(c, user_id)
        start, _ = _range(c, user_id, rng)
        allowance = seat_allowance_uinr(c, sub, user_id) / UINR
        fx = float(billing.get_settings_all(c)["usd_to_inr"])
        rows = c.execute("""SELECT substr(created,1,10) AS day, SUM(COALESCE(cost_inr, total_cost * ?)) cost, COUNT(DISTINCT request_id) n
                            FROM usage_ledger WHERE user_id=? AND created>=? AND billed_to='plan' GROUP BY day""",
                         (fx, user_id, start)).fetchall()
    by_day = {r["day"]: r for r in rows}
    out, d, end = [], parse(start).date(), now().date()
    while d <= end:
        r = by_day.get(d.isoformat())
        out.append({"date": d.isoformat(), "percent": round((r["cost"] or 0) / allowance * 100, 2) if r and allowance else 0,
                    "requests": r["n"] if r else 0})
        d += timedelta(days=1)
    return {"range": rng, "start": start, "unit": "percent", "days": out}


def seat_by_category(user_id: int) -> dict:
    """An AI-allowance seat's usage this period by kind of work, as a % of its allowance."""
    with transaction() as c:
        sub = billing.current(c, user_id)
        allowance = seat_allowance_uinr(c, sub, user_id) / UINR
        fx = float(billing.get_settings_all(c)["usd_to_inr"])
        rows = c.execute("""SELECT feature, SUM(COALESCE(cost_inr, total_cost * ?)) cost, COUNT(DISTINCT request_id) n
                            FROM usage_ledger WHERE user_id=? AND subscription_id=? AND billing_period_start=?
                            AND billed_to='plan' GROUP BY feature ORDER BY cost DESC""",
                         (fx, user_id, sub["id"], sub["current_period_start"])).fetchall()
    return {"unit": "percent", "categories": [{"feature": r["feature"], "label": FEATURES.get(r["feature"], r["feature"]),
                                               "percent": round((r["cost"] or 0) / allowance * 100, 2) if allowance else 0,
                                               "requests": r["n"]} for r in rows]}


def admin_user_detail(user_id: int) -> dict:
    with transaction() as c:
        u = c.execute("SELECT id, name, email, role, active, created FROM users WHERE id=?", (user_id,)).fetchone()
        if u is None:
            raise billing.BillingError("User not found.", 404)
        fx = float(billing.get_settings_all(c)["usd_to_inr"])
        sub = billing.current(c, user_id)
        s = summary(c, sub, user_id)
        period = (sub["id"], sub["current_period_start"])
        seat = {"cost_inr": round(seat_used_uinr(c, *period, user_id) / UINR, 2),
                "allowance_inr": round(seat_allowance_uinr(c, sub, user_id) / UINR, 2),
                "adjustments_inr": teams.adjustment_minor(c, *period, user_id) / 100} if s.get("mode") == "ai" else None
        m = teams.membership(c, user_id)
        tot = _period_used(c, *period)
        comp = c.execute("""SELECT COALESCE(SUM(system_tokens),0) system, COALESCE(SUM(history_tokens),0) history,
                            COALESCE(SUM(context_tokens),0) context, COALESCE(SUM(question_tokens),0) question,
                            COALESCE(SUM(other_tokens),0) other FROM usage_ledger
                            WHERE subscription_id=? AND billing_period_start=? AND system_tokens IS NOT NULL
                            AND billed_to='plan'""", period).fetchone()
        models = c.execute("""SELECT model, billed_to, SUM(total_tokens) t, SUM(total_cost) cost, COUNT(*) calls
                              FROM usage_ledger WHERE subscription_id=? AND billing_period_start=?
                              GROUP BY model, billed_to ORDER BY t DESC""", period).fetchall()
        sub_view = billing.subscription_view(sub, c)
    return {"user": dict(u), "usage": s, "subscription": sub_view,
            "provider_cost_usd": round(tot["cost"], 6), "provider_cost_inr": round(tot["cost"] * fx, 2),
            "components": dict(comp), "models": [{"model": r["model"], "billed_to": r["billed_to"],
                                                  "total_tokens": r["t"], "calls": r["calls"],
                                                  "cost_inr": round(r["cost"] * fx, 2)} for r in models],
            "subscriptions": billing.user_subscriptions(user_id), "own_keys": _own_keys_admin(user_id),
            "seat": seat, "team": {"org": m["org_name"], "role": m["role"]} if m else None}


def _own_keys_admin(user_id: int) -> dict:
    """The user's own-key setup for the admin (provider, last 4, status; never the key)."""
    from app.services import byok
    return byok.admin_view(user_id)


def attachments_this_period(user_id: int) -> tuple:
    """(files attached in the current billing period, plan) for the plan's attachment limits."""
    with transaction() as c:
        sub = billing.current(c, user_id)
        n = c.execute("SELECT COUNT(*) FROM activity WHERE user_id=? AND action='attachment' AND ts>=?",
                      (user_id, sub["current_period_start"])).fetchone()[0]
    return n, sub["plan"]


def plan_for(user_id: int) -> dict:
    with transaction() as c:
        return billing.current(c, user_id)["plan"]
