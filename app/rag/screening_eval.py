"""The lender screening evaluator (LENDER_RULES_PROMPT.md Stage 1): reads a case's answers, checks each active rule's
conditions and gathers the lender lists the matching rules name. No model call, no eval(): a condition is data
({"field", "op", "value"}, nested in {"all": [...]} / {"any": [...]}) checked by the code below.

Three-valued: every fact is True / False / a value, or None when the case does not say (not asked, "Do Not Know",
not checked). A comparison with None is None; "all" is False if any part is False, else None if any part is None;
"any" is True if any part is True, else None if any part is None. A rule fires only when its conditions are True; a
rule that is None is shown as "needs answers" with the questions that would decide it, never as a match.

Screening, not approval: every result says the lender makes the final decision (LENDER_RULES_AUDIT.md section 10)."""
import re
from typing import Dict, Iterable, List, Optional, Tuple

from app.rag.eligibility import NTC, cibil_reading, num, unknown_answer

INDICATIVE = "Indicative only. The lender makes the final decision."
OPS = ("==", "!=", ">=", ">", "<=", "<", "between", "in", "is_unknown", "is_known")
CAR = "Car Loan"
LOAN_TYPE_ALIASES = {"New Car": CAR, "Used Car": CAR}

# The facts a condition may name: label (shown when a rule needs an answer) and kind (for checking a rule's values)
FIELDS = {
    "cibil_score":            ("CIBIL score", "number"),
    "cibil_kind":             ("CIBIL score type (score / NTC)", "text"),
    "has_dpd":                ("DPD in the credit history", "bool"),
    "active_overdue":         ("Current overdue", "bool"),
    "settled_or_written_off": ("Settled or written-off account", "bool"),
    "emi_bounce":             ("EMI or cheque bounce", "bool"),
    "adverse_remarks":        ("Adverse remarks in the CIBIL report", "bool"),
    "cibil_issue":            ("CIBIL issue (score below 700, overdue or settlement)", "bool"),
    "pl_app_bt":              ("App loan balance transfer wanted", "bool"),
    "pl_cc_bt":               ("Credit card balance transfer wanted", "bool"),
    "pl_od":                  ("Personal Loan in OD format wanted", "bool"),
    "hl_od":                  ("Home Loan overdraft wanted", "bool"),
    "applicant_age":          ("Applicant's age", "number"),
    "coapp_age":              ("Co-applicant's age", "number"),
    "profile":                ("Customer profile", "text"),
    "property_type":          ("Property type", "text"),
    "legal_cat":              ("Property's legal category", "text"),
    "hl_purpose":             ("Home Loan purpose", "text"),
    "loan_type":              ("Loan type", "text"),
}


# ---------------------------------------------------------------------------------------------- facts
def _yn(v) -> Optional[bool]:
    if unknown_answer(v):
        return None
    s = str(v).strip().lower()
    if s in ("y", "yes", "true", "1"):
        return True
    if s in ("n", "no", "false", "0", "none", "nil"):
        return False
    from app.rag.indic_words import answer_kind
    k = answer_kind(str(v))
    return True if k == "yes" else False if k == "no" else None


def _count(v) -> Optional[float]:
    if unknown_answer(v):
        return None
    if _yn(v) is False:
        return 0
    return num(v)


def _or(*vals) -> Optional[bool]:
    if any(v is True for v in vals):
        return True
    return None if any(v is None for v in vals) else False


def _and(*vals) -> Optional[bool]:
    if any(v is False for v in vals):
        return False
    return None if any(v is None for v in vals) else True


def loan_type_of(case: dict, loan_type: str = "") -> str:
    lt = loan_type or case.get("loan_type") or ""
    return LOAN_TYPE_ALIASES.get(lt, lt)


