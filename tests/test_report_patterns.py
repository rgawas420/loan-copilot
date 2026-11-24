"""Report patterns in the New Chat customer-case answer (REPORT_PATTERNS_PROMPT.md, Stage 4): pick, fill, guidance,
the token budget, the flag (off / shadow / on) and the follow-up figures. No model is called."""
import re
from types import SimpleNamespace

import pytest

import app.rag.bankers as bankers_mod
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.core.config import get_settings
from app.rag import eligibility, live_check, profile as profiles, report_patterns as rp
from app.services import db, report_blueprints as rb
from tests.test_profile import AUG, FIELDS, PROFILE_Q, _match, _profile

ADMIN = "admin@example.com"
POST = {"sources": [], "unsupported_figures": [], "invalid_citations": [], "contact_mismatches": [], "not_found": False}
FIGURE = re.compile(r"₹|\brs\.?\s?\d|\d\s*%|\d+(?:\.\d+)?\s*(?:lakh|lac|crore|cr)\b", re.I)

# one made-up case per product blueprint (loan type, fields, what the partner wrote)
CASES = {
    "personal_loan": ("Personal Loan", {"employment": "Salaried", "monthly_income": "₹85,000", "loan_amount": "₹8,00,000",
                                        "existing_emi": "₹12,000", "cibil": "760"}),
    "business_loan": ("Business Loan", {"employment": "Self-Employed Business", "monthly_income": "₹2,00,000",
                                        "loan_amount": "₹30,00,000", "existing_emi": "None"}),
    "home_loan": ("Home Loan", dict(FIELDS, property_value="₹1,30,00,000")),
    "lap": ("LAP", {"employment": "Self-Employed Business", "monthly_income": "₹1,50,000", "loan_amount": "₹60,00,000",
                    "existing_emi": "₹20,000", "property_value": "₹1,20,00,000"}),
    "vehicle": ("New Car", {"employment": "Salaried", "monthly_income": "₹90,000", "loan_amount": "₹9,00,000",
                            "existing_emi": "None"}),
    "education_domestic": ("Education Loan", {"employment": "Salaried", "monthly_income": "₹70,000",
                                              "loan_amount": "₹12,00,000", "existing_emi": "None"}),
    "education_abroad": ("Education Loan", {"employment": "Salaried", "monthly_income": "₹1,20,000",
                                            "loan_amount": "₹40,00,000", "existing_emi": "None",
                                            "loan_purpose": "MS in Canada"}),
    "working_capital": ("Working Capital", {"employment": "Self-Employed Business", "monthly_income": "₹3,00,000",
                                            "loan_amount": "₹50,00,000", "existing_emi": "₹40,000"}),
}


@pytest.fixture(autouse=True)
def store(monkeypatch):
    rb.init_db()
    with db.transaction() as c:
        c.execute("DELETE FROM report_pattern_versions")
        c.execute("DELETE FROM report_pattern_events")
    monkeypatch.setattr(get_settings(), "loan_checklist", "off")
    rp._SHADOW_LOG.clear()
    return rb


def _approve_all():
    rb.sync()
    for row in rb.status():
        rb.approve(row["id"], row["version"], ADMIN)


def _mode(monkeypatch, m):
    monkeypatch.setattr(get_settings(), "report_patterns", m)


def _case(fam):
    lt, f = CASES[fam]
    f = dict(f, loan_type=lt)
    return f, profiles.compute(f)


def _text(fields):
    return " ".join(str(v) for v in fields.values())


# ------------------------------------------------------------------ pick
def test_nothing_is_picked_until_an_admin_approves_it():
    rb.sync()
    assert rp.pick("Home Loan") is None
    _approve_all()
    assert rp.pick("Home Loan")["id"] == "home_loan"
    rb.withdraw("home_loan", ADMIN)
    assert rp.pick("Home Loan") is None


def test_each_loan_type_finds_its_family():
    _approve_all()
    assert rp.pick("LRD")["id"] == "lap"
    assert rp.pick("Used Car")["id"] == rp.pick("Car Loan")["id"] == "vehicle"
    assert rp.pick("Education Loan", text="B.Tech in Pune")["id"] == "education_domestic"
    assert rp.pick("Education Loan", text="MS in Canada, I-20 received")["id"] == "education_abroad"
    assert rp.pick("Gold Loan") is None and rp.pick("") is None


