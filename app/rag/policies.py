"""Structured lender policies (data/policies/*.yaml) used by the deterministic rules engine."""
import logging
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Literal, Optional

import yaml
from pydantic import BaseModel, Field

from app.core.config import get_settings

log = logging.getLogger(__name__)


PROPERTY_CATEGORIES = ("Residential", "Commercial", "Industrial", "Agricultural", "Plot")


class Program(BaseModel):
    id: str
    lender: str = ""
    name: str
    loan_type: str
    sample: bool = False
    profiles: Optional[List[str]] = None
    age_min: Optional[float] = None
    age_max: Optional[float] = None
    min_cibil: Optional[int] = None
    cibil_deviation_floor: Optional[int] = None
    min_monthly_income: Optional[float] = None
    min_job_years: Optional[float] = None
    min_total_exp_years: Optional[float] = None
    min_business_years: Optional[float] = None
    min_turnover: Optional[float] = None
    amount_min: Optional[float] = None
    amount_max: Optional[float] = None
    max_ltv: Optional[float] = None
    ltv_slabs: Optional[List[List[Optional[float]]]] = None   # [[upto_amount or null, ltv], ...]
    foir: Optional[float] = None
    roi: Optional[float] = None
    tenure_years: Optional[float] = None
    legal_allowed: Optional[List[str]] = None
    legal_case_to_case: List[str] = Field(default_factory=list)
    rera_required_under_construction: bool = False
    salary_modes: Optional[List[str]] = None
    # Blank = the policy says nothing, which is neither a pass nor a fail. Property types: PROPERTY_CATEGORIES.
    property_types_allowed: Optional[List[str]] = None
    property_types_excluded: List[str] = Field(default_factory=list)
    locations_allowed: Optional[List[str]] = None
    locations_excluded: List[str] = Field(default_factory=list)
    max_unsecured_loans: Optional[int] = None
    max_enquiries_3m: Optional[int] = None
    no_bounces: bool = False
    no_overdue: bool = False
    no_settled: bool = False
    # ---- 21-point checklist rules (app/rag/checklist.py; LOAN_CHECKLIST_PROMPT.md section 8). Each is optional:
    # blank means the lender's rule is not loaded, never a default. The rules engine checks them only when
    # LOAN_CHECKLIST=on (rules.evaluate).
    age_max_at_maturity: Optional[float] = None                     # 2: age + tenure at the end of the loan
    pins_allowed: Optional[List[str]] = None                        # 4: PIN codes or prefixes ("4110")
    pins_excluded: List[str] = Field(default_factory=list)
    location_applies_to: Optional[List[Literal["residence", "workplace", "business", "property"]]] = None
    ownership_proof_required: Optional[bool] = None                 # 5
    ownership_docs_accepted: Optional[List[str]] = None
    ownership_proof_waivable: bool = False                         # without proof: a deviation, not a rejection
    overdue_6m_max_count: Optional[int] = None                      # 6: overdue instances in the last 6 months
    overdue_max_dpd: Optional[int] = None                           # 6: days past due, per instance
    enquiries_6m_max: Optional[int] = None                          # 6
    foir_income_basis: Optional[Literal["gross", "net"]] = None     # 7
    foir_obligations_counted: Optional[List[str]] = None            # 7: e.g. ["emi", "card_dues"]
    assessment_methods: Optional[List[str]] = None                  # 8: ITR, Banking surrogate, GST surrogate, Other
    facility_types: Optional[List[Literal["TL", "CC", "OD"]]] = None  # 9
    roi_min: Optional[float] = None                                 # 10: % a year (a lender term)
    roi_max: Optional[float] = None
    tenure_min_months: Optional[int] = None                         # 11
    tenure_max_months: Optional[int] = None
    renewal_months: Optional[int] = None                            # 11: CC / OD renewal
    insurance: Optional[Literal["compulsory", "optional", "none"]] = None   # 12 (a lender term)
    insurance_premium: Optional[str] = None
    insurance_collection: Optional[str] = None
    min_salary_credits: Optional[int] = None                        # 13: months of salary credits
    salary_mode_proof: Optional[Dict[str, str]] = None              # 14: proof per salary mode
    constitutions_allowed: Optional[List[str]] = None               # 16
    qualifications_accepted: Optional[List[str]] = None             # 17
    registration_required: Optional[bool] = None
    min_gross_receipts: Optional[float] = None                      # 17: rupees a year
    occupancy_allowed: Optional[List[Literal["Self-occupied", "Rented", "Vacant"]]] = None   # 18
    valuation_basis: Optional[Literal["purchase", "valuation", "lower_of"]] = None   # 19: what LTV is worked on
    employer_categories: Optional[List[str]] = None                 # 20
    approved_companies: Optional[List[str]] = None                  # 20: the lender's approved company list
    min_salary_by_category: Optional[Dict[str, float]] = None       # 20: monthly take-home per employer category
    bt_app_loans: Optional[bool] = None                             # 21: takes over a lending-app loan
    bt_credit_card: Optional[bool] = None                           # 21: takes over credit card balances / EMIs
    bt_conditions: Optional[str] = None
    # ---- the four business loans (NEW_LOAN_TYPES=on; app/rag/business_figures.py works out what they are checked
    # against). Blank = not loaded, never a default. Checked by rules.business_checks.
    min_dscr: Optional[float] = None                                # e.g. 1.25
    min_promoter_share: Optional[float] = None                      # fraction of cost the customer brings, e.g. 0.25
    max_ltv_by_condition: Optional[Dict[Literal["New", "Used", "Refurbished"], float]] = None   # LTV per asset condition
    max_asset_age_at_maturity: Optional[float] = None               # years: the machine's age at the end of the loan
    cgtmse_accepted: Optional[bool] = None                          # lends without collateral under CGTMSE cover
    udyam_classes: Optional[List[Literal["Micro", "Small", "Medium"]]] = None   # Udyam classes it lends to
    banker_rm: str = "Not available in KB"
    mobile: str = "Not available in KB"
    urban_money_code: str = "Not available in KB"
    policy_last_verified: Optional[date] = None
    source: str = ""