def facts(case: dict, loan_type: str = "") -> dict:
    """The case's answers as the facts the rules read (LENDER_RULES_AUDIT.md section 2, field map). A question the
    intake never asked (key absent) counts only where the audit says so: "DPD older than 6 months" (dpd_older) is
    asked from Stage 2; until then has_dpd reads the last-6-months answers alone."""
    case = case or {}
    score, kind = cibil_reading(case.get("cibil"))
    od6 = _count(case.get("overdue_6m"))
    dpd6 = _count(case.get("max_dpd_6m"))
    recent = None if od6 is None else (od6 > 0 or (dpd6 or 0) > 0)
    older = _yn(case.get("dpd_older")) if "dpd_older" in case else False
    has_dpd = _or(recent, older)
    if "overdue_6m" not in case and "dpd_older" not in case:
        has_dpd = None
    active = _yn(case.get("overdue"))
    settled = _yn(case.get("settled"))
    if "bounces_6m" in case:
        bounce = _yn(case.get("bounces_6m"))
        if bounce is None and not unknown_answer(case.get("bounces_6m")):
            n = _count(case.get("bounces_6m"))
            bounce = None if n is None else n > 0
    else:
        bounce = False if od6 == 0 else None
    low = None if kind == "unknown" else (False if kind == NTC else score < 700)
    return {
        "cibil_score": score, "cibil_kind": kind,
        "has_dpd": has_dpd, "active_overdue": active, "settled_or_written_off": settled, "emi_bounce": bounce,
        "adverse_remarks": _yn(case.get("adverse_remarks")) if "adverse_remarks" in case else None,
        "cibil_issue": _or(low, active, settled),
        "pl_app_bt": _yn(case.get("bt_app_loan")), "pl_cc_bt": _yn(case.get("bt_credit_card")),
        "pl_od": _yn(case.get("pl_od")), "hl_od": _yn(case.get("hl_od")),
        "applicant_age": None if unknown_answer(case.get("age")) else num(case.get("age")),
        "coapp_age": None if unknown_answer(case.get("coapp_age")) else num(case.get("coapp_age")),
        "profile": None if unknown_answer(case.get("profile")) else case.get("profile"),
        "property_type": None if unknown_answer(case.get("prop_type")) else case.get("prop_type"),
        "legal_cat": None if unknown_answer(case.get("legal_cat")) else case.get("legal_cat"),
        "hl_purpose": None if unknown_answer(case.get("hl_purpose")) else case.get("hl_purpose"),
        "loan_type": loan_type_of(case, loan_type) or None,
    }


def band(fact: dict, bands: Iterable[dict], ntc_action: str) -> Optional[dict]:
    """The CIBIL band of the case: {"label", "action"}; NTC is its own band, never a low score."""
    if fact.get("cibil_kind") == NTC:
        return {"label": "NTC (new to credit)", "action": ntc_action}
    s = fact.get("cibil_score")
    if s is None:
        return None
    for b in bands:
        if b["min"] <= s <= b["max"]:
            return {"label": f"{b['min']}-{b['max']}" if b["min"] > 1 else f"Below {b['max'] + 1}",
                    "action": b["action"]}
    return None


# ---------------------------------------------------------------------------------------------- conditions
def _norm(v):
    return " ".join(v.lower().split()) if isinstance(v, str) else v


def _cmp(op: str, have, want) -> Optional[bool]:
    if op == "is_unknown":
        return have is None
    if op == "is_known":
        return have is not None
    if have is None:
        return None
    if op == "in":
        return _norm(have) in [_norm(w) for w in (want or [])]
    if op == "between":
        lo, hi = want
        return lo <= have <= hi
    a, b = _norm(have), _norm(want)
    if op in ("==", "!="):
        return (a == b) if op == "==" else (a != b)
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return None                                   # an order on text or yes/no is not a fact
    return {">=": a >= b, ">": a > b, "<=": a <= b, "<": a < b}[op]


