"""The policy-data gap report: per lender and loan type, which eligibility criteria the policy facts give and how far
each is verified; a missing value stays "missing" (never zero, never a rejection)."""
from datetime import date

from app.services import policy_gaps as pg

TODAY = date(2026, 10, 15)


def F(fact, status="approved", product="Home Loan", lender_key="testco", **k):
    return {"lender_key": lender_key, "product": product, "fact": fact, "value": "x", "status": status, **k}


def test_each_criterion_gets_its_best_state():
    facts = [F("min_cibil"), F("min_cibil", "pending"),                          # verified wins over pending
             F("foir", "pending"),
             F("roi", effective_until="2026-09-30"),                               # expired only
             F("ltv", source_type="regulator"), F("min_income", source_type="public"),
             F("tenure", product=""),                                              # no product: every product
             F("age", effective_from="2027-01-01")]                                # approved, not in force yet
    got = pg.criteria([("testco", "Home Loan"), ("testco", "Personal Loan"), ("other", "Home Loan")], facts, TODAY)
    hl = got[("testco", "Home Loan")]
    assert hl == {"min_cibil": "verified", "foir": "pending", "ltv": "partial", "min_income": "partial",
                  "roi": "expired", "max_amount": "missing", "tenure": "verified", "age": "pending"}
    pl = got[("testco", "Personal Loan")]
    assert pl["ltv"] == "n/a" and pl["tenure"] == "verified" and pl["min_cibil"] == "missing"
    assert set(got[("other", "Home Loan")].values()) == {"missing"}


def test_totals_and_csv():
    rows = [{"loan_type": "Home Loan", "lender": "Testco", "rms": 3, "cities": 2, "rules": "missing",
             "criteria": pg.criteria([("testco", "Home Loan")], [F("min_cibil")], TODAY)[("testco", "Home Loan")]}]
    t = pg.totals(rows)
    assert t["min_cibil"]["verified"] == 1 and t["foir"]["missing"] == 1
    csv = pg.to_csv(rows).splitlines()
    assert csv[0].startswith("loan_type,lender,rms,cities,rules,Minimum CIBIL,Maximum FOIR")
    assert csv[1].startswith("Home Loan,Testco,3,2,missing,verified,missing")


def test_coverage_carries_the_criteria():
    from app.rag import lender_eligibility
    cov = lender_eligibility.coverage()
    assert cov["criteria"] == pg.CRITERIA and set(cov["criteria_totals"]) == set(pg.CRITERIA)
    assert all(set(r["criteria"]) == set(pg.CRITERIA) for r in cov["lenders"])