# ------------------------------------------------------------------ fill
@pytest.mark.parametrize("fam", sorted(CASES))
def test_every_family_fills_from_the_formula_code(fam):
    _approve_all()
    fields, calc = _case(fam)
    bp = rp.pick(fields["loan_type"], text=_text(fields))
    assert bp["id"] == fam
    filled = rp.fill(bp, fields, calc)
    assert filled, fam
    assert all(f.status for f in filled)
    for f in filled:
        if f.known:
            assert f.rows
        else:
            assert f.needs and not f.rows
    grid = [f for f in filled if f.known and f.id == "loan.foir_grid"]
    assert not grid or "limits" in grid[0].assumed                       # the FOIR limits are always an assumption
    assert not rp.IN_ELIGIBILITY_TABLE & {f.id for f in filled}          # never a second copy of the app's table


def test_the_report_uses_the_same_rate_and_tenure_as_the_eligibility_table():
    _approve_all()
    fields, calc = _case("personal_loan")
    filled = {f.id: f for f in rp.fill(rp.pick("Personal Loan"), fields, calc)}
    want = eligibility.emi(8_00_000, calc["roi"], calc["years"])
    rows = dict(filled["loan.foir_grid"].rows)
    assert rows["EMI of the requested loan"] == calc_rupees(want)
    assert calc_rupees(want) in calc["table"]                             # the same EMI as the eligibility table
    assert calc["foir"] in rp.inputs("personal_loan", fields, calc).values["limits"]     # the app's own FOIR is a row
    line = "\n".join(rp.assumed_inputs(list(filled.values())))
    assert "app eligibility table default" in line and "not confirmed by an admin" in line   # labelled once each
    assert line.count("FOIR limits") == 1


def calc_rupees(x):
    from app.rag.calculators import rupees
    return rupees(x)


def test_a_missing_input_stays_unknown_and_says_what_settles_it():
    _approve_all()
    fields = {"loan_type": "Personal Loan", "employment": "Salaried", "loan_amount": "₹5,00,000"}   # no income
    filled = {f.id: f for f in rp.fill(rp.pick("Personal Loan"), fields, profiles.compute(fields))}
    grid = filled["loan.foir_grid"]
    assert not grid.known and "net monthly income" in grid.needs
    assert "unknown (needs net monthly income" in grid.text()
    assert "loan.bt_savings" not in filled                    # applies only "when" a transfer: left out, not unknown


def test_the_lowest_of_rule_uses_the_apps_own_limits():
    _approve_all()
    fields, calc = _case("lap")
    caps = rp.inputs("lap", fields, calc).values["caps"]
    assert caps["Income limit (FOIR)"] == calc["max_loan"]
    assert caps["Collateral limit (LTV)"] == pytest.approx(1_20_00_000 * max(rp.inputs("lap", fields, calc).values["ltvs"]))


# ------------------------------------------------------------------ modules
def test_modules_come_from_case_rules_and_what_the_partner_wrote():
    _approve_all()
    base = {"loan_type": "Personal Loan", "monthly_income": "₹80,000"}
    ids = lambda case, text="": [m["id"] for m in rp.modules_for("personal_loan", case, text)]
    assert "card_utilisation" in ids(dict(base, card_dues="₹90,000"))
    assert "adverse_credit" in ids(base, "One 30 DPD in March on a card")
    assert "adverse_credit" not in ids(base, "No bounces, no DPD.\nDPD history: nil")
    assert "bt_topup" in ids(base, "BT of existing PL with top up")
    assert "property_legal" not in ids(base, "gaothan property")              # not a personal-loan module
    assert len(ids(dict(base, card_dues="1 lakh", age="58"), "BT with top up, 30 DPD, co-applicant wife")) <= rp.MAX_MODULES


