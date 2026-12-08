"""Admin > Content > Lender rules (LENDER_RULES_PROMPT.md Stage 5): the screening rules and the named lender lists
they point to. List them with their status, version, source and verification, and when each rule last matched;
edit a draft (conditions as field / operator / value in all / any groups; actions: lender lists, category, CIBIL
Call, warning); approve, reject, archive (withdraw), restore, copy as a new draft; try a sample case against the
active rules or the drafts; read recent runs (rule keys, lender classes and failed-check names only: no case
answers are stored). Admin-only, and 404 while LENDER_RULES is off. Every change is in the activity log."""
from typing import Any, Dict, List, Literal, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.api.deps import admin_user
from app.rag import categories as cat, screening_eval, screening_seed
from app.services import accounts, screening

router = APIRouter(prefix="/api/admin/lender-rules")

ItemType = Literal["rule", "set"]
LOAN_TYPES = [screening_seed.HL, screening_seed.LAP, screening_seed.PL, screening_seed.BL, screening_seed.PROF,
              screening_seed.WC, screening_seed.LRD, screening_seed.CAR, screening_seed.EDU, screening_seed.CF]
# The answers "Try a case" offers (the case keys the screening facts read: screening_eval.facts), with the words
# the intake uses. Anything left blank is "not asked", which the rules read as unknown.
TRY_FIELDS = [
    {"key": "loan_type", "label": "Loan type", "kind": "choice", "choices": LOAN_TYPES},
    {"key": "cibil", "label": "CIBIL score (-1 or 0 = new to credit)", "kind": "number"},
    {"key": "overdue_6m", "label": "Late EMIs / overdue in the last 6 months (count)", "kind": "number"},
    {"key": "max_dpd_6m", "label": "Highest DPD in the last 6 months (days)", "kind": "number"},
    {"key": "dpd_older", "label": "DPD older than 6 months", "kind": "yn"},
    {"key": "overdue", "label": "Current overdue", "kind": "yn"},
    {"key": "settled", "label": "Settled or written-off account", "kind": "yn"},
    {"key": "bounces_6m", "label": "EMI or cheque bounces (last 6 months)", "kind": "yn"},
    {"key": "adverse_remarks", "label": "Adverse remarks in the CIBIL report", "kind": "yn"},
    {"key": "bt_app_loan", "label": "PL: app loan balance transfer", "kind": "yn"},
    {"key": "bt_credit_card", "label": "PL: credit card balance transfer", "kind": "yn"},
    {"key": "pl_od", "label": "PL in OD format", "kind": "yn"},
    {"key": "hl_od", "label": "Home Loan overdraft", "kind": "yn"},
    {"key": "hl_purpose", "label": "Home Loan purpose", "kind": "choice",
     "choices": [cat.NEW_PURCHASE, cat.RESALE, cat.HL_BT, cat.SELF_CONSTRUCTION]},
    {"key": "age", "label": "Applicant's age", "kind": "number"},
    {"key": "coapp_age", "label": "Co-applicant's age", "kind": "number"},
    {"key": "profile", "label": "Profile", "kind": "choice", "choices": [cat.SALARIED, cat.PROFESSIONAL, cat.BUSINESS]},
    {"key": "prop_type", "label": "Property type", "kind": "choice",
     "choices": ["Flat", "Independent House", "Row House", "Shop", "Office", "Mixed-use building", "Factory",
                 "Warehouse", "Open plot"]},
    {"key": "legal_cat", "label": "Property's legal category", "kind": "choice",
     "choices": [x for x in dict.fromkeys(cat.LEGAL + cat.LAP_LEGAL) if x not in (cat.DK, "Other")]},
]
_TRY_KEYS = {f["key"] for f in TRY_FIELDS}


def _on(user=Depends(admin_user)):
    if screening.mode() == "off":
        raise HTTPException(404, "Lender rules are not switched on.")
    return user


def _guard(fn):
    try:
        return fn()
    except screening.ScreeningError as e:
        raise HTTPException(422, {"code": "rule_input", "problems": e.problems, "message": e.problems[0]})


def _done(item):
    if item is None:
        raise HTTPException(404, "Rule or list not found.")
    return item


def _label(item: dict) -> str:
    name = (item.get("body") or {}).get("name") or item["key"]
    return f"{'rule' if item['item_type'] == 'rule' else 'list'} {item['key']} ({name})"[:200]


def _detail(item: dict) -> dict:
    out = dict(item)
    if item["item_type"] == screening.SET:
        out["names"] = screening.name_check(item["body"])
        out["used_by"] = sorted({r["key"] for r in screening.list_items(screening.RULE)
                                 if item["key"] in ((r["body"].get("actions") or {}).get("sets") or [])})
    return out


class ItemIn(BaseModel):
    item_type: ItemType
    key: str = Field(..., min_length=1, max_length=60)
    body: Dict[str, Any]
    source: str = Field("", max_length=300)
    verification: str = Field(screening_seed.SCREENING_LIST, max_length=30)
    verified_on: Optional[str] = Field(None, max_length=10)
    note: str = Field("", max_length=500)


