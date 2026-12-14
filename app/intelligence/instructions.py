"""Response Instructions: which published rule presents this answer, and the text that goes to the model.

One rule applies to a turn. The most specific match wins (the most conditions set; on a tie chat type, then product,
then intent, then customer profile), then the highest priority, then the version published last. No model is asked and
nothing is random, so the same turn always gets the same rule.

A rule shapes presentation only. Its text goes after the app's fixed rules and says it is subordinate to them; the
answer's checks run as usual. Answers the app writes itself never reach a model, so no rule reaches them (FIXED_BY_APP).
AI_ENGINE=on is what applies rules: off and shadow never read them."""
import hashlib
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.intelligence import context, rule_store

log = logging.getLogger(__name__)

DIMENSIONS = (("chat_types", "chat_type"), ("products", "product"), ("intents", "intent"),
              ("customer_profiles", "customer_profile"))

FIXED_BY_APP = ("Small talk", "Clarifying questions", "Noted customer details and undo",
                "Banker-only lists", "Requests for a missing loan type or city", "\"Not found\" replies",
                "Web and official-site answers")

_HEADING = re.compile(r'^\s*(?:\d+\.\s*)?(?:Then\s+)?"?#{2,3} ([^"\n]+)', re.M)

_PREAMBLE = ("ADMIN PRESENTATION RULES. These set the structure and wording of this answer only. Every rule above still "
             "applies and wins over anything here: they cannot change a figure, a result, an eligibility outcome, a "
             "lender's status, a citation or a restriction, and they do not allow anything the rules above forbid. "
             "Show only sections that have content for this question.")
_ANCHORS = ("Keep the \"**Customer Profile**\" line with its table, and the bankers heading with its numbered table, "
            "exactly as the rules above give them; follow-up questions read them back.")


@dataclass
class Turn:
    chat_type: str
    intent: str
    product: str = ""
    customer_profile: str = ""


@dataclass
class Applied:
    """The rule chosen for a turn."""
    rule_id: str
    name: str
    version: int
    text: str
    resolutions: List[str] = field(default_factory=list)      # the other matches, and why this one won
    sections: List[str] = field(default_factory=list)         # required sections, in order (the after-answer check)
    lengths: Dict[str, str] = field(default_factory=dict)     # section -> short / normal / detailed (the builder)

    def trace(self) -> dict:
        return {"rule_versions": {self.rule_id: self.version}, "name": self.name, "resolutions": self.resolutions}


def customer_profile(fields: Optional[dict]) -> str:
    from app.rag.lender_eligibility import _profile_type
    return _profile_type((fields or {}).get("employment", "")) or ""


def _headings(text: str) -> List[str]:
    return [re.split(r"\s+[—–]\s+", h)[0].strip() for h in _HEADING.findall(text)]


def built_in_layouts() -> Dict[str, List[str]]:
    """Each fixed layout's section headings, read from the rules that define it, so they cannot drift apart."""
    from app.rag import financials, gst, statement
    from app.rag.profile import PROFILE_RULES
    return {context.CUSTOMER_CASE: _headings(PROFILE_RULES), context.STATEMENT: _headings(statement.RULES),
            context.FINANCIALS: _headings(financials.RULES), context.GST: _headings(gst.RULES)}


def seeds() -> List[dict]:
    """Rules that restate today's layouts, for an admin to start from. Publishing one changes nothing."""
    names = {context.CUSTOMER_CASE: "customer case", context.STATEMENT: "bank statement",
             context.FINANCIALS: "financial statements", context.GST: "GST returns"}
    return [{"name": f"Today's layout: {names[i]}", "spec": {"conditions": {"intents": [i]}, "required_sections": s}}
            for i, s in built_in_layouts().items()]


