"""Tools > CIBIL Check (PARTNER_TOOLS_PROMPT.md Stage 5; decisions in TOOLS_AUDIT.md section 7).

A partner pulls a customer's credit report with the customer's OTP, or a customer pulls their own. Price: Rs 100 +
GST (CIBIL_PRICE_MINOR before GST at the billing GST rate: Rs 118 at 18%), paid once through the payment provider,
with a GST invoice. The steps, each checked by the server:

    start      the customer's details (name, PAN, date of birth, mobile; gender / PIN optional) -> status "consent"
    consent    the exact consent text is accepted; the bureau sends the OTP to the customer's mobile -> "otp_sent"
    OTP        the customer's OTP is typed in (10 minutes, 5 tries, 3 sends); a one-time order is made -> "payment"
    paid       ONLY a verified payment event (signed webhook, or a checkout the server verified) moves it on: the
               payment is recorded once with its invoice -> "paid"; the pull then runs once -> "pulling"
    done       the report is stored (encrypted) and summarised by code -> "done"
    no_hit / failed   the bureau found no record or failed: the payment is refunded in full, automatically
               (decision 4), with a credit note

A pull already done for the same PAN by the same account in the last 24 hours is opened again instead of being
charged twice. Every personal value (the customer's details, the report, its summary) is encrypted at rest with
AES-GCM under BYOK_ENCRYPTION_KEY; lists and the admin view show masked values only. The report, the details and
the summary are deleted CIBIL_RETENTION_DAYS (30) after the pull (decision 5); the masked row and the amounts stay
for the accounts. Only the account that started a pull and admins (each admin view is in the activity log) can open
it. No model call anywhere: the "What lenders will notice" list is made by the rules below."""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from typing import List, Optional

from app.core import permissions
from app.core.config import get_settings
from app.services import credit_bureau, payments
from app.services.db import iso, now, parse, read, transaction

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS cc_pulls(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, for_self INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL, name_mask TEXT, pan_mask TEXT, mobile_mask TEXT, pan_hash TEXT, applicant_enc TEXT,
    consent_version TEXT, consent_at TEXT, otp_ref TEXT, otp_expires TEXT, otp_attempts INTEGER NOT NULL DEFAULT 0,
    otp_sends INTEGER NOT NULL DEFAULT 0, pay_provider TEXT, order_id TEXT, payment_id TEXT,
    amount_minor INTEGER NOT NULL DEFAULT 0, report_enc TEXT, summary_enc TEXT, score_band TEXT, error TEXT,
    refund_status TEXT, refund_id TEXT, created TEXT NOT NULL, updated TEXT NOT NULL, done_at TEXT, purged_at TEXT);
