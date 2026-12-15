"""Who may see where an answer came from: one rule for New Chat, Document Chat and the PDF reports.

Sources (knowledge-base files, sheets, pages and passages; the passages of the user's own uploads; Document Chat
passages; the app's calculation notes) are shown to admins only. Everyone else (customers and partners: role
"user") gets the answer without them; the only cards they keep are public web pages (the lender's official site
and other public pages an answer came from), which are not internal and let them check the answer at its source
(decided 2026-10-30). Applied on the server to everything that leaves it: streamed answers, API
replies, recommendation results, saved chats (old chats are cleaned when read), Document Chat's history and its PDF
reports. The role comes from the signed-in session, never from the request.

Hiding is only on the way out: retrieval, citations, answer checks, answer monitoring and support hand-offs keep
the full sources on the server.
"""
import copy
import re
from typing import Optional

# [S1] knowledge base, [A1] the user's attachment, [D1] Document Chat passage, also as [S1, S2], [Source: S1] and
# 【S1】: markers that point to sources a non-admin does not get. [W1] stays: its web card is shown.
CITE_MARKERS = re.compile(r"\s?(?:\[\s*(?:sources?\s*:\s*)?[SAD]\d+(?:\s*(?:[,;&]|and)?\s*[SAD]?\d+)*\s*\]|【\s*[SAD]\d+[^】]{0,20}】)",
                          re.I)


def is_admin(user: Optional[dict]) -> bool:
    return bool(user) and user.get("role") == "admin"


def sources_for(user: Optional[dict], sources):
    """The answer's sources this user may see: all of them for admins; public web pages only for anyone else."""
    if is_admin(user) or not sources:
        return sources
    return [s for s in sources if isinstance(s, dict) and s.get("web") and not s.get("attachment")
            and str(s.get("url") or "").startswith(("http://", "https://"))]


def text_for(user: Optional[dict], text: str) -> str:
    """The answer as shown to this user: for non-admins without the citation markers of sources they do not get
    (the stored answer is not changed)."""
    return text if is_admin(user) or not text else CITE_MARKERS.sub("", text)


# A recommendation's partner-only parts: RM contacts (rm_contacts) and the code book / payout grid
# (partner_documents). Removed here, on the way out, because the result is built where the request's account is
# not known to every step (the RM block is added after the metered run, where metering counts anyone as a partner).
RM_KEYS = ("rm_contacts", "banker_rm", "mobile", "decision")
PARTNER_DOC_KEYS = ("urban_money_code", "commercial")


def partner_material_for(user: Optional[dict], result: dict) -> dict:
    """The result without what this account may not see: a customer, a banker and a partner awaiting approval get
    no RM names or numbers, no UM codes and no payout."""
    from app.core import permissions
    kind = permissions.effective_type(user)
    drop = ((RM_KEYS if kind not in permissions.FEATURES["rm_contacts"] else ()) +
            (PARTNER_DOC_KEYS if kind not in permissions.FEATURES["partner_documents"] else ()))
    if not drop:
        return result
    out = {k: v for k, v in result.items() if k not in drop}
    if "rm_contacts" in drop:
        out["contacts_hidden"] = True
    return out


def result_for(user: Optional[dict], result: dict) -> dict:
    """A recommendation result without its document citations (for non-admins), and with the lender screening
    block only for those who may see it (app/services/screening.py for_user: LENDER_RULES)."""
    if not isinstance(result, dict):
        return result
    from app.core import permissions
    from app.rag.bankers import CHANNEL_PARTNER_CONTACT_LIMIT
    result = partner_material_for(user, result)
    contacts = result.get("rm_contacts")
    if permissions.is_channel_partner(user) and isinstance(contacts, dict) and isinstance(contacts.get("lenders"), list):
        remaining = CHANNEL_PARTNER_CONTACT_LIMIT
        lenders = []
        for lender in contacts["lenders"]:
            if not isinstance(lender, dict):
                continue
            rows = lender.get("bankers")
            rows = rows[:remaining] if isinstance(rows, list) else []
            remaining -= len(rows)
            lenders.append({**lender, "bankers": rows})
        result = {**result, "rm_contacts": {**contacts, "lenders": lenders}}
    if "screening" in result:
        from app.services import screening
        block = screening.for_user(user, result["screening"])
        result = {k: v for k, v in result.items() if k != "screening"}
        if block is not None:
            result["screening"] = block
    if is_admin(user) or "citations" not in result:
        return result
    return {k: v for k, v in result.items() if k != "citations"}


def conversation_for(user: Optional[dict], data):
    """A saved chat with sources removed from every message (for non-admins)."""
    if is_admin(user) or not isinstance(data, dict) or not isinstance(data.get("messages"), list):
        return data
    out = copy.copy(data)
    from app.core import permissions
    from app.rag import bankers
    customer = permissions.general_style(permissions.effective_type(user))   # a General User or a Banking Partner
    channel_partner = permissions.is_channel_partner(user)
    contact_turns = {}
    question_id, previous = None, ""
    msgs = []
    for m in data["messages"]:
        if customer and isinstance(m, dict):
            if m.get("role") == "user":
                question_id = m.get("id")
                question = str(m.get("text") or "")
                if question_id and bankers.contact_requested(question, previous):
                    contact_turns[question_id] = bankers.contact_products(question, prior_question=previous)
                previous = question
            elif m.get("kind") == "answer" and (m.get("replyTo") or question_id) in contact_turns:
                products = contact_turns[m.get("replyTo") or question_id]
                stored_state = m.get("state")
                if isinstance(stored_state, dict) and stored_state.get("state") == "BANKER_CONTACT_HANDOFF":
                    products = products or stored_state.get("loan_products") or []
                m = {**m, "text": bankers.HIDDEN, "sources": [], "moreBankers": None, "verification": None,
                     "state": {"state": "BANKER_CONTACT_HANDOFF", "loan_products": products}}
        if channel_partner and isinstance(m, dict):
            state = m.get("state")
            if isinstance(state, dict) and "more_bankers" in state:
                m = {**m, "state": {k: v for k, v in state.items() if k != "more_bankers"}, "moreBankers": None}
        if isinstance(m, dict) and (m.get("sources") or isinstance(m.get("result"), dict)):
            m = dict(m)
            if m.get("sources"):
                m["sources"] = sources_for(user, m["sources"])
            if isinstance(m.get("result"), dict):
                m["result"] = result_for(user, m["result"])
        msgs.append(m)
    out["messages"] = msgs
    if isinstance(out.get("result"), dict):
        out["result"] = result_for(user, out["result"])
    return out