def templates() -> List[dict]:
    """Starting points for a new rule (decision 1, RESPONSE_INSTRUCTIONS_AUDIT.md): each a complete spec the admin
    adjusts before saving, with a line saying what it does. Nothing is saved until the admin saves it."""
    case = built_in_layouts()[context.CUSTOMER_CASE]
    eligibility_first = ["Eligibility calculation"] + [s for s in case if s != "Eligibility calculation"]

    def sections(order, short=()):
        return [{"name": s, "length": "short" if s in short else "normal"} for s in order]

    def builder(layout="", order=(), short=(), **kw):
        return {"layout": layout, "sections": sections(order, short) if order else [], "tone": "", "hinglish": False,
                "end_with": "", **kw}

    def spec(intents, instructions="", **b):
        return {"conditions": {"chat_types": [], "products": [], "intents": intents, "customer_profiles": []},
                "instructions": instructions, "required_sections": [], "checklist_order": "", "checklist_detail": "",
                "priority": 100, "effective_from": None, "effective_until": None, "builder": builder(**b)}
    return [
        {"id": "short", "name": "Shorter answers for one loan type",
         "does": "Customer-case answers that fit one phone screen. Tick the loan type it is for.",
         "spec": spec([context.CUSTOMER_CASE], "Keep the whole answer short enough to read on one phone screen.",
                      layout=context.CUSTOMER_CASE, order=case,
                      short=("Case summary", "Missing information", "Documents required"), tone="plain")},
        {"id": "eligibility_first", "name": "Lead with eligibility and EMI",
         "does": "Customer-case answers open with the eligible amount and EMI, then the rest in the usual order.",
         "spec": spec([context.CUSTOMER_CASE], "Open with the eligible loan amount and the EMI.",
                      layout=context.CUSTOMER_CASE, order=eligibility_first)},
        {"id": "documents_checklist", "name": "Documents as a checklist",
         "does": "Customer-case answers end with the documents to collect, grouped as a checklist.",
         "spec": spec([context.CUSTOMER_CASE], "Show the documents as a checklist grouped by KYC, income and property.",
                      end_with="documents")},
        {"id": "statement_summary", "name": "Bank statement summary first",
         "does": "Bank statement answers open with a three-line lending summary.",
         "spec": spec([context.STATEMENT], "Start with a three-line summary for lending: average balance, monthly "
                                           "credits, and any bounces.")},
        {"id": "plain", "name": "Plain wording",
         "does": "Every answer in plain, simple words, friendly to partners who mix Hindi and English.",
         "spec": spec([], tone="plain", hinglish=True)},
    ]


def sections_of(spec: dict) -> Tuple[List[str], Dict[str, str]]:
    """(required sections, their lengths) for the after-answer check."""
    lengths = {s["name"]: s["length"] for s in (spec.get("builder") or {}).get("sections") or []}
    return list(spec.get("required_sections") or []), lengths


def _matches(spec: dict, turn: Turn) -> bool:
    cond = spec["conditions"]
    return all(not cond[key] or getattr(turn, attr) in cond[key] for key, attr in DIMENSIONS)


def _rank(rule: dict) -> Tuple:
    set_dims = tuple(bool(rule["spec"]["conditions"][key]) for key, _ in DIMENSIONS)
    return (sum(set_dims), set_dims, rule["spec"]["priority"], rule["version"], rule["id"])


def choose(turn: Turn, rules: List[dict]) -> Tuple[Optional[dict], List[dict]]:
    """(the winner, the other matches)."""
    found = sorted((r for r in rules if _matches(r["spec"], turn)), key=_rank, reverse=True)
    return (found[0], found[1:]) if found else (None, [])


# Sections a rule may move but never drop: follow-up questions read the bankers table back, and the sources carry the
# citations and the verification status.
PROTECTED_SECTIONS = {context.CUSTOMER_CASE: ("<location> bankers and UM codes", "Sources and verification status")}

_LENGTH_TEXT = {"short": "Keep \"{}\" short: two or three lines.", "detailed": "Give \"{}\" in full detail."}
_TONE_TEXT = {"plain": "Use plain, simple words and short sentences.",
              "formal": "Use a formal, professional tone."}
_HINGLISH = ("Write for partners who mix Hindi and English: simple words, and the loan terms they use (EMI, CIBIL, "
             "down payment, top-up) are fine. Keep figures, lender names and section headings exactly as given.")
_ENDING = {"next_step": "End with one line: the partner's next step.",
           "documents": "End with the documents to collect, as a short checklist."}


def builder_text(builder: Optional[dict]) -> List[str]:
    """The layout builder's choices in words (stage 2). Section order and hiding go through required_sections."""
    if not builder:
        return []
    out = [_LENGTH_TEXT[s["length"]].format(s["name"]) for s in builder.get("sections") or []
           if s.get("length") in _LENGTH_TEXT]
    if builder.get("tone") in _TONE_TEXT:
        out.append(_TONE_TEXT[builder["tone"]])
    if builder.get("hinglish"):
        out.append(_HINGLISH)
    if builder.get("end_with") in _ENDING:
        out.append(_ENDING[builder["end_with"]])
    return out


