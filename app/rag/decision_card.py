"""The decision card: what a partner needs from a case answer, built by the app before the model writes
(PARTNER_ANSWERS_PLAN.md, Stage 1).

A customer-case answer in New Chat starts with this card, sent as its own stream event before the first token, so
the partner sees the result in about two seconds instead of waiting for the whole written answer:

- the eligible amount against the amount asked (the app's own calculation, the same one the answer's table shows),
- the first three lenders of the app's banker ranking, each with one RM to call (and the UM code for partners),
- the one thing to clear first, and at most two missing details,
- buttons for the follow-ups partners ask most ("more lenders", "why these", "documents").

Nothing here is written by a model, and nothing is added that the app did not establish: a lender without an RM in
the city says so, and an amount that was not calculated says why. The written answer is told which lenders the card
shows, so it opens with the same ones.

PARTNER_CARD: off (default) = answers exactly as before; admins = only answers an admin asks for; on = every account
that may see RM contacts (partners and staff). Customers and bankers never get the card (they get no RM contacts).
"""
from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional

from app.core.config import get_settings

log = logging.getLogger(__name__)

LENDERS = 3                                   # lenders on the card
MISSING = 2                                   # missing details on the card

# Follow-ups partners asked most after a case answer (production answer log, 2026-10-30 to 2026-12-13): an RM to
# call, other lenders, and why. Each button sends this text as the next question in the same chat.
ACTIONS = (
    ("More lenders", "Show more lenders for this customer"),
    ("Why these lenders?", "Why these lenders for this customer? Answer in one short paragraph."),
    ("Documents", "Which documents should I collect for this customer?"),
)


def mode() -> str:
    v = (get_settings().partner_card or "off").strip().lower()
    return v if v in ("off", "admins", "on") else "off"


def is_on() -> bool:
    """For the answer being prepared: the switch allows it and the account may see RM contacts; or a General User
    with CUSTOMER_CASE_ANSWERS=on (their card has no RM, and the 9paisa team's numbers instead)."""
    from app.rag import bankers
    if bankers.customer_lenders_on():
        return True
    m = mode()
    if m == "off":
        return False
    from app.rag import detail_states, metering
    if m == "admins":
        user = detail_states._viewer.get()          # set by the chat route (NATURAL_ANSWERS uses the same viewer)
        if not user or user.get("role") != "admin":
            return False
    return metering.shows("rm_contacts")


def _tel(phone: str) -> str:
    d = re.sub(r"[\s()\-]", "", phone or "")
    d = re.sub(r"^(\+91|0091|0)", "", d)
    return f"+91{d}" if re.fullmatch(r"[6-9]\d{9}", d) else ""


# Income nobody can document yet: no ITR filed, cash salary, no income proof. The partner's own words (message,
# profile and other details). The amount is then only as good as the stated income, and the card says so first.
_NO_ITR = re.compile(r"(?i)(?:\b(?:no|not|never|haven'?t|hasn'?t|havent|hasnt|didn'?t|without|nil|zero)\b[^.;,|\n]{0,30}"
                     r"\bitrs?\b|\bitrs?\b[^.;,|\n]{0,25}\b(?:not|never|nahi|nahin|nil|pending)\b)")
_NO_PROOF = re.compile(r"(?i)\b(?:cash salary|salary (?:in|by) cash|no income proof|without (?:any )?income proof|"
                       r"no (?:salary slips?|payslips?|form ?16))\b")


def income_proof_gap(profile) -> str:
    """"no ITR" / "cash salary" / "no income proof" when the partner said so, else ""."""
    text = profile.case_text
    if _NO_ITR.search(text):
        return "no ITR"
    m = _NO_PROOF.search(text)
    return m.group(0).lower() if m else ""


