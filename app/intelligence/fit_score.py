"""Bank Fit Score (0-100) and the lender ranking (BANK_RECOMMENDATION_PROMPT.md section 3.3, Stage 2).

The score only summarises the rules engine (app/rag/rules.py): every point comes from a check a lender's loaded rule
made. Decisions (BANK_RECOMMENDATION_AUDIT.md section 8, approved 2026-11-29):

  Part                  Points  Checks
  Eligibility rules       35    profile, age, income, vintage, turnover, legal, property, location, PIN, checklist ...
  Repayment capacity      25    FOIR (only when the lender states its FOIR), DSCR, credit card payments counted in FOIR
  Credit behaviour        15    CIBIL, overdue, settled (only when the lender bars them), enquiries, bounces, DPD ...
  Security and amount     15    LTV, loan amount range, LTV by asset condition, promoter contribution, machine age
  Policy confidence       10    verified date within POLICY_STALE_DAYS = 10, older = 5, unknown or sample data = 0

  - inside a part every check weighs the same: pass = full, deviation = half, unknown or fail = none;
  - a part with no check is left out and the score rescaled over the parts there are ("scored on N of 5 parts");
    fewer than MIN_PARTS parts: no score ("too few rules to score"), the lender keeps its band;
  - any failed rule: band Not eligible, score at most 39; a deviation or a missing detail: Conditional, at most 79;
  - a lender without rules for the loan: Not verified, no score (unscored); a lender whose rules all pass but are
    silent on the customer's property (bands.py): Not verified, scored and capped at 79, after the Conditional ones;
  - an unknown detail is listed as "up to N more points if <detail> is confirmed"; it never earns or costs points;
  - payout is never part of the score or the rank.

The app's general assumptions (an illustrative FOIR when the lender states none), plausibility notes and the checks
every program carries whatever its rules (overdue / settled without a rule) are not lender rules, so they score
nothing. Code only; no model call."""
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Dict, Iterable, List, Optional, Tuple

from app.core.config import get_settings
from app.intelligence.bands import BANDS, CONDITIONAL, ELIGIBLE, NOT_ELIGIBLE, NOT_VERIFIED
from app.rag.rules import DEV, FAIL, PASS, UNKNOWN

ELIGIBILITY, REPAYMENT, CREDIT, SECURITY, POLICY = (
    "Eligibility rules", "Repayment capacity", "Credit behaviour", "Security and amount", "Policy confidence")
WEIGHTS = {ELIGIBILITY: 35, REPAYMENT: 25, CREDIT: 15, SECURITY: 15, POLICY: 10}
MIN_PARTS = 3
# Not verified with rules: every loaded rule may pass, but they are silent on the customer's property (bands.py), so
# it needs a confirmation like a Conditional lender, and is ranked after the Conditional ones
CAP = {NOT_ELIGIBLE: 39, CONDITIONAL: 79, NOT_VERIFIED: 79, ELIGIBLE: 100}
CREDIT_VALUE = {PASS: 1.0, DEV: 0.5, UNKNOWN: 0.0, FAIL: 0.0}
TOO_FEW = "Too few rules to score"
NOT_LOADED = "Policy not loaded"

_PART_OF = {
    "Repayment capacity (FOIR)": REPAYMENT, "DSCR": REPAYMENT, "Credit card payments": REPAYMENT,
    "CIBIL": CREDIT, "Current overdue / DPD": CREDIT, "Settled / written-off": CREDIT, "Enquiries in 3 months": CREDIT,
    "Enquiries in 6 months": CREDIT, "Bounces": CREDIT, "Unsecured loans running": CREDIT,
    "Overdues in 6 months": CREDIT, "Highest DPD in 6 months": CREDIT,
    "LTV": SECURITY, "Loan amount": SECURITY, "LTV for the asset's condition": SECURITY,
    "Promoter contribution": SECURITY, "Machine age at loan end": SECURITY,
}
_NOT_RULES = {"Income check", "Policy freshness", "Sample data"}   # notes, and the policy part's own inputs


@dataclass
class Part:
    name: str
    max_points: int
    earned: float
    checks: List[str] = field(default_factory=list)       # "CIBIL: pass", for the explanation


