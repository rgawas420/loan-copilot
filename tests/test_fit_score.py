"""Bank Fit Score and ranking (app/intelligence/fit_score.py, Stage 2): hand-worked scores for each part, the caps,
rescaling, the minimum of 3 parts, unknown details never scored, no rule = no score, band before score."""
from datetime import date, timedelta

import pytest

from app.intelligence import fit_score as fs
from app.intelligence.bands import CONDITIONAL, ELIGIBLE, NOT_ELIGIBLE, NOT_VERIFIED
from app.rag import lender_eligibility as le, rules
from app.rag.policies import Program

TODAY = date(2026, 11, 29)


def P(**kw):
    base = dict(id="a", lender="Alpha Finance", name="HL", loan_type="Home Loan", profiles=["Salaried"], age_min=21,
                age_max=60, min_cibil=700, no_overdue=True, no_settled=True, foir=0.5, roi=9, tenure_years=20,
                max_ltv=0.8, policy_last_verified=TODAY)
    return Program(**{**base, **kw})


CASE = {"loan_type": "Home Loan", "profile": "Salaried", "age": "35", "cibil": "760", "overdue": "No", "settled": "No",
        "net_salary": "100000", "existing_emi": "0", "loan_amount": 40e5, "agreement_value": 60e5}


def S(program, case=CASE, band=None):
    return fs.score(rules.evaluate(program, case, TODAY), program, band, TODAY)


def test_everything_passes_100():
    s = S(P())
    assert (s.score, s.band, s.parts_scored, s.more_points, s.reason) == (100, ELIGIBLE, 5, [], "")
    assert {p.name: p.earned for p in s.parts} == {"Eligibility rules": 35, "Repayment capacity": 25,
                                                  "Credit behaviour": 15, "Security and amount": 15,
                                                  "Policy confidence": 10}
    assert s.label() == "100/100 (scored on 5 of 5 parts)"


def test_a_deviation_earns_half_and_caps_at_79():
    s = S(P(min_cibil=780, cibil_deviation_floor=740))      # CIBIL 760: deviation
    credit = next(p for p in s.parts if p.name == fs.CREDIT)
    assert credit.earned == pytest.approx(12.5)              # 15 x (0.5 + 1 + 1) / 3
    assert s.band == CONDITIONAL and s.score == 79 and "capped at 79" in s.reason     # 97.5 -> 98 -> 79


def test_an_unknown_detail_scores_nothing_and_says_what_it_would_add():
    s = S(P(), {**CASE, "agreement_value": None})             # no property value: LTV unknown
    assert next(p for p in s.parts if p.name == fs.SECURITY).earned == 0
    assert s.band == CONDITIONAL and s.score == 79 and s.more_points == [("LTV", 15)]


def test_a_failed_rule_caps_at_39():
    s = S(P(), {**CASE, "cibil": "650"})
    assert s.band == NOT_ELIGIBLE and s.score == 39 and s.fails == 1 and "capped at 39" in s.reason   # 95 before the cap


def test_parts_without_rules_are_left_out_and_the_score_rescaled():
    p = Program(id="b", lender="Beta Bank", name="HL", loan_type="Home Loan", profiles=["Salaried"], min_cibil=700,
                amount_max=1e7, policy_last_verified=TODAY)
    s = S(p)
    assert [x.name for x in s.parts] == [fs.ELIGIBILITY, fs.CREDIT, fs.SECURITY, fs.POLICY]  # no FOIR rule: no part
    assert s.score == 100 and s.label() == "100/100 (scored on 4 of 5 parts)"
    low = S(p, {**CASE, "loan_amount": 2e7})                  # above the maximum: security 0 of 15
    assert low.band == NOT_ELIGIBLE and low.score == 39


def test_rescaled_hand_worked():
    # eligibility 35 + credit 15 + policy 10 = 60; age outside 21-60 fails, so 25 of 60 -> 42 -> capped 39
    p = Program(id="c", lender="Gamma", name="HL", loan_type="Home Loan", age_min=21, age_max=60, min_cibil=700,
                policy_last_verified=TODAY)
    s = S(p, {**CASE, "age": "65"})
    assert [x.earned for x in s.parts] == [0, 15, 10] and s.score == 39
    s2 = S(p, {**CASE, "cibil": "Not Checked"})                # 35 + 0 + 10 of 60 = 75; open -> 75 (below 79)
    assert s2.score == 75 and s2.band == CONDITIONAL and s2.more_points == [("CIBIL", 25)]


def test_too_few_rules_to_score():
    s = S(Program(id="d", lender="Delta", name="HL", loan_type="Home Loan", min_cibil=700, policy_last_verified=TODAY))
    assert s.score is None and s.reason.startswith(fs.TOO_FEW) and s.band == ELIGIBLE and s.parts_scored == 2


@pytest.mark.parametrize("verified, sample, points", [(TODAY, False, 10), (TODAY - timedelta(days=200), False, 5),
                                                     (None, False, 0), (TODAY, True, 0)])
def test_policy_confidence(verified, sample, points):
    s = S(P(policy_last_verified=verified, sample=sample))
    assert next(p for p in s.parts if p.name == fs.POLICY).earned == points


def test_checks_every_program_carries_are_not_lender_rules():
    p = P(no_overdue=False, no_settled=False, foir=None)      # the lender bars neither and states no FOIR
    s = S(p)
    names = [c for part in s.parts for c in part.checks]
    assert not any(c.startswith(("Current overdue", "Settled", "Repayment capacity")) for c in names)
    assert fs.REPAYMENT not in [x.name for x in s.parts] and s.score == 100


