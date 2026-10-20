"""Document Chat golden cases (evals/doc_chat_golden.yaml): the financial engine's deterministic parts, with no AI
model: formula results worked out by hand, the facts read from a synthetic bank statement, policy-check statuses
and the mapping from the main Loan Assistant's statuses."""
import math
from pathlib import Path

import pytest
import yaml

from app.rag import doc_calc, doc_policy, formulas, statement
from app.rag.calculators import UNVERIFIED
from app.rag.doc_calc import Value
from app.rag.doc_policy import Check, Condition

GOLDEN = yaml.safe_load((Path(__file__).resolve().parent.parent / "evals" / "doc_chat_golden.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", GOLDEN["formulas"], ids=[c["id"] for c in GOLDEN["formulas"]])
def test_formula(case):
    f = formulas.get(case["formula"])
    assert f is not None, case["formula"]
    r = f.compute(dict(case["values"]))
    assert r.formula_id == case["formula"]
    if case["expected"] is None:
        assert r.value is None and r.status == UNVERIFIED, f"{case['id']}: {r.value}"
    else:
        assert r.value is not None and math.isclose(r.value, case["expected"], abs_tol=case["tolerance"]), \
            f"{case['id']}: expected {case['expected']}, got {r.value}"


def test_every_formula_in_the_library_has_a_golden_case_or_its_own_cases():
    golden = {c["formula"] for c in GOLDEN["formulas"]}
    for fid, f in formulas.FORMULAS.items():
        assert fid in golden or f.cases, fid


def test_statement_facts(monkeypatch):
    from tests.test_doc_calc import _statement
    monkeypatch.setattr(statement, "_model_labels", lambda *a, **k: None)
    a = statement.analyse(_statement().decode(), use_llm=False)
    facts = []
    doc_calc._statement_facts({"id": "f1", "name": "statement.txt"}, a,
                              lambda key, label, value, unit, period, source, status, f: facts.append((key, value, status)))
    by = {k: (v, s) for k, v, s in facts}
    want = GOLDEN["statement"]
    assert by["statement.opening_balance"][0] == want["opening_balance"]
    assert by["statement.closing_balance"][0] == want["closing_balance"]
    assert by["statement.credits_by_month"][0] == want["credits_by_month"]
    assert by["statement.debits_by_month"][0] == want["debits_by_month"]
    assert by["statement.salary_latest"][0] == want["salary_latest"] and "inferred" in by["statement.salary_latest"][1]
    emis = sorted(v for k, (v, s) in by.items() if k.startswith("statement.emi:"))
    assert emis == want["emis"] and all("inferred" in s for k, (v, s) in by.items() if k.startswith("statement.emi:"))
    assert by["statement.returns"][0] == want["returns"]
    foir = formulas.get("loan.foir").compute({"monthly_income": want["salary_latest"],
                                              "existing_emis": {str(i): e for i, e in enumerate(emis)}})
    assert math.isclose(foir.value, want["foir_from_statement"], abs_tol=1e-4)


_HOW = {"stated": "given by you", "inferred": "inferred (narration)", "ocr": "read from a scanned page (OCR): check the original"}


@pytest.mark.parametrize("case", GOLDEN["policy_checks"], ids=[c["id"] for c in GOLDEN["policy_checks"]])
def test_policy_status(case):
    checks = []
    for c in case["checks"]:
        label = doc_policy.PARAMS[c["param"]][0]
        cond = Condition(c["param"], label, c["threshold"], str(c["threshold"]), c.get("applies_to") or "", "f", "p.txt",
                         "Page 1", "quote")
        if c["customer"] is None:
            checks.append(Check(cond, None, "unknown"))
        else:
            v = Value(c["customer"], str(c["customer"]), "test", _HOW[c["how"]])
            checks.append(Check(cond, v, doc_policy._compare(cond, float(c["customer"]))))
    status, reason = doc_policy.overall(checks)
    assert status == case["expect"], f"{case['id']}: {status} ({reason})"


@pytest.mark.parametrize("rules_status,doc_status", list(GOLDEN["status_mapping"].items()))
def test_status_mapping(rules_status, doc_status):
    assert doc_policy.from_rules_engine(rules_status) == doc_status