def check(cond: dict, fact: dict) -> Optional[bool]:
    """True / False / None for a condition tree against the facts."""
    if not cond:
        return True
    if "all" in cond:
        return _and(*(check(c, fact) for c in cond["all"]))
    if "any" in cond:
        return _or(*(check(c, fact) for c in cond["any"]))
    if "not" in cond:
        v = check(cond["not"], fact)
        return None if v is None else not v
    return _cmp(cond["op"], fact.get(cond["field"]), cond.get("value"))


def missing(cond: dict, fact: dict) -> List[str]:
    """The fields whose answers would decide a condition that is None (labels, in order, once each)."""
    out: List[str] = []

    def walk(c):
        if not c:
            return
        for k in ("all", "any"):
            if k in c:
                for part in c[k]:
                    if check(part, fact) is None:
                        walk(part)
                return
        if "not" in c:
            return walk(c["not"])
        if c["op"] not in ("is_unknown", "is_known") and fact.get(c["field"]) is None:
            label = FIELDS.get(c["field"], (c["field"],))[0]
            if c["field"] == "cibil_score" and fact.get("cibil_kind") == NTC:
                label = "No CIBIL score (NTC): assessed separately"
            if label not in out:
                out.append(label)
    walk(cond)
    return out


def validate(cond, path: str = "conditions") -> List[str]:
    """Problems with a condition tree, one sentence each ([] when it is fine)."""
    if cond in (None, {}):
        return []
    if not isinstance(cond, dict):
        return [f"{path}: a condition must be an object."]
    groups = [k for k in ("all", "any", "not") if k in cond]
    if groups:
        if len(groups) > 1 or len(cond) > 1:
            return [f"{path}: use one of all / any / not on its own."]
        k = groups[0]
        if k == "not":
            return validate(cond["not"], f"{path}.not")
        if not isinstance(cond[k], list) or not cond[k]:
            return [f"{path}.{k}: needs a list of one or more conditions."]
        return [p for i, c in enumerate(cond[k]) for p in validate(c, f"{path}.{k}[{i}]")]
    field, op, value = cond.get("field"), cond.get("op"), cond.get("value")
    if field not in FIELDS:
        return [f"{path}: unknown field {field!r}."]
    if op not in OPS:
        return [f"{path}: unknown operator {op!r} (use {', '.join(OPS)})."]
    kind = FIELDS[field][1]
    if op in ("is_unknown", "is_known"):
        return []
    if op == "between":
        ok = isinstance(value, list) and len(value) == 2 and all(isinstance(v, (int, float)) for v in value) \
            and value[0] <= value[1]
        return [] if ok else [f"{path}: between needs [low, high] numbers."]
    if op == "in":
        return [] if isinstance(value, list) and value else [f"{path}: in needs a list of values."]
    if op in (">=", ">", "<=", "<"):
        return [] if kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool) \
            else [f"{path}: {op} needs a number field and a number."]
    if kind == "bool" and not isinstance(value, bool):
        return [f"{path}: {field} is yes / no: compare it with true or false."]
    return []


_OP_WORDS = {"==": "is", "!=": "is not", ">=": "at least", ">": "above", "<=": "at most", "<": "below",
             "between": "between", "in": "one of"}


def _shown(v) -> str:
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, list):
        return " and ".join(_shown(x) for x in v) if len(v) == 2 and all(isinstance(x, (int, float)) for x in v) \
            else ", ".join(_shown(x) for x in v)
    return str(v)


def condition_text(c: dict, fact: dict) -> str:
    """One condition in words with the case's value: "CIBIL score at least 750 (case: 780)"."""
    label = FIELDS.get(c["field"], (c["field"],))[0]
    if c["op"] == "is_unknown":
        return f"{label} not known"
    if c["op"] == "is_known":
        return f"{label} known"
    have = fact.get(c["field"])
    if FIELDS.get(c["field"], ("", ""))[1] == "bool" and c["op"] == "==":
        text = f"{label}: {_shown(c['value'])}"
    else:
        text = f"{label} {_OP_WORDS.get(c['op'], c['op'])} {_shown(c['value'])}"
    if have is None:
        return text + (" (no CIBIL score: NTC)" if c["field"] == "cibil_score" and fact.get("cibil_kind") == NTC
                       else " (not known)")
    return text if FIELDS.get(c["field"], ("", ""))[1] == "bool" else f"{text} (case: {_shown(have)})"