CREATE INDEX IF NOT EXISTS cc_pulls_user ON cc_pulls(user_id, created);
CREATE UNIQUE INDEX IF NOT EXISTS cc_pulls_order ON cc_pulls(order_id) WHERE order_id IS NOT NULL;
"""
KIND = "cibil_check"                                     # payments.kind
DESCRIPTION = "CIBIL report check"
OTP_TTL_S, OTP_TRIES, OTP_SENDS, STARTS_PER_DAY, REUSE_HOURS = 600, 5, 3, 20, 24
CONSENT_VERSION = "2026-12-08"
CONSENT_TEXT = (
    "I authorise 9paisa and its credit bureau partner to obtain my credit information report and credit score from "
    "a credit information company, for the purpose of assessing my eligibility for loans{who}. I understand that the "
    "report and my details are kept for {days} days and then deleted, and that the summary figures (score, overdue, "
    "days past due, settled or written-off accounts and enquiries) may be copied into a loan case I am applying for. "
    "I give this consent by entering the one-time password sent to my mobile number {mobile}.")
PAN_RE, MOBILE_RE, PIN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$"), re.compile(r"^[6-9]\d{9}$"), re.compile(r"^\d{6}$")
LIVE = ("consent", "otp_sent", "payment", "paid", "pulling")


class CibilError(Exception):
    def __init__(self, message: str, status: int = 422, code: str = "cibil"):
        super().__init__(message)
        self.status, self.code = status, code


def mode() -> str:
    from app.services import tool_settings
    v = (tool_settings.get("tool_cibil") or "off").strip().lower()
    return v if v in ("off", "admin", "on") else "off"


def visible(user) -> bool:
    from app.api.tools import page_on
    m = mode()
    if not page_on() or m == "off" or not permissions.allowed(user, "tools_cibil"):
        return False
    return m == "on" or user.get("role") == "admin"


def init_db():
    with read() as c:
        c.executescript(SCHEMA)
        # the consent record's IP and time: where and when the customer's OTP was typed in (added in Stage 6)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(cc_pulls)")}
        if "consent_ip" not in cols:
            c.execute("ALTER TABLE cc_pulls ADD COLUMN consent_ip TEXT")
        if "consent_verified_at" not in cols:
            c.execute("ALTER TABLE cc_pulls ADD COLUMN consent_verified_at TEXT")


def price() -> dict:
    """{"base_minor", "gst_minor", "total_minor", "gst_rate"}: Rs 100 + GST (decision 3)."""
    from app.services import billing
    rate = float(billing.get_settings_all()["gst_rate_pct"])
    base = int(get_settings().cibil_price_minor)
    total = round(base * (100 + rate) / 100)
    return {"base_minor": base, "gst_minor": total - base, "total_minor": total, "gst_rate": rate}


# ------------------------------------------------------------------ encryption at rest
def _masters():
    from app.services import byok
    try:
        return byok._masters()
    except ValueError:
        return []


def can_store() -> bool:
    return bool(_masters())


def _seal(pid: str, field: str, value) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    masters = _masters()
    if not masters:
        raise CibilError("CIBIL Check is not set up on this server (no encryption key). Ask an admin.", 503,
                         "not_configured")
    kid, key = masters[0]
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, json.dumps(value).encode(), f"cibil:{pid}:{field}".encode())
    return f"v1:{kid}:{base64.urlsafe_b64encode(nonce + ct).decode()}"


def _open(pid: str, field: str, token: Optional[str]):
    if not token:
        return None
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    _, kid, body = token.split(":", 2)
    blob = base64.urlsafe_b64decode(body)
    for k, key in sorted(_masters(), key=lambda m: m[0] != kid):
        try:
            return json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], f"cibil:{pid}:{field}".encode()))
        except InvalidTag:
            continue
    raise CibilError("This report cannot be opened (its key is no longer on this server).", 500)


def _pan_hash(pan: str) -> str:
    key = _masters()[0][1] if _masters() else b"cibil"
    return hmac.new(key, f"pan:{pan}".encode(), hashlib.sha256).hexdigest()


# ------------------------------------------------------------------ masking and checking
def mask_name(name: str) -> str:
    return " ".join(w[0].upper() + "***" for w in name.split() if w)


def mask_tail(value: str, keep: int = 4) -> str:
    return "X" * max(0, len(value) - keep) + value[-keep:]


def _clean(data: dict) -> dict:
    name = " ".join(str(data.get("name") or "").split())
    pan = str(data.get("pan") or "").strip().upper()
    mobile = re.sub(r"\D", "", str(data.get("mobile") or ""))[-10:]
    dob = str(data.get("dob") or "").strip()
    gender = str(data.get("gender") or "").strip().upper()[:1]
    pin = str(data.get("pin") or "").strip()
    problems = []
    if not (2 <= len(name) <= 100) or not re.fullmatch(r"[A-Za-z .'-]+", name):
        problems.append("Enter the customer's full name as on the PAN card (letters only).")
    if not PAN_RE.match(pan):
        problems.append("Enter a valid PAN (5 letters, 4 digits, 1 letter, e.g. ABCDE1234F).")
    if not MOBILE_RE.match(mobile):
        problems.append("Enter the customer's 10-digit mobile number: the OTP is sent there.")
    try:
        born = date.fromisoformat(dob)
        age = (date.today() - born).days / 365.25
        if not 18 <= age <= 100:
            problems.append("The date of birth must make the customer 18 or older.")
    except ValueError:
        problems.append("Enter the date of birth.")
    if gender and gender not in ("M", "F", "T"):
        problems.append("Gender must be male, female or transgender, or left blank.")
    if pin and not PIN_RE.match(pin):
        problems.append("The PIN code must have 6 digits.")
    if problems:
        e = CibilError(problems[0])
        e.problems = problems
        raise e
    return {"name": name, "pan": pan, "mobile": mobile, "dob": dob, "gender": gender, "pin": pin}


# ------------------------------------------------------------------ the steps
def _row(c, pid: str, user: Optional[dict] = None, admin: bool = False) -> dict:
    r = c.execute("SELECT * FROM cc_pulls WHERE id=?", (pid,)).fetchone()
    if r is None or (not admin and (user is None or r["user_id"] != user["id"])):
        raise CibilError("CIBIL check not found.", 404, "not_found")
    return dict(r)


def consent_text(mobile_mask: str, for_self: bool) -> str:
    return CONSENT_TEXT.format(who="" if for_self else ", and for the 9paisa partner helping me to see it",
                               days=get_settings().cibil_retention_days, mobile=mobile_mask)


def start(user: dict, data: dict) -> dict:
    """A new check (or the one done in the last 24 hours for the same PAN: {"reused": True})."""
    if not can_store():
        raise CibilError("CIBIL Check is not set up on this server (no encryption key). Ask an admin.", 503,
                         "not_configured")
    a = _clean(data)
    for_self = permissions.effective_type(user) == permissions.CUSTOMER or bool(data.get("for_self"))
    ph = _pan_hash(a["pan"])
    t = now()
    with transaction() as c:
        since = iso(t - timedelta(hours=REUSE_HOURS))
        old = c.execute("SELECT id FROM cc_pulls WHERE user_id=? AND pan_hash=? AND status='done' AND created>=? "
                        "AND purged_at IS NULL ORDER BY created DESC LIMIT 1", (user["id"], ph, since)).fetchone()
        if old:
            return {**view(_row(c, old["id"], user)), "reused": True}
        n = c.execute("SELECT COUNT(*) FROM cc_pulls WHERE user_id=? AND created>=?",
                      (user["id"], iso(t - timedelta(days=1)))).fetchone()[0]
        if n >= STARTS_PER_DAY:
            raise CibilError("Too many CIBIL checks started today. Try again tomorrow.", 429, "too_many")
        pid = secrets.token_hex(12)
        c.execute("""INSERT INTO cc_pulls(id, user_id, for_self, status, name_mask, pan_mask, mobile_mask, pan_hash,
                     applicant_enc, amount_minor, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (pid, user["id"], int(for_self), "consent", mask_name(a["name"]), mask_tail(a["pan"]),
                   mask_tail(a["mobile"]), ph, _seal(pid, "applicant", a), price()["total_minor"], iso(t), iso(t)))
        return view(_row(c, pid, user))


