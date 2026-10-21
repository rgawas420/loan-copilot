"""A question about one lender's loan product whose policy the knowledge base does not hold ("personal loan of
L&T Finance for salary person"): the app says so and shows what it does hold, instead of "not found".

It answers only when both are true:
1. no ACTIVE document is tagged with this lender and product, other than contact lists, payout grids, code books,
   pincode and company lists (they hold no policy);
2. no passage the search selected names both the lender and the product, other than from such lists (a row
   "L & T | Personal Loan | Amol" names both, but is not the policy).
Then the reply lists, each with its source: approved policy facts for exactly this product, facts still pending
review (marked so), the RM lists' coverage (counts only, no names), and the lender's other documents by product
(named, never used: a business-loan program is not a personal-loan policy). Nothing is inferred: no minimum
salary, CIBIL, ROI or fee is written unless a fact row holds it. Facts tagged with no product, or another one
("Salaried" from a LAP flyer), are left out.

Contact, code, payout and pincode questions are not handled here (the directory and the table lookup answer them),
nor are questions naming several lenders or products. With the lender's-website fallback switched on
(OFFICIAL_WEB_FALLBACK), the lender's site is read too, and the reply has three sections (with_website): what the
knowledge base holds, what the website states, and what neither source has.
"""
import logging
import re
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple

log = logging.getLogger(__name__)
NOT_POLICY = {"Contacts", "Payout", "Codes", "Pincode list", "Company list"}   # document types that hold no policy
NOT_HERE = {"code", "payout", "pincode", "contact"}
TITLES_SHOWN = 2                  # other documents named per loan type
FACTS_SHOWN = 8
TOP_CITIES = 3
CHUNKS_READ = 400                 # chunks of an untagged lender document read for the product's name
_ID_WORD = re.compile(r"(?=\w*\d)\w{16,}")  # "1 ceqfSyl7rOMJyctxhX7KdMdu fVy9KA", "file 000000004f4c81f6...": no title


@dataclass
class PolicyGap:
    question: str
    lender: str
    product: str
    approved: List[dict] = field(default_factory=list)
    pending: List[dict] = field(default_factory=list)
    rm: Optional[dict] = None                                    # banker_directory.city_counts
    other_docs: Dict[str, List[str]] = field(default_factory=dict)   # product ('' = untagged) -> titles
    untitled: Dict[str, int] = field(default_factory=dict)           # product -> documents with no readable title

    @property
    def what(self) -> str:
        return f"{self.lender} {self.product}"

    def text(self) -> str:
        return (f"**{self.what}**\n\nA complete {self.what} eligibility policy was not found in the knowledge base, "
                "so its eligibility terms (minimum income, CIBIL, FOIR, rate, fees) can't be confirmed from our "
                "sources.\n\n**What the knowledge base does have**\n" + "\n".join(self._held()) +
                f"\n\nAsk the {self.lender} RM for the current {self.product} policy, or ask an admin to add it to "
                "the knowledge base.")

    def with_website(self) -> Tuple[str, str]:
        """(the text before, the text after) the answer from the lender's website: the knowledge-base section first,
        the website's answer in between, then what neither source has."""
        head = (f"**{self.what}**\n\n**From our knowledge base**\nNo complete {self.what} policy is in the "
                "knowledge base. It does have:\n" + "\n".join(self._held()) +
                f"\n\n**From {self.lender}'s official website**\n")
        tail = (f"\n\n**Not available**\nAnything asked that neither section above states is not in our sources. "
                f"Ask the {self.lender} RM for the current {self.product} policy, or ask an admin to add it to the "
                "knowledge base.")
        return head, tail

    def _held(self) -> List[str]:
        from app.services.policy_facts import FACTS
        have = []
        for r in self.approved[:FACTS_SHOWN]:
            have.append(f"- **{FACTS.get(r['fact'], r['fact'])}** (approved; {_where(r)}): {_value(r)}")
        for r in self.pending[:FACTS_SHOWN]:
            have.append(f"- {FACTS.get(r['fact'], r['fact'])} (**pending review, not confirmed**; {_where(r)}): "
                        f"{_value(r)}")
        if self.rm and self.rm["cities"]:
            top = ", ".join(f"{c} {n}" for c, n in self.rm["cities"][:TOP_CITIES])
            n_cities = len(self.rm["cities"])
            have.append(f"- **RMs:** {self.rm['bankers']} {self.what} RMs for {n_cities} "
                        f"cit{'y' if n_cities == 1 else 'ies'} (most in {top}), from the RM lists. "
                        "Ask with the city to see them.")
        groups = []
        for prod in sorted(set(self.other_docs) | set(self.untitled), key=lambda p: (p == "", p)):
            titles = self.other_docs.get(prod, [])
            n = len(titles) + self.untitled.get(prod, 0)
            named = ", ".join(f'"{t}"' for t in titles[:TITLES_SHOWN]) if prod else ""
            groups.append(f"{prod or 'no loan type'} ({n}{': ' + named if named else ''})")
        if groups:
            have.append(f"- **Other {self.lender} documents:** {'; '.join(groups)}. None of them is a "
                        f"{self.product} policy, so nothing from them is used here.")
        return have

    def chips(self) -> List[dict]:
        from app.rag import states
        if self.rm and self.rm["cities"]:
            return [states.action(f"{self.product} RMs", f"{self.what} RM")]
        return []

    def trace(self) -> dict:
        return {"lender": self.lender, "product": self.product,
                "approved": [r.get("fact_id") for r in self.approved], "pending": [r.get("fact_id") for r in self.pending],
                "rm_bankers": (self.rm or {}).get("bankers", 0), "other_docs": self.other_docs, "untitled": self.untitled}