def explain(cond: dict, fact: dict) -> Tuple[List[str], List[str]]:
    """(conditions met, conditions still unknown) behind a rule's result, in words. Under "any", a met rule names
    the parts that were met; the others do not matter."""
    met: List[str] = []
    unknown: List[str] = []

    def walk(c):
        if not c:
            return
        if "all" in c or "any" in c:
            parts = c.get("all") or c.get("any")
            for part in parts:
                v = check(part, fact)
                if "any" in c and check(c, fact) is True and v is not True:
                    continue
                walk(part)
            return
        if "not" in c:
            return walk(c["not"])
        v = check(c, fact)
        if v is True:
            met.append(condition_text(c, fact))
        elif v is None:
            unknown.append(condition_text(c, fact))
    walk(cond)
    return met, unknown


# ---------------------------------------------------------------------------------------------- property data
# The case's answers in the property list's words (9Paisa_Simple_Lender_List). "Special-use" names no one type.
PROPERTY_WORDS = {
    "flat": ["Flat"], "independent house": ["House"], "house": ["House"], "row house": ["Row house", "House"],
    "shop": ["Shop"], "office": ["Office"], "mixed-use building": ["Mixed-use residential/commercial building"],
    "factory": ["Factory", "Industrial shed"], "warehouse": ["Warehouse", "Godown"],
    "open plot": ["Open plot", "Plot with sanctioned construction"],
}
LEGAL_WORDS = {
    "na-tp": ["NA-TP"], "gram panchayat": ["Gram Panchayat"], "gp": ["Gram Panchayat"], "gaothan": ["Gaothan"],
    "gunthewari": ["Gunthewari"], "r-zone": ["R-Zone"], "mhada": ["MHADA"], "patra": ["Patra property"],
    "sheti na vikas": ["Sheti Na Vikas (ambiguous banker terminology)"], "industrial": ["MIDC industrial authority"],
}


def property_match(row: dict, fact: dict) -> Tuple[Optional[bool], str]:
    """Whether a lender's listed property types cover the case: (True / False / None, what was looked for)."""
    want = PROPERTY_WORDS.get(_norm(fact.get("property_type") or ""))
    legal = LEGAL_WORDS.get(_norm(fact.get("legal_cat") or ""))
    if not want and not legal:
        return None, ""
    have = set(row.get("types") or [])
    parts = []
    if want:
        parts.append(any(w in have for w in want))
    if legal:
        parts.append(any(w in have for w in legal))
    looked = " / ".join(x for x in (fact.get("property_type") if want else "", fact.get("legal_cat") if legal else "")
                        if x)
    return all(parts), looked


# ---------------------------------------------------------------------------------------------- screening
def _key(name: str) -> Tuple[str, str]:
    from app.services.banker_directory import canonical_lender
    shown, known = canonical_lender(name)
    shown = shown if known else name
    return re.sub(r"[^a-z0-9&]+", " ", shown.lower()).strip(), shown


def _applies(loan_types: List[str], loan_type: str) -> bool:
    return not loan_types or loan_type in loan_types


