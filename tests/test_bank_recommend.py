"""Bank recommendation in New Chat (app/intelligence/bank_recommend.py, Stage 4): the recommendation written by code,
the follow-up readings (show all, type filter, lowest rate), the answer's blocks and rules, the stored record, the
score check, the admin trace and the questionnaire result. BANK_COMPARE off: the answer, records and results are as
before."""
from datetime import date

import pytest

import app.rag.bankers as bankers_mod
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.core.config import get_settings
from app.intelligence import bank_compare, bank_recommend as br, context, fit_score as fs, validator
from app.intelligence.bands import CONDITIONAL, ELIGIBLE, NOT_ELIGIBLE, NOT_VERIFIED
from app.rag import lender_eligibility as le, policies, profile as profiles
from app.rag.policies import Program
from app.services import recommendations
from tests.test_chat_stream import DOCS
from tests.test_profile import AUG, PROFILE_Q, _match, _profile

TODAY = date.today()
FIELDS = {"loan_type": "Home Loan", "employment": "Salaried", "monthly_income": "₹1,20,000", "loan_amount": "₹45 lakh",
          "cibil": "770", "age": "36", "existing_emi": "None", "agreement_value": "₹62 lakh", "property_location": "Pune"}
SAID = "no current overdue, never settled"


def P(id_, lender, **kw):
    base = dict(id=id_, lender=lender, name="HL", loan_type="Home Loan", profiles=["Salaried"], min_cibil=700,
                no_overdue=True, no_settled=True, foir=0.5, roi=9, tenure_years=20, max_ltv=0.8,
                policy_last_verified=TODAY)
    return Program(**{**base, **kw})


PROGRAMS = [P("a", "Alpha Finance"), P("b", "Beta Bank", min_cibil=790, cibil_deviation_floor=750),
            P("c", "Gamma Housing", min_cibil=800)]


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_engine", "on")
    monkeypatch.setattr(get_settings(), "bank_compare", "on")


@pytest.fixture
def programs(monkeypatch):
    monkeypatch.setattr(policies, "programs_for", lambda lt: list(PROGRAMS) if lt == "Home Loan" else [])
    monkeypatch.setattr(le, "programs_for", lambda lt: list(PROGRAMS) if lt == "Home Loan" else [])
    from app.services import policy_facts
    monkeypatch.setattr(policy_facts, "lenders_for", lambda p: [])
    from app.intelligence import preference
    monkeypatch.setattr(preference, "confirmed_types", lambda: {"alphafinance": "NBFC", "betabank": "Private Bank"})
    monkeypatch.setattr(le, "_key", lambda n: n.lower().replace(" ", ""))
    monkeypatch.setattr(preference, "_key", lambda n: n.lower().replace(" ", ""))


def _advice(question=SAID, rm=("Alpha Finance", "Delta Bank"), **kw):
    return br.build("Home Loan", FIELDS, question, list(rm), [], "Pune", **kw)


# ------------------------------------------------------------------ the recommendation, written by code
def test_approach_first_and_alternatives(on, programs):
    a = _advice()
    assert [r.lender for r in a.comparison.rows] == ["Alpha Finance", "Beta Bank", "Gamma Housing", "Delta Bank"]
    first, alts, disclaimer = a.recommendation.splitlines()
    assert first == "**Approach first: Alpha Finance** (Bank Fit Score 100/100, Eligible)."
    assert alts == "**Alternatives:** Beta Bank (79/100, Conditional)."
    assert disclaimer == br.DISCLAIMER
    assert "Gamma Housing" not in a.recommendation                    # ruled out by its rules: never recommended


def test_only_one_lender_scored_says_so_and_names_rm_lenders(on, programs, monkeypatch):
    monkeypatch.setattr(policies, "programs_for", lambda lt: [PROGRAMS[0]])
    monkeypatch.setattr(le, "programs_for", lambda lt: [PROGRAMS[0]])
    a = _advice()
    assert "Only 1 lender could be scored" in a.recommendation
    assert "Lenders with RMs in Pune whose rules are not loaded: Delta Bank" in a.recommendation


