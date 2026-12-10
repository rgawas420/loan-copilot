"""GST invoices and credit notes for subscription payments.

Plan prices are before GST; the customer pays price + GST, and Razorpay collects that total. Each captured payment
gets one tax invoice; each refund gets a credit note against it. Amounts are integer paise:

    total   = what the customer paid (from the payment provider)
    taxable = total x 100 / (100 + GST rate), rounded to the paisa
    gst     = total - taxable

Numbers are sequential per financial year (April to March, India time) and kind: 9P/2026-27/00001 for invoices,
9P/CN/2026-27/00001 for credit notes. The sequence is taken under the database write lock, in the same transaction
as the payment, so two payments never share a number and a repeated webhook issues nothing new.

Revenue reports use the taxable amount (GST collected is the government's, not revenue).

The tax set-up (GSTIN, SAC code, CGST + SGST or IGST by place of supply, reverse charge) MUST be reviewed by the
business's accountant; the invoice shows GST as one line at the configured rate.
"""
import io
import json
from datetime import timedelta, timezone
from typing import List, Optional

from app.services.db import iso, now, parse, read, transaction

IST = timezone(timedelta(hours=5, minutes=30))
SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY AUTOINCREMENT, number TEXT NOT NULL UNIQUE, fy TEXT NOT NULL,
    seq INTEGER NOT NULL, kind TEXT NOT NULL, user_id INTEGER, subscription_id INTEGER, payment_id INTEGER,
    related_invoice_id INTEGER, ref TEXT, description TEXT, taxable_minor INTEGER NOT NULL, gst_rate REAL NOT NULL,
    gst_minor INTEGER NOT NULL, total_minor INTEGER NOT NULL, currency TEXT NOT NULL DEFAULT 'INR', issued TEXT NOT NULL,
    seller TEXT, buyer TEXT, UNIQUE(fy, kind, seq));