def screen(case: dict, rules: List[dict], sets: Dict[str, dict], loan_type: str = "") -> dict:
    """Run the active rules on a case. rules: [{"key", "body"}]; sets: {key: {"body", "verification", ...}}.

    Returns {"loan_type", "band", "rules" (each rule's outcome: match / needs answers / no), "lenders" (the union,
    each lender once, with every rule and list that brought it in: "Why this lender matched"), "excluded" (lenders a
    list names but whose own floor or profile the case misses), "warnings", "disclaimer"}. Each rule says the
    conditions met (with the case's value: CIBIL, age, yes / no answers; never a name, mobile or ID) and those still
    unknown. The run log (app/services/screening.py) keeps rule keys and lender classes only."""
    fact = facts(case, loan_type)
    lt = fact["loan_type"] or ""
    out_rules, warnings = [], []
    lenders: Dict[str, dict] = {}
    excluded: Dict[str, dict] = {}
    bands_def, ntc_action = None, ""
    adverse = _or(fact["has_dpd"], fact["active_overdue"], fact["settled_or_written_off"], fact["emi_bounce"],
                  fact["adverse_remarks"])
    flags = {"standard_matching": False, "cibil_call": False}
    for r in sorted(rules, key=lambda r: -int(r["body"].get("priority") or 0)):
        body = r["body"]
        if not _applies(body.get("loan_types") or [], lt):
            continue
        acts = body.get("actions") or {}
        if acts.get("bands") and bands_def is None:
            bands_def, ntc_action = acts["bands"], acts.get("ntc_action", "")
        v = check(body.get("conditions") or {}, fact)
        met, unknown = explain(body.get("conditions") or {}, fact) if v is not False else ([], [])
        out_rules.append({"key": r["key"], "name": body.get("name", r["key"]), "category": acts.get("category", ""),
                          "outcome": "match" if v else "needs answers" if v is None else "no",
                          "missing": missing(body.get("conditions") or {}, fact) if v is None else [],
                          "met": met, "unknown": unknown})
        if not v:
            continue
        if acts.get("warning"):
            warnings.append(acts["warning"])
        for f in flags:
            flags[f] = flags[f] or bool(acts.get(f))
        for set_key in acts.get("sets") or []:
            s = sets.get(set_key)
            if not s:
                continue
            sb = s["body"]
            if not _applies(sb.get("loan_types") or [], lt) or (sb.get("when") and check(sb["when"], fact) is not True):
                continue
            for row in sb.get("rows") or []:
                _add_row(row, sb, s, body.get("name", r["key"]), acts.get("category", ""), fact, lt, adverse,
                         lenders, excluded, r["key"])
    for key in [k for k in excluded if k in lenders]:          # another list brings it in: keep it, say why not here
        for reason in excluded.pop(key)["reasons"]:
            note = f"Not via {reason}"
            if note not in lenders[key]["notes"]:
                lenders[key]["notes"].append(note)
    if lt in PROPERTY_LOAN_TYPES:
        rows = [row for s in sets.values() if s["body"].get("type") == "property" for row in s["body"].get("rows") or []]
        for key, e in lenders.items():
            e["property"] = property_status(key, rows, fact, lt)
    if fact["cibil_kind"] == NTC and bands_def is None:
        from app.rag.screening_seed import NTC_ACTION
        ntc_action = NTC_ACTION
    return {"loan_type": lt, "band": band(fact, bands_def or [], ntc_action), **flags, "rules": out_rules,
            "lenders": sorted(lenders.values(), key=lambda x: (-len(x["why"]), x["lender"].lower())),
            "excluded": sorted(excluded.values(), key=lambda x: x["lender"].lower()),
            "warnings": warnings, "disclaimer": INDICATIVE}


def _exclude(excluded, key, shown, reason):
    reasons = excluded.setdefault(key, {"lender": shown, "reasons": []})["reasons"]
    if reason not in reasons:
        reasons.append(reason)


PROPERTY_LOAN_TYPES = ("Home Loan", "LAP")


