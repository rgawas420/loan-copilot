"""Values worked out from the template answers, in code (CUSTOMER_TEMPLATES_AUDIT.md section 2, "→ derive").

The engine (rules, eligibility, checklist, formulas, Bank Fit Score) reads keys such as turnover, net_profit,
hl_purpose, facility, prop_type, veh_cost: these functions set them from what the 9PAISA templates ask, the same way
categories.py does for the old flow. A template lists the derive steps it runs ("derive": ["common", "lap"]); they run
in that order after every answer. A worked-out value is dropped when its source is gone, never left stale, and a value
the partner answered directly is never overwritten. Admins cannot edit these (the builder shows them read-only).
"""
from typing import Callable, Dict, Optional

from app.rag.qtemplates import seed as S

DERIVES: Dict[str, Callable[[dict], None]] = {}
PROVIDES: Dict[str, set] = {}          # derive name -> the keys it can set (for the engine test and the builder)


def register(name: str, provides: set):
    def deco(fn):
        DERIVES[name], PROVIDES[name] = fn, set(provides)
        return fn
    return deco


def _num(v) -> Optional[float]:
    """An amount as partners type it ("12 lakh", "1.2 cr", "₹45,000"): the app's one number reader."""
    if v is None or isinstance(v, bool) or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    from app.rag.eligibility import num
    return num(v)


def _latest(v) -> Optional[float]:
    from app.rag.eligibility import num_list
    vals = num_list(v) if v not in (None, "") else []
    return vals[-1] if vals else None


def _fmt(x: float) -> str:
    return str(int(x)) if x == int(x) else f"{x:.2f}"


def _set(c: dict, key: str, value, mine: set):
    """Set a worked-out key, or drop it when value is None (only if this step set it before)."""
    if value is None:
        if key in mine:
            c.pop(key, None)
        return
    c[key] = value
    mine.add(key)


def run(template: dict, c: dict) -> dict:
    """Apply the template's derive steps to the answers (in place) and return them. c["_derived"] lists the keys
    set here, so a later run can drop them when their source is gone, and so they are never shown as answers."""
    mine = set(c.get("_derived") or [])
    answered = {k for k in c if k not in mine and not k.startswith("_")}
    for name in template.get("derive") or []:
        DERIVES[name](c, mine, answered)
    c["_derived"] = sorted(mine)
    return c


def _free(key: str, answered: set) -> bool:
    """A worked-out key may be set only when the partner did not answer it directly."""
    return key not in answered


# ------------------------------------------------------------------ common (every template)
@register("common", {"turnover", "net_profit", "itr_income", "gross_receipts", "income_amt", "owns_premises",
                     "facility", "max_dpd_6m", "overdue_6m", "net_salary"})
def _common(c: dict, mine: set, answered: set):
    if _free("turnover", answered):
        v = _num(c.get("itr_turnover"))
        v = v if v is not None else _latest(c.get("turnover_2y"))
        v = v if v is not None else _num(c.get("turnover_last"))
        _set(c, "turnover", _fmt(v) if v is not None else None, mine)
    if _free("net_profit", answered):
        m = _num(c.get("monthly_net_profit"))
        v = m * 12 if m is not None else _latest(c.get("profit_2y"))        # stored yearly (audit section 5.2)
        v = v if v is not None else _num(c.get("net_profit_last"))
        _set(c, "net_profit", _fmt(v) if v is not None else None, mine)
    if _free("itr_income", answered):
        v = _latest(c.get("income_2y"))
        _set(c, "itr_income", _fmt(v) if v is not None else None, mine)
    if _free("gross_receipts", answered):
        v = _num(c.get("receipts_annual"))
        v = v if v is not None else _latest(c.get("receipts_2y"))
        _set(c, "gross_receipts", _fmt(v) if v is not None else None, mine)
    if _free("owns_premises", answered):
        p = c.get("premises_owned")
        _set(c, "owns_premises", {"Owned": "Yes", "Rented": "No"}.get(p), mine)
    if _free("facility", answered):
        _set(c, "facility", c.get("product") or None, mine)
    # "Any DPD in the last 6 months? No": the engine's counts are 0, not unknown
    for k in ("max_dpd_6m", "overdue_6m"):
        if _free(k, answered):
            _set(c, k, "0" if c.get("dpd_6m_any") == "No" else None, mine)
    # one monthly income figure (Car Loan asks "Monthly Income" once for every profile)
    inc = _num(c.get("income_monthly"))
    if _free("net_salary", answered):
        _set(c, "net_salary", _fmt(inc) if inc is not None and c.get("profile") == S.SALARIED else None, mine)
    if _free("income_amt", answered):
        v = None
        if c.get("profile") in (S.BUSINESS, S.PROFESSIONAL):
            v = inc if inc is not None else _num(c.get("prof_net_monthly"))
            if v is None and _num(c.get("monthly_net_profit")) is not None:
                v = _num(c.get("monthly_net_profit"))
            if v is None and _num(c.get("itr_income")) is not None:
                v = round(_num(c["itr_income"]) / 12)
        _set(c, "income_amt", _fmt(v) if v is not None else None, mine)