class DraftIn(BaseModel):
    body: Dict[str, Any]
    source: Optional[str] = Field(None, max_length=300)
    verification: Optional[str] = Field(None, max_length=30)
    verified_on: Optional[str] = Field(None, max_length=10)
    note: Optional[str] = Field(None, max_length=500)


class TryIn(BaseModel):
    case: Dict[str, Union[str, int, float, None]]
    use_drafts: bool = False

    @field_validator("case")
    @classmethod
    def _known_keys(cls, v):
        bad = [k for k in v if k not in _TRY_KEYS]
        if bad:
            raise ValueError(f"Unknown answers: {', '.join(sorted(bad))}")
        return {k: x for k, x in v.items() if x not in (None, "")}       # blank = not asked


@router.get("/status")
def status(user=Depends(admin_user)):
    """Whether the admin tab shows: LENDER_RULES off / shadow / admin / on."""
    return {"mode": screening.mode()}


@router.get("")
def listing(user=Depends(_on)):
    """Every rule and list, newest version first per key, with each rule's last match; plus what the editor offers."""
    items = screening.list_items()
    activity = screening.rule_activity()
    for i in items:
        i["activity"] = activity.get(i["key"]) if i["item_type"] == screening.RULE else None
    return {"mode": screening.mode(), "items": items,
            "fields": [{"key": k, "label": lab, "kind": kind} for k, (lab, kind) in screening_eval.FIELDS.items()],
            "ops": list(screening_eval.OPS), "categories": list(screening.CATEGORIES),
            "verifications": list(screening.VERIFICATIONS), "loan_types": LOAN_TYPES,
            "deviations": list(screening.DEVIATIONS), "try_fields": TRY_FIELDS,
            "seed_missing": _seed_missing(items)}


def _seed_missing(items: List[dict]) -> int:
    have = {(i["item_type"], i["key"]) for i in items}
    want = [(screening.SET, s["key"]) for s in screening_seed.all_sets()] + \
        [(screening.RULE, r["key"]) for r in screening_seed.RULES]
    return sum(1 for w in want if w not in have)


@router.post("/seed")
def seed(user=Depends(_on)):
    """Add the rules and lists from the 9paisa documents as drafts, once each (an existing key is never touched)."""
    res = screening.seed(by=user["email"])
    if res["added"]:
        accounts.log(user["id"], "lender_rules_seeded", f"{len(res['added'])} drafts from the 9paisa documents")
    return res


@router.get("/runs")
def runs(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), user=Depends(_on)):
    names = {i["key"]: i["body"].get("name") or i["key"] for i in screening.list_items(screening.RULE)}
    return {"runs": screening.recent_runs(limit, offset), "rule_names": names}


@router.post("/try")
def try_case(body: TryIn, user=Depends(_on)):
    """A sample case against the active rules (or the drafts, to check them before approving): every rule's result
    and the final list with reasons. Not logged as a run, and nothing is saved."""
    case = dict(body.case)
    if "cibil" in case and isinstance(case["cibil"], (int, float)):
        case["cibil"] = str(int(case["cibil"]))
    res = screening.screen(case, loan_type=case.get("loan_type") or "", use_drafts=body.use_drafts, log_run=False)
    return {**res, "used": "drafts" if body.use_drafts else "active"}


@router.post("/items")
def create(body: ItemIn, user=Depends(_on)):
    item = _guard(lambda: screening.create_draft(body.item_type, body.key, body.body, body.source, body.verification,
                                                 body.verified_on, body.note, user["email"]))
    accounts.log(user["id"], "lender_rule_created", f"{_label(item)} draft")
    return _detail(item)


@router.get("/items/{item_id}")
def detail(item_id: int, user=Depends(_on)):
    return _detail(_done(screening.get_item(item_id)))


@router.put("/items/{item_id}")
def update(item_id: int, body: DraftIn, user=Depends(_on)):
    item = _done(_guard(lambda: screening.update_draft(item_id, body.body, body.source, body.verification,
                                                       body.verified_on, body.note)))
    accounts.log(user["id"], "lender_rule_edited", f"{_label(item)} draft")
    return _detail(item)


ACTIONS = {"approve": (screening.approve, "approved"), "reject": (screening.reject, "rejected"),
           "restore": (screening.restore, "restored"), "withdraw": (screening.withdraw, "archived"),
           "copy": (screening.copy_as_draft, "copied")}


@router.post("/items/{item_id}/{action}")
def act(item_id: int, action: Literal["approve", "reject", "restore", "withdraw", "copy"], user=Depends(_on)):
    fn, word = ACTIONS[action]
    item = _done(_guard(lambda: fn(item_id, user["email"])))
    accounts.log(user["id"], f"lender_rule_{word}",
                 f"{_label(item)}" + (f" v{item['version']}" if item.get("version") else " draft"))
    return _detail(item)