def send_otp(user: dict, pid: str, agree: bool) -> dict:
    """The consent is accepted (agree) and the bureau sends the OTP to the customer's mobile."""
    if not agree:
        raise CibilError("The customer's consent is needed before the OTP is sent.")
    with transaction() as c:
        r = _row(c, pid, user)
        if r["status"] not in ("consent", "otp_sent"):
            raise CibilError("The OTP step is over for this check.")
        if r["otp_sends"] >= OTP_SENDS:
            raise CibilError("The OTP was sent 3 times. Start a new check.", 429, "otp_sends")
        a = _open(pid, "applicant", r["applicant_enc"])
        sent = credit_bureau.get_provider().send_otp(a["mobile"])
        t = now()
        c.execute("""UPDATE cc_pulls SET status='otp_sent', consent_version=?, consent_at=?, otp_ref=?, otp_expires=?,
                     otp_attempts=0, otp_sends=otp_sends+1, updated=? WHERE id=?""",
                  (CONSENT_VERSION, iso(t), sent["ref"], iso(t + timedelta(seconds=OTP_TTL_S)), iso(t), pid))
        out = view(_row(c, pid, user))
    if sent.get("dev_code") and get_settings().app_env != "production":
        out["dev_code"] = sent["dev_code"]                # the mock bureau's OTP, shown in development only
    return out


