"""Show / hide conditions of the customer input templates, as data (CUSTOMER_TEMPLATES_PROMPT.md section 2).

A condition is JSON an admin can edit; it is evaluated here and nowhere else, by a pure function: no eval, no model,
no I/O. None (or {}) means "always".

    {"key": "profile", "eq": "Salaried"}
    {"key": "loan_amount", "gte": 500000}
    {"all": [cond, ...]}   {"any": [cond, ...]}   {"not": cond}
    {"fn": "is_bt_case"}   a named code predicate (FUNCTIONS), shown read-only in the builder

Operators on one key: eq, ne, in, not_in, gt, gte, lt, lte, answered, not_answered, has (a multi-choice answer
includes the value). A key that is not answered fails every comparison except ne / not_in / not_answered, so a
question behind "profile = Salaried" stays hidden until the profile is known.
"""
from typing import Any, Callable, Dict, Optional

OPERATORS = ("eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "answered", "not_answered", "has")
GROUPS = ("all", "any", "not")
MAX_DEPTH = 8

FUNCTIONS: Dict[str, Callable[[dict], bool]] = {}


class ConditionError(ValueError):
    pass


def register(name: str):
    def deco(fn):
        FUNCTIONS[name] = fn
        return fn
    return deco


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, tuple)) and not v)


def _num(v) -> Optional[float]:
    """A figure as partners type it ("12 lakh", "₹45,000"), read by the app's number reader."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        from app.rag.eligibility import num
        return num(v)


def _values(v) -> list:
    """A multi-choice answer as a list (stored as a list, or as "a, b" text by older paths)."""
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    if _blank(v):
        return []
    return [p.strip() for p in str(v).split(",") if p.strip()]


def evaluate(cond: Optional[dict], answers: dict, _depth: int = 0) -> bool:
    if not cond:
        return True
    if _depth > MAX_DEPTH:
        raise ConditionError("Condition nested too deeply.")
    if not isinstance(cond, dict):
        raise ConditionError("A condition must be an object.")
    if "all" in cond:
        return all(evaluate(c, answers, _depth + 1) for c in cond["all"])
    if "any" in cond:
        return any(evaluate(c, answers, _depth + 1) for c in cond["any"])
    if "not" in cond:
        return not evaluate(cond["not"], answers, _depth + 1)
    if "fn" in cond:
        fn = FUNCTIONS.get(cond["fn"])
        if fn is None:
            raise ConditionError(f"Unknown function {cond['fn']!r}.")
        return bool(fn(answers))
    key = cond.get("key")
    if not key:
        raise ConditionError("A condition needs a key.")
    v = answers.get(key)
    if "answered" in cond:
        return not _blank(v)
    if "not_answered" in cond:
        return _blank(v)
    if "ne" in cond:
        return _blank(v) or str(v) != str(cond["ne"])
    if "not_in" in cond:
        return _blank(v) or str(v) not in [str(x) for x in cond["not_in"]]
    if _blank(v):
        return False
    if "eq" in cond:
        return str(v) == str(cond["eq"])
    if "in" in cond:
        return str(v) in [str(x) for x in cond["in"]]
    if "has" in cond:
        return str(cond["has"]) in _values(v)
    for op, test in (("gt", lambda a, b: a > b), ("gte", lambda a, b: a >= b), ("lt", lambda a, b: a < b),
                     ("lte", lambda a, b: a <= b)):
        if op in cond:
            a, b = _num(v), _num(cond[op])
            return a is not None and b is not None and test(a, b)
    raise ConditionError(f"No operator in {cond!r}.")


def validate(cond: Optional[dict], known_keys=None, _depth: int = 0) -> None:
    """Raise ConditionError when a condition is malformed (the builder calls this before saving)."""
    if not cond:
        return
    if _depth > MAX_DEPTH:
        raise ConditionError("Condition nested too deeply.")
    if not isinstance(cond, dict):
        raise ConditionError("A condition must be an object.")
    groups = [g for g in GROUPS if g in cond]
    if groups:
        if len(cond) != 1:
            raise ConditionError("A group (all / any / not) must be alone in its object.")
        g = groups[0]
        if g == "not":
            validate(cond["not"], known_keys, _depth + 1)
        else:
            if not isinstance(cond[g], list) or not cond[g]:
                raise ConditionError(f"'{g}' needs a non-empty list.")
            for c in cond[g]:
                validate(c, known_keys, _depth + 1)
        return
    if "fn" in cond:
        if cond["fn"] not in FUNCTIONS:
            raise ConditionError(f"Unknown function {cond['fn']!r}.")
        return
    if not cond.get("key"):
        raise ConditionError("A condition needs a key.")
    if known_keys is not None and cond["key"] not in known_keys:
        raise ConditionError(f"Unknown key {cond['key']!r}.")
    ops = [o for o in OPERATORS if o in cond]
    if len(ops) != 1:
        raise ConditionError("A condition needs exactly one operator.")
    if ops[0] in ("in", "not_in") and not isinstance(cond[ops[0]], list):
        raise ConditionError(f"'{ops[0]}' needs a list.")


def keys_in(cond: Optional[dict]) -> set:
    """The answer keys a condition reads (so the builder can warn before a key is removed)."""
    if not cond:
        return set()
    out = set()
    for g in ("all", "any"):
        for c in cond.get(g, []):
            out |= keys_in(c)
    if "not" in cond:
        out |= keys_in(cond["not"])
    if cond.get("key"):
        out.add(cond["key"])
    return out


# ------------------------------------------------------------------ helpers for writing seeds and tests
def eq(key: str, value: Any) -> dict:
    return {"key": key, "eq": value}


def isin(key: str, *values) -> dict:
    return {"key": key, "in": list(values)}


def has(key: str, value: Any) -> dict:
    return {"key": key, "has": value}


def answered(key: str) -> dict:
    return {"key": key, "answered": True}


def all_(*conds) -> dict:
    conds = [c for c in conds if c]
    return conds[0] if len(conds) == 1 else {"all": conds}


def any_(*conds) -> dict:
    return {"any": list(conds)}


def not_(cond) -> dict:
    return {"not": cond}