@dataclass
class FitScore:
    lender: str
    band: str
    score: Optional[int] = None
    raw: Optional[int] = None                               # before the band's cap: orders lenders inside a band
    program: str = ""
    program_id: str = ""
    parts: List[Part] = field(default_factory=list)
    reason: str = ""                                        # why there is no score, or why it was capped
    more_points: List[Tuple[str, int]] = field(default_factory=list)   # (detail, points it could add)
    max_loan: Optional[float] = None
    fails: int = 0
    open_items: int = 0
    findings: List[Tuple[str, str, str]] = field(default_factory=list)   # (criterion, result, detail): the reasons
    scored: List[str] = field(default_factory=list)                     # criteria that are the lender's own rules
    status_code: str = ""                                   # lender_status code (KNOWLEDGE_GAPS), never above the band

    @property
    def parts_scored(self) -> int:
        return len(self.parts)

    def label(self) -> str:
        """"82/100 (scored on 4 of 5 parts)", or why there is no score."""
        if self.score is None:
            return self.reason or NOT_LOADED
        return f"{self.score}/100 (scored on {self.parts_scored} of {len(WEIGHTS)} parts)"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["parts_scored"], d["label"] = self.parts_scored, self.label()
        return d


def _counts(check: dict, program) -> bool:
    """Whether a check comes from a rule the lender has (and so may score)."""
    c = check["criterion"]
    if c in _NOT_RULES:
        return False
    if program is None:
        return c not in ("Current overdue / DPD", "Settled / written-off", "Repayment capacity (FOIR)")
    if c == "Current overdue / DPD":
        return bool(program.no_overdue)
    if c == "Settled / written-off":
        return bool(program.no_settled)
    if c == "Repayment capacity (FOIR)":
        return program.foir is not None
    return True


def _policy_points(result: dict, today: date) -> Tuple[float, str]:
    if result.get("sample"):
        return 0.0, "sample data"
    raw = str(result.get("policy_last_verified") or "")
    try:
        verified = date.fromisoformat(raw[:10])
    except ValueError:
        return 0.0, "verification date unknown"
    if (today - verified).days > get_settings().policy_stale_days:
        return WEIGHTS[POLICY] / 2, f"verified {verified}, over {get_settings().policy_stale_days} days ago"
    return float(WEIGHTS[POLICY]), f"verified {verified}"


def _band_of(result: dict) -> str:
    results = {c["result"] for c in result["checks"]}
    if FAIL in results:
        return NOT_ELIGIBLE
    return CONDITIONAL if results & {DEV, UNKNOWN} else ELIGIBLE


def score(result: dict, program=None, band: Optional[str] = None, today: Optional[date] = None) -> FitScore:
    """The Bank Fit Score of one rules-engine result (rules.evaluate). program: the Program it checked (looked up by
    id when not given), to tell the lender's own rules from the checks every program carries. band: the band the
    intelligence layer gave it (bands.py), which wins when it says less (a lender silent on the property is Not
    verified, never scored)."""
    today = today or date.today()
    if program is None:
        from app.rag.policies import load_programs
        program = next((p for p in load_programs() if p.id == result.get("program_id")), None)
    checks = result["checks"]
    own = _band_of(result)
    band = band or own
    if BANDS.index(own) > BANDS.index(band):           # the rules say less than the band given: keep the rules'
        band = own
    out = FitScore(lender=result["lender"], band=band, program=result.get("program", ""),
                   program_id=result.get("program_id", ""), max_loan=result.get("max_loan"),
                   fails=sum(c["result"] == FAIL for c in checks),
                   open_items=sum(c["result"] in (DEV, UNKNOWN) for c in checks),
                   findings=[(c["criterion"], c["result"], c["detail"]) for c in checks
                             if c["criterion"] not in ("Policy freshness", "Sample data")],
                   scored=[c["criterion"] for c in checks if _counts(c, program)])
    if result.get("status_code"):
        from app.intelligence import lender_status
        out.status_code = lender_status.no_better_than(result["status_code"], band)
    groups: Dict[str, List[dict]] = {}
    for c in checks:
        if _counts(c, program):
            groups.setdefault(_PART_OF.get(c["criterion"], ELIGIBILITY), []).append(c)
    parts, open_pts = [], []
    for name in WEIGHTS:
        if name == POLICY:
            pts, how = _policy_points(result, today)
            parts.append(Part(POLICY, WEIGHTS[POLICY], pts, [f"Policy: {how}"]))
            continue
        cs = groups.get(name)
        if not cs:
            continue
        each = WEIGHTS[name] / len(cs)
        parts.append(Part(name, WEIGHTS[name], sum(each * CREDIT_VALUE[c["result"]] for c in cs),
                          [f"{c['criterion']}: {c['result']}" for c in cs]))
        open_pts += [(c["criterion"], each) for c in cs if c["result"] == UNKNOWN]
    out.parts = parts
    if len(parts) < MIN_PARTS:
        out.reason = f"{TOO_FEW} (the lender's loaded rules cover {len(parts)} of {len(WEIGHTS)} parts)"
        return out
    scale = 100 / sum(p.max_points for p in parts)
    raw = round(sum(p.earned for p in parts) * scale)
    out.raw, out.score = raw, min(raw, CAP[band])
    if band == NOT_VERIFIED:
        out.reason = "the lender's rules do not cover this case's property; confirm it is accepted"
    elif out.score < raw:
        out.reason = {NOT_ELIGIBLE: "capped at 39: a loaded rule fails",
                      CONDITIONAL: "capped at 79: a detail is missing or a deviation needs approval"}[band]
    merged: Dict[str, float] = {}
    for crit, pts in open_pts:
        merged[crit] = merged.get(crit, 0) + pts * scale
    out.more_points = [(c, max(1, round(p))) for c, p in sorted(merged.items(), key=lambda kv: -kv[1])]
    return out


