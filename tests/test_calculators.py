"""Deterministic calculators: each figure checked by hand, missing inputs reported as Unverified, assumptions
listed, never silent."""
import pytest

import app.rag.calculators as calc
from app.rag.eligibility import emi

L, CR = 1e5, 1e7


def test_dscr():
    r = calc.dscr(pat=10 * L, depreciation=2 * L, interest=3 * L, annual_debt_service=10 * L)
    assert r.value == 1.5 and r.status == "Computed" and not r.warnings
    assert "| DSCR | 1.50 |" in r.table() and "| Formula |" in r.table()
    assert calc.dscr(5 * L, 1 * L, 2 * L, 10 * L).warnings          # 0.8 is below the usual floor


def test_dscr_with_the_proposed_loan():
    ds = calc.proposed_debt_service(existing_annual=2 * L, amount=50 * L, roi=9, years=20)
    assert ds == pytest.approx(2 * L + 12 * emi(50 * L, 9, 20))
    assert round(emi(50 * L, 9, 20)) == 44986                       # standard EMI table value


def test_missing_inputs_are_unverified_not_zero():
    r = calc.dscr(pat=10 * L, depreciation=None, interest=3 * L, annual_debt_service=10 * L)
    assert r.value is None and r.status == "Unverified"
    assert "depreciation" in r.warnings[0] and "| DSCR | Unverified |" in r.table()
    assert calc.dscr(1, 1, 1, 0).status == "Unverified"


def test_ratios_and_ebitda():
    assert calc.current_ratio(50 * L, 40 * L).value == 1.25
    assert calc.current_ratio(50 * L, 40 * L).warnings                # below 1.33
    assert calc.debt_to_equity(60 * L, 20 * L).value == 3.0
    assert calc.debt_to_equity(80 * L, 20 * L).warnings
    assert calc.debt_to_equity(80 * L, -5 * L).status == "Unverified"
    e = calc.ebitda(pat=10 * L, tax=3 * L, interest=4 * L, depreciation=2 * L, revenue=100 * L)
    assert e.value == 19 * L and "| EBITDA margin | 19% |" in e.table()


def test_mpbf_tandon():
    assert calc.mpbf_tandon(100 * L, 40 * L, method=1).value == 45 * L     # 0.75 × 60L
    assert calc.mpbf_tandon(100 * L, 40 * L, method=2).value == 35 * L     # 75L − 40L
    assert calc.mpbf_tandon(100 * L, 90 * L).value == 0                    # never negative
    with pytest.raises(ValueError):
        calc.mpbf_tandon(1, 1, method=3)


def test_mpbf_nayak():
    r = calc.mpbf_nayak(4 * CR)
    assert r.value == 80 * L and r.assumptions                              # 20%, full margin assumed
    assert calc.mpbf_nayak(4 * CR, available_margin=30 * L).value == 70 * L # extra margin lowers the limit
    short = calc.mpbf_nayak(4 * CR, available_margin=12 * L)
    assert short.value == 80 * L and "bring in ₹8,00,000" in short.warnings[0]


def test_drawing_power():
    r = calc.drawing_power(stock=40 * L, debtors_eligible=30 * L, unpaid_creditors=10 * L,
                           stock_margin=0.25, debtor_margin=0.40)
    assert r.value == 22.5 * L + 18 * L and not r.assumptions             # 30L×0.75 + 30L×0.60
    capped = calc.drawing_power(40 * L, 30 * L, 10 * L, 0.25, 0.40, sanctioned_limit=35 * L)
    assert capped.value == 35 * L
    assumed = calc.drawing_power(40 * L, 30 * L)
    assert len(assumed.assumptions) == 2 and "sanction letter decides" in assumed.assumptions[0]