def _amount(profile) -> Dict[str, object]:
    """The eligibility in card form, from the app's calculation (never recalculated here)."""
    from app.rag.profile import lakh
    c = profile.calc or {}
    if not c.get("computed"):
        reason = str(c.get("reason") or "the customer's income was not given")
        return {"status": "not_calculated", "text": f"Not calculated yet: {reason}."}
    max_loan = float(c.get("max_loan") or 0)
    if max_loan <= 0:                             # calculated: the existing EMIs already use the whole limit
        out = {"status": "above", "headline": str(c.get("headline") or "nil"), "max_loan": lakh(0),
               "emi_known": bool(c.get("existing_emi_known", True)),
               "text": "At the app's EMI limit the existing EMIs already use all of it."}
        if c.get("requested"):
            out.update(requested=lakh(float(c["requested"])), gap=lakh(float(c["requested"])))
        return out
    out: Dict[str, object] = {"headline": str(c.get("headline") or lakh(max_loan)), "max_loan": lakh(max_loan),
                              "emi_known": bool(c.get("existing_emi_known", True))}
    req = c.get("requested")
    if not req:
        out.update(status="no_amount", text="Loan amount not given.")
        return out
    req = float(req)
    gap = abs(req - max_loan)
    out["requested"] = lakh(req)
    v = str(c.get("verdict") or "")
    if v.startswith("not yet known"):
        out.update(status="unknown", text="Depends on the existing loan's EMI, which was not given.")
    elif gap < 1000:
        out.update(status="within", text="About the same as the indicative maximum.")
    elif c.get("covers"):
        out.update(status="within", gap=lakh(gap), text=f"Within the indicative maximum, about {lakh(gap)} to spare.")
    else:
        out.update(status="above", gap=lakh(gap), text=f"About {lakh(gap)} above the indicative maximum.")
    if not out["emi_known"] and out["status"] != "unknown":
        out["text"] = str(out["text"]) + " Existing EMIs not deducted."
    if income_proof_gap(profile):
        out["income_unverified"] = True
        out["text"] = str(out["text"]) + " Based on the stated income, which no document supports yet."
    return out


def _clear_first(profile, amount: Dict[str, object], general: bool = False) -> str:
    """The one thing to clear first: the case's own check, the calculation's warning, the amount gap, then the
    most decisive missing detail. "" when nothing stands out."""
    checks = profile.case_checks()
    if checks:
        return checks[0]
    warnings = (profile.calc or {}).get("warnings") or []
    if warnings:
        return str(warnings[0])[:1].upper() + str(warnings[0])[1:]
    gap = income_proof_gap(profile)
    if gap:
        from app.rag.profile import rupees
        inc = (profile.calc or {}).get("income")
        stated = f"the stated {rupees(float(inc))} a month" if inc else "the stated income"
        what = "No ITR filed" if gap == "no ITR" else gap[:1].upper() + gap[1:]
        if general:
            return (f"{what}: lenders may not accept {stated}. The 9paisa team can check which income proof each "
                    "lender accepts instead (for example bank statements or GST returns).")
        return (f"{what}: lenders may not accept {stated}. Ask each RM which income proof they accept "
                "instead (for example bank statements, GST returns or a surrogate program) before login.")
    if amount.get("status") == "above":
        return (f"The amount asked is about {amount['gap']} above the indicative maximum: a lower amount, a longer "
                "tenure or a co-applicant's income would close the gap.")
    if amount.get("status") == "unknown":
        return "Get the existing loan's EMI: whether the amount fits depends on it."
    missing = profile.missing_for_eligibility()
    if missing:
        return f"Ask for {missing[0]}."
    return ""