def test_nothing_to_recommend(on, programs):
    a = _advice(question="", rm=("Delta Bank",)) if False else br.build(
        "Home Loan", {**FIELDS, "cibil": "650"}, SAID, ["Delta Bank"], [], "Pune")
    assert a.recommendation.startswith("**No lender can be recommended on the rules loaded in the app**")
    assert "3 fail a loaded rule" in a.recommendation and "Delta Bank" in a.recommendation


# ------------------------------------------------------------------ follow-ups read from the words
@pytest.mark.parametrize("text, types", [
    ("only NBFCs please", ("NBFC",)), ("PSU banks only", ("Public Bank",)), ("show only private banks", ("Private Bank",)),
    ("customer works at a PSU, salary 1.2 lakh", ()), ("private limited company, needs LAP", ()),
    ("HFC only", ("HFC",)), ("only small finance banks", ("Small Finance Bank",))])
def test_type_filter(text, types):
    assert br.type_filter(text) == types


def test_type_filter_keeps_only_confirmed_types(on, programs):
    a = _advice("only NBFCs, " + SAID)
    assert [r.lender for r in a.comparison.rows] == ["Alpha Finance"]
    assert "lenders without a confirmed type are left out" in a.notes[0]


def test_show_all_and_compare_named_and_exclude(on, programs):
    assert _advice().top == br.TOP and _advice("show all lenders; " + SAID).top == br.ALL
    named = _advice(named=["Beta Bank", "Zeta Finance"])
    assert [r.lender for r in named.comparison.rows] == ["Beta Bank", "Zeta Finance"]   # asked-about, even unknown
    assert "Alpha Finance" not in [r.lender for r in _advice(exclude=["Alpha Finance"]).comparison.rows]


def test_lowest_rate_first(on, programs, monkeypatch):
    rates = {"Alpha Finance": 9.5, "Beta Bank": 8.4, "Gamma Housing": None}
    orig = bank_compare._from_program

    def fake(col, p, amount):
        if col == "rate" and p is not None:
            v = rates[p.lender]
            return bank_compare.Cell(f"{v}%", bank_compare.RULE) if v else None
        return orig(col, p, amount)
    monkeypatch.setattr(bank_compare, "_from_program", fake)
    a = _advice("lowest rate first; " + SAID)
    assert [r.lender for r in a.comparison.rows][:2] == ["Beta Bank", "Alpha Finance"] and a.order == "rate"
    assert a.comparison.rows[0].rank == 2                              # the # column stays the fit rank
    assert "Ordered by the lowest rate" in a.notes[-1]


# ------------------------------------------------------------------ the answer's blocks and rules
def test_off_the_answer_rules_and_blocks_are_unchanged():
    p = _profile()
    assert profiles.rules_for(p) == profiles.PROFILE_RULES and p._bank_sections() == []


def test_on_blocks_and_rules(on, programs):
    p = _profile()
    p.fields = dict(FIELDS)
    p.bank = _advice()
    names = [n for n, _ in p.sections(None)]
    assert names[0].startswith("RECOMMENDATION") or any(n.startswith("RECOMMENDATION") for n in names)
    for block in ("LENDER COMPARISON TABLE", "COMPARISON NOTE", "WHY LINES"):
        assert any(n.startswith(block) for n in names)
    table = dict(p.sections(None))[next(n for n in names if n.startswith("LENDER COMPARISON TABLE"))]
    assert table.splitlines()[2].startswith("| 1 | Alpha Finance (NBFC) | Eligible, 100/100 |")
    rules = profiles.rules_for(p)
    assert rules.startswith(profiles.PROFILE_RULES) and "**Lender comparison**" in rules
    assert "### Suitable lenders" in rules                              # the heading the layout checks expect stays


def test_why_lender_adds_its_score_and_place(on, programs):
    p = _profile()
    p.fields, p.explain, p.bank = dict(FIELDS), ["Beta Bank"], _advice()
    text = p.why(None)
    assert "Beta Bank is #2 of 4 compared lenders: Conditional, Bank Fit Score 79/100" in text


