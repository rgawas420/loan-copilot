"""What kind of evidence a question needs, decided by rules before any search (and recorded in the trace).

    private     Urban Money's own data: codes, payouts, commissions, slabs, private RM / DSA contacts. Internal
                sources only; never a public search, even when the question also asks something public
    public      public facts about an institution or a regulator (websites, customer care, RBI rates, news):
                a web search, limited to official sites when the institution is known
    insurance   a question about an insurer's plan (SBI Life, HDFC ERGO ...): the insurer's own site and the
                regulator (IRDAI) only, never its parent bank's site
    ambiguous   names an insurer but no plan and nothing specific to look up ("SBI Life insurance policy"): a
                short clarifying question instead of guessing which plan or what about it
    case        a loan case or lender policy: the knowledge base, the structured rules and the eligibility engine
    general     an explanation that needs no institution-specific evidence

Only 'ambiguous' and 'insurance' change where a question goes today; the others keep their existing routes
(app/rag/websearch.py for public facts, the knowledge base for the rest) and are kept for the trace.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional

from app.rag import sources

PRIVATE, PUBLIC, INSURANCE, AMBIGUOUS, CASE, GENERAL = "private", "public", "insurance", "ambiguous", "case", "general"

# what an insurance question can ask for; any of these makes it specific enough to look up
INSURANCE_ASKS = re.compile(
    r"\b(claims?|premiums?|surrender|maturity|revival|lapse|grievance|customer care|toll[- ]?free|helpline|branch|"
    r"status|renew\w*|terms?|wording|exclusions?|benefits?|uin|brochure|riders?|sum assured|cover(?:age)?|"
    r"free[- ]look|nominee|nomination|tax|80c|10\(10d\)|returns?|nav|fund|loan against policy|plans? (?:list|options))\b",
    re.I)
GENERIC = {"insurance", "policy", "policies", "plan", "plans", "life", "general", "health", "term", "company", "the",
           "a", "an", "of", "for", "about", "details", "detail", "info", "information", "tell", "me", "give", "what",
           "is", "are", "which", "best", "good", "please", "kya", "hai", "ke", "ka", "ki", "bare", "mein", "batao",
           "sangaa", "mahiti", "and", "my", "customer", "client"}
# A question about a person ("my customer Ramesh's policy") keeps only the fixed words for its search: a name cannot
# be told apart from a plan name, so neither is sent.
PERSON_HINT = re.compile(r"\b(customer|client|applicant|mr|mrs|ms|shri|smt|my|his|her|ka|ki|ke|cha|chi|che|name)\b", re.I)
OPTIONS = [("Plan types", "overview of {i}'s plan types"), ("A specific plan", "{i} plan "),
           ("Premium or servicing", "{i} premium payment and policy servicing"),
           ("Claims", "{i} claim process")]


@dataclass
class Route:
    kind: str
    reason: str
    institution: str = ""
    domains: List[str] = field(default_factory=list)
    clarification: str = ""
    options: List[dict] = field(default_factory=list)
    terms: List[str] = field(default_factory=list)      # public words for the search: the plan and what is asked
    question: str = ""                                  # the question as routed (a follow-up names the insurer)

    @property
    def followup(self) -> bool:
        return bool(self.question)

    def trace(self) -> dict:
        return {"kind": self.kind, "reason": self.reason, "institution": self.institution or None,
                "domains": self.domains, **({"routed_question": self.question} if self.question else {})}


FOLLOWUP_WORDS = 10                  # a follow-up this short ("child plan", "and the claim process?") continues the chat


# An insurance product named with a bank means the bank's insurer: SBI has no child plan, SBI Life does.
LIFE_PRODUCT = re.compile(r"\b(child(?:ren)?'?s? (?:plans?|policy|policies|insurance)|term (?:plans?|insurance|policy)|"
                          r"ulips?|endowment|money ?back|pension plans?|retirement plans?|life (?:insurance|cover|policy)|"
                          r"savings? plans?|guaranteed (?:returns?|income) plans?|annuity)\b", re.I)
GENERAL_PRODUCT = re.compile(r"\b(health (?:insurance|policy|plans?)|mediclaim|motor (?:insurance|policy)|car insurance|"
                             r"bike insurance|home insurance|travel insurance|general insurance)\b", re.I)
BANK_INSURERS = {"State Bank of India": ("SBI Life Insurance", "SBI General Insurance"),
                 "HDFC Bank": ("HDFC Life Insurance", "HDFC ERGO General Insurance"),
                 "ICICI Bank": ("ICICI Prudential Life Insurance", "ICICI Lombard General Insurance"),
                 "Kotak Mahindra Bank": ("Kotak Life Insurance", ""),
                 "Bajaj Finserv": ("Bajaj Allianz Life Insurance", "Bajaj Allianz General Insurance")}
HISTORY_MESSAGES = 12                # the messages the app sends with a question (frontend chatHistory)


def bank_insurer(question: str) -> str:
    """The insurer a question means when it names a bank and an insurance product ("SBI child plans")."""
    from app.rag import entities
    life, general = LIFE_PRODUCT.search(question or ""), GENERAL_PRODUCT.search(question or "")
    if not (life or general):
        return ""
    for bank in entities.find_banks(question):
        pair = BANK_INSURERS.get(bank)
        if pair:
            return pair[0] if life else pair[1]
    return ""


def _insurer_of(history: Optional[list]) -> str:
    """The insurer the conversation is about: the latest message (the partner's or the assistant's) naming one,
    unless a later question of the partner's moved on to a lender ("" then, and when none is named)."""
    from app.rag import entities
    for m in reversed((history or [])[-HISTORY_MESSAGES:]):
        text = str(m.get("text", ""))
        found = sources.insurers_in(text) or ([bank_insurer(text)] if bank_insurer(text) else [])
        if found:
            return found[0]
        if m.get("role", "user") == "user" and entities.find_banks(text):
            return ""                     # the chat moved on to a lender
    return ""


