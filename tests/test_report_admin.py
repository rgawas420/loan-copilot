"""Report patterns, admin and evaluation (REPORT_PATTERNS_PROMPT.md, Stage 6): the admin API (list, sync, approve,
deactivate, roll back, history, preview, assumptions) for signed-in admins only; the blueprint recorded with the
answer; the structure score; the eval script's estimate and its refusal to spend without an OK. No model is called."""
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.rag import report_patterns as rp
from app.services import answer_log, db, report_assumptions as ra, report_blueprints as rb, report_eval
from tests.test_ai_security import _account
from tests.test_report_patterns import _mode, _profile, store  # noqa: F401  (store: autouse fixture)

BASE = "/api/admin/report-patterns"


@pytest.fixture
def admin():
    ra.init_db()
    with db.transaction() as c:
        c.execute("DELETE FROM report_assumptions")
        c.execute("DELETE FROM report_assumption_events")
    return _account("admin")[0]


def _routes():
    return [(m, p.replace("{bid}", "home_loan").replace("{family}", "lap").replace("{key}", "rate_pct"))
            for p, ops in app.openapi()["paths"].items() if p.startswith(BASE) for m in ops]


# ------------------------------------------------------------------ access
@pytest.mark.parametrize("role,code", [("user", 403), (None, 401)])
def test_only_a_signed_in_admin_reaches_the_screen(role, code):
    assert len(_routes()) >= 10
    client = _account(role)[0] if role else TestClient(app)
    for method, path in _routes():
        kw = {} if method in ("get", "delete") else {"json": {"version": 1, "value": 1}}
        assert getattr(client, method)(path, **kw).status_code == code, (method, path)
        assert getattr(TestClient(app), method)(path, headers={"x-admin-key": "test-admin-key"}, **kw).status_code == 401


# ------------------------------------------------------------------ approve, deactivate, roll back, history
def test_sync_approve_deactivate_and_history(admin):
    listed = admin.get(BASE).json()
    assert listed["mode"] == "off" and listed["budget_tokens"] == rp.BLOCK_TOKENS and not listed["file_error"]
    home = next(b for b in listed["blueprints"] if b["id"] == "home_loan")
    assert home["state"] == "not stored" and home["unsynced"] and home["source_cases"] > 0
    assert admin.post(f"{BASE}/sync").json()["added"]
    assert admin.post(f"{BASE}/sync").json()["added"] == []                       # nothing new the second time
    assert admin.post(f"{BASE}/home_loan/approve", json={"version": 1}).status_code == 200
    home = next(b for b in admin.get(BASE).json()["blueprints"] if b["id"] == "home_loan")
    assert home["state"] == "approved" and home["in_force"] == 1 and home["approved_by"].endswith("@example.com")
    assert rp.pick("Home Loan")["id"] == "home_loan"
    assert admin.post(f"{BASE}/home_loan/deactivate").status_code == 200
    assert rp.pick("Home Loan") is None
    events = [e["action"] for e in admin.get(f"{BASE}/home_loan").json()["history"]]
    assert events[:3] == ["withdrawn", "approved", "stored"]
    assert admin.post(f"{BASE}/home_loan/approve", json={"version": 9}).status_code == 404