def property_status(key: str, rows: List[dict], fact: dict, lt: str) -> dict:
    """The lender's property screening data for this product against the case (LENDER_RULES_AUDIT.md decision 7):
    "listed" (its list names the type), "not listed" / "no data" / "type unknown": each a confirmation to ask,
    never a reason to hide the lender (only a loaded program's own property rule hides one)."""
    mine = [r for r in rows if _key(r["lender"])[0] == key and (not r.get("product") or r["product"] == lt)]
    looked = " / ".join(x for x in (fact.get("property_type"), fact.get("legal_cat")) if x)
    if not mine:
        return {"status": "no data", "text": "Property eligibility confirmation required (no property list loaded "
                                             f"for this lender's {lt})"}
    ok, what = property_match(mine[0], fact)
    if ok is None:
        return {"status": "type unknown", "text": "Property eligibility confirmation required (property type not known)"}
    if ok:
        return {"status": "listed", "text": f"Property ({what}) listed in the lender's {lt} screening data: confirm "
                                            "with the lender" + (f"; {mine[0]['condition']}" if mine[0].get("condition")
                                                                 else "")}
    return {"status": "not listed", "text": f"Property eligibility confirmation required ({looked or what} is not in "
                                            f"the lender's {lt} screening list)"}


def _add_row(row, sb, s, rule_name, category, fact, lt, adverse, lenders, excluded, rule_key=""):
    if row.get("products") and lt not in row["products"]:
        return
    if sb.get("type") == "property":
        if row.get("product") and row["product"] != lt:
            return
        ok, looked = property_match(row, fact)
        if not ok:
            return
        note = f"Property ({looked}) listed in the lender's screening data: confirm with the lender"
        if row.get("condition"):
            note += f"; {row['condition']}"
        notes = [note]
    else:
        notes = []
    key, shown = _key(row["lender"])
    score = fact.get("cibil_score")
    floor = row.get("min_cibil")
    if floor and score is not None and score < floor:
        _exclude(excluded, key, shown, f"{sb.get('name')}: needs CIBIL {floor}+")
        return
    profiles = row.get("profiles") or []
    if profiles and fact.get("profile") and fact["profile"] not in profiles:
        _exclude(excluded, key, shown, f"{sb.get('name')}: for {', '.join(profiles)} profiles")
        return
    e = lenders.setdefault(key, {"lender": shown, "key": key, "categories": [], "why": [], "rule_keys": [],
                                 "lists": [], "programs": [], "notes": [], "deviation": False,
                                 "needs_confirmation": False})
    for bucket, val in (("categories", category), ("why", rule_name), ("rule_keys", rule_key),
                        ("lists", sb.get("name", "")), ("programs", row.get("program") or "")):
        if val and val not in e[bucket]:
            e[bucket].append(val)
    if floor:
        notes.append(f"CIBIL {floor}+")
    if profiles and not fact.get("profile"):
        notes.append(f"For {', '.join(profiles)} profiles")
    for n in (row.get("condition") if sb.get("type") != "property" else "", row.get("note")):
        if n:
            notes.append(n)
    if row.get("confirm") and "requires confirmation" not in (row.get("condition") or ""):
        notes.append("Availability requires confirmation")
    for n in notes:
        if n not in e["notes"]:
            e["notes"].append(n)
    name = sb.get("name", "")
    e.setdefault("by_list", {})[name] = {"program": row.get("program") or "", "min_cibil": floor,
                                         "condition": row.get("condition") or "", "note": row.get("note") or "",
                                         "confirm": bool(row.get("confirm"))}
    if rule_key:
        lists = e.setdefault("rule_lists", {}).setdefault(rule_key, [])
        if name not in lists:
            lists.append(name)
    dev = row.get("deviation")
    if dev == "always" or (dev == "if_adverse" and adverse):
        e["deviation"] = True
    if s.get("verification") == "NEEDS_CONFIRMATION" or row.get("confirm"):
        e["needs_confirmation"] = True
    if lt and lt in (sb.get("loan_types") or []) and sb.get("type") != "property":
        e["product_listed"] = True               # a list for this loan type names it (not only the all-products one)
