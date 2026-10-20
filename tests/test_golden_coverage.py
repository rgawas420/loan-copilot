"""The golden cases keep covering the sample policies (evals/golden_coverage.py): every check result that can
happen through the full flow, and every numeric threshold at, just inside and just outside it. A new rule or
threshold in a sample policy fails this test until cases for it are added."""
from evals.golden_coverage import coverage


def test_the_golden_cases_cover_every_check_and_threshold_of_the_sample_policies():
    r = coverage()
    assert r["gaps"] == [], "\n".join(r["gaps"])
    assert all(n > 0 for n in r["statuses"].values())
