"""Commercial terms for net-revenue answers: the partner's share of a lender payout (aggregator and in-house), and
the GST / TDS rates and clawback period shown beside it. Edited by admins (Admin > Billing & usage > Sharing
terms). Every term starts empty: an empty term is never assumed, the answer says "Unverified" instead."""
import json
from typing import Optional

from app.services.db import read, transaction

# key -> (label, maximum). Percentages are stored as entered (90 means 90%).
TERMS = {
    "aggregator_share_pct": ("Partner share, aggregator (% of gross payout)", 100),
    "inhouse_share_pct": ("Partner share, in-house (% of gross payout)", 100),
    "gst_rate_pct": ("GST on the partner's invoice (%)", 100),
    "tds_rate_pct": ("TDS deducted on payout (%)", 100),
    "clawback_months": ("Clawback period (months)", 120),
}
CHANNELS = {"aggregator": "aggregator_share_pct", "in-house": "inhouse_share_pct"}


class TermsError(ValueError):
    pass


def init_db():
    with transaction() as c:
        c.execute("CREATE TABLE IF NOT EXISTS commercial_terms(key TEXT PRIMARY KEY, value TEXT NOT NULL)")


def get_terms() -> dict:
    """All terms; None for a term not set."""
    with read() as c:
        stored = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM commercial_terms")}
    return {k: stored.get(k) for k in TERMS}


def update_terms(values: dict) -> dict:
    """Set the given terms; an empty value ("" or None) clears a term."""
    clean = {}
    for k, v in values.items():
        if k not in TERMS:
            continue
        if v in (None, ""):
            clean[k] = None
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise TermsError(f"{TERMS[k][0]}: enter a number.")
        if not 0 <= v <= TERMS[k][1]:
            raise TermsError(f"{TERMS[k][0]}: enter a value from 0 to {TERMS[k][1]}.")
        clean[k] = int(v) if k == "clawback_months" else v
    with transaction() as c:
        for k, v in clean.items():
            if v is None:
                c.execute("DELETE FROM commercial_terms WHERE key=?", (k,))
            else:
                c.execute("INSERT INTO commercial_terms(key, value) VALUES (?,?) "
                          "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))
    return get_terms()


def _frac(v: Optional[float]) -> Optional[float]:
    return None if v is None else v / 100


def share(channel: str, terms: Optional[dict] = None) -> Optional[float]:
    """The partner's share (a fraction) for 'aggregator' or 'in-house', or None when it is not set."""
    terms = terms if terms is not None else get_terms()
    return _frac(terms.get(CHANNELS[channel]))


def tax_rates(terms: Optional[dict] = None) -> dict:
    terms = terms if terms is not None else get_terms()
    return {"gst_rate": _frac(terms.get("gst_rate_pct")), "tds_rate": _frac(terms.get("tds_rate_pct")),
            "clawback_months": terms.get("clawback_months")}
