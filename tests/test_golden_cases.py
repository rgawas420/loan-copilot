"""Golden cases (evals/golden_cases.yaml) through the full graph, without an LLM or KB: the decision must
come from the rules engine alone, so these results are deterministic. Every expectation a case states is checked
(evals/run_evals.check); a case waiting for review is skipped, never counted as a pass."""
import pytest

import app.rag.workflow as wf
from evals.run_evals import check, load_cases

CASES = list(load_cases())


@pytest.mark.parametrize("cid,case,expect", CASES, ids=[c[0] for c in CASES])
def test_golden_case(monkeypatch, cid, case, expect):
    if expect.get("pending_review"):
        pytest.skip("expectation waiting for review (pending_review)")
    wf.build_graph.cache_clear()
    monkeypatch.setattr(wf, "_llm", lambda kind="fast": None)
    monkeypatch.setattr(wf, "_web", lambda: None)
    monkeypatch.setattr(wf, "search", lambda *a, **k: [])
    r = wf.run_recommendation(case)
    bad = check(r, expect)
    assert not bad, f"{cid}: " + "; ".join(bad)


def test_the_case_file_is_well_formed():
    ids = [c[0] for c in CASES]
    assert len(ids) == len(set(ids)), "duplicate case ids"
    for cid, case, expect in CASES:
        assert expect["status"] in ("Strong Match", "Possible - Credit Check Required", "Not Suitable",
                                    "More Information Required"), cid
        assert "lender" in expect, cid
        assert check({"status": expect["status"], "top_lender": expect["lender"]},
                     {k: expect[k] for k in ("status", "lender")}) == []


def test_the_checker_names_each_mismatch():
    r = {"status": "Not Suitable", "top_lender": None, "comparison": [
        {"lender": "L", "status": "Not Suitable", "max_loan": 100,
         "checks": [{"criterion": "CIBIL", "result": "fail", "detail": "680 is below the minimum 700"}]}]}
    assert check(r, {"status": "Not Suitable", "lender": None, "checks": {"CIBIL": "fail"},
                     "reason_contains": ["below the minimum 700"], "max_loan": {"value": 100}}) == []
    bad = check(r, {"status": "Strong Match", "lender": "L", "checks": {"CIBIL": "pass"}, "max_loan": {"value": 5},
                    "reason_contains": ["meets"], "typo_field": 1})
    assert any(b.startswith("status:") for b in bad) and any(b.startswith("lender:") for b in bad)
    assert any("checks[CIBIL]: expected 'pass', got 'fail'" in b for b in bad)
    assert any(b.startswith("max_loan:") for b in bad) and any(b.startswith("reason_contains:") for b in bad)
    assert any("unknown expectation field" in b for b in bad)
