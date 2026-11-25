"""The category-wise New Chat questionnaire (NEW_QUESTIONNAIRE=on; NEW_QUESTIONNAIRE_PROMPT.md, split and decisions in
NEW_QUESTIONNAIRE_AUDIT.md).

One registry describes every loan category the partner's PDF covers. A category is a list of sections in PDF order:
the customer's details first (name, mobile, current overdue, settled, urgency: decision 5), then the PDF's own
sections ("Common questions", "A. Builder purchase", "Choose the vehicle type" ...), then a short "Checking points"
section asking only the page-1 points the category's list leaves out (decision 10). A section applies when its branch
answer says so (a Home Loan's purpose, a LAP's facility ...); inside it, each step is one PDF question, split into
answers that each have a key, a type and their own branch condition.

The flow is the sections' questions in that order, nothing reordered: this replaces, for a registered category, the
old question sets (questionnaire.py modules), their "needed to match lenders first" ordering, the car flowchart
intake and the 21-checkpoint ordering (checklist_flow). The checkpoints stay as the assessment the answers feed.

Keys shared with the rest of the app keep their meaning, so the rules engine, the figures, case memory, the case
sheet and saved chats read these cases as any other. A saved case started on the old questions keeps its answers:
KEY_MAP carries an old key's answer over to the new key it became (never overwriting an answer the new key has),
and the case is then asked only what it has not answered.

Nothing here calls a model.
"""
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from app.core.config import get_settings
from app.rag.question_spec import Q

Cond = Callable[[dict], bool]


@dataclass
class Step:
    n: int                        # the PDF question number within its section
    heading: str                  # a few words: "Project cost"
    questions: List[Q]


@dataclass
class Section:
    key: str                      # stable id: "customer", "common", "A", "type", "checks" ...
    title: str                    # shown in the heading: "A. Builder purchase"
    steps: List[Step]
    when: Optional[Cond] = None   # the section's branch; None = always
    pdf: bool = True              # numbered as the PDF numbers it; False (checking points): count the steps asked

    def applies(self, case: dict) -> bool:
        return self.when is None or bool(self.when(case))


@dataclass
class Category:
    loan_type: str                                    # the stored loan type (a questionnaire LOAN_TYPES name)
    sections: List[Section]
    profile: Optional[str] = None                     # set from the category, not asked (None: asked or derived)
    min_keys: List[str] = field(default_factory=list)          # needed to match lenders, where they apply
    labels: Dict[str, str] = field(default_factory=dict)       # case-sheet labels for the category's keys
    personal_keys: set = field(default_factory=set)            # names: never sent to a model or a web query
    name_keys: set = field(default_factory=set)                # answers that must be names in words
    derived_keys: set = field(default_factory=set)             # set by derive(), kept with the case
    derive: Optional[Callable[[dict], dict]] = None            # answers worked out from others (no model)
    key_map: Dict[str, str] = field(default_factory=dict)      # old key -> new key, for saved cases
    aliases: Tuple[str, ...] = ()                              # other stored loan types it answers for (a car case
                                                               # is "Car Loan" until it becomes New Car / Used Car)
    enabled: Optional[Callable[[], bool]] = None               # an extra switch the category needs (the business
                                                               # loans need NEW_LOAN_TYPES=on); None = always


REGISTRY: Dict[str, Category] = {}


def register(cat: Category) -> Category:
    """Add or replace a category. A key is asked once per section; sections that never apply together (a
    Professional Loan's term-loan, overdraft and equipment paths) may each ask it, and the first section that applies
    to a case asks it there."""
    for s in cat.sections:
        seen = set()
        for st in s.steps:
            for q in st.questions:
                if q.key in seen:
                    raise ValueError(f"{cat.loan_type}: key {q.key} is asked twice in section {s.key}")
                seen.add(q.key)
    for name in (cat.loan_type, *cat.aliases):
        REGISTRY[name] = cat
    return cat


def is_on() -> bool:
    return (get_settings().new_questionnaire or "off").strip().lower() == "on"


def category(case: dict) -> Optional[Category]:
    cat = REGISTRY.get(case.get("loan_type") or "")
    return cat if cat and (cat.enabled is None or cat.enabled()) else None


def applies(case: dict) -> bool:
    """A case the new questionnaire asks: switch on and its category built. While the build is in progress, a
    category not yet registered keeps the old flow."""
    return is_on() and category(case) is not None