def classify(question: str, history: Optional[list] = None) -> Route:
    """The route of a question; history: the conversation so far, so a short follow-up ("child plan") after a
    question about an insurer is about that insurer."""
    from app.rag import entities, websearch
    q = question or ""
    insurer = "" if sources.insurers_in(q) or websearch.INTERNAL.search(q) else bank_insurer(q)
    if insurer:                           # "SBI child plans": SBI Life's
        routed = classify(f"{insurer} {q}")
        routed.question = f"{insurer} {q}"
        routed.reason += f" (an insurance product of the bank's insurer, {insurer})"
        return routed
    if history and not sources.insurers_in(q) and not entities.find_banks(q) and not websearch.INTERNAL.search(q) \
            and len(q.split()) <= FOLLOWUP_WORDS:
        insurer = _insurer_of(history)
        if insurer:
            routed = classify(f"{insurer} {q}")
            if routed.kind in (INSURANCE, AMBIGUOUS):
                routed.question = f"{insurer} {q}"
                routed.reason += " (a follow-up: the conversation is about this insurer)"
                return routed
    if websearch.INTERNAL.search(q):
        return Route(PRIVATE, "asks for Urban Money's own data (codes, payouts, contacts)")
    insurers = sources.insurers_in(q)
    if insurers:
        name = insurers[0]
        domains = sources.insurer_domains(name) + sources.INSURANCE_REGULATOR
        rest = re.sub(r"[^a-z0-9 ]+", " ", q.lower())
        for sp in sources.insurer_spellings():
            rest = rest.replace(sp, " ")
        specific = [w for w in rest.split() if w not in GENERIC and len(w) > 1]
        if not INSURANCE_ASKS.search(q) and not specific:
            return Route(AMBIGUOUS, "names an insurer but no plan or what to look up", name, domains,
                         clarification=(f"{name} offers many plans. What do you need: an overview of its plan "
                                        "types, one plan's terms (name the plan or its UIN), premium payment and "
                                        "policy servicing, or the claim process?"),
                         options=[{"label": label, "text": text.format(i=name), "send": not text.endswith(" ")}
                                  for label, text in OPTIONS])
        asks = [m.group(0).lower() for m in INSURANCE_ASKS.finditer(q)]
        nouns = [w for w in ("plan", "policy") if specific and re.search(rf"\b{w}s?\b", q, re.I)]   # "child plan"
        terms = asks if PERSON_HINT.search(q) else list(dict.fromkeys(specific + nouns + asks))
        return Route(INSURANCE, "asks about an insurer's plan or service", name, domains, terms=terms[:8])
    if websearch.is_web_question(q):
        return Route(PUBLIC, "asks for public information about an institution or a regulator")
    if entities.find_banks(q) or re.search(r"\b(roi|foir|ltv|cibil|eligib\w*|salary|income|emi|lakh|crore)\b", q, re.I):
        return Route(CASE, "a lender policy or a loan case")
    return Route(GENERAL, "an explanation")
