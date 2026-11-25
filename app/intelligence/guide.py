"""Plain words for the AI Intelligence admin screens (RESPONSE_INSTRUCTIONS_PROMPT.md stage 1, decisions in
RESPONSE_INSTRUCTIONS_AUDIT.md): what each condition value means with an example question, the "Applies to"
sentence for a rule, and warnings that inform without blocking (a named lender the app does not know, a lender
preference that looks like lender policy). Nothing here changes how a rule is matched or what an answer says.

The text refusals themselves live in rule_store.lint; this module adds what to write instead."""
import re
from typing import Dict, List

from app.intelligence import context

# chat type -> (screen name, what it covers)
CHAT_TYPES: Dict[str, tuple] = {
    context.NEW_CHAT: ("New Chat", "Questions and customer cases typed in New Chat"),
    context.FOLLOW_UP: ("Questions after a result", "Questions asked after \"Find suitable banks\" gave a result"),
    context.DOCUMENT_CHAT: ("Document Chat", "Questions about uploaded documents"),
    context.RECOMMENDATION: ("The recommendation itself", "The lender recommendation written for a questionnaire case"),
}
# question type (intent) -> (screen name, an example a partner might type)
INTENTS: Dict[str, tuple] = {
    context.CUSTOMER_CASE: ("Customer case", "Salaried, 32, 85k in hand, wants a 60L home loan in Pune"),
    context.CALCULATION: ("Calculation", "What EMI on 40 lakh for 20 years at 8.75%?"),
    context.BANKER_LOOKUP: ("Banker or RM lookup", "Who is the home loan RM for Bajaj Finserv in Pune?"),
    context.TABLE_LOOKUP: ("Codes, payouts and rates tables", "What is the UM code and payout for Axis LAP?"),
    context.STATEMENT: ("Bank statement analysis", "Summarise this bank statement"),
    context.FINANCIALS: ("Financial statements analysis", "Analyse this balance sheet and P&L"),
    context.GST: ("GST returns analysis", "What turnover do these GST returns show?"),
    context.INCOME_DOCS: ("Income documents", "What income does this salary slip / ITR show?"),
    context.CROSS_CHECK: ("Documents checked against each other", "Do the ITR and bank statement match?"),
    context.POLICY_CHECK: ("A case checked against one lender's policy", "Is this case fine for HDFC's LAP policy?"),
    context.LENDER_MATCH: ("Which lenders suit a case", "Which lenders will fund a 650 CIBIL LAP?"),
    context.DOCUMENT_QUESTION: ("A question about an uploaded document", "What is the property value in this report?"),
    context.POLICY_QUESTION: ("A lender policy question", "What is ICICI's maximum LTV for resale flats?"),
    context.CHECKLIST: ("What is still pending for a case", "What is still pending for this case?"),
}


def labels() -> dict:
    """For the editor: each value's screen name and its help line."""
    return {"chat_types": {k: {"name": n, "help": h} for k, (n, h) in CHAT_TYPES.items()},
            "intents": {k: {"name": n, "example": e} for k, (n, e) in INTENTS.items()}}


def _join(items: List[str], all_word: str) -> str:
    if not items:
        return all_word
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _profiles(values: List[str]) -> str:
    words = {"Salaried": "salaried", "Self-Employed Business": "self-employed business",
             "Self-Employed Professional": "self-employed professional"}
    return _join([words.get(v, v) for v in values], "")