# ------------------------------------------------------------------ Home Loan
_HL = {"Fresh Purchase": S.HL_NEW, "Builder Purchase": S.HL_NEW, "Resale Purchase": S.HL_RESALE,
       "Seller BT": S.HL_RESALE, "Balance Transfer": S.HL_BT, "BT + Top-up": S.HL_BT, "Self-construction": S.HL_SELF}


@register("home_loan", {"hl_purpose", "prop_type", "rera", "seller_loan"})
def _home_loan(c: dict, mine: set, answered: set):
    pick = c.get("hl_purpose_pick")
    _set(c, "hl_purpose", _HL.get(pick), mine)
    if _free("seller_loan", answered):
        _set(c, "seller_loan", "Yes" if pick == "Seller BT" else None, mine)
    if _free("prop_type", answered):
        _set(c, "prop_type", "Independent House" if pick == "Self-construction" else None, mine)
    if _free("rera", answered):
        rn = str(c.get("rera_no") or "").strip()
        _set(c, "rera", ("No" if rn.lower() in ("no", "none", "na", "n/a", "not registered") else "Yes") if rn else None,
             mine)


# ------------------------------------------------------------------ LAP
_LAP_TYPE = {"Flat": "Flat", "House": "House", "Shop": "Shop", "Office": "Office",
             "Mixed-use Building": "Mixed-use building", "Factory": "Factory", "Warehouse": "Warehouse",
             "Open Plot": "Open plot", "School": "Special-use", "Hospital": "Special-use", "Hotel": "Special-use",
             "Hostel": "Special-use"}
_PROP_USE = {"Flat": "Residential", "House": "Residential", "Shop": "Commercial", "Office": "Commercial",
             "Mixed-use building": "Commercial", "Special-use": "Commercial", "Factory": "Industrial",
             "Warehouse": "Industrial"}


@register("lap", {"prop_type", "prop_use", "special_use", "occupancy", "loan_amount"})
def _lap(c: dict, mine: set, answered: set):
    t = _LAP_TYPE.get(c.get("lap_prop_type"))
    if _free("prop_type", answered):
        _set(c, "prop_type", t, mine)
    _set(c, "prop_use", _PROP_USE.get(t), mine)
    _set(c, "special_use", c.get("lap_prop_type") if t == "Special-use" else None, mine)
    occ = c.get("prop_occupancy")
    if _free("occupancy", answered):
        _set(c, "occupancy", ("Rented" if occ == "Partly rented" else occ) or None, mine)
    if _free("loan_amount", answered):
        _set(c, "loan_amount", c.get("od_limit") if c.get("facility") == "Overdraft (OD)" and c.get("od_limit") else None,
             mine)


# ------------------------------------------------------------------ Working Capital
@register("working_capital", {"facility", "wc_limit", "receivables"})
def _wc(c: dict, mine: set, answered: set):
    fac = {"Cash credit (CC)": "Cash credit (CC)", "Overdraft (OD)": "Overdraft (OD)",
           "Working capital term loan": "Term loan (TL)"}.get(c.get("wc_facility"))
    if _free("facility", answered):
        _set(c, "facility", fac, mine)                  # LC / BG: no TL / CC / OD to match on
    _set(c, "wc_limit", c.get("loan_amount") or None, mine)
    _set(c, "receivables", c.get("debtors") or None, mine)


# ------------------------------------------------------------------ Professional Loan
@register("professional", {"facility", "loan_amount", "collateral", "od_type", "equip_cost"})
def _prof(c: dict, mine: set, answered: set):
    pf = c.get("prof_facility")
    if _free("facility", answered):
        _set(c, "facility", {"Overdraft": "Overdraft (OD)", "Equipment": "Term loan (TL)"}.get(pf), mine)
    if _free("loan_amount", answered) or "loan_amount" in mine:
        _set(c, "loan_amount", c.get("od_limit") if pf == "Overdraft" and c.get("od_limit") else None, mine)
    if _free("collateral", answered):
        _set(c, "collateral", c.get("od_security") or None, mine)
    if _free("od_type", answered):
        _set(c, "od_type", c.get("od_kind") or None, mine)
    v = _num(c.get("invoice_amt")) if pf == "Equipment" else None
    _set(c, "equip_cost", _fmt(v) if v is not None else None, mine)