def _lenders(profile, match) -> List[Dict[str, object]]:
    """The first LENDERS lenders of the app's banker ranking (the answer's banker table order), one RM each;
    then, when fewer, lenders the RM lists name without an RM for this city ("Also check")."""
    out: List[Dict[str, object]] = []
    seen = set()
    fit = set(getattr(profile, "fit", {}) or {})
    hidden = getattr(match, "contacts_hidden", False)        # a General User: lenders only
    for b in getattr(match, "top", []) or []:
        if b.lender in seen:
            continue
        seen.add(b.lender)
        out.append({"lender": b.lender, "fit": b.lender in fit,
                    "rm": None if hidden or not b.name else
                    {"name": b.name, "phone": b.phone, "tel": _tel(b.phone),
                     "designation": b.designation or "", "branch": b.branch or ""}})
        if len(out) == LENDERS:
            break
    if len(out) < LENDERS:
        from app.rag.profile import also_check
        for name in also_check(match):
            if name not in seen:
                seen.add(name)
                out.append({"lender": name, "fit": name in fit, "rm": None})
            if len(out) == LENDERS:
                break
    return out


def with_codes(card: Dict[str, object]) -> Optional[Dict[str, object]]:
    """The card again with each lender's UM code from the newest code book, or None when there is nothing to add.
    Run in a worker thread while the answer is written: a code-book lookup takes seconds, the card must not wait."""
    if not card or not card.get("codes"):
        return None
    from app.rag.profile import um_codes
    lenders = [x["lender"] for x in card["lenders"]]          # type: ignore[union-attr]
    try:
        codes = um_codes(lenders, str(card.get("loan_type") or ""))
    except Exception:
        log.exception("UM codes for the decision card failed")
        return None
    found = {k: v for k, v in codes.items() if v and v != "Not in code book"}
    if not found:
        return None
    return {**card, "codes": False,
            "lenders": [{**x, "code": found.get(x["lender"], "")} for x in card["lenders"]]}   # type: ignore[union-attr]


def build(profile, match) -> Optional[Dict[str, object]]:
    """The card for a customer-case answer, or None (switch off, not a plain case answer, or an error: a card that
    fails is left out, the answer is never affected)."""
    try:
        if profile is None or match is None or not is_on():
            return None
        if profile.equipment or profile.explain or profile.compare:      # their own answer shapes
            return None
        from app.rag import metering
        amount = _amount(profile)
        card: Dict[str, object] = {
            "version": 1,
            "loan_type": profile.loan_type,
            "city": profile.city,
            "amount": amount,
            "lenders": _lenders(profile, match),
            "codes": metering.shows("partner_documents"),         # UM codes follow (with_codes), partners only
            "clear_first": _clear_first(profile, amount, getattr(match, "contacts_hidden", False)),
            "missing": profile.missing_for_eligibility()[:MISSING],
            "basis": profile.ranking_basis(),
            "more": bool(profile.exclude),                       # a "more lenders" follow-up
            "scenario": profile.scenario if profile.hypothetical else "",
            "actions": [{"label": a, "text": t, "send": True} for a, t in ACTIONS],
        }
        if match.error:
            card["note"] = "The RM lists could not be read just now, so the lender list may be incomplete."
        if getattr(match, "contacts_hidden", False):          # a General User: the 9paisa team instead of RMs
            card.update(codes=False, general=True, contact=team_contact(profile.loan_type),
                        basis="the lenders the app ranks for this case; the 9paisa team contacts them for you")
        return card
    except Exception:
        log.exception("Decision card failed")
        return None


def team_contact(loan_type: str) -> Dict[str, str]:
    """The 9paisa team's numbers for this loan type and customer care (Admin > customer contact numbers)."""
    try:
        from app.services import support
        numbers = support.contact_numbers()
    except Exception:
        log.exception("9paisa contact numbers unavailable")
        numbers = {}
    phone = numbers.get(loan_type) or (numbers.get("Car Loan") if loan_type in ("New Car", "Used Car") else "") or ""
    care = numbers.get("customer_care") or ""
    return {"product": loan_type if phone else "", "phone": phone, "tel": _tel(phone) or phone,
            "customer_care": care, "customer_care_tel": _tel(care) or care}


def prompt_section(card: Optional[Dict[str, object]]):
    """The model's note about the card, or None: it opens with the same lenders and never contradicts the card."""
    if not card or not card.get("lenders"):
        return None
    names = ", ".join(str(x["lender"]) for x in card["lenders"])          # type: ignore[index]
    return ("DECISION CARD (the app shows the partner a card above your answer with the eligible amount and these "
            "lenders, in this order; start with the same lenders in the same order and never contradict the card)",
            names)