def verify_otp(user: dict, pid: str, code: str, ip: Optional[str] = None) -> dict:
    """The customer's OTP: on success the consent record gets its IP and time, and a one-time order is made for
    Rs 100 + GST."""
    with transaction() as c:
        r = _row(c, pid, user)
        if r["status"] != "otp_sent":
            raise CibilError("Send the OTP first." if r["status"] == "consent" else "The OTP step is over for this check.")
        if parse(r["otp_expires"]) < now():
            raise CibilError("The OTP has expired. Send a new one.", 422, "otp_expired")
        if r["otp_attempts"] >= OTP_TRIES:
            raise CibilError("Too many wrong OTPs. Send a new one.", 429, "otp_tries")
        ok = credit_bureau.get_provider().check_otp(r["otp_ref"], code)
        if not ok:
            c.execute("UPDATE cc_pulls SET otp_attempts=otp_attempts+1, updated=? WHERE id=?", (iso(now()), pid))
            left = OTP_TRIES - r["otp_attempts"] - 1
            return {**view(_row(c, pid, user)), "otp_error": f"The OTP does not match. {left} tries left."
                    if left else "The OTP does not match. Send a new one."}
        c.execute("UPDATE cc_pulls SET consent_ip=?, consent_verified_at=?, updated=? WHERE id=?",
                  ((ip or "")[:64] or None, iso(now()), iso(now()), pid))
    provider = payments.get_provider()
    order = provider.create_order(r["amount_minor"], f"cibil-{pid}", f"{DESCRIPTION} (incl. GST)", user)
    with transaction() as c:
        c.execute("UPDATE cc_pulls SET status='payment', pay_provider=?, order_id=?, updated=? WHERE id=?",
                  (provider.name, order["external_id"], iso(now()), pid))
        out = view(_row(c, pid, user))
    out["checkout"] = order["client"]
    return out


