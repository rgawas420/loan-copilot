"""The RMs to call for a "Find suitable banks" result: for the suggested lender and the next suitable ones, the
bankers the RM lists name for the case's loan type in the case's city (app/rag/bankers.py, the banker directory).

The city comes from the case itself, in this order: the property's place, the customer's location / city, the job
location, then the property PIN and the home PIN (India Post: its city, else its district). A place the RM lists do
not name is searched as its district city ("Mohol" -> "Solapur"), and the result says so. Names and numbers are
copied from the RM lists only, never guessed; a lender with no RM listed there says so. Plain code, no model."""
import logging
from typing import List, Optional

log = logging.getLogger(__name__)

PER_LENDER = 2                     # RMs shown for each lender
MAX_LENDERS = 3                    # the suggested lender and the next two suitable ones
PLACE_KEYS = ("property_location", "prop_city", "location", "city", "job_location")
PIN_KEYS = ("prop_pin", "pin")


def case_city(case: dict):
    """(city in the RM lists, the place as given, note) or ("", place, "") when none is found. Also used by the chat
    for "provide RM list" when the typed case has no place (app/rag/chat.py _case_bankers)."""
    return _city(case or {})


def suggested_lenders(result: dict) -> List[str]:
    """The suggested lender and the next suitable ones, in the result's order (never a "Not Suitable" one)."""
    top = (result or {}).get("top_lender")
    if not top:
        return []
    names = [top] + [a["lender"] for a in result.get("alternative_lenders") or []
                     if a.get("lender") and a.get("status") != "Not Suitable"]
    return list(dict.fromkeys(names))[:MAX_LENDERS]


def _city(case: dict):
    """(city in the RM lists, the place as given, note) or ("", place, "") when none is found."""
    from app.services import banker_directory, places
    place = next((str(case[k]).strip() for k in PLACE_KEYS if str(case.get(k) or "").strip()), "")
    if place:
        city = banker_directory.known_city(place)
        if city:
            return city, place, ""
        dist = places.district(place)
        city = banker_directory.known_city(dist) if dist else ""
        if city:
            return city, place, f"No RM is listed for {place}, so these are the RMs listed for {city}, its district city."
    for k in PIN_KEYS:
        pin = str(case.get(k) or "").strip()
        p = places.pin_place(pin) if pin else None
        if not p:
            continue
        for name in (p.get("city"), p.get("district")):
            city = banker_directory.known_city(name or "")
            if city:
                where = p.get("city") or pin
                note = "" if city.lower() == (where or "").lower() else \
                    f"PIN {pin} is in {where}; these are the RMs listed for {city}."
                return city, place or where, note
    return "", place, ""


def _directory_ready() -> bool:
    from contextlib import closing
    from app.services import banker_directory
    from app.services.knowledge_base import _db
    with closing(_db()) as db:
        return banker_directory.ready(db)


def for_result(result: dict, case: dict) -> Optional[dict]:
    """{city, place, note, loan_type, lenders: [{lender, suggested, bankers: [...]}], ask} for the result, or None
    when there is no lender to suggest. Never raises: a failure only means no RM block."""
    try:
        return _for_result(result or {}, case or {})
    except Exception:
        log.exception("RM contacts for the result failed")
        return None


def _for_result(result: dict, case: dict) -> Optional[dict]:
    from app.rag import bankers
    from app.services import banker_directory
    top = result.get("top_lender")
    if not top or not _directory_ready():
        return None                        # no directory: no city names to match, so no place or PIN is looked up
    names = suggested_lenders(result)
    lt = case.get("loan_type") or ""
    city, place, note = _city(case)
    out = {"city": city, "place": place, "note": note, "loan_type": lt, "lenders": [], "ask": ""}
    if not city:
        out["ask"] = ("Add the customer's city or PIN code to see the RMs to call: the RM lists are kept by city."
                      if not place else f"No RM is listed for {place}. Add a nearby city to see the RMs to call.")
        out["lenders"] = [{"lender": n, "suggested": i == 0, "bankers": []} for i, n in enumerate(names)]
        return out
    for i, name in enumerate(names):
        canon = banker_directory.canonical_lender(name)[0] or name
        m = bankers.find(lt, city, [canon], top=PER_LENDER)
        rows = [{"name": b.name, "phone": b.phone, "designation": b.designation, "branch": b.branch,
                 "match": b.match, "listed": bankers._month_name(b.recency),
                 "check": "verify number" if len(bankers._digits(b.phone)) != 10 else ""} for b in m.top]
        out["lenders"].append({"lender": name, "suggested": i == 0, "bankers": rows})
    return out