def allowed_for(user: Optional[dict]) -> bool:
    """For a request handled outside the metered answer (the recommendation result): the switch and this account's
    own type, never the metering fallback (which counts a request without a meter as a partner's)."""
    m = mode()
    if m == "off" or not user:
        return False
    if m == "admins" and user.get("role") != "admin":
        return False
    from app.core import permissions
    return permissions.effective_type(user) in permissions.FEATURES["rm_contacts"]


def for_result(result: dict, user: Optional[dict]) -> Optional[Dict[str, object]]:
    """The same card on a "Find suitable banks" result, from the result's own figures and RM block: the suggested
    lender and the next suitable ones, one RM each. None when the switch is off, nothing was recommended, or on an
    error (the result is never affected)."""
    try:
        if not isinstance(result, dict) or not result.get("top_lender") or not allowed_for(user):
            return None
        from app.rag.profile import lakh
        e = result.get("eligibility_calc") or {}
        max_loan, req = e.get("indicative_max_loan"), e.get("requested")
        if isinstance(max_loan, (int, float)):
            amount: Dict[str, object] = {"headline": lakh(float(max_loan)), "max_loan": lakh(float(max_loan)),
                                         "emi_known": bool(e.get("existing_emi_known", True))}
            if isinstance(req, (int, float)) and req > 0:
                gap = abs(float(req) - float(max_loan))
                amount.update(requested=lakh(float(req)), gap=lakh(gap))
                if gap < 1000:
                    amount.update(status="within", text="About the same as the indicative maximum.")
                elif max_loan >= req:
                    amount.update(status="within", text=f"Within the indicative maximum, about {lakh(gap)} to spare.")
                else:
                    amount.update(status="above", text=f"About {lakh(gap)} above the indicative maximum.")
            else:
                amount.update(status="no_amount", text="Loan amount not given.")
            if not amount["emi_known"]:
                amount["text"] = str(amount["text"]) + " Existing EMIs not deducted."
        else:
            amount = {"status": "not_calculated", "text": "Not calculated yet: see the eligibility section below."}
        rms = result.get("rm_contacts") or {}
        lenders = []
        for x in (rms.get("lenders") or [])[:LENDERS]:
            b = (x.get("bankers") or [None])[0]
            lenders.append({"lender": x.get("lender"), "fit": bool(x.get("suggested")),
                            "rm": {"name": b.get("name", ""), "phone": b.get("phone", ""), "tel": _tel(b.get("phone", "")),
                                   "designation": b.get("designation", ""), "branch": b.get("branch", "")} if b else None})
        if not lenders:
            lenders = [{"lender": result["top_lender"], "fit": True, "rm": None}]
        flags = [str(f) for f in (result.get("red_flags") or []) if f]
        warnings = [str(w) for w in (e.get("warnings") or []) if w]
        clear = (flags[0] if flags else warnings[0][:1].upper() + warnings[0][1:] if warnings else
                 (f"The amount asked is about {amount['gap']} above the indicative maximum: a lower amount, a longer "
                  "tenure or a co-applicant's income would close the gap.") if amount.get("status") == "above" else "")
        missing = [str(m).replace("_", " ") for m in (result.get("missing_fields") or [])][:MISSING]
        return {"version": 1, "loan_type": rms.get("loan_type") or "", "city": rms.get("city") or "",
                "amount": amount, "lenders": lenders, "clear_first": clear, "missing": missing,
                "basis": "the recommendation's suggested lender first, then the next suitable ones",
                "suggested_first": True, "more": False, "scenario": "", "codes": False,
                **({"note": rms["ask"]} if rms.get("ask") else {}),
                "actions": [{"label": a, "text": t, "send": True} for a, t in ACTIONS]}
    except Exception:
        log.exception("Decision card for the result failed")
        return None
