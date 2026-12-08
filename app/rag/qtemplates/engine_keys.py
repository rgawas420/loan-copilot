"""The answer keys the engine reads (CUSTOMER_TEMPLATES_AUDIT.md section 1): rules, eligibility, checklist, formulas,
business figures, Bank Fit Score, case flags, case memory / sheet, documents list and reports. Measured 2026-11-30 by
scanning app/ for each key outside the question definitions.

A question whose key is here is "used in calculations"; any other question an admin adds is "information only": it
is stored, shown on the case sheet and given to the AI as context, but changes no lender check until code reads it
(decision 3). Adding a key here without code that reads it changes nothing.
"""
from app.rag.qtemplates import derive

ENGINE_KEYS = frozenset("""
abb advance_paid age agreement_value biz_income biz_pin bounces_6m bt_app_loan bt_credit_card bt_kind bt_outstanding
bt_topup builder business_years car_txn card_dues ce_request cibil coapp_income collateral collateral_value
constitution constr_cost cost_to_complete course_cost creditor_days creditors current_job_years cv_request
debtor_days debtors developer down_payment edu_path edu_secured emi_capacity employer employer_category end_use
enquiries_6m equip_cost excess_drawings existing_ccod existing_emi existing_limits existing_outstanding facility
gross_receipts gross_rent gross_salary hl_purpose income_2y income_amt income_method install_pin insurance_premium
invoice_amt itr_income land_owned lap_bt legal_cat loan_amount lrd_kind machine_condition margin market_value
max_dpd_6m mfg_year mobile monthly_gain monthly_rent net_profit net_salary occupancy office_pin onroad overdue
overdue_6m own_contribution ownership_proof owns_premises pin plot_value possession practice_years prof_facility
profession profile profit_2y project_cost project_pin promoter_balance_by promoter_cash promoter_land prop_owner
prop_pin prop_type prop_use qualification receivables rera residual_life salary_credits salary_mode saleable_area
scholarship settled stock stock_days tenure_months turnover turnover_2y valuation veh_cost wc_facility wc_limit
dpd_older hl_od pl_od
""".split())


def feeds() -> dict:
    """{question key: the engine keys it feeds through a derive step} (shown in the builder)."""
    from app.rag.qtemplates import seed  # noqa: F401  (the library is built on import)
    return {
        "itr_turnover": ["turnover"], "turnover_last": ["turnover"], "monthly_net_profit": ["net_profit"],
        "net_profit_last": ["net_profit"], "receipts_annual": ["gross_receipts"], "receipts_2y": ["gross_receipts"],
        "income_2y": ["itr_income"], "premises_owned": ["owns_premises"], "product": ["facility"],
        "dpd_6m_any": ["max_dpd_6m", "overdue_6m"], "income_monthly": ["net_salary", "income_amt"],
        "prof_net_monthly": ["income_amt"], "hl_purpose_pick": ["hl_purpose"], "rera_no": ["rera"],
        "lap_prop_type": ["prop_type", "prop_use"], "prop_occupancy": ["occupancy"], "od_limit": ["loan_amount"],
        "msme_facility": ["facility"], "net_rent_credited": ["monthly_rent"], "rent_per_tenant": ["gross_rent"],
        "legal_structure": ["profile", "constitution"], "lrd_prop_type": ["prop_type"], "edu_security": ["edu_secured"],
        "tuition": ["course_cost"], "land_owner": ["land_owned"], "procedures_month": ["monthly_gain"],
        "fee_per_procedure": ["monthly_gain"], "med_cond": ["equip_cond"], "od_security": ["collateral"],
    }


def used_in_calculations(key: str) -> bool:
    return key in ENGINE_KEYS or key in feeds()


def derived_keys() -> set:
    """Worked out in code, never asked: shown read-only."""
    return {k for v in derive.PROVIDES.values() for k in v}
