"""Knowledge gaps Stage 3: the smart next action (app/intelligence/next_action.py; KNOWLEDGE_GAPS_PROMPT.md phase 4,
acceptance 3 and 10). One targeted question for the detail most lenders still need, never one the case holds or the
customer does not know; why no lender can be recommended; missing policy is never a rejection; shown only to the
accounts KNOWLEDGE_GAPS allows."""
import pytest

from app.api import routes
from app.core.config import get_settings
from app.intelligence import lender_status as ls
from app.intelligence import next_action as na


def _r(lender, code, missing=()):
    return {"lender": lender, "status_code": code, "missing": list(missing)}


def test_asks_the_detail_most_lenders_need_first():
    results = [_r("A Bank", ls.MORE_INFORMATION_REQUIRED, ["CIBIL: not given", "Age: not given"]),
               _r("B Bank", ls.MORE_INFORMATION_REQUIRED, ["CIBIL: not given"]),
               _r("C Bank", ls.POSSIBLE_MATCH, ["Age: not given"]),
               _r("D Bank", ls.MORE_INFORMATION_REQUIRED, ["CIBIL: not given"])]
    card = na.build(results, {}, "Home Loan")
    assert card["question"]["criterion"] == "CIBIL" and card["question"]["lenders"] == 3
    assert card["question"]["prefill"] == "CIBIL score: "
    assert card["others"] == [na.QUESTIONS["Age"][0]]
    assert "Answer the question above" in card["action"]


def test_never_asks_a_detail_the_case_holds_or_the_customer_does_not_know():
    results = [_r("A Bank", ls.MORE_INFORMATION_REQUIRED, ["CIBIL: not given", "Age: not given", "Loan amount: x"])]
    card = na.build(results, {"cibil": "760", "age": "Do not know"}, "Home Loan")
    assert card["question"]["criterion"] == "Loan amount"
    assert all("CIBIL" not in q and "How old" not in q for q in card["others"])


def test_ties_follow_the_priority_order():
    results = [_r("A Bank", ls.MORE_INFORMATION_REQUIRED, ["Tenure: x", "Repayment capacity (FOIR): x"])]
    assert na.build(results, {}, "Home Loan")["question"]["criterion"] == "Repayment capacity (FOIR)"


def test_policy_gaps_are_named_not_rejected_and_why_is_given():
    results = [_r("A Bank", ls.POLICY_NOT_AVAILABLE), _r("B Bank", ls.POLICY_OUTDATED),
               _r("C Bank", ls.DOES_NOT_MATCH)]
    card = na.build(results, {}, "Business Loan", "Pune")
    assert card["question"] is None
    groups = {g["code"]: g["lenders"] for g in card["unverified"]}
    assert groups == {ls.POLICY_NOT_AVAILABLE: ["A Bank"], ls.POLICY_OUTDATED: ["B Bank"]}
    assert {g["code"] for g in card["verified"]} == {ls.DOES_NOT_MATCH}
    assert "No lender can be recommended yet" in card["why"] and "not a rejection" in card["why"]
    assert "A Bank" in card["action"] and "Pune" in card["action"]


def test_nothing_to_say_when_a_lender_matches_and_nothing_is_missing():
    assert na.build([_r("A Bank", ls.STRONG_MATCH), _r("B Bank", ls.POLICY_NOT_AVAILABLE)], {}, "Home Loan") is None
    card = na.build([_r("A Bank", ls.POSSIBLE_MATCH, ["CIBIL: x"])], {}, "Home Loan")
    assert card["why"] == "" and card["question"]["criterion"] == "CIBIL"


def test_knows_lists_detail_names_never_values():
    card = na.build([_r("A Bank", ls.MORE_INFORMATION_REQUIRED, ["CIBIL: x"])],
                    {"monthly_income": "85000", "_internal": "x"}, "Home Loan")
    assert card["knows"] and "85000" not in " ".join(card["knows"])


def test_questionnaire_result_without_any_lender_rules():
    card = na.for_result({"loan_type": "Gold Loan"}, {"comparison": []})
    assert "not a rejection" in card["why"] and "Gold Loan" in card["action"]
    assert na.for_result({}, {"comparison": []}) is None


def test_questionnaire_result_takes_the_best_program_per_lender():
    comparison = [{"lender": "A Bank", "status_code": ls.DOES_NOT_MATCH, "checks": []},
                  {"lender": "A Bank", "status_code": ls.MORE_INFORMATION_REQUIRED,
                   "checks": [{"criterion": "CIBIL", "result": "unknown"}]}]
    card = na.for_result({"loan_type": "Home Loan"}, {"comparison": comparison})
    assert card["question"]["criterion"] == "CIBIL"
    assert [g["code"] for g in card["verified"]] == [ls.MORE_INFORMATION_REQUIRED]