def test_payout_is_not_an_input():
    import inspect
    assert "payout" not in inspect.getsource(fs).split('"""', 2)[2]          # nowhere in the code


def test_a_band_given_can_only_say_less():
    assert S(P(), band=CONDITIONAL).score == 79                               # a preference / band downgrade holds
    assert S(P(), {**CASE, "cibil": "650"}, band=ELIGIBLE).band == NOT_ELIGIBLE   # never upgrades a failed rule
    nv = S(P(), band=NOT_VERIFIED)                                            # rules silent on the property
    assert nv.band == NOT_VERIFIED and nv.score == 79 and "property" in nv.reason


def F(lender, band, score, fails=0, open_items=0, max_loan=None):
    return fs.FitScore(lender=lender, band=band, score=score, fails=fails, open_items=open_items, max_loan=max_loan,
                       reason="" if score is not None else fs.NOT_LOADED)


def test_rank_band_first_then_score():
    items = [F("NE", NOT_ELIGIBLE, 39), F("NV", NOT_VERIFIED, None), F("C", CONDITIONAL, 79),
             F("E-none", ELIGIBLE, None), F("E90", ELIGIBLE, 90), F("E100", ELIGIBLE, 100), F("NV-scored", NOT_VERIFIED, 79)]
    assert [x.lender for x in fs.rank(items)] == ["E100", "E90", "E-none", "C", "NV-scored", "NV", "NE"]


def test_ties_use_the_rules_engines_order_then_the_order_given():
    items = [F("A", CONDITIONAL, 79, open_items=2), F("B", CONDITIONAL, 79, open_items=1),
             F("C", CONDITIONAL, 79, open_items=1, max_loan=5e6), F("D", CONDITIONAL, 79, open_items=1, max_loan=5e6)]
    assert [x.lender for x in fs.rank(items)] == ["C", "D", "B", "A"]


def test_inside_a_band_the_score_before_the_cap_orders():
    near, far = F("Near", NOT_ELIGIBLE, 39, fails=1), F("Far", NOT_ELIGIBLE, 39, fails=1)
    near.raw, far.raw = 80, 60
    assert [x.lender for x in fs.rank([far, near])] == ["Near", "Far"]
    s = S(P(), {**CASE, "cibil": "650"})
    assert (s.score, s.raw) == (39, 95)


def test_one_entry_per_lender_keeps_the_best_program():
    items = [F("A", CONDITIONAL, 70), F("B", ELIGIBLE, 80), F("A", ELIGIBLE, 95)]
    assert [(x.lender, x.score) for x in fs.rank(items)] == [("A", 95), ("B", 80)]
    assert [(x.lender, x.score) for x in fs.rank(x for x in items)] == [("A", 95), ("B", 80)]   # a generator too


def test_unscored_lender():
    u = fs.unscored("HDFC Bank")
    assert u.band == NOT_VERIFIED and u.score is None and u.label() == fs.NOT_LOADED
    d = u.to_dict()
    assert d["label"] == fs.NOT_LOADED and d["parts_scored"] == 0


# ------------------------------------------------------------------ a typed case
FIELDS = {"loan_type": "Home Loan", "employment": "Salaried", "monthly_income": "₹1,00,000", "loan_amount": "₹40 lakh",
          "cibil": "760", "age": "35", "existing_emi": "None", "agreement_value": "₹60 lakh"}


def test_for_profile(monkeypatch):
    progs = [P(id="a", lender="Alpha Finance"), P(id="b", lender="Beta Bank", min_cibil=800)]
    monkeypatch.setattr(le, "programs_for", lambda lt: progs)
    import app.rag.policies as policies
    monkeypatch.setattr(policies, "programs_for", lambda lt: progs)
    out = fs.for_profile(FIELDS, ["Beta Bank", "Nobody Finance", "Alpha Finance"], today=TODAY)
    by = {x.lender: x for x in out}
    assert [x.lender for x in out] == ["Alpha Finance", "Nobody Finance", "Beta Bank"]
    assert by["Alpha Finance"].band == CONDITIONAL                   # overdue / settled not given: open
    assert by["Alpha Finance"].more_points[0][0] in ("Current overdue / DPD", "Settled / written-off")
    assert by["Beta Bank"].band == NOT_ELIGIBLE and by["Beta Bank"].score == 39
    assert by["Nobody Finance"].score is None and by["Nobody Finance"].reason.startswith(fs.NOT_LOADED)


def test_for_profile_property_the_rules_do_not_cover(monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "ai_engine", "on")
    monkeypatch.setattr(get_settings(), "bank_compare", "on")         # overdue / settled read from the words
    p = P()
    monkeypatch.setattr(le, "programs_for", lambda lt: [p])
    import app.rag.policies as policies
    monkeypatch.setattr(policies, "programs_for", lambda lt: [p])
    said = "no current overdue, never settled"
    eligible = fs.for_profile(FIELDS, ["Alpha Finance"], said, today=TODAY)[0]
    assert eligible.band == ELIGIBLE and eligible.score == 100
    school = fs.for_profile({**FIELDS, "property_type": "school building"}, ["Alpha Finance"], said, today=TODAY)[0]
    assert school.band == NOT_VERIFIED and school.score == 79