def _value(r: dict) -> str:
    v = f"{r['value']} {r['unit']}".strip() if r.get("unit") else r["value"]
    return v + (f" ({r['customer_category']})" if r.get("customer_category") else "")


def _where(r: dict) -> str:
    return f"source: {r['source']}" if r.get("source") else "no source recorded"


def find(question: str, plan, selected) -> Optional[PolicyGap]:
    """The gap reply for this question, or None when the normal answer should run (see the module docstring)."""
    if len(plan.banks) != 1 or len(plan.products) != 1 or NOT_HERE & set(plan.metrics):
        return None
    try:
        if any(c.bank_match and c.product_match and _is_policy(c) for c in selected):
            return None
        return _build(question, plan.banks[0], plan.products[0])
    except Exception:
        log.exception("Policy gap check failed")
        return None


def _is_policy(c) -> bool:
    """A selected passage that can hold a policy: not from a contact list, payout grid, code book or pincode list
    (a row "L & T | Personal Loan | Amol" names both, but is not the policy). Unknown documents count."""
    from app.services import kb_versions
    a = kb_versions.authority_map().get(c.doc.metadata.get("source") or "") or {}
    return a.get("doc_type") not in NOT_POLICY


def _build(question: str, lender: str, product: str) -> Optional[PolicyGap]:
    from app.rag import bankers, entities
    from app.services import kb_versions
    from app.services.banker_directory import canonical_product, key
    from app.services.knowledge_base import _db, document_chunks
    from app.services.policy_facts import APPROVED, PENDING
    product = canonical_product(product) or product
    active = kb_versions.active_versions()
    gap = PolicyGap(question=question, lender=lender, product=product)
    with closing(_db()) as db:
        docs = [dict(r) for r in db.execute("SELECT path, title, product, doc_type FROM kb_docs WHERE bank=?", (lender,))]
        docs = [d for d in docs if d["path"] in active]
        if any(d["product"] == product and d["doc_type"] not in NOT_POLICY for d in docs):
            return None                     # a policy document exists: the search answers (or misses) it
        for d in docs:
            if d["product"] == product:     # this product's contact list / payout grid: not a policy
                continue
            title = d["title"] or ""
            if _ID_WORD.search(title) or not title:
                gap.untitled[d["product"] or ""] = gap.untitled.get(d["product"] or "", 0) + 1
                continue
            titles = gap.other_docs.setdefault(d["product"] or "", [])
            if title not in titles:
                titles.append(title)
        today = date.today().isoformat()
        rows = [dict(r) for r in db.execute(
            "SELECT * FROM policy_facts WHERE lender_key=? AND product=? AND status IN (?,?) "
            "AND (effective_from IS NULL OR effective_from<=?) AND (effective_until IS NULL OR effective_until>=?) "
            "ORDER BY status, fact, effective_from DESC", (key(lender), product, APPROVED, PENDING, today, today))]
    # an untagged policy document of the lender's that names the product may be its policy: not a gap
    for d in docs:
        if not d["product"] and d["doc_type"] not in NOT_POLICY and any(
                entities.mentions(c.page_content, [product], entities.table("product"))
                for c in document_chunks(d["path"], CHUNKS_READ)):
            return None
    gap.approved = [r for r in rows if r["status"] == APPROVED]
    gap.pending = [r for r in rows if r["status"] == PENDING]
    summary = bankers.city_summary(question, lender, product)
    gap.rm = summary.counts if summary and summary.counts["cities"] else None
    if not (gap.approved or gap.pending or gap.rm or gap.other_docs or gap.untitled):
        return None                         # nothing to show: the normal answer says what it can
    return gap