def describe(kind: str, spec: dict) -> str:
    """One sentence an admin can read back: what the rule applies to."""
    c = spec.get("conditions") or {}
    products = _join(list(c.get("products") or []), "every loan type")
    profiles = _profiles(list(c.get("customer_profiles") or []))
    who = f" for {profiles} customers" if profiles else ""
    if kind == "lender":
        extra = []
        if c.get("locations"):
            extra.append("in " + _join([str(x).title() for x in c["locations"]], ""))
        for k, label in (("credit_score", "credit score"), ("amount", "loan amount"), ("income", "income"),
                         ("tenure", "tenure")):
            lo, hi = c.get(f"{k}_min"), c.get(f"{k}_max")
            if lo is not None or hi is not None:
                extra.append(f"{label} {'' if lo is None else f'{lo:g}'}–{'' if hi is None else f'{hi:g}'}")
        tail = (", " + ", ".join(extra)) if extra else ""
        cases = f"{products} cases" if c.get("products") else "cases of every loan type"
        return f"Orders lenders inside each eligibility band for {cases}{who}{tail}."
    chats = _join([CHAT_TYPES.get(x, (x,))[0] for x in c.get("chat_types") or []], "every chat")
    intents = _join([INTENTS.get(x, (x,))[0].lower() for x in c.get("intents") or []], "every question type")
    return f"Applies to {intents} in {chats}, for {products}{who}."


# ---------------------------------------------------------------------------------------------- warnings
_POLICY_WORDS = re.compile(r"(?i)\b(cibil|credit score|insurance|ltv|foir|policy|eligib\w*|reject\w*|approv\w*|"
                           r"min(imum)?|max(imum)?|criteria|norms?|deviation)\b")


def warnings(kind: str, spec: dict, name: str = "") -> List[str]:
    """Things to know before saving; never a reason to refuse."""
    out: List[str] = []
    if kind == "lender":
        from app.services.banker_directory import canonical_lender
        unknown = [n for n in spec.get("lenders") or [] if not canonical_lender(n)[1]]
        if unknown:
            out.append("Not found in the app's lender list, so they will move nothing: "
                       + ", ".join(f"\"{n}\"" for n in unknown)
                       + ". Write the lender's name only (for example \"HDFC Bank\", not \"HDFC HL\"), without "
                         "numbering or a product.")
        if _POLICY_WORDS.search(name or ""):
            out.append("Lender preferences only reorder lenders inside each eligibility band. They never decide who "
                       "is eligible. If this rule is about lender policy (minimum CIBIL, insurance, LTV ...), add it "
                       "as a policy fact in Data quality › Policy facts, so the rules engine applies it.")
    return out


# What to write instead, for each refusal (rule_store._LINT messages, keyed by their first words)
INSTEAD = {
    "Instructions cannot change figures": "Say how to present figures instead, for example \"show the EMI first\" "
                                          "or \"put the FOIR calculation in a table\".",
    "Instructions cannot remove citations": "Citations stay. You can ask for a shorter answer instead.",
    "Instructions cannot reveal file": "Partners never see file names. Ask for the lender and the policy date "
                                       "instead.",
    "Instructions cannot promise approval": "Say \"final approval rests with the lender\", or ask for the "
                                            "conditions to clear first.",
    "Instructions cannot set aside": "Describe the layout you want; the app's rules always apply.",
    "Instructions cannot ask for invented": "Ask for missing details to be listed as \"to confirm\" instead.",
    "\"Customer Profile\" and the bankers table": "Leave those two as they are; place your sections around them.",
    "Instructions cannot hide or filter lenders": "To put some lenders first, use Lender preferences: they reorder "
                                                 "lenders inside each eligibility band and never hide one.",
}


def with_instead(message: str) -> str:
    """A refusal followed by what to write instead."""
    for start, tip in INSTEAD.items():
        if message.startswith(start):
            return f"{message} {tip}"
    return message


# ---------------------------------------------------------------------------------------------- the outcome (stage 3)
def _covers(other: dict, mine: dict) -> bool:
    """Every turn `mine` matches, `other` matches too: each of other's conditions is empty, or holds all of mine
    (and mine is not empty there, else mine matches values other does not)."""
    from app.intelligence.instructions import DIMENSIONS
    for key, _ in DIMENSIONS:
        o, m = other["conditions"].get(key) or [], mine["conditions"].get(key) or []
        if o and (not m or not set(m) <= set(o)):
            return False
    return True


def _overlaps(other: dict, mine: dict) -> bool:
    from app.intelligence.instructions import DIMENSIONS
    for key, _ in DIMENSIONS:
        o, m = other["conditions"].get(key) or [], mine["conditions"].get(key) or []
        if o and m and not set(o) & set(m):
            return False
    return True


