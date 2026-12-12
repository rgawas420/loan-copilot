"""The natural customer-case answer (NATURAL_ANSWERS_PROMPT.md stage 3): with NATURAL_ANSWERS=on the case answer uses the
advisor-style layout, the bank comparison and report patterns follow it, amounts in sentences are rounded by code, and
the tables follow-ups read back are kept; with it off, every prompt is byte-for-byte as before."""
import pytest

import app.rag.bankers as bankers_mod
import app.rag.chat as chat
from app.core.config import get_settings
from app.intelligence import bank_recommend
from app.rag import followup, profile, report_patterns as rp
from app.rag.equipment import EQUIPMENT_RULES
from app.services import db, report_blueprints as rb
from tests.test_profile import AUG, FIELDS, PROFILE_Q, _match, _profile
from tests.test_report_patterns import _approve_all, _case
from tests.test_validator import kb  # noqa: F401  (fixture: the knowledge base stand-ins)


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "on")


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "off")


class _Bank:
    compact = False


def _with(**kw):
    p = _profile()
    for k, v in kw.items():
        setattr(p, k, v)
    return p


@pytest.fixture
def ce(monkeypatch):
    """A construction-equipment case (Profile.equipment is worked out from the fields; set it for the test)."""
    monkeypatch.setattr(profile.Profile, "equipment", property(lambda self: True))


# ------------------------------------------------------------------ which rules
def test_off_every_layout_is_exactly_as_before(off):
    assert profile.rules_for(_profile()) == profile.PROFILE_RULES
    assert profile.rules_for(_with(bank=_Bank())) == profile.PROFILE_RULES + bank_recommend.BANK_RULES


def test_off_the_ce_report_is_as_before(off, ce):
    assert profile.rules_for(_profile()) == EQUIPMENT_RULES


def test_on_the_case_uses_the_natural_layout(on):
    assert profile.rules_for(_profile()) == profile.NATURAL_PROFILE_RULES
    assert profile.rules_for(_with(bank=_Bank())) == profile.NATURAL_PROFILE_RULES + bank_recommend.NATURAL_BANK_RULES


def test_on_the_ce_report_keeps_its_sections_and_gets_the_wording(on, ce):
    assert profile.rules_for(_profile()) == EQUIPMENT_RULES + profile.NATURAL_WORDING


def test_the_natural_prompt_is_no_bigger_than_ten_percent_more():
    assert len(profile.NATURAL_PROFILE_RULES) <= 1.10 * len(profile.PROFILE_RULES)
    assert (len(profile.NATURAL_PROFILE_RULES + bank_recommend.NATURAL_BANK_RULES)
            <= 1.10 * len(profile.PROFILE_RULES + bank_recommend.BANK_RULES))


@pytest.mark.parametrize("must", [
    "the CUSTOMER PROFILE TABLE exactly", "\"**Customer Profile**\"", "the BANKERS TABLE exactly",
    "the ELIGIBILITY CALCULATION TABLE exactly", "the CASE CHECKS\n   bullets exactly", "at most two questions",
    "calculate nothing", "never say approval is guaranteed", "A missing policy is never a rejection",
    "never say that a person, an RM or a lender checked, confirmed or approved anything", "PLAIN FIGURES",
    "DETAIL STATES", "HYPOTHETICAL SCENARIO", "ALREADY SHOWN", "WHY <LENDER>", "\"bankers\"\n    stays",
])
def test_the_natural_prompt_keeps_every_accuracy_and_table_rule(must):
    assert must in profile.NATURAL_PROFILE_RULES


def test_the_natural_bank_rules_keep_the_comparison_exact_and_the_score_a_ranking():
    r = bank_recommend.NATURAL_BANK_RULES
    assert "the LENDER COMPARISON TABLE exactly" in r and "never add, drop, reorder or change a row or a cell" in r
    assert "never an approval" in r and "RECOMMENDATION lines exactly" in r and "LENDER DOCUMENTS lines exactly" in r


# ------------------------------------------------------------------ plain figures
def test_plain_figures_round_by_code_and_say_the_gap():
    f = dict(FIELDS, monthly_income="₹60,000", loan_amount="₹60,00,000")
    c = profile.compute(f)
    lines = profile.plain_figures(c)
    assert lines[0] == f"Indicative maximum loan: about {profile.lakh(c['max_loan'])}"
    assert lines[-1] == f"The indicative maximum is about {profile.lakh(60_00_000 - c['max_loan'])} below the requested amount"