# ------------------------------------------------------------------ equipment / machinery cost (LTV base)
@register("equipment_cost", {"equip_cost", "equip_cond"})
def _equipment_cost(c: dict, mine: set, answered: set):
    v = _num(c.get("invoice_amt"))
    if c.get("equip_cond") == "Used" and _num(c.get("valuation")) is not None:
        v = _num(c.get("valuation"))
    _set(c, "equip_cost", _fmt(v) if v is not None else None, mine)


# ------------------------------------------------------------------ Car Loan
@register("car", {"loan_type", "loan_amount", "loan_amount_from_bt", "veh_cost", "mfg_year"})
def _car(c: dict, mine: set, answered: set):
    txn = c.get("car_txn")
    c["loan_type"] = "New Car" if txn == S.CAR_NEW else "Used Car" if txn else "Car Loan"   # the lender products
    if _free("loan_amount", answered) or "loan_amount" in mine:
        amt = None
        if txn == S.CAR_NEW:                      # the on-road price less what the customer pays
            onroad = _num(c.get("onroad"))
            paid = sum(x for x in (_num(c.get("booking_advance")), _num(c.get("down_payment"))) if x is not None)
            if onroad is not None and c.get("down_payment") not in (None, ""):
                amt = max(onroad - paid, 0)
        elif txn == S.CAR_BT:                     # closure plus any top-up
            closure, top = _num(c.get("bt_closure")), _num(c.get("topup_amount"))
            if closure is not None and top is not None:
                amt = closure + top
        _set(c, "loan_amount", _fmt(amt) if amt is not None else None, mine)
        _set(c, "loan_amount_from_bt", "Yes" if txn == S.CAR_BT and amt is not None else None, mine)
    base = _num(c.get("onroad")) if txn == S.CAR_NEW else _num(c.get("valuation"))
    _set(c, "veh_cost", _fmt(base) if base is not None else None, mine)


# ------------------------------------------------------------------ Commercial Vehicle
@register("cv", {"veh_cond", "veh_cost", "turnover", "net_profit"})
def _cv(c: dict, mine: set, answered: set):
    req = c.get("cv_request")
    _set(c, "veh_cond", "New" if req == S.CV_REQ[0] else "Used" if req else None, mine)
    cost = {S.CV_REQ[0]: "onroad", S.CV_REQ[1]: "seller_price", S.CV_REQ[2]: "valuation"}.get(req)
    v = _num(c.get(cost)) if cost else None
    _set(c, "veh_cost", _fmt(v) if v else None, mine)


# ------------------------------------------------------------------ Construction Equipment
@register("ce", {"equip_cond", "equip_cost"})
def _ce(c: dict, mine: set, answered: set):
    req = c.get("ce_request")
    _set(c, "equip_cond", ("New" if req == S.CE_REQ[0] else "Used") if req else None, mine)
    cost = {S.CE_REQ[0]: "invoice_amt", S.CE_REQ[1]: "seller_price", S.CE_REQ[2]: "valuation"}.get(req)
    v = _num(c.get(cost)) if cost else None
    _set(c, "equip_cost", _fmt(v) if v else None, mine)


# ------------------------------------------------------------------ Education Loan
@register("education", {"country", "course_cost", "edu_secured"})
def _edu(c: dict, mine: set, answered: set):
    path = c.get("edu_path")
    if _free("country", answered) or "country" in mine:
        _set(c, "country", "India" if path == S.EDU_INDIA else None, mine)
    keys = ("tuition", "hostel_fees", "equipment_fees", "other_fees") if path == S.EDU_INDIA else \
        ("tuition", "living_exp", "travel_cost", "insurance_cost")
    parts = [_num(c.get(k)) for k in keys]
    in_rupees = path == S.EDU_INDIA or (path == S.EDU_ABROAD and c.get("cost_currency") == "INR")
    total = sum(p for p in parts if p is not None) if in_rupees and parts[0] is not None else None
    _set(c, "course_cost", _fmt(total) if total is not None else None, mine)   # never converted from another currency
    _set(c, "edu_secured", {"Collateral-free": "Unsecured", "Can offer security": "Secured"}.get(c.get("edu_security")),
         mine)