class PolicyFile(BaseModel):
    lender: str
    sample: bool = False
    programs: List[Program]


def parse_policy(text: str) -> PolicyFile:
    """Validate one YAML policy file; raises ValueError with a readable message."""
    try:
        data = yaml.safe_load(text)
        pf = PolicyFile.model_validate(data)
    except Exception as e:
        raise ValueError(f"Invalid policy YAML: {e}") from e
    for p in pf.programs:
        p.lender = p.lender or pf.lender
        p.sample = p.sample or pf.sample
    return pf


_LOAD_ERRORS: List[dict] = []         # policy files that could not be read at the last load (lender_status)


@lru_cache
def load_programs() -> List[Program]:
    d: Path = get_settings().policy_dir
    out: List[Program] = []
    errors: List[dict] = []
    for f in sorted(d.glob("*.y*ml")) if d.exists() else []:
        text = ""
        try:
            text = f.read_text(encoding="utf-8")
            out.extend(parse_policy(text).programs)
        except (ValueError, OSError, UnicodeDecodeError) as e:
            log.exception("Skipping invalid policy file %s", f.name)
            errors.append(_load_error(f.name, text, e))
    _LOAD_ERRORS[:] = errors
    return out


def _load_error(name: str, text: str, e: Exception) -> dict:
    """What can still be read from a policy file that failed: its lender and loan types, from the raw text, so the
    lender shows "could not be read" rather than "no policy" (KNOWLEDGE_GAPS_AUDIT.md decision 3)."""
    import re
    lenders = re.findall(r"(?m)^\s*-?\s*lender:\s*['\"]?([^'\"\n#]+)", text)
    types = re.findall(r"(?m)^\s*-?\s*loan_type:\s*['\"]?([^'\"\n#]+)", text)
    return {"file": name, "lenders": sorted({x.strip() for x in lenders if x.strip()}),
            "loan_types": sorted({x.strip() for x in types if x.strip()}), "error": f"{type(e).__name__}"}


def load_errors() -> List[dict]:
    """Policy files that could not be read, as of the last load."""
    load_programs()
    return list(_LOAD_ERRORS)


def programs_for(loan_type: str) -> List[Program]:
    return [p for p in load_programs() if p.loan_type == loan_type]


def reload():
    load_programs.cache_clear()