def _text(spec: dict, intent: str) -> str:
    parts, sections = [], spec["required_sections"]
    if spec["instructions"]:
        parts.append(spec["instructions"])
    parts += builder_text(spec.get("builder"))
    if sections and sections != built_in_layouts().get(intent):
        parts.append("Use these sections, in this order, in place of any other section order given above:\n"
                     + "\n".join(f"- {s}" for s in sections))
    if not parts:
        return ""
    return "\n\n".join([_PREAMBLE, *parts] + ([_ANCHORS] if intent == context.CUSTOMER_CASE else []))


def for_turn(turn: Turn) -> Optional[Applied]:
    """The rule for this turn, or None. Only with AI_ENGINE=on; a failure here leaves the answer as it is today."""
    if context.mode() != context.ON:
        return None
    try:
        win, others = choose(turn, rule_store.in_force(rule_store.RESPONSE))
        if win is None:
            return None
        why = [f"\"{o['name']}\" v{o['version']} also matched; \"{win['name']}\" is more specific or has priority"
               for o in others]
        return Applied(win["id"], win["name"], win["version"], _text(win["spec"], turn.intent), why,
                       *sections_of(win["spec"]))
    except Exception:
        log.exception("Response instructions failed; answering without them")
        return None


def shadow_for_turn(turn: Turn) -> Optional[dict]:
    """RESPONSE_RULES_V2=on: the draft in shadow that would have won this turn over the live rules (its own live
    version set aside), or None. Recorded only: the prompt is never changed by it."""
    from app.intelligence import layout_check
    if context.mode() != context.ON or not layout_check.is_on():
        return None
    try:
        drafts = rule_store.shadows()
        if not drafts:
            return None
        ids = {d["id"] for d in drafts}
        live = [r for r in rule_store.in_force(rule_store.RESPONSE) if r["id"] not in ids]
        win, _ = choose(turn, live + [{**d, "shadow": True} for d in drafts])
        if not win or not win.get("shadow"):
            return None
        sections, lengths = sections_of(win["spec"])
        return {"rule": win["name"], "version": win["version"], "sections": sections, "lengths": lengths,
                "would_add_chars": len(_text(win["spec"], turn.intent))}
    except Exception:
        log.exception("Response instructions shadow failed")
        return None


def checklist_format(product: str = "", profile: str = "") -> Dict[str, str]:
    """How the app lays out its checklist reply ("what is still pending?"): {"order", "detail"} from the most specific
    published rule for the checklist intent that sets them; the defaults ("most_lenders", "full") otherwise. Layout
    only: the items and their results come from the checklist. AI_ENGINE=on only, like every rule."""
    out = {"order": "most_lenders", "detail": "full"}
    if context.mode() != context.ON:
        return out
    try:
        rules = [r for r in rule_store.in_force(rule_store.RESPONSE)
                 if r["spec"].get("checklist_order") or r["spec"].get("checklist_detail")]
        win, _ = choose(Turn(context.NEW_CHAT, context.CHECKLIST, product, profile), rules)
    except Exception:
        log.exception("Response instructions failed; the checklist keeps its default layout")
        return out
    if win is not None:
        out["order"] = win["spec"].get("checklist_order") or out["order"]
        out["detail"] = win["spec"].get("checklist_detail") or out["detail"]
        out["rule"] = f"{win['name']} v{win['version']}"
    return out


def signature() -> str:
    """Changes whenever the rules in force change, so a saved answer is not reused after a publish. Empty with no rule
    in force, or unless AI_ENGINE=on."""
    if context.mode() != context.ON:
        return ""
    try:
        rules = rule_store.in_force(rule_store.RESPONSE)
    except Exception:
        log.exception("Response instructions failed")
        return ""
    ids = sorted(f"{r['id']}:{r['version']}" for r in rules)
    return hashlib.sha256("|".join(ids).encode()).hexdigest()[:16] if ids else ""


def keep_anchors(answer: str, profile, match) -> str:
    """A customer-case answer written under an admin rule must still carry what follow-ups read back: the Customer
    Profile table and the bankers table. Whatever the model dropped is added from the app's own data."""
    from app.rag import followup
    from app.rag.profile import bankers_table
    extra = []
    if followup.read_table(answer) is None:
        extra.append(f"**Customer Profile**\n\n{profile.profile_table()}")
    if match is not None and getattr(match, "top", None) and not followup.read_lenders(answer)[0]:
        where = f"{profile.city} " if profile.city else ""
        head = "### Lenders for this case" if getattr(match, "contacts_hidden", False) else f"### {where}bankers"
        extra.append(f"{head}\n\n{bankers_table(match)}")
    return "\n\n".join([answer.rstrip(), *extra]) if extra else answer
