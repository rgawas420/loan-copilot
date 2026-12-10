"""Golden cases for the knowledge-gap lender statuses (evals/golden_status_cases.yaml; KNOWLEDGE_GAPS_PROMPT.md
phase 10, audit decision 13): the rules engine alone, no LLM or KB, against tests/fixtures/policies_status. Each
case states the status code the app must give a lender: missing policy, an outdated or conflicting policy, a read
failure and a sample lender are never a rejection; a verified rule failure is. Part of the rules regression run
after a policy change (app/services/rules_regression.py, audit decision 7)."""
import shutil
from datetime import date
from pathlib import Path

import pytest

import app.rag.workflow as wf
from app.core.config import get_settings
from app.rag import policies
from evals.run_evals import check, load_cases

CASES_FILE = Path(__file__).resolve().parent.parent / "evals" / "golden_status_cases.yaml"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "policies_status"
VERIFIED_ON = date(2026, 12, 1)                    # policy_last_verified of the current fixture lenders
CASES = list(load_cases(CASES_FILE))


@pytest.fixture(scope="module")
def status_policies(tmp_path_factory):
    folder = tmp_path_factory.mktemp("policies_status")
    for f in FIXTURES.iterdir():
        shutil.copy(f, folder / f.name)
    return folder


@pytest.fixture
def engine(monkeypatch, status_policies):
    s = get_settings()
    monkeypatch.setattr(s, "policy_dir", status_policies)
    # the fixtures' 2026-12-01 stays current on any run date; Outdated Bank has no date at all
    monkeypatch.setattr(s, "policy_stale_days", (date.today() - VERIFIED_ON).days + 365)
    policies.reload()
    wf.build_graph.cache_clear()
    monkeypatch.setattr(wf, "_llm", lambda kind="fast": None)
    monkeypatch.setattr(wf, "_web", lambda: None)
    monkeypatch.setattr(wf, "search", lambda *a, **k: [])
    yield
    monkeypatch.undo()
    policies.reload()
    wf.build_graph.cache_clear()


@pytest.mark.parametrize("cid,case,expect", CASES, ids=[c[0] for c in CASES])
def test_golden_status_case(engine, cid, case, expect):
    if expect.get("pending_review"):
        pytest.skip("expectation waiting for review (pending_review)")
    r = wf.run_recommendation(case)
    r.setdefault("loan_type", case.get("loan_type"))
    bad = check(r, expect)
    assert not bad, f"{cid}: " + "; ".join(bad)


def test_the_status_case_file_is_well_formed():
    from app.intelligence import lender_status as ls
    ids = [c[0] for c in CASES]
    assert len(ids) == len(set(ids)) and len(ids) >= 10
    seen = set()
    for cid, _, expect in CASES:
        assert expect["lender_status_code"], cid
        assert set(expect["lender_status_code"].values()) <= set(ls.CODES) | {None}, cid
        seen |= set(expect["lender_status_code"].values())
    assert seen - {None} == set(ls.CODES), f"codes with no golden case: {set(ls.CODES) - seen}"
