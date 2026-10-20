"""Document Chat golden cases (evals/doc_chat_golden.yaml): the financial engine's deterministic parts, with no AI
model: formula results worked out by hand, the facts read from a synthetic bank statement, policy-check statuses
and the mapping from the main Loan Assistant's statuses."""
import math
from pathlib import Path

import pytest
import yaml

from app.rag import doc_calc, doc_policy, formulas, gst, statement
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


_HOW = {"stated": "given by you", "inferred": "inferred (narration)", "ocr": "read from a scanned page (OCR): check the original",
        "gst_year": "computed from the returns",
        "gst_part_year": "inferred (part-year: 4 of 12 months; months with no return are not counted)"}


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


_MONTHS = ["April", "May", "June", "July", "August", "September", "October", "November", "December", "January",
           "February", "March"]


def _gst_reading(fl: dict):
    rets = list(fl.get("returns") or [])
    if fl.get("full_year"):
        y = fl["full_year"]
        rets += [{"form": "GSTR-3B", "period": f"{m} {y['fy_start'] + (i >= 9)}",
                  "values": {"taxable_value": y["taxable_value"]}} for i, m in enumerate(_MONTHS)]
    entries = [{"form": r["form"], "gstin": "27ABCDE1234F1Z5", "period": r["period"], "financial_year": None,
                "where": f"Page {i}", "values": dict(r["values"])} for i, r in enumerate(rets, 1)]
    hidden = set(fl.get("not_in_document") or [])
    text = "".join(f"{e['where']}\nForm {e['form']} GSTIN 27ABCDE1234F1Z5 {e['period']}\n"
                   + " ".join(x for v in e["values"].values() for x in str(v).split(" + ") if x not in hidden) + "\n"
                   for e in entries)
    return gst.read_text(text, fl["name"], set(),
                         read=lambda t: {"entries": [dict(e, values=dict(e["values"])) for e in entries]})


@pytest.mark.parametrize("case", GOLDEN["gst"], ids=[c["id"] for c in GOLDEN["gst"]])
def test_gst(case):
    from types import SimpleNamespace
    returns, notes = gst.combine([_gst_reading(f) for f in case["files"]])
    fin = (SimpleNamespace(years=[SimpleNamespace(label=k, values={"revenue": float(v)}) for k, v in case["books"].items()])
           if case.get("books") else None)
    a = gst.analyse(returns, notes, fin, None)
    exp = case["expect"]
    years = {y.fy: y for y in a.years}
    for fy, want in (exp.get("years") or {}).items():
        y = years[fy]
        got = {"total": y.total, "taxable": y.taxable, "months": len(y.months), "missing": len(y.missing),
               "average": y.average, "complete": y.complete}
        for k, v in want.items():
            ok = got[k] == v if isinstance(v, bool) else got[k] == pytest.approx(v)
            assert ok, f"{case['id']}: {fy} {k} = {got[k]}, expected {v}"
    assert sorted(r.period.label for r in a.rows if r.excluded) == sorted(exp.get("excluded") or []), case["id"]
    blocks = dict(a.blocks)
    for name, key in (("GSTR-1 VS GSTR-3B", "gstr1_vs_3b"), ("ITC: GSTR-3B VS GSTR-2B", "itc_vs_2b"),
                      ("GST VS PROFIT AND LOSS", "books")):
        for period, row in (exp.get(key) or {}).items():
            line = next((ln for ln in blocks.get(name, "").splitlines() if ln.startswith(f"| {period} |")), "")
            assert row in line, f"{case['id']}: {name} {period}: {line!r}"
    for ref, state in (exp.get("states") or {}).items():
        form, period, key = ref.split(" ")
        r = next(x for x in returns if x.form == form and x.period.key == period)
        assert r.state(key) == state, f"{case['id']}: {ref} is {r.state(key)}"
