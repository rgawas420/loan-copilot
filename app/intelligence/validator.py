"""Answer validation: lender claims checked against what the app worked out, and one verification status per answer.

The figure, citation, contact and claim checks already exist (app/rag/grounding.py, live_check.py). This adds what they
cannot see: a figure can appear in the sources yet belong to another lender, and a model can call a lender eligible
when the rules say otherwise. All of it is plain code, with no model call.

Lender check, per sentence or table row that names exactly one lender (a sentence comparing lenders is left alone):
  status  a claim better than the lender's band, or a rejection of a lender not ruled out, is an issue
  value   a rate, LTV, FOIR or tenure must be one of that lender's approved values or program values, or appear in
          a passage about that lender, or in what the partner typed. A passage-only value passes, but the answer cannot
          be Verified.

Status (AI_ENGINE=on only). Verified needs every cited source to be official, every claim checked, and no open condition;
a confidence level is never a substitute for it."""
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set

from app.intelligence import bands

VERIFIED, CONDITIONAL, INSUFFICIENT, NOT_VERIFIED = ("Verified", "Conditional / Requires Confirmation",
                                                     "Insufficient Evidence", "Not Verified")
METRICS = ("roi", "ltv", "foir", "tenure")
STRONG_KB_SOURCE = "OFFICIAL_POLICY"
STRONG_FACT_SOURCES = ("lender_official", "regulator")
REMOVED_NOTE = "> **Note:** A lender detail the app could not confirm was removed from this answer."

_CLAIMS = [(bands.NOT_ELIGIBLE, r"\b(not eligible|ineligible|not suitable|does not fit|rejected|fails? (?:a|the) loaded)\b"),
           (bands.NOT_VERIFIED, r"\b(unverified|not verified|not loaded|can(?:'|no)t (?:be )?verif\w+)\b"),
           (bands.CONDITIONAL, r"\b(conditional|credit check|deviation)\b"),
           (bands.ELIGIBLE, r"\b(eligible|policy match|strong match|meets the loaded rules|passes all)\b")]
_CLAIMS = [(b, re.compile(p, re.I)) for b, p in _CLAIMS]

# NATURAL_ANSWERS=on (NATURAL_ANSWERS_PROMPT.md stage 2, audit F4): conversational wording is a claim too. Three levels:
#   soft "not eligible"  "unlikely to approve", "won't fund": only the rules can rule a lender out
#   soft "eligible"      "should accept", "a good fit", "ho jayega": as strong as "eligible"
#   "worth a try"        "worth exploring", "I'd start with": fine for Eligible, Conditional and Not verified lenders
#                        (the user's own examples use it for open cases), wrong only for a lender the rules rule out
EXPLORE = "Worth exploring"
_SOFT_NOT = (r"\b(?:unlikely|not likely|not expected) to (?:accept|approve|sanction|fund|consider|take)\b|"
             r"\b(?:won'?t|will not|would not|wouldn'?t|cannot|can'?t) (?:accept|approve|sanction|fund|consider|take) "
             r"(?:this|the|such)\b|\bwill (?:reject|decline|turn down)\b|\bnot (?:a )?(?:good )?fit\b|"
             r"\b(?:no|zero) chance\b|\b(?:loan|case|file|approval|sanction) (?:nahi|nahin) (?:hoga|hogaa|chalega|milega)\b|"
             r"\b(?:loan|case|file) (?:honar|milnar) nahi\b|लोन नहीं होगा|लोन होणार नाही|नामंजूर")