# ------------------------------------------------------------------ guidance
ISSUES = ("BT of existing loan with top up, card dues 90k, one 30 DPD, co-applicant wife",
          {"card_dues": "₹90,000", "card_limit": "₹1,50,000", "existing_outstanding": "₹4,00,000"})


@pytest.mark.parametrize("fam", sorted(CASES))
def test_the_guidance_holds_no_figure_and_keeps_the_layout(fam):
    _approve_all()
    fields, calc = _case(fam)
    fields.update(ISSUES[1])
    for budget in (10 ** 6, rp.BLOCK_TOKENS):
        rep = rp.build(fields["loan_type"], fields, calc, text=_text(fields) + " " + ISSUES[0], budget=budget)
        assert not FIGURE.search(rep.rules), FIGURE.search(rep.rules)
        assert "### What decides this case" in rep.rules and "Customer Profile table" in rep.rules
        assert "calculate nothing yourself" in rep.rules
        assert rep.section[0] == rp.SECTION_TITLE
        assert rep.tokens <= budget or set(rp.TRIM_ORDER) - {"module"} <= set(rep.dropped)    # trimmed all it may


def test_the_budget_trims_in_order_and_never_the_figures():
    _approve_all()
    fields, calc = _case("personal_loan")
    fields.update(ISSUES[1])
    text = _text(fields) + " " + ISSUES[0]
    full = rp.build("Personal Loan", fields, calc, text=text, budget=10 ** 6)
    assert "Exemplars" in full.rules and len(full.modules) == rp.MAX_MODULES and not full.dropped
    tight = rp.build("Personal Loan", fields, calc, text=text, budget=full.tokens - 1)
    assert tight.dropped == ["exemplars"] and "Exemplars" not in tight.rules
    least = rp.build("Personal Loan", fields, calc, text=text, budget=1)
    assert least.dropped[-1] == "module" and len(least.modules) < len(full.modules)
    known = [f.text() for f in full.filled if f.known]
    assert known and all(k in least.section[1] for k in known)          # figures are never trimmed


def test_with_the_checklist_on_the_open_checkpoints_replace_the_blueprints_points():
    _approve_all()
    fields, calc = _case("home_loan")
    rep = rp.build("Home Loan", fields, calc, open_points=["Property title: share the title chain"])
    assert "Property title: share the title chain" in rep.rules and "add no point of your own" in rep.rules
    assert rp.pick("Home Loan")["decisive_points"][0] not in rep.rules
    none_open = rp.build("Home Loan", fields, calc, open_points=[])
    assert "no open checkpoint" in none_open.rules


def test_the_planning_tat_is_labelled_as_no_lender_sla():
    _approve_all()
    fields, calc = _case("personal_loan")
    assert "not a lender SLA" in rp.build("Personal Loan", fields, calc).section[1]


# ------------------------------------------------------------------ the answer path and the flag
def _kb(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(retrieval, "bank_keyword_hits", lambda q, k, banks: [])
    monkeypatch.setattr(retrieval, "raw_hits", lambda q, k: [])
    monkeypatch.setattr(live_check, "enabled", lambda: False)
    monkeypatch.setattr(bankers_mod, "find", lambda *a, **k: _match([
        (AUG, "Lender Name: Axis Bank | Type of Loan: Home Loan | City*: Pune | Bank/ NBFC RM Name: Test RM | "
              "Bank/ NBFC RM Contact No: 8983240885")]))


def _prep(monkeypatch, p=None):
    _kb(monkeypatch)
    return chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=p or _profile())


def _prompt(prep):
    return [m.content for m in prep.messages]


def test_off_and_shadow_send_exactly_todays_prompt(monkeypatch):
    _approve_all()
    _mode(monkeypatch, "off")
    off = _prep(monkeypatch)
    _mode(monkeypatch, "shadow")
    shadow = _prep(monkeypatch)
    assert _prompt(off) == _prompt(shadow)
    assert off.report is None and shadow.report is None
    assert "report_pattern" not in off.trace("", POST,
                                             None, {})
    logged = rp._SHADOW_LOG[-1]
    assert logged["blueprint"] == "home_loan" and logged["version"] == 1 and logged["tokens"] > 0
    flat = str(rp._SHADOW_LOG)
    assert "1,45,000" not in flat and "Pune" not in flat and "845" not in flat           # ids and sizes only