def test_plain_figures_say_when_the_loan_fits_and_when_emis_were_not_deducted():
    c = profile.compute(dict(FIELDS, loan_amount="₹20,00,000"))
    assert profile.plain_figures(c)[-1].startswith("The requested loan is within the indicative maximum, with about ₹")
    c = profile.compute({k: v for k, v in FIELDS.items() if k != "existing_emi"})
    assert "(before existing EMIs, which were not deducted)" in profile.plain_figures(c)[0]
    assert profile.plain_figures(profile.compute({"loan_type": "Home Loan"})) == []


def test_plain_figures_reach_the_answer_only_when_on(on, monkeypatch):
    assert any(t.startswith("PLAIN FIGURES") for t, _ in _profile().sections())
    monkeypatch.setattr(get_settings(), "natural_answers", "off")
    assert not any(t.startswith("PLAIN FIGURES") for t, _ in _profile().sections())


# ------------------------------------------------------------------ report patterns
@pytest.fixture
def blueprints():
    rb.init_db()
    with db.transaction() as c:
        c.execute("DELETE FROM report_pattern_versions")
        c.execute("DELETE FROM report_pattern_events")
    _approve_all()


def test_report_guidance_follows_the_natural_layout(on, blueprints):
    fields, calc = _case("home_loan")
    rules = rp.build(fields["loan_type"], fields, calc, budget=10 ** 6).rules
    assert "Keep the seven sections" not in rules and "### Case summary" not in rules
    assert "Keep the layout above" in rules and "two-question limit" in rules
    assert "Opening (in the opening paragraph):" in rules
    assert "### What could hold it up" in rules or "### Lenders to approach" in rules


def test_off_report_guidance_is_as_before(off, blueprints):
    rules = rp.build("Home Loan", dict(FIELDS), profile.compute(FIELDS), budget=10 ** 6).rules
    assert "Keep the seven sections" in rules and "Opening (in Case summary):" in rules


# ------------------------------------------------------------------ what follow-ups read back
def _natural_answer(prep):
    sec = dict(prep.profile.sections(prep.bankers))
    table = next(v for k, v in sec.items() if k.startswith("CUSTOMER PROFILE TABLE"))
    bankers = next(v for k, v in sec.items() if k.startswith("BANKERS TABLE"))
    return ("The customer needs a home loan of ₹98 lakh in Pune, and the result is **about ₹90 lakh**. I would start "
            "with Axis Bank.\n\n**Customer Profile**\n\n" + table + "\n\n### Lenders to approach\nAxis Bank is worth "
            "exploring.\n\n### Pune bankers and UM codes\n\n" + bankers + "\n\n### Next step\nCall the Axis RM.")


def _prep(monkeypatch):
    monkeypatch.setattr(bankers_mod, "find", lambda *a, **k: _match([
        (AUG, "Lender Name: Axis Bank | Type of Loan: Home Loan | City*: Pune | Bank/ NBFC RM Name: Ajit | "
              "Bank/ NBFC RM Contact No: 8983240885")]))
    return chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=_profile())


def test_follow_ups_read_the_natural_answer(on, kb, monkeypatch):
    answer = _natural_answer(_prep(monkeypatch))
    fields, _ = followup.read_table(answer)
    assert fields["loan_type"] == "Home Loan" and fields["existing_emi"] == "None"
    assert followup.read_lenders(answer)[0] == ["Axis Bank"]


def test_a_natural_answer_that_drops_the_tables_gets_them_back(on, kb, monkeypatch):
    prep = _prep(monkeypatch)
    out = prep.anchored("I would start with Axis Bank; the result is **about ₹90 lakh**.", {})
    assert followup.read_table(out)[0]["loan_type"] == "Home Loan"
    assert followup.read_lenders(out)[0] == ["Axis Bank"]


def test_off_without_an_admin_rule_nothing_is_added(off, kb, monkeypatch):
    prep = _prep(monkeypatch)
    assert prep.anchored("Short answer.", {}) == "Short answer."
