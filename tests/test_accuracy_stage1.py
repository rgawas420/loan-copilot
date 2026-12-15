"""ACCURACY_PROMPT.md Stage 1: the accuracy report's pure parts and the judge calibration (no model, no server)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


report = _load("accuracy_report")
calib = _load("judge_calibration")


def test_mask_hides_values_but_keeps_shape():
    assert report.mask("12-month") == "99-aaaaa"
    assert report.mask("₹4,50,000") == "₹9,99,999"
    assert report.mask("9paisa") == "9aaaaa"


def test_not_found_causes():
    has = lambda bank: bank == "HDFC Bank"          # noqa: E731  the index names HDFC only
    plan = lambda **k: {"retrieval": {"plan": {"question": "q", "banks": [], "products": [], "metrics": [], **k}}}  # noqa: E731
    assert report.not_found_cause(plan(banks=["HDFC Bank"]), has) == "retrieval_miss"
    assert report.not_found_cause(plan(banks=["State Bank of India"]), has) == "kb_lacks_lender"
    assert report.not_found_cause(plan(products=["Home Loan"]), has) == "general_question"
    assert report.not_found_cause(plan(followup=True), has) == "followup"
    assert report.not_found_cause(plan(), has) == "out_of_scope"
    assert report.not_found_cause({"retrieval": {}}, has) == "app_reply"


def test_replay_uses_the_stored_allowed_text_and_skips_old_case_drafts():
    draft = {"generation": {"correction": {"before": {"unsupported_figures": ["₹40 lakh"]}, "original": "Loan ₹40 lakh."}}}
    old_case = {**draft, "profile": {"x": 1}, "prompt": {"full": "--- HUMAN ---\nnothing"}}
    assert report.figure_replay(old_case) == "case"
    new = {**draft, "profile": {"x": 1}, "prompt": {"context": "ROI 9%", "allowed": "wants 40 lakh"}}
    assert report.figure_replay(new) == (["₹40 lakh"], [])


def test_calibration_sample_spreads_over_categories():
    results = [{"id": i, "category": c, "judge": {"verdict": "PASS"}} for i, c in enumerate("aaaaabbc")]
    picked = calib.sample(results, 4)
    assert {r["category"] for r in picked} == {"a", "b", "c"} and len(picked) == 4


def test_calibration_agreement():
    a = calib.agreement([("yes", "yes"), ("yes", "no"), ("partly", "yes"), ("no", "no"), ("", "yes")])
    assert a["graded"] == 4 and a["agree"] == 2 and a["agree_pct"] == 50.0
    assert a["judge_stricter"] == 1 and a["judge_softer"] == 1


def test_calibration_round_trip(tmp_path, monkeypatch):
    from openpyxl import load_workbook
    monkeypatch.setattr(calib, "OUT", tmp_path)
    results = [{"id": 1, "category": "policy", "question": "q1", "answer_text": "a1", "sources": ["S"],
                "expected_answer": "x", "judge": {"verdict": "PASS", "correctness": "correct"}},
               {"id": 2, "category": "case", "question": "q2", "answer_text": "a2", "sources": [],
                "reference_answer": "r", "judge": {"verdict": "FAIL", "correctness": "incorrect"}}]
    monkeypatch.setattr(calib, "_results", lambda run_id: results)
    path = calib.export(5, 30)
    wb = load_workbook(path)
    ws = wb.active
    sheet_text = " ".join(str(c.value or "") for row in ws.iter_rows() for c in row).lower()
    assert "pass" not in sheet_text and "fail" not in sheet_text          # the grader can't see the judge's verdict
    for row in ws.iter_rows(min_row=2):
        row[6].value, row[7].value = ("yes", "yes") if row[0].value == 1 else ("yes", "no")
    wb.save(path)
    s = calib.score(Path(path))
    assert s["correct"]["agree"] == 1 and s["correct"]["judge_stricter"] == 1 and s["grounded"]["agree"] == 2
    assert json.loads(path.with_suffix(".judge.json").read_text())["2"]["verdict"] == "FAIL"