_SOFT_YES = (r"\b(?:should|will|would) (?:surely |definitely |easily |certainly )?(?:accept|approve|sanction|fund)\b|"
             r"\b(?:likely|expected|sure|bound) to (?:accept|approve|sanction|fund|go through)\b|"
             r"\b(?:a |an )?(?:good|strong|great|ideal|perfect|safe|right) (?:fit|match|bet)\b|"
             r"\bfits (?:the|its|their|all) (?:policy|norms|criteria|rules|requirements)\b|"
             r"\b(?:accepts?|funds?) (?:this|such|the customer'?s?) (?:case|profile|customer|property)\b|"
             r"\b(?:no|without any) (?:issue|problem)s? (?:in|with|for) (?:approval|sanction|this case)\b|"
             r"\b(?:loan|case|file|approval|sanction|kaam) (?:pakka )?(?:ho|chal|nikal) (?:jayega|jaega|jaayega|jaiga)\b|"
             r"\b(?:approve|sanction|pass) (?:ho|kar) (?:jayega|jaega|dega|degi)\b|"
             r"\b(?:loan|case|file) (?:pass |approve |sanction |manjur )?hoil\b|\b(?:approve|sanction|mañjur|manjur) hoil\b|"
             r"लोन हो जाएगा|मंजूर हो जाएगा|मंजूर होईल|लोन होईल")
_SOFT_TRY = (r"\bworth (?:exploring|approaching|trying|a try|a shot|checking|considering|a look)\b|"
             r"\b(?:i'?d|i would|we would|i will|let'?s) (?:start|begin|go) with\b|\b(?:approach|try|start with) \S+(?: \S+)? first\b|"
             r"\b(?:a |an )?(?:good|reasonable|sensible|decent) (?:option|choice|place|lender) (?:to (?:start|try|approach)|for this)\b|"
             r"\btry karo\b|\btry kara\b|\btry करें\b")
_SOFT = [(bands.NOT_ELIGIBLE, re.compile(_SOFT_NOT, re.I)), (bands.ELIGIBLE, re.compile(_SOFT_YES, re.I)),
         (EXPLORE, re.compile(_SOFT_TRY, re.I))]


def _natural() -> bool:
    from app.rag import detail_states
    return detail_states.is_on()
_WORDS = {"roi": r"roi|rate of interest|interest rate|interest|rate", "ltv": r"ltv|loan[- ]to[- ]value",
          "foir": r"foir", "tenure": r"tenure"}
_HEADERS = {m: re.compile(rf"\b({w})\b", re.I) for m, w in _WORDS.items()}
_PERCENT = r"(\d+(?:\.\d+)?)\s*%"
_YEARS = r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\b"
_NEAR = {m: re.compile(rf"\b(?:{w})\b[^|\n]{{0,40}}?{_YEARS if m == 'tenure' else _PERCENT}"
                       rf"(?:\s*(?:-|â€“|to)\s*{_YEARS if m == 'tenure' else _PERCENT})?", re.I) for m, w in _WORDS.items()}


@dataclass
class Truth:
    """What the app knows about one lender for this answer."""
    lender: str
    band: Optional[str] = None
    values: Dict[str, Set[float]] = field(default_factory=dict)     # approved facts and program values, per metric
    passages: List[str] = field(default_factory=list)               # evidence that is about this lender


@dataclass
class Issue:
    lender: str
    kind: str                       # status | value | checkpoint
    line: str
    text: str


def _numbers(metric: str, text: str) -> Set[float]:
    return {float(x) for x in re.findall(_YEARS if metric == "tenure" else _PERCENT, text or "", re.I)}