def _dates_meet(a: dict, b: dict) -> bool:
    return ((not a.get("effective_until") or not b.get("effective_from") or a["effective_until"] >= b["effective_from"])
            and (not b.get("effective_until") or not a.get("effective_from") or b["effective_until"] >= a["effective_from"]))


def _no_effect(spec: dict) -> bool:
    """The rule would send nothing to the model: no instructions, no builder wording, and its sections are the
    built-in order (or none)."""
    from app.intelligence import instructions
    if spec.get("instructions") or instructions.builder_text(spec.get("builder")):
        return False
    if spec.get("checklist_order") or spec.get("checklist_detail"):
        return False
    sections = spec.get("required_sections") or []
    intents = spec["conditions"].get("intents") or []
    layouts = instructions.built_in_layouts()
    return not sections or (len(intents) == 1 and sections == layouts.get(intents[0]))


def outcome(kind: str, spec: dict, rule_id: str = "", name: str = "") -> dict:
    """What publishing this response rule would do, in plain words, from the live rules (code only, free): the rules
    it beats and loses to, whether one always wins over it, whether it changes nothing, and its dates.
    {"summary": [...], "warnings": [...], "beats": [...], "loses_to": [...]}"""
    from datetime import datetime
    from app.intelligence import instructions, rule_store
    out = {"summary": [], "warnings": [], "beats": [], "loses_to": []}
    today = datetime.now(rule_store.IST).date().isoformat()
    if spec.get("effective_until") and spec["effective_until"] < today:
        out["warnings"].append(f"Its last day ({spec['effective_until']}) has passed: it would apply to nothing.")
    elif spec.get("effective_from") and spec["effective_from"] > today:
        out["summary"].append(f"Scheduled: it starts on {spec['effective_from']}.")
    if kind != "response":
        return out
    if _no_effect(spec):
        out["warnings"].append("It changes nothing: it adds no wording, and its sections are the built-in order. "
                               "Edit the sections, the tone or the instructions.")
    me = {"id": rule_id or "", "name": name, "version": 10 ** 6, "spec": spec}     # a publish is the newest version
    for other in rule_store.published("response"):
        if other["id"] == rule_id or not _dates_meet(other["spec"], spec) or not _overlaps(other["spec"], spec):
            continue
        tag = f"\"{other['name']}\" v{other['version']}"
        if instructions._rank(other) > instructions._rank(me):
            out["loses_to"].append(other["name"])
            if _covers(other["spec"], spec):
                out["warnings"].append(f"{tag} always wins over it: it matches every question this rule does and is "
                                       f"more specific or has a higher priority. This rule would never apply.")
            else:
                out["summary"].append(f"Where it overlaps {tag}, that rule wins (more specific or higher priority).")
        else:
            out["beats"].append(other["name"])
            out["summary"].append(f"Where it overlaps {tag}, this rule wins.")
    if not out["loses_to"] and not out["beats"]:
        out["summary"].append("No live rule overlaps it.")
    return out


def preview(spec: dict) -> dict:
    """A free, code-only view of the layout this rule asks for: the sections in their final order with their lengths,
    and the exact text it adds to the prompt for its question type."""
    from app.intelligence import context as ctx, instructions
    intents = spec["conditions"].get("intents") or []
    intent = intents[0] if len(intents) == 1 else ctx.CUSTOMER_CASE
    layouts = instructions.built_in_layouts()
    order = spec.get("required_sections") or layouts.get(intent) or []
    lengths = {s["name"]: s["length"] for s in (spec.get("builder") or {}).get("sections") or []}
    return {"question_type": INTENTS.get(intent, (intent,))[0], "example": INTENTS.get(intent, ("", ""))[1],
            "sections": [{"name": s, "length": lengths.get(s, "normal")} for s in order],
            "built_in": not spec.get("required_sections"), "prompt_text": instructions._text(spec, intent)}
