"""The three lender-screening questions (LENDER_RULES_PROMPT.md Stage 2): asked only with LENDER_RULES on, in the
right place in each intake, translated, and read from what partners type."""
import pytest

from app.core.config import get_settings
from app.intelligence import bank_case
from app.rag import localise, questionnaire as qn, screening_eval as ev, screening_questions as sq

PL = {"loan_type": "Personal Loan", "profile": "Salaried"}
HL = {"loan_type": "Home Loan", "profile": "Salaried"}


@pytest.fixture
def switches(monkeypatch):
    def set_(rules="admin", checklist="off", categories="off"):
        monkeypatch.setattr(get_settings(), "lender_rules", rules)
        monkeypatch.setattr(get_settings(), "loan_checklist", checklist)
        monkeypatch.setattr(get_settings(), "new_questionnaire", categories)
        monkeypatch.setattr(get_settings(), "question_templates", "off")
    return set_


def keys(case):
    return [q.key for q in qn.applicable(case)]


def test_nothing_changes_with_the_switch_off(switches):
    switches(rules="off")
    for case in (PL, HL, {"loan_type": "LAP"}):
        assert not set(keys(case)) & sq.KEYS


@pytest.mark.parametrize("checklist", ["off", "on"])
@pytest.mark.parametrize("categories", ["off", "on"])
def test_each_loan_type_gets_its_questions(switches, checklist, categories):
    switches(checklist=checklist, categories=categories)
    pl, hl, lap = keys(PL), keys(HL), keys({"loan_type": "LAP", "profile": "Salaried"})
    assert {"dpd_older", "pl_od"} <= set(pl) and "hl_od" not in pl
    assert {"dpd_older", "hl_od"} <= set(hl) and "pl_od" not in hl
    assert "dpd_older" in lap and not {"pl_od", "hl_od"} & set(lap)
    for flow in (pl, hl):
        assert flow.count("dpd_older") == 1


def test_the_dpd_question_comes_after_the_other_credit_questions(switches):
    switches()
    pl = keys(PL)
    before = [k for k in ("overdue", "settled", "overdue_6m", "max_dpd_6m") if k in pl]
    assert before and all(pl.index(k) < pl.index("dpd_older") for k in before)
    hl = keys(HL)
    assert hl.index("hl_od") == hl.index("hl_purpose") + 1


def test_the_checklist_files_them_under_their_checkpoints(switches):
    switches(checklist="on")
    payload = qn.question_payload(qn.find_question(PL, "dpd_older"), PL)
    assert payload["checkpoint"]["id"] == 6
    assert qn.question_payload(qn.find_question(HL, "hl_od"), HL)["checkpoint"]["id"] == 3


def test_answers_are_required_and_take_do_not_know(switches):
    switches()
    q = qn.find_question(PL, "dpd_older")
    assert qn.validate(q, "")[1]
    assert qn.validate(q, "No") == ("No", None)
    assert qn.validate(q, "Do Not Know") == ("Do Not Know", None)
    assert qn.validate(q, "haan")[0] == "Yes"
    assert qn.prune_case({**PL, "pl_od": "Yes"}).get("pl_od") == "Yes"
    assert qn.label_of("dpd_older") == "DPD before the last 6 months"


def test_answers_are_dropped_when_the_switch_goes_off(switches):
    switches(rules="off")
    assert "pl_od" not in qn.prune_case({**PL, "pl_od": "Yes"})


def test_the_free_text_extraction_list_has_them_only_when_on(switches):
    switches()
    assert "dpd_older:" in qn.field_catalogue() and "hl_od:" in qn.field_catalogue()
    switches(rules="off")
    assert "dpd_older:" not in qn.field_catalogue()


@pytest.mark.parametrize("lang", ["hi", "hi-latn", "mr", "mr-latn"])
def test_translated(lang):
    for q in sq.QUESTIONS:
        assert q.text not in localise.missing(lang)
    for label in sq.LABELS.values():
        assert label not in localise.missing(lang)


# ---------------------------------------------------------------------------------------------- typed words
@pytest.mark.parametrize("text, want", [
    ("DPD in 2021 on old PL, now regular", {"dpd_older": "Yes"}),
    ("old DPD on a card", {"dpd_older": "Yes"}),
    ("overdue 2 years ago, cleared", {"dpd_older": "Yes"}),
    ("2022 dpd of 30 days", {"dpd_older": "Yes"}),
    ("no DPD ever", {"dpd_older": "No"}),
    ("clean track record", {"dpd_older": "No"}),
    ("never any DPD", {"dpd_older": "No"}),
    ("PL in OD format", {"pl_od": "Yes"}),
    ("wants flexi PL of 5 lakh", {"pl_od": "Yes"}),
    ("home loan with MaxGain", {"hl_od": "Yes"}),
    ("HL OD wanted", {"hl_od": "Yes"}),
    ("CC overdue 5k", {"overdue": "Yes"}),
    ("credit card dues pending", {"overdue": "Yes"}),
    ("salary 60k, CIBIL 760", {}),
    ("no DPD in last 6 months", {}),                 # says nothing about before 6 months
])
def test_reads_what_partners_type(text, want):
    assert sq.read(text) == want


def test_term_loan_only_is_no_for_the_loan_type_given():
    assert sq.read("term loan only", "Personal Loan") == {"pl_od": "No"}
    assert sq.read("no OD needed", "Home Loan") == {"hl_od": "No"}
    assert sq.read("MaxGain", "Personal Loan") == {}     # an HL product on a PL case: not read


def test_the_bank_case_reader_picks_them_up():
    got = bank_case.credit_details("settled 2022, CC overdue 5k, DPD in 2021")
    assert got["settled"] == "Yes" and got["overdue"] == "Yes" and got["dpd_older"] == "Yes"
    assert bank_case.credit_details("no overdue, no DPD ever")["overdue"] == "No"


# ---------------------------------------------------------------------------------------------- screening reads them
def test_the_screening_rules_read_the_answers():
    clean = {"loan_type": "Home Loan", "cibil": "780", "overdue": "No", "settled": "No", "overdue_6m": "0"}
    assert ev.facts({**clean, "dpd_older": "Yes"})["has_dpd"] is True
    assert ev.facts({**clean, "dpd_older": "No"})["has_dpd"] is False
    assert ev.facts({**clean, "hl_od": "Yes"})["hl_od"] is True
    assert ev.facts({"loan_type": "Personal Loan", "pl_od": "No"})["pl_od"] is False