def test_on_adds_the_guidance_and_the_figures_under_todays_layout(monkeypatch):
    _approve_all()
    _mode(monkeypatch, "off")
    before = _prompt(_prep(monkeypatch))
    _mode(monkeypatch, "on")
    prep = _prep(monkeypatch)
    system, human = _prompt(prep)[0], _prompt(prep)[-1]
    assert "REPORT BLUEPRINT" in system and "### Case summary" in system                 # today's layout still there
    assert system.index("### Case summary") < system.index("REPORT BLUEPRINT")             # under the fixed rules
    assert rp.SECTION_TITLE in human and "FOIR at assumed limits" in human
    assert before != _prompt(prep)
    t = prep.trace("", POST, None, {})
    assert t["report_pattern"]["blueprint"] == "home_loan" and t["report_pattern"]["version"] == 1
    assert t["report_pattern"]["digest"]
    # the figure check accepts the filled figures: they are part of the app's sections
    shown = [v for f in prep.report.filled if f.known for _, v in f.rows]
    assert shown and all(v in prep.extra_text for v in shown)


def test_on_without_an_approved_blueprint_is_todays_answer(monkeypatch):
    rb.sync()                                                              # stored, not approved
    _mode(monkeypatch, "off")
    off = _prompt(_prep(monkeypatch))
    _mode(monkeypatch, "on")
    assert _prompt(_prep(monkeypatch)) == off


def test_what_if_and_why_not_keep_todays_layout(monkeypatch):
    _approve_all()
    _mode(monkeypatch, "on")
    p = _profile()
    p.hypothetical, p.scenario = True, "income 2 lakh"
    assert rp.for_chat(p) is None
    p = _profile()
    p.explain = ["Axis Bank"]
    assert rp.for_chat(p) is None


def test_the_allowlist_decides_who_gets_the_blueprints(monkeypatch):
    _approve_all()
    _mode(monkeypatch, "on")
    admin, partner = {"email": "Boss@Example.com", "role": "admin"}, {"email": "p@example.com", "role": "user"}
    monkeypatch.setattr(get_settings(), "report_patterns_only", "")
    assert rp.allowed(partner) and rp.allowed(None)                   # empty: everyone
    monkeypatch.setattr(get_settings(), "report_patterns_only", "admins")
    assert rp.allowed(admin) and not rp.allowed(partner) and not rp.allowed(None)
    monkeypatch.setattr(get_settings(), "report_patterns_only", "boss@example.com, other@example.com")
    assert rp.allowed(admin) and not rp.allowed(partner)
    for user, sent in ((admin, True), (partner, False)):
        holder = {"allow": rp.allowed(user)}
        token = rp.used.set(holder)
        try:
            rep = rp.for_chat(_profile())
        finally:
            rp.used.reset(token)
        assert (rep is not None) is sent
        assert ("report_pattern" in holder) is sent
    assert rp._SHADOW_LOG and rp._SHADOW_LOG[-1]["blueprint"] == "home_loan"   # the partner's case, logged as shadow
    assert rp.for_chat(_profile()) is None                            # no holder (another entry point): not allowed


def test_a_failure_never_breaks_the_answer(monkeypatch):
    _approve_all()
    _mode(monkeypatch, "on")
    monkeypatch.setattr(rp, "build", lambda *a, **k: 1 / 0)
    assert rp.for_chat(_profile()) is None


def test_a_follow_up_gets_the_same_figures_as_the_report(monkeypatch):
    _approve_all()
    _mode(monkeypatch, "on")
    fields = dict(FIELDS)
    rep = rp.build("Home Loan", fields, profiles.compute(fields), text=PROFILE_Q)
    memory = SimpleNamespace(case=SimpleNamespace(facts=fields, original_question=PROFILE_Q))
    title, body = rp.followup_section(memory)
    assert title.startswith(rp.SECTION_TITLE)
    for f in rep.filled:
        if f.known:
            assert f.text() in body
    _mode(monkeypatch, "shadow")
    assert rp.followup_section(memory) is None