# ------------------------------------------------------------------ record, score check, trace, questionnaire
def test_record_round_trip_and_old_records_unchanged(on, programs):
    common = dict(relation="new_profile", question="q", loan_type="Home Loan", city="Pune", profile={}, shown=[],
                  seen=[], evaluations=[], sources=[], state="")
    old = recommendations.save(7, "conv-bank", **common)
    new = recommendations.save(7, "conv-bank", **common, scores=_advice().record())
    assert "scores" not in recommendations.get(old, 7)
    rec = recommendations.get(new, 7)["scores"]
    assert rec["rows"][0]["lender"] == "Alpha Finance" and rec["rows"][0]["score"].startswith("100/100")
    assert rec["recommendation"].startswith("**Approach first: Alpha Finance**")


def test_score_check():
    scores = {"Alpha Finance": 100, "Beta Bank": 79, "Delta Bank": None}
    ok = "| 1 | Alpha Finance | Eligible, 100/100 |\n| 2 | Beta Bank | Conditional, 79/100 |"
    assert validator.score_issues(ok, scores) == []
    bad = validator.score_issues("Beta Bank scores 85/100 on fit.\nDelta Bank: 60/100.", scores)
    assert [(i.lender, i.kind) for i in bad] == [("Beta Bank", "score"), ("Delta Bank", "score")]
    assert validator.score_issues("Alpha Finance 100/100 vs Beta Bank 79/100", scores) == []   # two lenders: left


def test_admin_trace_carries_scores_not_values():
    lenders = context._with_scores([{"lender": "Alpha Finance", "outcome": "eligible"}],
                                   {"rows": [{"lender": "Alpha Finance", "score": "100/100 (scored on 5 of 5 parts)",
                                              "rank": 1, "band": ELIGIBLE, "why": "770 meets 700+"},
                                             {"lender": "Delta Bank", "score": "Policy not loaded", "rank": 2,
                                              "band": NOT_VERIFIED, "why": ""}]})
    assert lenders[0]["fit_rank"] == 1 and lenders[1] == {"lender": "Delta Bank", "band": NOT_VERIFIED,
                                                         "fit_score": "Policy not loaded", "fit_rank": 2}
    assert all("why" not in l for l in lenders)
    assert context._with_scores([{"lender": "X"}], None) == [{"lender": "X"}]


def test_questionnaire_result(on, programs):
    case = {"loan_type": "Home Loan", "profile": "Salaried", "age": "36", "cibil": "770", "overdue": "No",
            "settled": "No", "net_salary": "120000", "existing_emi": "0", "loan_amount": "4500000",
            "agreement_value": "6200000", "hl_purpose": "Resale"}
    out = br.for_questionnaire(case)
    assert out["subcategory"] == "Resale" and out["rows"][0]["lender"] == "Alpha Finance"
    assert out["table"].startswith("| # | Lender | Fit |") and out["recommendation"].startswith("**Approach first")
    assert br.for_questionnaire({**case, "loan_type": ""}) is None


def test_questionnaire_result_off():
    assert br.for_questionnaire({"loan_type": "Home Loan"}) is None


# ------------------------------------------------------------------ New Chat end to end (no live model)
def _new_chat(monkeypatch, lenders):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(bankers_mod, "find", lambda *a, **k: _match(
        [(AUG, f"Lender Name: {n} | Type of Loan: Home Loan | City*: Pune | Bank/ NBFC RM Name: RM {i} | "
               f"Bank/ NBFC RM Contact No: 98765{i:05d}") for i, n in enumerate(lenders)]))
    p = _profile()
    p.fields, p.question = dict(FIELDS), PROFILE_Q + " " + SAID
    return chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=p)


def test_new_chat_off_has_no_comparison(monkeypatch, programs):
    prep = _new_chat(monkeypatch, ["Alpha Finance", "Delta Bank"])
    assert prep.profile.bank is None


def test_new_chat_on_builds_the_comparison(on, monkeypatch, programs):
    prep = _new_chat(monkeypatch, ["Alpha Finance", "Delta Bank"])
    adv = prep.profile.bank
    assert adv is not None and adv.comparison.rows[0].lender == "Alpha Finance"
    rows = {r.lender: r for r in adv.comparison.rows}
    assert rows["Alpha Finance"].rm is True and rows["Gamma Housing"].rm is False     # scored without a Pune RM
    assert rows["Delta Bank"].score == "Policy not loaded for Home Loan"