def _names(lender: str) -> List[re.Pattern]:
    from app.rag import entities
    names = {lender.lower(), *[a.lower() for a in entities.bank_aliases(lender)]}
    return [re.compile(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", re.I) for n in names if n]


def _named(text: str, patterns: Dict[str, List[re.Pattern]]) -> List[str]:
    return [lender for lender, ps in patterns.items() if any(p.search(text) for p in ps)]


def _cells(line: str) -> List[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _segments(answer: str) -> Iterable[tuple]:
    """(the source line, text of a sentence or row, the table header of the row or None)."""
    header = None
    lines = answer.splitlines()
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("|"):
            if set(s) <= set("|-: "):
                continue
            if i + 1 < len(lines) and set(lines[i + 1].strip()) <= set("|-: ") and "-" in lines[i + 1]:
                header = _cells(s)
                continue
            yield line, s, header
        else:
            header = None
            for sentence in re.split(r"(?<=[.;!?])\s+", s):
                if sentence:
                    yield line, sentence, None


def _claimed(text: str) -> Optional[str]:
    """The band a sentence claims. With NATURAL_ANSWERS=on, a soft "not eligible" is read with the plain one (before
    anything else), and soft "eligible" / "worth a try" wording only when no plain status word is there, so "not
    verified, but worth exploring" stays the weaker claim it is."""
    soft = _SOFT if _natural() else []
    for band, pattern in [_CLAIMS[0], *[s for s in soft if s[0] == bands.NOT_ELIGIBLE], *_CLAIMS[1:],
                          *[s for s in soft if s[0] != bands.NOT_ELIGIBLE]]:
        if pattern.search(text):
            return band
    return None


def _wrong_status(claim: Optional[str], truth: Optional[str]) -> bool:
    if claim is None or truth is None or claim == truth:
        return False
    if claim == EXPLORE:
        return truth == bands.NOT_ELIGIBLE              # worth a try: wrong only for a lender the rules rule out
    if claim == bands.NOT_ELIGIBLE:
        return True                                     # only the rules can rule a lender out
    return bands.BANDS.index(claim) < bands.BANDS.index(truth)     # saying less than the rules is not a false claim


def _claimed_values(text: str, header: Optional[List[str]]) -> Dict[str, Set[float]]:
    out: Dict[str, Set[float]] = {}
    if header is not None:
        cells = _cells(text)
        for name, cell in zip(header, cells):
            for m, pattern in _HEADERS.items():
                if pattern.search(name):
                    out.setdefault(m, set()).update(_numbers(m, cell))
        return out
    for m, pattern in _NEAR.items():
        for match in pattern.finditer(text):
            out.setdefault(m, set()).update(float(g) for g in match.groups() if g)
    return out


def _supported(value: float, metric: str, truth: Truth, typed: str) -> bool:
    known = truth.values.get(metric) or set()
    if value in known or (metric == "roi" and len(known) > 1 and min(known) <= value <= max(known)):
        return True
    return any(value in _numbers(metric, t) for t in [*truth.passages, typed])


def check(answer: str, truths: List[Truth], typed: str = "") -> List[Issue]:
    """The lender claims in an answer that the app cannot stand behind."""
    by_name = {t.lender: t for t in truths}
    patterns = {t.lender: _names(t.lender) for t in truths}
    out: List[Issue] = []
    for line, text, header in _segments(answer or ""):
        scope = _cells(text)[1 if _cells(text)[0].isdigit() else 0] if header is not None else text
        named = _named(scope, patterns)
        if len(named) != 1:
            continue
        t = by_name[named[0]]
        claim = _claimed(text)
        if _wrong_status(claim, t.band):
            out.append(Issue(t.lender, "status", line, f"{t.lender} is shown as {claim}, but the app's result is {t.band}"))
        for metric, values in _claimed_values(text, header).items():
            for v in sorted(values):
                if not _supported(v, metric, t, typed):
                    out.append(Issue(t.lender, "value", line, f"{metric.upper()} {v:g} for {t.lender} is not an approved "
                                                              "value or in a passage about this lender"))
    return out


# Checkpoint claims ("meets HDFC's FOIR limit"), checked against the 21-point checklist (LOAN_CHECKLIST=on). A sentence
# or row naming one lender and one checkpoint: saying it is met when the checklist does not show it met, or failed when
# the checklist does not show it failed, is an issue. Only the checklist's own results count.
_CHECKPOINT_WORDS = {
    2: r"\bage\b", 4: r"\b(?:pin(?: ?code)?|location)\b", 6: r"\b(?:cibil|credit score|bureau score)\b",
    7: r"\b(?:foir|obligations?)\b", 11: r"\btenure\b",
    13: r"\b(?:work experience|employment history|job stability|years in (?:the )?(?:current )?job)\b",
    14: r"\bsalary (?:payment )?mode\b|\bsalary (?:is )?paid\b", 15: r"\bbusiness (?:vintage|history)\b",
    16: r"\bconstitution\b", 19: r"\b(?:ltv|loan[- ]to[- ]value)\b", 20: r"\b(?:employer|company) category\b"}
_CHECKPOINT_WORDS = {k: re.compile(p, re.I) for k, p in _CHECKPOINT_WORDS.items()}
_MEETS = re.compile(r"\b(?:meets|met|within|satisfies|satisfied|passes|clears|qualifies|is fine|acceptable)\b", re.I)
_FAILS = re.compile(r"\b(?:fails?|failed|exceeds|outside|below (?:the|its) minimum|above (?:the|its) (?:limit|maximum)|"
                    r"does not (?:meet|satisfy)|doesn't (?:meet|satisfy)|not met|breach\w*)\b", re.I)
_SHOWN_MET, _SHOWN_FAILED = {"met"}, {"not_met"}


def _label(row: dict) -> str:
    from app.rag.checklist import LABELS
    return LABELS.get(row["result"], row["result"]).lower()


def checkpoint_issues(answer: str, lenders: List[dict]) -> List[Issue]:
    """Claims about one lender's checkpoint that the checklist does not support. lenders: checklist.view()'s rows."""
    rows = {l["lender"]: {r["id"]: r for r in l["checkpoints"]} for l in lenders}
    patterns = {name: _names(name) for name in rows}
    out: List[Issue] = []
    for line, text, header in _segments(answer or ""):
        named = _named(text, patterns)
        ids = [k for k, p in _CHECKPOINT_WORDS.items() if p.search(text)]
        if len(named) != 1 or len(ids) != 1:
            continue
        r = rows[named[0]].get(ids[0])
        if r is None or r["result"] == "not_applicable":
            continue
        fails, meets = bool(_FAILS.search(text)), bool(_MEETS.search(text))
        if fails and r["result"] not in _SHOWN_FAILED:
            out.append(Issue(named[0], "checkpoint", line, f"{named[0]}: \"{r['name']}\" is described as failed, but "
                                                           f"the checklist shows {_label(r)}"))
        elif meets and not fails and r["result"] not in _SHOWN_MET:
            out.append(Issue(named[0], "checkpoint", line, f"{named[0]}: \"{r['name']}\" is described as met, but "
                                                           f"the checklist shows {_label(r)}"))
    return out


_SCORE = re.compile(r"\b(\d{1,3})\s*/\s*100\b")


def score_issues(answer: str, scores: Dict[str, Optional[int]]) -> List[Issue]:
    """BANK_COMPARE=on: a Bank Fit Score ("82/100") next to one lender must be the score the app gave that lender; a
    score for a lender the app could not score is an issue too. scores: lender -> score or None."""
    patterns = {name: _names(name) for name in scores}
    out: List[Issue] = []
    for line, text, header in _segments(answer or ""):
        found = {int(x) for x in _SCORE.findall(text)}
        if not found:
            continue
        named = _named(text, patterns)
        if len(named) != 1:
            continue
        truth = scores[named[0]]
        wrong = sorted(v for v in found if v != truth)
        if wrong:
            out.append(Issue(named[0], "score", line, f"{named[0]} is shown with a Bank Fit Score of {wrong[0]}/100, "
                                                       f"but the app's score is {truth if truth is not None else 'none'}"))
    return out


def repair(answer: str, issues: List[Issue]) -> str:
    """The answer without the lines that still fail, and a note saying so. The last resort after the one rewrite."""
    if not issues:
        return answer
    bad = {i.line for i in issues}
    kept = [line for line in answer.splitlines() if line not in bad]
    return "\n".join(kept).rstrip() + "\n\n" + REMOVED_NOTE


def _values_of(lender: str, product: str) -> Dict[str, Set[float]]:
    from app.rag import lender_eligibility as le
    from app.rag.policies import programs_for
    from app.services import policy_facts
    out: Dict[str, Set[float]] = {m: set() for m in METRICS}
    for r in policy_facts.current([lender], list(METRICS), product):
        value = str(r.get("value") or "")
        out[r["fact"]] |= _numbers(r["fact"], value)
        if r["fact"] == "tenure":
            out["tenure"] |= {float(x) for x in re.findall(r"\d+(?:\.\d+)?", value)}
    for p in (programs_for(product) if product else []):
        if le._key(p.lender) == le._key(lender):
            for metric, v in (("roi", p.roi), ("ltv", (p.max_ltv or 0) * 100), ("foir", (p.foir or 0) * 100),
                              ("tenure", p.tenure_years)):
                if v:
                    out[metric].add(round(float(v), 4))
    return out


def truths(answer: str, known: Dict[str, Optional[str]], product: str, evidence: List[str]) -> List[Truth]:
    """known: lender -> band for the lenders the app assessed; every other lender named in the answer is checked on its
    values only. evidence: the passages and sections, each kept for a lender when it names that lender."""
    from app.rag import entities
    names = dict.fromkeys([*known, *entities.find_banks(answer)])
    out = []
    for name in names:
        ps = _names(name)
        out.append(Truth(name, known.get(name), _values_of(name, product),
                         [e for e in evidence if any(p.search(e) for p in ps)]))
    return out


def view(status: str, reasons: List[str]) -> dict:
    return {"status": status, "reasons": list(dict.fromkeys(reasons))[:4]}


def weak_sources(sources: List[dict], fact_strength: str) -> List[str]:
    """Why the cited sources cannot make an answer Verified."""
    out = []
    for s in sources:
        if s.get("app"):
            out.append("Includes figures calculated by the app (indicative)")
        elif s.get("source") == "Structured policy facts":
            if fact_strength != "official":
                out.append("Uses approved values that are not from the lender's own document")
        elif s.get("warnings"):
            out.append("A source carries a review warning")
        elif s.get("source_type") != STRONG_KB_SOURCE:
            out.append("Uses a source that is not an official policy")
    return out


def for_chat(post: dict, state: str, conf: Optional[dict], fact_strength: str, lender_bands: List[str], removed: int,
             conflict: bool) -> dict:
    """New Chat's status for a finished answer."""
    if post.get("not_found"):
        return view(NOT_VERIFIED, ["The knowledge base does not hold this"])
    level = (conf or {}).get("level")
    gaps = []
    if post.get("unsupported_figures"):
        gaps.append("Some figures could not be matched to the sources")
    if post.get("contact_mismatches") or post.get("invalid_citations"):
        gaps.append("Some references could not be matched to the sources")
    if removed:
        gaps.append("A lender detail the app could not confirm was removed")
    if level == "low":
        gaps.append("Several statements are not supported by the sources")
    if conflict:
        gaps.append("The sources disagree")
    if gaps:
        return view(INSUFFICIENT, gaps)
    open_points = weak_sources(post.get("sources") or [], fact_strength)
    if not post.get("sources"):
        open_points.append("No source was cited")
    if level == "medium":
        open_points.append("Some statements need checking")
    elif level is None:
        open_points.append("Statements were not individually checked")
    if state == "STALE_SOURCE":
        open_points.append("An older edition was used")
    if any(b != bands.ELIGIBLE for b in lender_bands):
        open_points.append("Lender eligibility still needs confirming")
    return view(CONDITIONAL, open_points) if open_points else view(VERIFIED, ["Every source is official and every statement was checked"])


def for_document(not_found: bool, figures: List[str], removed: int) -> dict:
    """Document Chat's status. Its answers have figure checks but no claim-by-claim check, so they stop at Conditional."""
    if not_found:
        return view(NOT_VERIFIED, ["The documents do not hold this"])
    if figures or removed:
        return view(INSUFFICIENT, ["Some figures could not be matched to the documents"] if figures
                    else ["A lender detail the app could not confirm was removed"])
    return view(CONDITIONAL, ["Figures were checked against your documents; the wording was not checked claim by claim"])