# ------------------------------------------------------------------ LRD
@register("lrd", {"monthly_rent", "gross_rent", "profile", "constitution", "prop_type"})
def _lrd(c: dict, mine: set, answered: set):
    net = _num(c.get("net_rent_credited"))
    if _free("monthly_rent", answered):
        _set(c, "monthly_rent", _fmt(net) if net is not None else None, mine)
    from app.rag.eligibility import num_list
    rents = num_list(c.get("rent_per_tenant")) if c.get("rent_per_tenant") else []
    _set(c, "gross_rent", _fmt(sum(rents)) if rents else None, mine)
    ls = c.get("legal_structure")
    if _free("profile", answered):
        _set(c, "profile", S.BUSINESS if ls and ls != "Individual" else None, mine)     # an entity owner
    if _free("constitution", answered):
        _set(c, "constitution", ls if ls and ls != "Individual" else None, mine)
    if _free("prop_type", answered):
        _set(c, "prop_type", c.get("lrd_prop_type") or None, mine)


# ------------------------------------------------------------------ Construction Finance
@register("construction_finance", {"promoter_contribution", "receivables", "rera", "land_owned", "approvals"})
def _cf(c: dict, mine: set, answered: set):
    land, cash = _num(c.get("promoter_land")), _num(c.get("promoter_cash"))
    _set(c, "promoter_contribution", _fmt(land + cash) if land is not None and cash is not None else None, mine)
    sold, got = _num(c.get("sold_value")), _num(c.get("collection"))
    _set(c, "receivables", _fmt(max(sold - got, 0)) if sold is not None and got is not None else None, mine)
    rn = str(c.get("rera_no") or "").strip()
    _set(c, "rera", ("No" if rn.lower() in ("no", "none", "na", "n/a", "not registered") else "Yes") if rn else None, mine)
    owner = str(c.get("land_owner") or "").strip()
    if owner:
        consent = c.get("doc_landowner_consent") == "Available"
        devag = c.get("doc_development_agreement") == "Available"
        same = owner.lower() in str(c.get("developer") or "").lower() or owner.lower() in ("developer", "self", "the developer")
        _set(c, "land_owned", "The developer" if same else "A landowner, under a development agreement" if devag
             else "A landowner, with consent" if consent else "A landowner, under a development agreement", mine)
    else:
        _set(c, "land_owned", None, mine)
    appr = [label for key, label in (("rera_no", "RERA registration"), ("doc_sanctioned_plan", "Sanctioned plans"),
                                     ("doc_commencement", "Commencement permission"))
            if (key == "rera_no" and c.get("rera") == "Yes") or c.get(key) == "Available"]
    _set(c, "approvals", appr or (["None of these"] if any(c.get(k) for k in ("rera_no", "doc_sanctioned_plan",
                                                                           "doc_commencement")) else None), mine)


# ------------------------------------------------------------------ Project Funding
@register("project", {"promoter_contribution", "equip_cost"})
def _project(c: dict, mine: set, answered: set):
    land, cash = _num(c.get("promoter_land")), _num(c.get("promoter_cash"))
    _set(c, "promoter_contribution", _fmt(land + cash) if land is not None and cash is not None else None, mine)


# ------------------------------------------------------------------ Medical Equipment
@register("medical", {"equip_cost", "equip_cond", "monthly_gain"})
def _medical(c: dict, mine: set, answered: set):
    cond = c.get("med_cond")
    _set(c, "equip_cond", ("Used" if cond == "Refurbished" else "New") if cond else None, mine)
    v = _num(c.get("valuation")) if cond == "Refurbished" and _num(c.get("valuation")) is not None \
        else _num(c.get("invoice_amt"))
    _set(c, "equip_cost", _fmt(v) if v is not None else None, mine)
    n, fee = _num(c.get("procedures_month")), _num(c.get("fee_per_procedure"))
    if n is not None and fee is not None:
        costs = sum(x for x in (_num(c.get(k)) for k in ("consumables_cost", "staff_cost", "maint_cost")) if x is not None)
        _set(c, "monthly_gain", _fmt(n * fee - costs), mine)
    else:
        _set(c, "monthly_gain", None, mine)


# ------------------------------------------------------------------ MSME
@register("msme", {"facility", "equip_cost"})
def _msme(c: dict, mine: set, answered: set):
    f = c.get("msme_facility")
    if _free("facility", answered):
        _set(c, "facility", f if f and f != "Both" else None, mine)
    v = _num(c.get("invoice_amt"))
    _set(c, "equip_cost", _fmt(v) if v is not None else None, mine)