def test_roll_back_to_an_earlier_version(tmp_path):
    import shutil
    import yaml
    shutil.copy(rb.FOLDER / "home_loan.yaml", tmp_path / "home_loan.yaml")
    rb.sync(folder=tmp_path)
    rb.approve("home_loan", 1, "a@example.com")
    spec = yaml.safe_load((tmp_path / "home_loan.yaml").read_text(encoding="utf-8"))
    spec["version"], spec["title"] = 2, "Home loan assessment report, revised"
    (tmp_path / "home_loan.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    rb.sync(folder=tmp_path)
    rb.approve("home_loan", 2, "a@example.com")
    assert rb.in_force("home_loan")["_version"] == 2
    rb.rollback("home_loan", 1, "b@example.com")
    assert rb.in_force("home_loan")["_version"] == 1
    assert [e["action"] for e in rb.history("home_loan")][-1] == "rolled back"
    with pytest.raises(ValueError):
        rb.rollback("home_loan", 1, "b@example.com")                              # already in force


# ------------------------------------------------------------------ preview
def test_preview_fills_a_draft_by_code_and_stores_nothing(admin):
    admin.post(f"{BASE}/sync")
    body = {"blueprint": "lap", "version": 1, "loan_type": "LAP", "notes": "BT of the existing LAP with top up",
            "fields": {"monthly_income": "₹1,50,000", "loan_amount": "₹60,00,000", "existing_emi": "₹20,000",
                       "property_value": "₹1,20,00,000", "existing_outstanding": "₹30,00,000", "not_a_field": "x"}}
    out = admin.post(f"{BASE}/preview", json=body).json()
    assert out["version"] == 1 and "REPORT BLUEPRINT" in out["guidance"] and "Property value needed" in out["figures"]
    assert out["tokens"] <= out["budget_tokens"] and out["eligibility_table"]
    assert admin.post(f"{BASE}/preview", json={**body, "version": None}).status_code == 404   # none in force
    assert admin.post(f"{BASE}/preview", json={**body, "version": 7}).status_code == 404            # not stored
    assert admin.post(f"{BASE}/preview", json={**body, "blueprint": "bt_topup"}).status_code == 400  # a module
    assert all(r["last_used"] is None for r in rb.listing()["blueprints"])          # a preview is not a use


# ------------------------------------------------------------------ assumptions
def test_assumptions_are_edited_and_reset_by_an_admin(admin):
    d = admin.get(f"{BASE}/assumptions").json()
    assert d["families"]["lap"]["rate_pct"]["source"] == ra.BUILT_IN
    assert admin.put(f"{BASE}/assumptions/lap/rate_pct", json={"value": 11.25}).json()["value"] == 11.25
    assert admin.put(f"{BASE}/assumptions/lap/rate_pct", json={"value": 99}).status_code == 400
    assert admin.put(f"{BASE}/assumptions/lap/ltv_grid", json={"value": [0.5, 0.6]}).status_code == 200
    assert ra.resolve("lap", "rate_pct") == (11.25, ra.ADMIN)
    assert admin.delete(f"{BASE}/assumptions/lap/rate_pct").status_code == 200
    assert ra.resolve("lap", "rate_pct")[1] == ra.BUILT_IN
    assert admin.delete(f"{BASE}/assumptions/nope/rate_pct").status_code == 404


# ------------------------------------------------------------------ the answer records its blueprint
def test_an_answer_with_a_blueprint_records_it(monkeypatch):
    rb.sync()
    rb.approve("home_loan", 1, "a@example.com")
    _mode(monkeypatch, "on")
    holder = {}
    token = rp.used.set(holder)
    try:
        assert rp.for_chat(_profile()) is not None
    finally:
        rp.used.reset(token)
    assert holder == {"report_pattern": "home_loan v1"}
    assert next(b for b in rb.listing()["blueprints"] if b["id"] == "home_loan")["last_used"]
    answer_log.init_db()
    monkeypatch.setattr(answer_log, "should_log", lambda uid, source: True)
    rid = answer_log.record({"id": 1}, "chat", "answer", "q", "a", report_pattern=holder["report_pattern"])
    with db.read() as c:
        assert c.execute("SELECT report_pattern FROM answer_log WHERE id=?", (rid,)).fetchone()[0] == "home_loan v1"
    plain = answer_log.record({"id": 1}, "chat", "answer", "q2", "a2")
    with db.read() as c:
        assert c.execute("SELECT report_pattern FROM answer_log WHERE id=?", (plain,)).fetchone()[0] == ""


def test_shadow_and_off_record_no_use(monkeypatch):
    rb.sync()
    rb.approve("home_loan", 1, "a@example.com")
    for m in ("off", "shadow"):
        _mode(monkeypatch, m)
        holder = {}
        token = rp.used.set(holder)
        try:
            rp.for_chat(_profile())
        finally:
            rp.used.reset(token)
        assert holder == {}
    assert next(b for b in rb.listing()["blueprints"] if b["id"] == "home_loan")["last_used"] is None


# ------------------------------------------------------------------ the structure score
GOOD = """### Case summary
**Indicative eligibility: about ₹50 lakh**
### What decides this case
- Income proof: the ITR settles it.
- Property title: the title chain settles it.
### Eligibility calculation
| Metric | Value |
|---|---:|
| EMI of the requested loan | ₹75,000 |
### Suitable lenders
| Lender | Status | Why this lender | Conditions to confirm |
|---|---|---|---|
### Documents required
- KYC: PAN
- Income: ITR
### Pune bankers and UM codes
| # | Banker |
### Sources and verification status
| Source | Used for | Status |"""


def test_the_structure_score_reads_the_layout_figures_and_points():
    rb.sync()
    rb.approve("home_loan", 1, "a@example.com")
    bp = rp.pick("Home Loan")
    filled = [rp.Filled("loan.foir_grid", "FOIR", "", "", value=0.4, rows=[("EMI of the requested loan", "₹75,000")])]
    bp = {**bp, "lender_table_columns": ["Lender", "Status", "Why this lender", "Conditions to confirm"]}
    good = report_eval.score(GOOD, bp, filled)
    assert good["parts"]["sections"] == 1.0 and good["parts"]["calculations"] == 1.0
    assert good["parts"]["lender_table"] == 1.0 and good["parts"]["decisive"] == 1.0 and good["missing_sections"] == []
    bad = report_eval.score("### Case summary\nIt depends.", bp, filled)
    assert bad["structure"] < 0.3 and "eligibility_calculation" not in bad["missing_sections"] and "calculation" in bad["missing_sections"]
    rows = [{"arm": "on", "score": good}, {"arm": "off", "score": bad}]
    s = report_eval.summary(rows)
    assert s["on"]["structure"] > s["off"]["structure"]


# ------------------------------------------------------------------ the eval script spends nothing without an OK
def test_the_eval_script_estimates_and_refuses_to_run_without_the_ok():
    from scripts import report_patterns_eval as ev
    e = ev.estimate(20)
    assert e["cases"] == 20
    if (ev.STORE / "redacted.jsonl").exists():
        p = subprocess.run([sys.executable, "scripts/report_patterns_eval.py", "--run"], capture_output=True, text=True,
                           cwd=str(ev.BASE_DIR), timeout=120)
        assert p.returncode == 2 and "needs --accept-cost" in p.stdout