def test_abb_and_bto():
    r = calc.abb({"2026-04": [100, 200, 300], "2026-05": [400, 600]})
    assert r.value == 350 and "| ABB 2026-04 | ₹200 |" in r.table()
    assert "only 2 month(s)" in r.warnings[0]
    assert calc.abb({}).status == "Unverified"
    b = calc.bto({"2026-04": 12 * L, "2026-05": 8 * L}, {"2026-04": 2 * L})
    assert b.value == 108 * L                                               # 18L over 2 months × 12
    assert calc.bto({"2026-04": 10 * L}).assumptions


def test_interest_cost_comparison_ranks_by_total_cost():
    r = calc.interest_cost_comparison(50 * L, [
        {"lender": "A", "roi": 8.75, "years": 20, "fees": 0},
        {"lender": "B", "roi": 8.5, "years": 20, "fees": 1 * L}])
    assert r.rows[-1] == ("Lowest total cost", "B")
    assert r.value == round(emi(50 * L, 8.5, 20) * 240 - 50 * L + 1 * L)


def test_bt_savings():
    r = calc.bt_savings(outstanding=50 * L, current_roi=9.5, remaining_years=15, new_roi=8.5, switching_cost=50000)
    monthly = emi(50 * L, 9.5, 15) - emi(50 * L, 8.5, 15)
    assert r.value == round(monthly * 180 - 50000) and r.value > 0 and not r.warnings
    assert any(k == "Break-even" and v.endswith("months") for k, v in r.rows)
    assert calc.bt_savings(50 * L, 8.6, 1, 8.5, 1 * L).warnings             # does not pay for itself


def test_top_up_takes_the_lower_limit():
    r = calc.top_up(outstanding=40 * L, property_value=100 * L, ltv_cap=0.75, income=1.5 * L, existing_emi=0,
                    foir=0.5, roi=9, years=20)
    by_income = 75000 * (1 - (1 + 0.0075) ** -240) / 0.0075
    assert r.value == round(min(75 * L, by_income) - 40 * L)
    ltv_only = calc.top_up(40 * L, 100 * L, 0.75, None, 0, None, 9, 20)
    assert ltv_only.value == 35 * L and ltv_only.warnings
    assert calc.top_up(40 * L, 100 * L, None, None, 0, None, 9, 20).status == "Unverified"   # LTV cap never assumed


def test_lrd():
    r = calc.lrd(monthly_rent=2 * L, roi=9.5, years=12, lease_years_left=8, rent_share=0.8)
    assert "Tenure used | 8 years" in r.table() and r.warnings
    capped = calc.lrd(2 * L, 9.5, 12, rent_share=0.8, property_value=150 * L, ltv_cap=0.5)
    assert capped.value == 75 * L and capped.assumptions                     # lease term not given
    assert calc.lrd(2 * L, 9.5, 12).assumptions[0].startswith("rent share 85%")


def test_net_revenue_never_assumes_sharing_terms():
    r = calc.net_revenue(loan_amount=50 * L, payout_pct=0.0065, share_pct=None)
    assert r.value is None and r.status == "Unverified" and "sharing terms not set" in r.table()
    assert "₹32,500" in r.table()                                            # gross is still shown
    assert "check the lender's payout grid" in calc.net_revenue(50 * L, None, 0.9).table()
    assert "loan amount not given" in calc.net_revenue(None, 0.0065, 0.9).table()


def test_net_revenue_with_terms_shows_gst_and_tds_separately():
    r = calc.net_revenue(50 * L, 0.0065, 0.9, gst_rate=0.18, tds_rate=0.02, clawback_months=6)
    assert r.value == 29250                                                  # 32,500 × 90%
    t = r.table()
    assert "| GST on invoice (if registered) | ₹5,265 |" in t and "| TDS deducted | ₹585 |" in t
    assert "| Received in bank (before GST) | ₹28,665 |" in t and "6 months" in r.warnings[0]
    assert "GST" not in calc.net_revenue(50 * L, 0.0065, 0.9).table()        # no rate, no GST line