CREATE UNIQUE INDEX IF NOT EXISTS invoices_one_per_payment ON invoices(payment_id) WHERE kind='invoice';
CREATE UNIQUE INDEX IF NOT EXISTS invoices_one_per_refund ON invoices(ref) WHERE kind='credit_note';
CREATE INDEX IF NOT EXISTS invoices_user ON invoices(user_id, issued);
"""
KINDS = {"invoice": "Tax invoice", "credit_note": "Credit note"}


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def financial_year(t=None) -> str:
    """'2026-27' for any date from 1 April 2026 to 31 March 2027 (India time)."""
    d = (t or now()).astimezone(IST)
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def split_gst(total_minor: int, rate_pct: float) -> tuple:
    """(taxable, gst) of a GST-inclusive total, in paise; taxable + gst == total exactly."""
    taxable = round(total_minor * 100 / (100 + rate_pct)) if rate_pct else total_minor
    return taxable, total_minor - taxable


def _number(c, kind: str, fy: str, prefix: str) -> tuple:
    seq = c.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM invoices WHERE fy=? AND kind=?", (fy, kind)).fetchone()[0]
    mid = "/CN" if kind == "credit_note" else ""
    return seq, f"{prefix or '9P'}{mid}/{fy}/{seq:05d}"


def _seller(cfg: dict) -> dict:
    return {k: cfg.get(k, "") for k in ("seller_legal_name", "seller_gstin", "seller_address", "seller_state", "sac_code")}


def _buyer(c, user_id: Optional[int]) -> dict:
    u = c.execute("SELECT name, email FROM users WHERE id=?", (user_id,)).fetchone() if user_id else None
    return {"name": u["name"] if u else "", "email": u["email"] if u else ""}


def issue_for_payment(c, provider: str, external_payment_id: str) -> Optional[dict]:
    """The tax invoice of a captured payment (inside the payment's transaction). Idempotent: one per payment."""
    from app.services import billing
    pay = c.execute("SELECT * FROM payments WHERE provider=? AND external_payment_id=?",
                    (provider, external_payment_id)).fetchone()
    if pay is None or pay["status"] not in ("captured", "partially_refunded", "refunded") or pay["amount_minor"] <= 0:
        return None
    if c.execute("SELECT 1 FROM invoices WHERE payment_id=? AND kind='invoice'", (pay["id"],)).fetchone():
        return None
    cfg = billing.get_settings_all(c)
    rate = float(cfg["gst_rate_pct"])
    taxable, gst = split_gst(pay["amount_minor"], rate)
    fy = financial_year()
    seq, number = _number(c, "invoice", fy, cfg.get("invoice_prefix"))
    plan = c.execute("""SELECT p.name, s.current_period_start, s.current_period_end FROM subscriptions s
                        JOIN plans p ON p.id=s.plan_id WHERE s.id=?""", (pay["subscription_id"],)).fetchone()
    desc = (f"{plan['name']} plan, {plan['current_period_start'][:10]} to {plan['current_period_end'][:10]}"
            if plan else "Subscription")
    if pay["kind"] != "subscription":                  # a one-time payment (CIBIL Check): its own description
        desc = pay["description"] or pay["kind"]
    c.execute("""INSERT INTO invoices(number, fy, seq, kind, user_id, subscription_id, payment_id, description,
                 taxable_minor, gst_rate, gst_minor, total_minor, currency, issued, seller, buyer)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (number, fy, seq, "invoice", pay["user_id"], pay["subscription_id"], pay["id"], desc, taxable, rate, gst,
               pay["amount_minor"], pay["currency"] or "INR", iso(now()), json.dumps(_seller(cfg)),
               json.dumps(_buyer(c, pay["user_id"]))))
    return {"number": number, "taxable_minor": taxable, "gst_minor": gst}


def credit_note(c, payment: dict, amount_minor: int, ref: str) -> Optional[dict]:
    """A credit note for a refund (inside the refund's transaction). Idempotent per refund event."""
    from app.services import billing
    if amount_minor <= 0 or c.execute("SELECT 1 FROM invoices WHERE ref=? AND kind='credit_note'", (ref,)).fetchone():
        return None
    inv = c.execute("SELECT id, gst_rate FROM invoices WHERE payment_id=? AND kind='invoice'", (payment["id"],)).fetchone()
    cfg = billing.get_settings_all(c)
    rate = float(inv["gst_rate"]) if inv else float(cfg["gst_rate_pct"])
    taxable, gst = split_gst(amount_minor, rate)
    fy = financial_year()
    seq, number = _number(c, "credit_note", fy, cfg.get("invoice_prefix"))
    c.execute("""INSERT INTO invoices(number, fy, seq, kind, user_id, subscription_id, payment_id, related_invoice_id, ref,
                 description, taxable_minor, gst_rate, gst_minor, total_minor, currency, issued, seller, buyer)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (number, fy, seq, "credit_note", payment["user_id"], payment["subscription_id"], payment["id"],
               inv["id"] if inv else None, ref, "Refund", taxable, rate, gst, amount_minor,
               payment.get("currency") or "INR", iso(now()), json.dumps(_seller(cfg)),
               json.dumps(_buyer(c, payment["user_id"]))))
    return {"number": number, "taxable_minor": taxable, "gst_minor": gst}


def _view(r) -> dict:
    d = dict(r)
    for k in ("seller", "buyer"):
        d[k] = json.loads(d[k] or "{}")
    d.update(kind_label=KINDS.get(d["kind"], d["kind"]), taxable=d["taxable_minor"] / 100, gst=d["gst_minor"] / 100,
             total=d["total_minor"] / 100)
    return d


def _payer_and_role(c, user_id: int) -> tuple:
    from app.services import teams
    m = teams.membership(c, user_id)
    return (m["owner_user_id"], m["role"]) if m else (user_id, "owner")


def list_for(user_id: int) -> List[dict]:
    """The team's invoices: for the owner and admins (the payer's records); a member sees none."""
    with read() as c:
        payer, role = _payer_and_role(c, user_id)
        if role not in ("owner", "admin"):
            return []
        rows = c.execute("SELECT * FROM invoices WHERE user_id=? ORDER BY id DESC LIMIT 200", (payer,)).fetchall()
    return [_view(r) for r in rows]


def get_for(user_id: Optional[int], invoice_id: int, admin: bool = False) -> Optional[dict]:
    with read() as c:
        r = c.execute("SELECT * FROM invoices WHERE id=?", (invoice_id,)).fetchone()
        if r is None:
            return None
        if not admin:
            payer, role = _payer_and_role(c, user_id)
            if r["user_id"] != payer or role not in ("owner", "admin"):
                return None
    return _view(r)


def admin_list(limit: int = 200) -> List[dict]:
    with read() as c:
        rows = c.execute("SELECT * FROM invoices ORDER BY id DESC LIMIT ?", (max(1, min(limit, 1000)),)).fetchall()
    return [_view(r) for r in rows]


def _inr(minor: int) -> str:
    v = minor / 100
    s = f"{abs(v):,.2f}"
    return ("-" if v < 0 else "") + "Rs " + s


def pdf(inv: dict) -> bytes:
    """A one-page PDF of the invoice or credit note."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)               # A4 in points
    s, b = inv["seller"], inv["buyer"]
    y = 56

    def line(text: str, size: float = 10, bold: bool = False, x: float = 50):
        nonlocal y
        page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv")
        y += size + 6

    line(KINDS.get(inv["kind"], "Invoice").upper(), 16, True)
    line(f"No. {inv['number']}    Date {parse(inv['issued']).astimezone(IST):%d %b %Y}")
    y += 8
    line(s.get("seller_legal_name") or "Seller name not set", 11, True)
    for t in (s.get("seller_address") or "").splitlines()[:4]:
        line(t)
    line(f"GSTIN: {s.get('seller_gstin') or 'not set'}    State: {s.get('seller_state') or 'not set'}")
    y += 8
    line("Bill to", 11, True)
    line(f"{b.get('name') or ''}  {b.get('email') or ''}".strip() or "Customer")
    y += 12
    line("Description", 10, True)
    line(f"{inv.get('description') or ''}" + (f"    SAC {s['sac_code']}" if s.get("sac_code") else ""))
    y += 8
    for label, minor in (("Taxable value", inv["taxable_minor"]), (f"GST @ {inv['gst_rate']:g}%", inv["gst_minor"]),
                         ("Total", inv["total_minor"])):
        page.insert_text((50, y), label, fontsize=10, fontname="hebo" if label == "Total" else "helv")
        page.insert_text((400, y), _inr(minor), fontsize=10, fontname="hebo" if label == "Total" else "helv")
        y += 16
    if inv["kind"] == "credit_note":
        y += 6
        line("Issued against a refund of the original invoice.", 9)
    y += 24
    line("Computer-generated document. Tax treatment to be confirmed by the business's accountant.", 8)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()