def unscored(lender: str, reason: str = NOT_LOADED, band: str = NOT_VERIFIED, loan_type: str = "") -> FitScore:
    """A lender the app has no rules for (it is never scored or called suitable). loan_type: to tell a policy that
    could not be read or has conflicting facts from one that is simply not available (lender_status)."""
    from app.intelligence import lender_status
    code = lender_status.without_program(lender, loan_type)["status_code"] if loan_type else \
        lender_status.POLICY_NOT_AVAILABLE
    return FitScore(lender=lender, band=band, reason=reason, status_code=code)


def best_per_lender(scores: Iterable[FitScore]) -> List[FitScore]:
    """One entry per lender (a lender with a salaried and a self-employed program keeps the one that fits best)."""
    scores = list(scores)                         # read twice below: a generator would be empty the second time
    best: Dict[str, FitScore] = {}
    for s in scores:
        cur = best.get(s.lender)
        if cur is None or _key(s) < _key(cur):
            best[s.lender] = s
    seen = list(dict.fromkeys(s.lender for s in scores))
    return [best[l] for l in seen]


def _key(s: FitScore) -> tuple:
    """Band first; inside a band, scored lenders by their score before the cap (every Not eligible lender shows 39,
    but one that fails only its amount limit is nearer than one that fails three rules), then the rules engine's
    tie-break (fewer failed rules, fewer open items, the higher indicative maximum loan); lenders without a score
    after the scored ones."""
    r = s.raw if s.raw is not None else s.score
    return (BANDS.index(s.band), s.score is None, -(r or 0), s.fails, s.open_items, -(s.max_loan or 0))


def rank(scores: Iterable[FitScore]) -> List[FitScore]:
    """Most to least suitable. Python's sort is stable, so equal lenders keep the order given (the RM lists')."""
    return sorted(best_per_lender(scores), key=_key)


def for_profile(fields: Dict[str, str], lenders: Iterable[str], text: str = "",
                today: Optional[date] = None, bands_by_lender: Optional[Dict[str, str]] = None) -> List[FitScore]:
    """Scores for a typed customer case (the chat's profile) and the lenders to consider, ranked: each lender's
    programs for the loan type checked by the rules engine on the case lender_eligibility builds (with BANK_COMPARE on,
    the fuller case of bank_case.from_profile); a lender without programs is Not verified, never scored.
    bands_by_lender: the bands the chat already gave (preference.for_chat), which can only make a band say less."""
    from app.intelligence.bank_case import lender_key
    given = {lender_key(k): v for k, v in (bands_by_lender or {}).items() if v}
    from app.intelligence import bands
    from app.rag import lender_eligibility as le
    from app.rag.policies import programs_for
    from app.rag.rules import evaluate, property_text
    lt = fields.get("loan_type") or ""
    case = le.case_from_profile(fields, text)
    progs = programs_for(lt) if lt else []
    out = []
    for name in dict.fromkeys(lenders):
        mine = [p for p in progs if le._key(p.lender) == le._key(name)]
        if not mine:
            out.append(unscored(name, f"{NOT_LOADED} for {lt or 'this loan'}", loan_type=lt))
            continue
        for p in mine:
            r = {**evaluate(p, case, today), "lender": name}
            own = _band_of(r)
            silent = bands._silent(own, property_text(case), [c["criterion"] for c in r["checks"]])
            band = bands._settle(own, [], silent)[0]
            chat = given.get(lender_key(name))
            if chat and BANDS.index(chat) > BANDS.index(band):
                band = chat
            out.append(score(r, p, band, today))
    return rank(out)


def for_results(results: List[dict], programs: Optional[List] = None, bands_by_lender: Optional[Dict[str, str]] = None,
                today: Optional[date] = None) -> List[FitScore]:
    """Scores for rules-engine results (rules.match / evaluate), ranked. programs: the Programs checked (by id)."""
    by_id = {p.id: p for p in programs or []}
    bands_by_lender = bands_by_lender or {}
    return rank(score(r, by_id.get(r.get("program_id")), bands_by_lender.get(r["lender"]), today) for r in results)
