"""Product profiles for Document Chat eligibility (the 17 formula masters, FORMULA_MASTERS_AUDIT.md §3).

A profile says, for one loan product, which caps decide the indicative loan (the lowest applies), which gates can
stop it, its illustrative defaults and where a missing input is usually found. eligibility() computes every
applicable cap independently with app/rag/calc_masters.py, names every binding cap, and labels where each lender
number came from:

  given           the user or the documents;
  lender policy   the lender's VERIFIED parameter set (app/rag/lender_params.py);
  lender evidence a PENDING set (flyers, product pages): not confirmed policy;
  illustrative    the workbook's example default: never any lender's rule.

LTV is never applied to an unsecured product; LTC only to construction and project loans; a promoter / equity
shortfall never raises a loan; a builder's funding need caps it (user, 2026-11-01).

Document Chat status (decisions of 2026-10-20): every indicative figure is "Unverified" unless all the lender
numbers it used come from a VERIFIED set; then it is "Conditional Match" (credit, bureau, legal and document checks
still pending) or "Not Suitable" (the request exceeds it, no capacity, or a gate fails). A workbook's
NUMERIC_PASS / "PASS - NUMERIC ONLY" is never shown as a match."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.rag import calc_masters as m
from app.rag import lender_params as lp
from app.rag.calculators import Result, _pct
from app.rag.rules import rupees

UNVERIFIED, CONDITIONAL, NOT_SUITABLE = "Unverified", "Conditional Match", "Not Suitable"
POLICY_KEYS = ("foir", "ltv", "ltc", "min_dscr", "max_loan", "min_loan", "card_factor", "recognition", "rent_share",
               "max_tenure_months", "max_age_at_maturity", "stock_margin", "debtor_margin", "valuation_haircut")

WHERE = {   # where a missing input is usually found
    "monthly_income": "salary slips, Form 16 / ITR, or bank-statement salary credits",
    "annual_income": "ITR / audited P&L (cash available for debt service)",
    "pat": "ITR / audited P&L (profit after tax)", "existing_emi": "CIBIL report or bank-statement EMI debits",
    "roi": "the lender's quote or sanction letter", "years": "the tenure asked",
    "value": "the valuation report (lender-accepted value)", "requested": "the loan amount asked",
    "cfads": "CMA / projections (cash flow available for debt service)",
    "existing_debt_service": "the loan statements (principal + interest due in a year)",
    "invoice_ex_gst": "the supplier's invoice or quotation", "cost": "the project cost sheet / engineer's estimate",
    "equity": "the promoter's contribution proof", "course_cost": "the admission letter / fee schedule",
    "monthly_rent": "the lease deed and rent credits", "stock": "the stock statement",
    "debtors": "the stock statement / debtor ageing (within the lender's age limit)",
    "current_assets": "the balance sheet / CMA", "projected_turnover": "the CMA projections or GST returns",
}


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    workbook: str
    secured: str                      # "yes", "no" or "optional" (LTV only when collateral is given)
    caps: Tuple[str, ...]             # foir, ltv, ltc, dscr, funding_need, product, requested
    defaults: Dict[str, float]        # illustrative: foir, ltv, ltc, min_dscr, roi, years, max_loan …
    inputs: Tuple[str, ...]
    gates: Tuple[str, ...] = ()
    notes: Tuple[str, ...] = ()
    keywords: Tuple[str, ...] = field(default=())


_INC = ("lender", "segment", "monthly_income", "coapplicant_income", "existing_emi", "card_outstanding",
        "other_obligations", "bt_emi_removed", "foir", "roi", "years", "requested", "product_cap", "min_ticket")
_BIZ = ("pat", "depreciation", "interest", "recognition")
_SEC = ("value", "ltv", "haircut", "prior_lien", "legal_ok")
_DSCR = ("min_dscr", "cfads", "existing_debt_service")
_ASSET = ("invoice_ex_gst", "gst_rate", "gst_financed", "other_costs", "valuation", "valuation_haircut")

PROFILES: Dict[str, Profile] = {p.id: p for p in [
    Profile("pl", "Personal loan", "Unsecured PL", "no", ("foir", "product", "requested"),
            dict(foir=0.60, roi=12, years=5, max_loan=1e7, min_loan=50000, card_factor=0.05, max_tenure_months=84),
            _INC, ("minimum ticket", "maximum tenure"), ("no LTV: unsecured",), ("personal loan", "pl")),
    Profile("bl", "Business loan (unsecured)", "Unsecured BL", "no", ("foir", "abb", "product", "requested"),
            dict(foir=0.65, roi=15, years=4, max_loan=5e6),
            _INC + _BIZ + ("abb", "abb_multiplier"), (),
            ("income from the lender's program (ITR, GST, banking); the program's parameters must be known",
             "no LTV: unsecured"), ("business loan", "bl", "unsecured business")),
    Profile("professional", "Professional loan (doctor / CA)", "RECHECKED", "optional",
            ("foir", "ltv", "dscr", "product", "requested"),
            dict(foir=0.60, roi=12, years=5, max_loan=2.5e6, recognition=0.80, ltv=0.65, min_dscr=1.25),
            _INC + _BIZ + _SEC + _DSCR, (), ("gross receipts are not profit",), ("professional loan", "doctor", "ca loan")),
    Profile("hl", "Home loan", "Home Loan", "yes", ("foir", "ltv", "product", "requested"),
            dict(foir=0.60, ltv=0.80, roi=8.5, years=20, max_loan=1e7), _INC + _SEC, ("legal / title",),
            ("LTV on the lender-accepted value, not automatically the agreement price",), ("home loan", "hl", "housing")),
    Profile("lap", "Loan against property", "LAP", "yes", ("foir", "ltv", "product", "requested"),
            dict(foir=0.60, ltv=0.70, roi=11.5, years=15, max_loan=1e8), _INC + _SEC + ("property_type",),
            ("legal acceptance", "property type permitted"),
            ("other monthly obligations count in the FOIR",), ("lap", "loan against property", "mortgage loan")),
    Profile("lrd", "Lease rental discounting", "LRD Rental Only", "yes", ("rent", "ltv", "product"),
            dict(rent_share=0.90, ltv=0.65, roi=10, years=10, max_loan=1e8),
            ("lender", "monthly_rent", "rent_haircut", "roi", "years", "value", "ltv", "product_cap", "legal_ok",
             "lease_years_left"), ("mortgage acceptable",),
            ("rent of the mortgaged property only; existing EMIs not subtracted",), ("lrd", "lease rental")),
    Profile("wc", "Working capital (CC / OD)", "Working Capital DB", "yes", ("dp",),
            dict(stock_margin=0.25, debtor_margin=0.25),
            ("lender", "stock", "debtors", "creditors", "stock_margin", "debtor_margin", "sanctioned_limit",
             "current_assets", "other_current_liabilities", "projected_turnover"), (),
            ("drawing power, MPBF and the turnover method are shown side by side, not as one minimum",),
            ("working capital", "cc limit", "od limit", "cash credit")),
    Profile("msme", "MSME / SME term loan", "MSME/CGTMSE", "optional", ("foir", "ltv", "dscr", "product", "requested"),
            dict(foir=0.65, ltv=0.70, roi=12, years=5, max_loan=5e6, min_dscr=1.25), _INC + _BIZ + _SEC + _DSCR, (),
            ("CGTMSE cover is screened separately (business.cgtmse)",), ("msme", "sme", "term loan")),
    Profile("machinery", "Machinery loan (new / used / refinance)", "Machinery 2026", "yes",
            ("ltv", "foir", "dscr", "product", "requested"),
            dict(ltv=0.80, foir=0.65, min_dscr=1.25, roi=12, years=5, max_loan=1e7),
            _INC + _BIZ + _SEC + _DSCR + _ASSET + ("residual_life_years",), ("residual life",),
            ("a promoter shortfall is a funding gap, not a higher loan",), ("machinery", "machine loan", "plant")),
    Profile("ce", "Construction equipment loan", "Construction Equipment", "yes", ("ltv", "foir", "dscr", "product", "requested"),
            dict(ltv=0.80, foir=0.65, min_dscr=1.25, roi=13, years=5, max_loan=1e7),
            _INC + _BIZ + _SEC + _DSCR + _ASSET + ("asset_age", "max_age_at_maturity", "residual_life_years"),
            ("asset age",), (), ("construction equipment", "excavator", "jcb", "crane")),
    Profile("medical", "Medical equipment loan", "Medical Equipment", "yes", ("ltv", "foir", "dscr", "product", "requested"),
            dict(ltv=0.75, foir=0.65, min_dscr=1.25, roi=12, years=5, max_loan=1e7),
            _INC + _BIZ + _SEC + _DSCR + _ASSET, (), (), ("medical equipment", "mri", "ct scan", "hospital equipment")),
    Profile("cv", "Commercial vehicle loan", "Commercial Vehicle", "yes", ("ltv", "foir", "dscr", "product", "requested"),
            dict(ltv=0.80, foir=0.60, min_dscr=1.25, roi=12, years=5, max_loan=5e6),
            _INC + _BIZ + _SEC + _DSCR + ("asset_age", "max_age_at_maturity"), ("vehicle age at maturity",),
            ("income is the operating surplus after fuel, driver and repairs",),
            ("commercial vehicle", "cv", "truck", "bus", "tipper", "lcv")),
    Profile("car", "Car loan", "Car Loan", "yes", ("ltv", "foir", "product", "requested"),
            dict(ltv=0.85, foir=0.50, roi=10, years=5, max_loan=5e6),
            _INC + _SEC + ("asset_age", "max_age_at_maturity"), ("car age at maturity",), (), ("car loan", "auto loan")),
    Profile("education", "Education loan", "Education Loan", "optional", ("need", "ltv", "foir", "product", "requested"),
            dict(ltv=0.75, foir=0.60, roi=11, years=10, moratorium_months=36, max_loan=1e8),
            ("lender", "course_cost", "scholarship", "own_contribution", "other_costs", "monthly_income",
             "coapplicant_income", "existing_emi", "foir", "roi", "years", "moratorium_months", "value", "ltv",
             "haircut", "prior_lien", "product_cap", "requested"), (),
            ("FOIR is tested on the EMI after moratorium interest is added to the loan",),
            ("education loan", "student loan", "study loan")),
    Profile("self_construction", "Self-construction / plot + construction", "Construction Finance", "yes",
            ("foir", "ltv", "ltc", "product", "requested"),
            dict(foir=0.60, ltv=0.80, ltc=0.90, roi=9, years=20, max_loan=1e7),
            _INC + _SEC + ("cost",), ("stage-wise disbursal",), ("LTV on the completed value",),
            ("self construction", "plot and construction", "construction loan")),
    Profile("builder", "Builder / project finance", "Builder Project Finance", "yes",
            ("need", "foir", "dscr", "ltv", "ltc", "product"),
            dict(ltv=0.65, ltc=0.70, foir=0.65, min_dscr=1.25, roi=12, years=5, max_loan=1e8),
            ("lender", "annual_income", "existing_debt_service", "foir", "min_dscr", "cfads", "value", "ltv",
             "prior_lien", "cost", "ltc", "existing_debt", "equity", "collections", "roi", "years", "product_cap",
             "legal_ok"), ("land and approvals",),
            ("a single annual figure; construction finance needs period-by-period cash flows",),
            ("builder", "developer", "project finance", "construction finance")),
]}


# ------------------------------------------------------------------ parameters
class Params:
    """Where each lender number comes from: given > the lender's set > the profile's illustrative default."""

    def __init__(self, profile: Profile, v: dict):
        self.p, self.v, self.used = profile, v, {}
        self.set = lp.find(v.get("lender"), profile.id, v.get("segment"))
        self.notes: List[str] = []
        if v.get("lender") and self.set is None:
            self.notes.append(f"no parameter set for {v['lender']} ({profile.name}): illustrative defaults are used "
                              "where a figure was not given, never as that lender's rule")
        if self.set and self.set.get("notes"):
            self.notes.append(f"{self.set['lender']}: {self.set['notes']}")

    def get(self, key: str, label: str = "", given_key: Optional[str] = None, default: bool = True):
        given = self.v.get(given_key or key)
        if given is not None:
            self.used[key] = (given, "given")
            return given
        if self.set and key in (self.set.get("params") or {}):
            x = self.set["params"][key]
            self.used[key] = (x, "lender policy" if self.set["status"] == lp.VERIFIED else "lender evidence")
            return x
        if default and key in self.p.defaults:
            x = self.p.defaults[key]
            self.used[key] = (x, "illustrative")
            return x
        return None

    def put(self, key: str, value, source: str):
        self.used[key] = (value, source)

    def rows(self) -> List[Tuple[str, str]]:
        names = {"foir": "FOIR", "ltv": "LTV", "ltc": "LTC / cost share", "min_dscr": "Minimum DSCR", "roi": "Rate",
                 "years": "Tenure", "max_loan": "Product cap", "min_loan": "Minimum ticket", "card_factor": "Card factor",
                 "recognition": "Income recognition", "rent_share": "Rent share for EMI", "moratorium_months": "Moratorium",
                 "max_tenure_months": "Maximum tenure", "max_age_at_maturity": "Max asset age at maturity",
                 "stock_margin": "Stock margin", "debtor_margin": "Debtor margin", "valuation_haircut": "Valuation haircut"}
        out = []
        for k, (x, src) in self.used.items():
            if k not in names:
                continue
            shown = (f"{x:g}% p.a." if k == "roi" else f"{x:g} years" if k == "years" else
                     f"{x:g} months" if k in ("moratorium_months", "max_tenure_months") else
                     f"{x:g}" if k in ("min_dscr", "max_age_at_maturity") else
                     rupees(x) if k in ("max_loan", "min_loan") else _pct(x) if isinstance(x, (int, float)) else str(x))
            label = {"given": "given", "lender policy": f"{self.set['lender']} policy (verified)" if self.set else "",
                     "lender evidence": f"{self.set['lender']} evidence, pending verification" if self.set else "",
                     "illustrative": "illustrative default, not a lender rule"}.get(src, src)
            out.append((f"Parameter: {names[k]}", f"{shown} ({label})"))
        return out

    def policy_sources(self) -> set:
        return {src for k, (_, src) in self.used.items() if k in POLICY_KEYS}


# ------------------------------------------------------------------ eligibility
def eligibility(pid: str, v: dict) -> Result:
    p = PROFILES[pid]
    v = {k: x for k, x in (v or {}).items() if x is not None and x != ""}
    if pid == "lrd":
        return _lrd(p, v)
    if pid == "wc":
        return _wc(p, v)
    par = Params(p, v)
    caps: Dict[str, float] = {}
    rows: List[Tuple[str, str]] = []
    missing: Dict[str, str] = {}
    notes, warnings = par.notes, []              # the same list: notes added later still show
    gate_fail: List[str] = []

    roi, years = par.get("roi"), par.get("years")
    max_months = par.get("max_tenure_months", default=pid == "pl")
    if max_months and years and years * 12 > max_months:
        warnings.append(f"the tenure of {years:g} years is over the maximum of {max_months:g} months; "
                        f"{max_months:g} months used")
        years = max_months / 12
        par.put("years", years, "capped at the maximum")

    # ---- income and obligations
    income, inc_src = _income(p, v, par, rows)
    obl = _obligations(v, par, rows)

    # ---- FOIR cap
    if "foir" in p.caps:
        foir = par.get("foir")
        if pid == "education":
            pass                                           # tested after the moratorium below
        elif income is None:
            missing["monthly_income" if pid != "builder" else "annual_income"] = "income"
        elif income <= 0:
            warnings.append("no positive income: an income-based loan cannot be worked out")
        else:
            room = max(income * foir - obl, 0)
            caps["FOIR"] = m.pv(room, roi, years) if room else 0.0
            rows += [("Income used", f"{rupees(income)} a month ({inc_src})"), ("Counted obligations", rupees(obl)),
                     ("EMI room (income × FOIR − obligations)", rupees(room))]

    # ---- ABB program (BL)
    if "abb" in p.caps and v.get("abb") is not None and v.get("abb_multiplier") is not None:
        caps["ABB multiple"] = v["abb"] * v["abb_multiplier"]

    # ---- collateral
    value = _collateral_value(p, v, par, rows)
    if "ltv" in p.caps:
        if p.secured == "no":
            if v.get("value") or v.get("ltv"):
                notes.append("LTV not applied: an unsecured product has no collateral cap")
        elif value is None:
            if p.secured == "yes":
                missing["value"] = "collateral value"
        else:
            cap_ltv, why = _ltv_cap(p, v, par, value)
            if cap_ltv is not None:
                caps["LTV"] = cap_ltv
                rows.append(("Collateral value", rupees(value) + (f" ({why})" if why else "")))
            elif p.secured == "yes":
                missing["ltv"] = "the lender's LTV"

    # ---- cost (LTC)
    if "ltc" in p.caps:
        if v.get("cost") is None:
            missing["cost"] = "project cost"
        else:
            ltc = par.get("ltc")
            caps["LTC" if pid == "builder" else "cost share"] = max(v["cost"] * ltc - v.get("existing_debt", 0), 0)

    # ---- DSCR
    if "dscr" in p.caps:
        cash, basis = m.cash_available(v.get("cfads"), v.get("pat"), v.get("depreciation"), v.get("interest"))
        if cash is not None:
            dmin = par.get("min_dscr")
            room = max(cash / dmin - v.get("existing_debt_service", 0), 0)
            caps["DSCR"] = m.pv(room / 12, roi, years)
            rows.append(("Cash for debt service", f"{rupees(cash)} a year ({basis})"))
            if v.get("existing_debt_service") is None:
                notes.append("no existing debt service given for the DSCR: taken as zero")
        elif pid in ("machinery", "medical", "cv", "ce", "builder"):
            notes.append("DSCR not tested: give CFADS, or PAT + depreciation + interest")

    # ---- funding need (education, builder)
    if "need" in p.caps:
        if pid == "education":
            need = m.education_need(v.get("course_cost"), v.get("scholarship"), v.get("own_contribution"),
                                    v.get("other_costs"))
            if need.value is None:
                missing["course_cost"] = "course cost"
            else:
                caps["funding need"] = need.value
        else:
            if v.get("cost") is None or v.get("equity") is None:
                missing.setdefault("cost", "project cost")
                missing.setdefault("equity", "promoter equity")
            else:
                caps["funding need"] = max(v["cost"] - v["equity"] - v.get("collections", 0), 0)

    # ---- education: FOIR after the moratorium
    if pid == "education":
        if income is None:
            missing["monthly_income"] = "parents' / co-applicant's income"
        else:
            mor = par.get("moratorium_months")
            r = m.education_max_loan(income, par.get("foir"), roi, years, mor, "compound", None, obl)
            if r.value is not None:
                caps["FOIR (after moratorium)"] = r.value
                rows += [("Income used", f"{rupees(income)} a month ({inc_src})"), ("Counted obligations", rupees(obl))]

    # ---- product cap, requested
    cap_amt = par.get("max_loan", given_key="product_cap")
    if cap_amt:
        caps["product cap"] = cap_amt
    if v.get("requested") is not None:
        caps["requested"] = v["requested"]

    # ---- gates
    if v.get("legal_ok") is False:
        gate_fail.append("the property / security is not legally acceptable")
    age_cap = par.get("max_age_at_maturity", default=False) if v.get("asset_age") is not None else None
    if v.get("asset_age") is not None and age_cap:
        chk = m.asset_tenure_check(years, v["asset_age"], age_cap, v.get("residual_life_years"))
        if chk.value is not None and years > chk.value:
            gate_fail.append(f"the asset would be {v['asset_age'] + years:g} years old at maturity, over the "
                             f"{age_cap:g}-year limit")
    elif v.get("residual_life_years") is not None and years > v["residual_life_years"]:
        gate_fail.append(f"the tenure of {years:g} years is longer than the asset's residual life of "
                         f"{v['residual_life_years']:g} years")

    return _finish(p, par, caps, rows, missing, notes, warnings, gate_fail, v)


def _income(p: Profile, v: dict, par: Params, rows) -> Tuple[Optional[float], str]:
    if p.id == "builder":
        if v.get("annual_income") is None:
            return None, ""
        return v["annual_income"] / 12, "annual cash available ÷ 12"
    if v.get("monthly_income") is not None:
        inc = v["monthly_income"] + v.get("coapplicant_income", 0)
        return inc, "given" + (" incl. co-applicant" if v.get("coapplicant_income") else "")
    if v.get("pat") is not None and p.id in ("bl", "professional", "msme", "machinery", "ce", "medical", "cv"):
        k = par.get("recognition", default=p.id == "professional") or 1.0
        annual = v["pat"] + v.get("depreciation", 0) + v.get("interest", 0)
        rows.append(("Assessed yearly income (PAT + add-backs given)", rupees(annual)))
        return annual / 12 * k, f"PAT + add-backs ÷ 12 × {_pct(k)} recognised"
    return None, ""


def _obligations(v: dict, par: Params, rows) -> float:
    card = 0.0
    if v.get("card_outstanding"):
        k = par.get("card_factor")
        if k is None:
            par.notes.append("card outstanding not counted: no card factor given (lenders often take 5%)")
        else:
            card = v["card_outstanding"] * k
    if par.p.id == "builder":
        return v.get("existing_debt_service", 0) / 12
    o = max(v.get("existing_emi", 0) + card + v.get("other_obligations", 0) - v.get("bt_emi_removed", 0), 0)
    if card:
        rows.append(("Card proxy in obligations", rupees(card)))
    return o


def _collateral_value(p: Profile, v: dict, par: Params, rows) -> Optional[float]:
    if p.id in ("machinery", "ce", "medical") and v.get("invoice_ex_gst") is not None:
        r = m.eligible_asset_value(v["invoice_ex_gst"], v.get("gst_rate"), v.get("gst_financed"), v.get("other_costs"),
                                   v.get("valuation") or v.get("value"),
                                   par.get("valuation_haircut", given_key="valuation_haircut", default=False))
        return r.value
    return v.get("value")


def _ltv_cap(p: Profile, v: dict, par: Params, value: float) -> Tuple[Optional[float], str]:
    haircut = v.get("haircut", 0)
    lien = v.get("prior_lien", v.get("existing_debt", 0) if p.id == "builder" else 0)
    if v.get("ltv") is not None:
        par.put("ltv", v["ltv"], "given")
        return max(value * (1 - haircut) * v["ltv"] - lien, 0), ""
    sp = (par.set or {}).get("params") or {}
    src = "lender policy" if par.set and par.set["status"] == lp.VERIFIED else "lender evidence"
    if "ltv_by_property" in sp:
        hit = lp.ltv_for_property(sp, v.get("property_type"))
        if hit:
            par.put("ltv", hit[0], src)
            return max(value * (1 - haircut) * hit[0] - lien, 0), f"{hit[1]} LTV"
    if "ltv_bands" in sp:
        x, why = lp.ltv_band_cap(value * (1 - haircut), sp["ltv_bands"])
        par.put("ltv", f"bands ({why})", src)
        return max(x - lien, 0), why
    ltv = par.get("ltv")
    if ltv is None:
        return None, ""
    return max(value * (1 - haircut) * ltv - lien, 0), ""


def _status(par: Params, value: Optional[float], requested: Optional[float], gate_fail: List[str]) -> Tuple[str, str]:
    srcs = par.policy_sources()
    verified = bool(srcs) and srcs <= {"lender policy", "given"} and "lender policy" in srcs
    if gate_fail:
        return (NOT_SUITABLE if verified else UNVERIFIED), "; ".join(gate_fail)
    if value is None:
        return UNVERIFIED, "not enough information"
    if not verified:
        return UNVERIFIED, "indicative only: the lender numbers used are not a verified lender policy"
    if value <= 0 or (requested is not None and requested > value + 1):
        return NOT_SUITABLE, "the request exceeds the verified policy's limit" if value > 0 else "no capacity"
    return CONDITIONAL, "within the verified policy's numbers; credit, bureau, legal and document checks pending"


def _finish(p, par, caps, rows, missing, notes, warnings, gate_fail, v) -> Result:
    name = f"{p.name}: indicative eligibility"
    f = "lowest of: " + ", ".join(p.caps)
    inputs = dict(v)
    r = Result(name, None, f, inputs)
    loan_caps = {k: x for k, x in caps.items() if k != "requested"}
    usable = {k: x for k, x in caps.items()}
    if not loan_caps or (missing and not any(k in ("FOIR", "DSCR", "LTV", "ABB multiple", "FOIR (after moratorium)",
                                                    "cost share", "LTC") for k in caps)):
        r.status = UNVERIFIED
        r.rows = rows + par.rows() + [("To calculate this I need", "; ".join(
            f"{k.replace('_', ' ')} ({WHERE.get(k, d)})" for k, d in missing.items()) or "the inputs")]
        r.warnings = warnings + [f"missing input: {', '.join(missing)}"]
        r.assumptions = notes
        r.rows.append(("Document Chat status", f"{UNVERIFIED}: not enough information"))
        return r
    res = m.final_cap(usable, par.get("min_loan", given_key="min_ticket", default=p.id == "pl"))
    r.rows = rows + [(k, rupees(x)) for k, x in usable.items()]
    value = res.value
    if gate_fail:
        value = None
    st, why = _status(par, value, v.get("requested"), gate_fail)
    r.value = None if value is None else value
    r.rows += [("Indicative loan", rupees(value) if value is not None else "not available"),
               ("Binding", dict(res.rows).get("Binding", ""))] + par.rows()
    if missing:
        r.rows.append(("Not tested (missing)", "; ".join(f"{k.replace('_', ' ')} ({WHERE.get(k, d)})"
                                                        for k, d in missing.items())))
    r.rows.append(("Document Chat status", f"{st}: {why}"))
    r.status = "Computed" if value is not None else UNVERIFIED
    r.warnings = warnings + res.warnings + gate_fail
    r.assumptions = notes + [n for n in p.notes] + [
        "Indicative calculation only. Lender eligibility needs current lender policy, bureau, DPD, enquiries, "
        "employer, KYC, title and fraud checks."]
    if any(src == "illustrative" for _, src in par.used.values()):
        r.assumptions.insert(0, "some numbers are illustrative defaults from the formula masters, not any lender's rule "
                                "(see the Parameter rows)")
    return r


def _lrd(p: Profile, v: dict) -> Result:
    par = Params(p, v)
    roi, years = par.get("roi"), par.get("years")
    r = m.lrd_eligibility(v.get("monthly_rent"), roi, years, v.get("rent_haircut"), par.get("rent_share"),
                          v.get("value"), par.get("ltv") if v.get("value") is not None else None,
                          par.get("max_loan", given_key="product_cap"), v.get("legal_ok"), v.get("lease_years_left"))
    r.name = f"{p.name}: indicative eligibility"
    if r.value is None and v.get("monthly_rent") is None:
        r.rows = [("To calculate this I need", f"monthly rent ({WHERE['monthly_rent']})")]
    st, why = _status(par, r.value, v.get("requested"), [] if v.get("legal_ok") is not False else ["mortgage not acceptable"])
    r.rows += par.rows() + [("Document Chat status", f"{st}: {why}")]
    r.assumptions = par.notes + r.assumptions
    return r


def _wc(p: Profile, v: dict) -> Result:
    par = Params(p, v)
    r = Result(f"{p.name}: indicative limits", None, "drawing power, MPBF and turnover method side by side", dict(v))
    out = []
    if v.get("stock") is not None and v.get("debtors") is not None:
        dp = m.drawing_power(v["stock"], v["debtors"], v.get("creditors"), par.get("stock_margin"),
                             par.get("debtor_margin"), v.get("sanctioned_limit"))
        out += dp.rows
        usable = min(dp.value, v["sanctioned_limit"]) if v.get("sanctioned_limit") is not None else dp.value
        r.value = round(usable)
    if v.get("current_assets") is not None and v.get("other_current_liabilities") is not None:
        ca, ocl = v["current_assets"], v["other_current_liabilities"]
        out += [("MPBF (Tandon II: 0.75 × CA − OCL)", rupees(max(0.75 * ca - ocl, 0))),
                ("MPBF (Tandon I: 0.75 × (CA − OCL))", rupees(max(0.75 * (ca - ocl), 0)))]
    if v.get("projected_turnover") is not None:
        out.append(("Turnover method (20% of projected turnover)", rupees(0.20 * v["projected_turnover"])))
    if not out:
        r.status = UNVERIFIED
        r.rows = [("To calculate this I need", "; ".join(f"{k.replace('_', ' ')} ({WHERE[k]})" for k in
                                                         ("stock", "debtors", "current_assets", "projected_turnover")))]
        return r
    st, why = _status(par, r.value, v.get("requested"), [])
    r.rows = out + par.rows() + [("Document Chat status", f"{st}: {why}")]
    r.status = "Computed" if r.value is not None else UNVERIFIED
    if r.value is None:
        r.warnings.append("no stock and debtors: drawing power not worked out; the limits shown are assessment methods")
    r.assumptions = par.notes + list(p.notes) + ["the sanction letter decides the method, margins and debtor age"]
    return r