# ---------------------------------------------------------------------------------------------- the flow
def _walk(cat: Category, case: dict):
    """(section, step, question) for each question that applies, in order; a key already asked earlier in the flow
    is not asked again (the checking-points section asks only what the path has not)."""
    seen = set()
    for s in cat.sections:
        if not s.applies(case):
            continue
        for st in s.steps:
            for q in st.questions:
                if q.key not in seen and (q.when is None or q.when(case)):
                    seen.add(q.key)
                    yield s, st, q


def questions(case: dict) -> List[Q]:
    """The category's questions that apply to this case, in PDF order (the loan-type question comes from the
    caller)."""
    cat = category(case)
    return [q for _, _, q in _walk(cat, case)] if cat else []


def _place(case: dict, key: str) -> Optional[Tuple[Section, Step]]:
    cat = category(case)
    if not cat:
        return None
    for s, st, q in _walk(cat, case):               # where this case is asked it
        if q.key == key:
            return s, st
    for s in cat.sections:                          # else its first place (a question not applying yet)
        for st in s.steps:
            if any(q.key == key for q in st.questions):
                return s, st
    return None


def heading(case: dict, key: str) -> str:
    """'A. Builder purchase · 4 of 7 · Agreement value'; '' for a key outside the category."""
    hit = _place(case, key)
    if not hit:
        return ""
    s, st = hit
    if not s.pdf:                                   # the app's own list: count only the steps this case is asked
        asked = []
        for sec, step, _ in _walk(category(case), case):
            if sec is s and step not in asked:
                asked.append(step)
        if st in asked:
            return f"{s.title} · {asked.index(st) + 1} of {len(asked)} · {st.heading}"
    return f"{s.title} · {st.n} of {max(x.n for x in s.steps)} · {st.heading}"   # n of the PDF's questions


def section_title(case: dict, key: str) -> Optional[str]:
    hit = _place(case, key)
    return hit[0].title if hit else None


def step_id(case: dict, key: str) -> Optional[str]:
    """A stable id for the heading's step ("A-4"): the frontend shows one heading per step."""
    hit = _place(case, key)
    return f"{hit[0].key}-{hit[1].n}" if hit else None


def critical(case: dict) -> List[str]:
    """The category's keys lenders are matched on, of those that apply to this case."""
    cat = category(case)
    if not cat:
        return []
    asked = {q.key for q in questions(case)} | {"profile"}
    return [k for k in cat.min_keys if k in asked]


def all_keys(cat: Category) -> set:
    return {q.key for s in cat.sections for st in s.steps for q in st.questions}


def kept_keys(case: dict) -> set:
    """Keys the case keeps beyond its applicable questions: the derived ones."""
    cat = category(case)
    if not cat:
        return set()
    return set(cat.derived_keys) | ({"profile"} if cat.profile else set())


def migrate(case: dict) -> dict:
    """A saved case begun on the old questions: an old key's answer moves to the new key it became, unless the new
    key has an answer already. The old key stays (prune_case drops it if nothing asks it)."""
    cat = category(case)
    if not cat or not cat.key_map:
        return case
    c = dict(case)
    for old, new in cat.key_map.items():
        if c.get(old) not in (None, "") and c.get(new) in (None, ""):
            c[new] = c[old]
    return c


def sync(case: dict) -> dict:
    """Answers set from others: the profile fixed by the category, saved-case keys carried over, then the category's
    own derived answers."""
    if not applies(case):
        return case
    cat = category(case)
    c = migrate(case)
    if cat.profile:
        c["profile"] = cat.profile
    if cat.derive:
        c = cat.derive(dict(c))
    return c


def _categories() -> List[Category]:
    """Each registered category once (aliases point at the same one)."""
    out = []
    for c in REGISTRY.values():
        if all(c is not x for x in out):
            out.append(c)
    return out


def label(key: str) -> Optional[str]:
    for cat in _categories():
        if key in cat.labels:
            return cat.labels[key]
    return None


def personal_keys() -> set:
    return set().union(*(c.personal_keys for c in _categories())) if REGISTRY else set()


def name_keys() -> set:
    return set().union(*(c.name_keys for c in _categories())) if REGISTRY else set()


def known_keys() -> set:
    out = set()
    for c in _categories():
        out |= all_keys(c) | c.derived_keys
    return out


def all_questions() -> List[Q]:
    return [q for c in _categories() for s in c.sections for st in s.steps for q in st.questions]
