"""Stage 6 of the 21-point loan checklist: the admin "Checklist coverage" view and the fact template.
Fictitious sample lenders only (tests/fixtures/policies)."""
import csv
import io
from datetime import date

from fastapi.testclient import TestClient

from app.main import app
from app.rag import checklist as cl
from app.rag.policies import load_programs
from app.services import fact_programs, policy_facts


def test_coverage_has_every_program_and_checkpoint():
    data = cl.coverage(today=date(2026, 11, 23))
    assert [c["id"] for c in data["checkpoints"]] == list(range(1, 22))
    assert {p["program_id"] for p in data["programs"]} == {p.id for p in load_programs()}
    for p in data["programs"]:
        assert set(p["cells"].values()) <= {cl.COVERED, cl.MISSING}
        assert p["cells"][3] == cl.COVERED                      # the program is for its loan type
        assert p["covered"] == sum(v == cl.COVERED for v in p["cells"].values()) and p["applicable"] == len(p["cells"])
        for cp_id, labels in p["fields"].items():          # the fields behind a cell are listed for the admin
            assert labels and cp_id in p["cells"]


def test_a_covered_cell_means_a_rule_is_loaded_and_a_missing_one_means_rule_not_loaded(monkeypatch):
    """The coverage view and the partner's checklist (LOAN_CHECKLIST=on) say the same thing: a gap here is "rule not
    loaded" there."""
    from app.core.config import get_settings
    from tests.test_checklist_flow import walk
    from tests.test_workflow_routing import HL
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    data = {p["program_id"]: p for p in cl.coverage()["programs"]}
    cases = [dict(HL), walk("Home Loan", "Salaried")[0], walk("Home Loan", "Self-Employed Business")[0],
             walk("Personal Loan", "Salaried")[0], walk("Business Loan", "Self-Employed Business")[0]]
    for case, program in ((c, p) for c in cases for p in load_programs() if p.loan_type == c["loan_type"]):
        for r in cl.evaluate_checklist(case, program):
            cell = data[program.id]["cells"].get(r.id)
            if r.result == cl.RULE_NOT_LOADED:
                assert cell == cl.MISSING, (program.id, r.id)
            elif r.result in (cl.MET, cl.NOT_MET, cl.DEVIATION):
                assert cell == cl.COVERED, (program.id, r.id)


def test_checkpoints_that_do_not_apply_to_the_loan_type_are_blank():
    data = cl.coverage()
    for p in data["programs"]:
        if p["loan_type"] == "Home Loan":
            assert 20 not in p["cells"] and 21 not in p["cells"]          # personal-loan checkpoints
        if p["loan_type"] == "Personal Loan":
            assert 18 not in p["cells"] and 19 not in p["cells"]          # secured-loan checkpoints


def test_source_age_in_days():
    assert cl._age_days("2026-11-01", date(2026, 11, 23)) == 22
    assert cl._age_days("", date(2026, 11, 23)) is None and cl._age_days("not a date", date(2026, 11, 23)) is None


def test_the_csv_has_one_line_per_program():
    data = cl.coverage()
    rows = list(csv.reader(io.StringIO(cl.coverage_csv(data))))
    assert rows[0][:3] == ["Loan type", "Lender", "Program"] and rows[0][-1] == "21. Balance transfer (BT)"
    assert len(rows) == len(data["programs"]) + 1


def test_the_template_imports_and_every_example_is_read_into_a_rule(monkeypatch):
    text = policy_facts.template_csv()
    rows = list(csv.DictReader(io.StringIO(text)))
    assert {r["fact"] for r in rows} == set(policy_facts.TEMPLATE_EXAMPLES) == set(policy_facts.FACT_FORMATS)
    assert list(rows[0]) == list(policy_facts.TEMPLATE_COLUMNS)
    for r in rows:                               # each example value is one the fact reader accepts
        if r["fact"] == "cgtmse_ceiling":        # a scheme figure (business_figures.cgtmse_ceiling), never a rule
            assert r["lender"] == "CGTMSE" and r["source_type"] == "regulator" and r["source_url"]
            continue
        assert fact_programs._CHECKLIST[r["fact"]](r["value"]), (r["fact"], r["value"])


def test_the_admin_routes_need_an_admin():
    c = TestClient(app)
    assert c.get("/api/admin/rag/checklist-coverage").status_code in (401, 403)
    assert c.get("/api/admin/kb/facts/template").status_code in (401, 403)


def test_the_admin_routes_answer_for_an_admin(monkeypatch):
    from app.api import deps
    app.dependency_overrides[deps.admin_user] = lambda: {"id": 1, "email": "admin@example.com", "role": "admin"}
    try:
        c = TestClient(app)
        r = c.get("/api/admin/rag/checklist-coverage")
        assert r.status_code == 200 and r.json()["programs"]
        r = c.get("/api/admin/rag/checklist-coverage?format=csv")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert "checklist-coverage.csv" in r.headers["content-disposition"]
        r = c.get("/api/admin/kb/facts/template")
        assert r.status_code == 200 and "age_at_maturity" in r.text
    finally:
        app.dependency_overrides.pop(deps.admin_user, None)