def on_order_paid(c, provider: str, ev: payments.Event, after: list) -> str:
    """A verified order.paid event (inside billing.process_event's transaction): the payment is recorded once with
    its GST invoice, and the pull is queued to run once the transaction is committed."""
    order_id = (ev.extra or {}).get("order_id")
    r = c.execute("SELECT * FROM cc_pulls WHERE order_id=?", (order_id,)).fetchone() if order_id else None
    if r is None:
        return f"ignored: no CIBIL check for order {order_id}"
    if r["status"] != "payment":
        return f"ignored: CIBIL check {r['id']} already {r['status']}"
    if ev.amount_minor is not None and int(ev.amount_minor) != int(r["amount_minor"]):
        return f"ignored: paid {ev.amount_minor} for an order of {r['amount_minor']}"
    t = iso(now())
    c.execute("""INSERT INTO payments(user_id, subscription_id, provider, external_payment_id, kind, amount_minor,
                 currency, status, description, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
              (r["user_id"], None, provider, ev.external_payment_id, KIND, r["amount_minor"],
               (ev.currency or "INR").upper(), "captured", DESCRIPTION, t, t))
    from app.services import invoices
    invoices.issue_for_payment(c, provider, ev.external_payment_id)
    c.execute("UPDATE cc_pulls SET status='paid', payment_id=?, updated=? WHERE id=?", (ev.external_payment_id, t, r["id"]))
    after.append(lambda pid=r["id"]: run_pull(pid))
    return f"CIBIL check {r['id']} paid"


def run_pull(pid: str) -> str:
    """Pull the report once (paid -> pulling). No record / failure: a full refund (decision 4)."""
    with transaction() as c:
        cur = c.execute("UPDATE cc_pulls SET status='pulling', updated=? WHERE id=? AND status='paid'", (iso(now()), pid))
        if cur.rowcount != 1:
            return "not paid or already pulled"
        r = dict(c.execute("SELECT * FROM cc_pulls WHERE id=?", (pid,)).fetchone())
    try:
        report = credit_bureau.get_provider().pull(_open(pid, "applicant", r["applicant_enc"]))
        status, error = "done", None
    except credit_bureau.NoHit as e:
        report, status, error = None, "no_hit", str(e)
    except Exception as e:                                # the bureau failed: never keep the money
        log.warning("CIBIL pull %s failed: %s", pid, e)
        report, status, error = None, "failed", str(e)[:300]
    with transaction() as c:
        if report is not None:
            s = summarize(report)
            c.execute("""UPDATE cc_pulls SET status='done', report_enc=?, summary_enc=?, score_band=?, done_at=?, updated=?
                         WHERE id=?""", (_seal(pid, "report", report), _seal(pid, "summary", s), s["band"],
                                         iso(now()), iso(now()), pid))
        else:
            c.execute("UPDATE cc_pulls SET status=?, error=?, updated=? WHERE id=?", (status, error, iso(now()), pid))
    if status != "done":
        refund(pid)
    return status


def refund(pid: str, retry: bool = False) -> str:
    """The full payment back, once. The refund event (webhook; the mock sends its own) records it with a credit
    note through billing's normal path. retry: an admin tries again after refund_failed."""
    with transaction() as c:
        r = dict(c.execute("SELECT * FROM cc_pulls WHERE id=?", (pid,)).fetchone())
        if retry and r["refund_status"] == "refund_failed":
            r["refund_status"] = None
        if r["refund_status"] in ("refunded", "requested") or not r["payment_id"]:
            return r["refund_status"] or "nothing to refund"
        c.execute("UPDATE cc_pulls SET refund_status='requested', updated=? WHERE id=?", (iso(now()), pid))
    try:
        prov = payments.get_provider(r["pay_provider"])
        res = prov.refund(r["payment_id"])
        state = "refunded"
        if prov.name == "mock":
            from app.services import billing
            headers, body = prov.event("refund.created", payment_id=r["payment_id"], amount_minor=r["amount_minor"],
                                       currency="INR")
            billing.handle_webhook("mock", headers, body)
    except Exception as e:
        log.exception("CIBIL refund %s failed", pid)
        res, state = {}, "refund_failed"
        with transaction() as c:
            c.execute("UPDATE cc_pulls SET error=? WHERE id=?", (f"Refund failed: {e}"[:300], pid))
    with transaction() as c:
        c.execute("UPDATE cc_pulls SET refund_status=?, refund_id=?, updated=? WHERE id=?",
                  (state, res.get("id"), iso(now()), pid))
    return state


def mock_pay(user: dict, pid: str, outcome: str) -> dict:
    """Development only: pay (or fail to pay) a test order through a signed webhook and the normal path."""
    from app.services import billing
    with read() as c:
        r = _row(c, pid, user)
    if r["status"] != "payment" or r["pay_provider"] != "mock":
        raise CibilError("There is no test payment waiting for this check.")
    if outcome == "success":
        mock = payments.get_provider("mock")
        headers, body = mock.event("order.paid", order_id=r["order_id"], payment_id=f"pay_mock_{secrets.token_hex(6)}",
                                   amount_minor=r["amount_minor"], currency="INR")
        billing.handle_webhook("mock", headers, body)
    out = get(user, pid)
    if outcome != "success":
        out["payment_error"] = "The payment did not go through. Nothing was charged; try again."
    return out


def verify_payment(user: dict, pid: str, payload: dict) -> dict:
    """The browser says the order is paid: the provider's signature and API are checked before anything moves."""
    from app.services import billing
    with read() as c:
        r = _row(c, pid, user)
    if r["status"] != "payment":
        return get(user, pid)
    prov = payments.get_provider(r["pay_provider"])
    for ev in prov.verify_order(payload, r["order_id"]):
        billing.process_event(prov, ev)
    return get(user, pid)


# ------------------------------------------------------------------ reading
STATUS_TEXT = {"consent": "Waiting for the customer's consent", "otp_sent": "OTP sent to the customer",
               "payment": "Waiting for payment", "paid": "Paid: pulling the report", "pulling": "Pulling the report",
               "done": "Report ready", "no_hit": "No record found at the bureau", "failed": "The bureau did not answer"}


def view(r: dict, full: bool = False) -> dict:
    out = {k: r[k] for k in ("id", "status", "name_mask", "pan_mask", "mobile_mask", "amount_minor", "created",
                             "done_at", "refund_status", "score_band", "consent_version", "order_id")}
    out.update(for_self=bool(r["for_self"]), status_text=STATUS_TEXT.get(r["status"], r["status"]),
               amount=r["amount_minor"] / 100, purged=bool(r["purged_at"]), price=price(),
               consent_text=consent_text(r["mobile_mask"], bool(r["for_self"])),
               otp_expires=r["otp_expires"] if r["status"] == "otp_sent" else None,
               expires=iso(parse(r["created"]) + timedelta(days=get_settings().cibil_retention_days)))
    if full and r["status"] == "done" and not r["purged_at"]:
        out["summary"] = _open(r["id"], "summary", r["summary_enc"])
        out["case_fields"] = case_fields(out["summary"])
    return out


def get(user: dict, pid: str, admin: bool = False) -> dict:
    with read() as c:
        r = _row(c, pid, user, admin)
    return view(r, full=True)


def history(user: dict) -> List[dict]:
    with read() as c:
        rows = c.execute("SELECT * FROM cc_pulls WHERE user_id=? ORDER BY created DESC LIMIT 50", (user["id"],)).fetchall()
    return [view(dict(r)) for r in rows]


# ------------------------------------------------------------------ the summary, by code
def band(score: Optional[int], ntc: bool = False) -> str:
    if ntc or score is None:
        return "New to credit (no score)"
    return ("Excellent" if score >= 750 else "Good" if score >= 700 else "Fair" if score >= 650 else
            "Weak" if score >= 600 else "Poor")


def summarize(rep: dict) -> dict:
    """The figures lenders look at, and "What lenders will notice" (rules, no model)."""
    accts = rep.get("accounts") or []
    today = date.fromisoformat(rep.get("report_date") or date.today().isoformat())

    def worst(a, months):
        return max((a.get("dpd") or [0])[:months] or [0])
    act = [a for a in accts if a.get("open")]
    cards = [a for a in act if a.get("type") == "Credit Card" and a.get("limit")]
    limit, used = sum(a["limit"] for a in cards), sum(a.get("balance") or 0 for a in cards)
    enq6 = [e for e in rep.get("enquiries") or [] if (today - date.fromisoformat(e["date"])).days <= 183]
    s = {
        "score": rep.get("score"), "ntc": bool(rep.get("ntc")), "band": band(rep.get("score"), rep.get("ntc")),
        "report_date": rep.get("report_date"), "bureau": rep.get("bureau"),
        "accounts_active": len(act), "accounts_closed": len(accts) - len(act),
        "balance": sum(a.get("balance") or 0 for a in act), "overdue_now": sum(a.get("overdue") or 0 for a in act),
        "max_dpd_6m": max([worst(a, 6) for a in accts] or [0]), "max_dpd_12m": max([worst(a, 12) for a in accts] or [0]),
        "max_dpd_24m": max([worst(a, 24) for a in accts] or [0]),
        "late_months_6m": sum(1 for a in accts for d in (a.get("dpd") or [])[:6] if d > 0),
        "dpd_older": any(d > 0 for a in accts for d in (a.get("dpd") or [])[6:24]),
        "written_off": sum(1 for a in accts if a.get("written_off")), "settled": sum(1 for a in accts if a.get("settled")),
        "card_limit": limit, "card_used": used, "card_utilisation": round(used * 100 / limit) if limit else None,
        "enquiries_6m": len(enq6),
        "accounts": [{"type": a.get("type"), "lender": a.get("lender"), "open": bool(a.get("open")),
                      "sanctioned": a.get("sanctioned"), "balance": a.get("balance"), "overdue": a.get("overdue"),
                      "max_dpd_12m": worst(a, 12), "written_off": bool(a.get("written_off")),
                      "settled": bool(a.get("settled"))} for a in accts],
        "enquiries": rep.get("enquiries") or [],
    }
    s["notices"] = notices(s)
    return s


def notices(s: dict) -> List[dict]:
    """[{"level": good / watch / problem, "text"}], in the order a credit officer reads them."""
    out = []

    def add(level, text):
        out.append({"level": level, "text": text})
    if s["ntc"]:
        add("watch", "No credit history (new to credit): lenders assess these cases separately; some have NTC programs.")
    elif s["score"] >= 750:
        add("good", f"Score {s['score']}: most lenders' prime programs start at 750.")
    elif s["score"] >= 700:
        add("watch", f"Score {s['score']}: standard programs; some prime programs need 750+.")
    else:
        add("problem", f"Score {s['score']}: below 700 most banks decline; CIBIL Call and affordable lenders may consider it.")
    if s["overdue_now"]:
        add("problem", f"Rs {s['overdue_now']:,} overdue now: lenders want it cleared (with a no-dues letter) before sanction.")
    if s["written_off"] or s["settled"]:
        add("problem", f"{s['written_off']} written-off and {s['settled']} settled account(s): most lenders decline or "
                       "ask for a closure letter and an explanation.")
    if s["max_dpd_6m"]:
        add("problem", f"Payments up to {s['max_dpd_6m']} days late in the last 6 months: most lenders want a clean "
                       "last 6 months.")
    elif s["max_dpd_12m"] >= 30:
        add("watch", f"A payment {s['max_dpd_12m']} days late in the last 12 months: expect questions.")
    elif s["max_dpd_24m"]:
        add("watch", "Some late payments 1-2 years ago: usually acceptable with a clean recent record.")
    elif not s["ntc"] and s["accounts_active"] + s["accounts_closed"]:
        add("good", "No late payments in the last 24 months.")
    if s["card_utilisation"] is not None:
        if s["card_utilisation"] > 50:
            add("problem", f"Credit cards {s['card_utilisation']}% used: above 50% lowers the score and worries lenders.")
        elif s["card_utilisation"] > 30:
            add("watch", f"Credit cards {s['card_utilisation']}% used: under 30% is better.")
    if s["enquiries_6m"] >= 4:
        add("watch", f"{s['enquiries_6m']} loan enquiries in 6 months: many recent applications look credit-hungry.")
    if not s["ntc"] and s["accounts_active"] == 0:
        add("watch", "No active loans or cards: a thin current record.")
    return out


def case_fields(s: Optional[dict]) -> dict:
    """The New Chat answers this report gives (Use in New Chat), in the intake's own words."""
    if not s:
        return {}
    yn = lambda v: "Yes" if v else "No"                      # noqa: E731
    return {"cibil": "-1" if s["ntc"] else str(s["score"]), "overdue": yn(s["overdue_now"]),
            "overdue_6m": str(s["late_months_6m"]), "max_dpd_6m": str(s["max_dpd_6m"]),
            "settled": yn(s["settled"] or s["written_off"]), "dpd_older": yn(s["dpd_older"]),
            "enquiries_6m": str(s["enquiries_6m"])}


# ------------------------------------------------------------------ PDF
def pdf(v: dict) -> tuple:
    from html import escape
    from app.services import doc_chat_report as R
    s = v["summary"]
    rows = [("Score", "No score (new to credit)" if s["ntc"] else f"{s['score']} ({s['band']})"),
            ("Report date", s["report_date"]), ("Active / closed accounts", f"{s['accounts_active']} / {s['accounts_closed']}"),
            ("Balance on active accounts", f"Rs {s['balance']:,}"), ("Overdue now", f"Rs {s['overdue_now']:,}"),
            ("Highest days past due (6 / 12 / 24 months)", f"{s['max_dpd_6m']} / {s['max_dpd_12m']} / {s['max_dpd_24m']}"),
            ("Written off / settled", f"{s['written_off']} / {s['settled']}"),
            ("Credit card use", f"{s['card_utilisation']}%" if s["card_utilisation"] is not None else "No card"),
            ("Enquiries (6 months)", str(s["enquiries_6m"]))]
    h = [f"<h1>CIBIL Check: {escape(v['name_mask'])}</h1>",
         f'<p class="question">PAN {escape(v["pan_mask"])} · {escape(s["bureau"] or "")}</p>', "<table>"]
    h += [f'<tr><td class="k">{escape(k)}</td><td>{escape(str(val))}</td></tr>' for k, val in rows] + ["</table>"]
    h += ["<h2>What lenders will notice</h2>", "<ul>" + "".join(f"<li>{escape(n['text'])}</li>" for n in s["notices"]) + "</ul>"]
    if s["accounts"]:
        h += ["<h2>Accounts</h2>", '<table class="sm"><tr><th>Type</th><th>Lender</th><th>Status</th><th>Balance</th>'
              "<th>Overdue</th><th>Worst DPD (12 m)</th></tr>"]
        h += [f"<tr><td>{escape(a['type'] or '')}</td><td>{escape(a['lender'] or '')}</td><td>"
              f"{'Written off' if a['written_off'] else 'Settled' if a['settled'] else 'Active' if a['open'] else 'Closed'}</td>"
              f"<td>Rs {a['balance'] or 0:,}</td><td>Rs {a['overdue'] or 0:,}</td><td>{a['max_dpd_12m']}</td></tr>"
              for a in s["accounts"]] + ["</table>"]
    h.append('<p class="important">From the credit bureau report pulled with the customer\'s consent. Indicative only: '
             "each lender reads the report with its own policy. This report is deleted from 9paisa after "
             f"{get_settings().cibil_retention_days} days.</p>")
    t = datetime.now(R.IST)
    out = R.render("".join(h), "CIBIL Check", f"9P-CB-{t:%y%m%d}-{v['id'][:6].upper()}", f"Prepared {t:%d %b %Y}",
                   tagline="Tools | CIBIL Check", footer="9paisa.com  |  Credit report summary  |  Indicative only",
                   creator="9paisa Tools")
    return out, f"9paisa-CIBIL-Check-{t:%Y-%m-%d}.pdf"


# ------------------------------------------------------------------ admin
def admin_list(limit: int = 200) -> dict:
    """Pulls (masked, never the report), with payments, refunds and failures; per-month counts and revenue."""
    with read() as c:
        rows = [dict(r) for r in c.execute(
            """SELECT p.*, u.email FROM cc_pulls p LEFT JOIN users u ON u.id=p.user_id ORDER BY p.created DESC LIMIT ?""",
            (max(1, min(limit, 1000)),))]
        months = [dict(r) for r in c.execute(
            """SELECT substr(created, 1, 7) AS month, COUNT(*) AS started,
                      SUM(CASE WHEN status='done' THEN 1 ELSE 0 END) AS done,
                      SUM(CASE WHEN status='no_hit' THEN 1 ELSE 0 END) AS no_hit,
                      SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
                      SUM(CASE WHEN refund_status='refunded' THEN 1 ELSE 0 END) AS refunded,
                      SUM(CASE WHEN refund_status='refund_failed' THEN 1 ELSE 0 END) AS refund_failed
               FROM cc_pulls GROUP BY month ORDER BY month DESC LIMIT 24""")]
        money = {r["month"]: dict(r) for r in c.execute(
            """SELECT substr(p.created, 1, 7) AS month, SUM(p.amount_minor) AS paid_minor, SUM(p.refunded_minor) AS refunded_minor,
                      SUM(COALESCE(i.taxable_minor, 0)) AS taxable_minor
               FROM payments p LEFT JOIN invoices i ON i.payment_id=p.id AND i.kind='invoice'
               WHERE p.kind=? GROUP BY month""", (KIND,))}
    for m in months:
        x = money.get(m["month"]) or {}
        paid, back, taxable = x.get("paid_minor") or 0, x.get("refunded_minor") or 0, x.get("taxable_minor") or 0
        m.update(paid=paid / 100, refunded=back / 100,
                 revenue=round(taxable * (1 - (back / paid if paid else 0))) / 100)     # before GST, after refunds
    pulls = [{**{k: r[k] for k in ("id", "status", "name_mask", "pan_mask", "mobile_mask", "amount_minor", "created",
                                   "done_at", "refund_status", "score_band", "payment_id", "error", "purged_at")},
              "for_self": bool(r["for_self"]), "by": r["email"]} for r in rows]
    return {"pulls": pulls, "months": months, "price": price(), "mode": mode(),
            "provider": get_settings().cibil_provider, "can_store": can_store()}


# ------------------------------------------------------------------ retention
def purge() -> int:
    """Decision 5: the report, the customer's details and the summary go CIBIL_RETENTION_DAYS after the pull; the
    masked row and the amounts stay for the accounts. Checks left unpaid for a day are closed the same way."""
    cutoff = iso(now() - timedelta(days=max(1, get_settings().cibil_retention_days)))
    stale = iso(now() - timedelta(days=1))
    with transaction() as c:
        n = c.execute("""UPDATE cc_pulls SET applicant_enc=NULL, report_enc=NULL, summary_enc=NULL, otp_ref=NULL,
                         purged_at=? WHERE purged_at IS NULL AND (created<? OR (status IN ('consent','otp_sent','payment')
                         AND created<?))""", (iso(now()), cutoff, stale)).rowcount
    return n


def forget_user(user_id: int):
    """An account is deleted: its checks' personal data goes now (the masked rows stay with the payments)."""
    with transaction() as c:
        c.execute("""UPDATE cc_pulls SET applicant_enc=NULL, report_enc=NULL, summary_enc=NULL, otp_ref=NULL,
                     name_mask='(deleted)', purged_at=COALESCE(purged_at, ?) WHERE user_id=?""", (iso(now()), user_id))


_sweeper, _lock = None, threading.Lock()


def ensure_sweeper():
    """Purge once now and every 6 hours."""
    global _sweeper
    with _lock:
        if _sweeper is not None and _sweeper.is_alive():
            return

        def run():
            while True:
                try:
                    purge()
                except Exception:
                    log.exception("CIBIL Check purge failed")
                time.sleep(6 * 3600)
        _sweeper = threading.Thread(target=run, name="cibil-purge", daemon=True)
        _sweeper.start()