@pytest.mark.parametrize("mode,user,shown", [("off", {"role": "admin"}, False), ("admin", {"role": "admin"}, True),
                                             ("admin", {"role": "user"}, False), ("on", {"role": "user"}, True)])
def test_the_result_card_follows_the_switch(monkeypatch, mode, user, shown):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", mode)
    result = {"comparison": []}
    routes._with_next_action(user, {"loan_type": "Gold Loan"}, result)
    assert ("next_action" in result) is shown


def test_a_broken_card_never_breaks_the_result(monkeypatch):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "on")
    monkeypatch.setattr(na, "for_result", lambda *a: 1 / 0)
    result = {"comparison": []}
    routes._with_next_action({"role": "user"}, {"loan_type": "Gold Loan"}, result)
    assert "next_action" not in result


# ------------------------------------------------------------------ Stage 8: Hindi / Marathi
def _english_left(text: str) -> list:
    """English words of 4+ letters left in a translated sentence, other than names, codes and loan types."""
    import re
    keep = {"Bank", "Pune", "Home", "Loan", "Business", "Gold", "CIBIL"}
    return [w for w in re.findall(r"[A-Za-z]{4,}", text or "") if w not in keep]


@pytest.mark.parametrize("lang", ["hi", "mr"])
def test_the_card_is_translated_and_keeps_names_and_figures(lang):
    results = [_r("A Bank", ls.POLICY_NOT_AVAILABLE), _r("B Bank", ls.POLICY_OUTDATED),
               _r("C Bank", ls.MORE_INFORMATION_REQUIRED, ["CIBIL: not given", "Age: not given"]),
               _r("D Bank", ls.DOES_NOT_MATCH)]
    en = na.build(results, {}, "Business Loan", "Pune")
    card = na.localised(en, lang)
    for text in [card["why"], card["action"], card["question"]["question"], *card["others"],
                 *[g["meaning"] for g in card["unverified"]]]:
        assert not _english_left(text), (lang, text)          # every sentence the card can carry is in the catalogue
    assert "Business Loan" in card["why"] and "2" in card["why"] and "1" in card["why"]
    assert card["question"]["prefill"] == en["question"]["prefill"] == "CIBIL score: "   # read back in English
    assert [g["label"] for g in card["unverified"]] == [g["label"] for g in en["unverified"]]  # the page translates
    assert en["why"].startswith("No lender")                  # the English card is not changed


@pytest.mark.parametrize("lang", ["hi", "mr"])
def test_every_question_and_meaning_has_a_translation(lang):
    from app.rag import localise
    for q, _ in na.QUESTIONS.values():
        assert not _english_left(localise.localise(q, lang)), q
    for meaning in ls.MEANING.values():
        assert not _english_left(localise.localise(meaning, lang)), meaning
    card = na.for_result({"loan_type": "Gold Loan"}, {"comparison": []})
    assert not _english_left(na.localised(card, lang)["why"]) and not _english_left(na.localised(card, lang)["action"])
    lone = na.build([_r("A Bank", ls.POLICY_NOT_AVAILABLE)], {}, "Home Loan")       # singular forms
    assert not _english_left(na.localised(lone, lang)["why"]) and not _english_left(na.localised(lone, lang)["action"])


def test_english_and_unknown_languages_keep_the_card():
    card = na.build([_r("A Bank", ls.MORE_INFORMATION_REQUIRED, ["CIBIL: x"])], {}, "Home Loan")
    assert na.localised(card, None) is card and na.localised(card, "en") is card and na.localised(None, "hi") is None


def test_the_result_card_follows_the_questionnaire_language(monkeypatch):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "on")
    result = {"comparison": []}
    routes._with_next_action({"role": "user"}, {"loan_type": "Gold Loan"}, result, "mr")
    assert "हा नकार नाही" in result["next_action"]["why"]


def test_new_chat_translates_the_card_only_with_multilingual_on():
    from types import SimpleNamespace
    from app.rag import chat
    card = na.for_result({"loan_type": "Gold Loan"}, {"comparison": []})
    assert chat._card(card, "hi", SimpleNamespace(notes={})) is card
    assert "यह अस्वीकृति नहीं है" in chat._card(card, "hi", SimpleNamespace(notes={"on": True}))["why"]


def test_chat_helper_is_silent_when_off(monkeypatch):
    from app.rag import chat
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "off")

    class P:
        eligibility = [_r("A Bank", ls.MORE_INFORMATION_REQUIRED, ["CIBIL: x"])]
        fields, city = {}, ""
    assert chat._next_action(P(), "Home Loan") is None
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "admin")
    assert chat._next_action(P(), "Home Loan")["question"]["criterion"] == "CIBIL"
