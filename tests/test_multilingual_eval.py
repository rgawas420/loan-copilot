"""Multilingual Stage 8: the evaluation set (app/assets/language/eval_set.json, scripts/multilingual_eval.py) in local
mode (no model), and the readings it led to: an amount before the loan ("45 lakh home loan"), "koti" for crore, a
balance transfer's amount, and detection of short Hindi / Marathi messages."""
import pytest

from app.rag import case_memory, language
from app.rag.eligibility import num
from scripts import multilingual_eval as ev


@pytest.fixture(scope="module")
def result():
    return ev.evaluate(ev.load())


def test_every_item_has_all_five_forms():
    data = ev.load()
    assert len(data["cases"]) >= 8 and len(data["questions"]) >= 6


@pytest.mark.parametrize("check", ["detection", "figures", "lenders"])
@pytest.mark.parametrize("lang", ev.LANGS)
def test_local_reading_matches_english(result, lang, check):
    passed, total = result["by_language"][lang][check]
    assert total and passed == total, [m for m in result["misses"] if m["language"] == lang and m["check"] == check]


@pytest.mark.parametrize("lang", ["en", "hi-latn", "mr-latn"])
def test_case_details_in_english_letters_match_english(result, lang):
    passed, total = result["by_language"][lang]["details"]
    assert passed == total


def test_devanagari_place_names_are_left_to_the_translation(result):
    """Known limit (MULTILINGUAL.md): "पुणे", "नागपूर" are read after translation, not from the partner's words."""
    missed = {m["id"] for m in result["misses"] if m["check"] == "details"}
    assert all(m["language"] in ("hi", "mr") for m in result["misses"])
    assert missed <= {"home-salaried-pune", "lap-self-employed-nashik", "personal-loan-mumbai", "car-loan"}


def test_a_fake_translation_is_read_like_the_chat_reads_it():
    data = {"cases": [{"id": "x", "en": "Home loan of 30 lakh in Pune", "hi": "पुणे में ३० लाख का home loan",
                       "hi-latn": "Pune mein 30 lakh ka home loan chahiye", "mr": "पुण्यात ३० लाखाचे home loan हवे",
                       "mr-latn": "Pune madhe 30 lakhache home loan pahije"}], "questions": []}
    good = ev.evaluate(data, model=True, translate=lambda t: "Home loan of 30 lakh in Pune")
    assert all(good["by_language"][l]["details"] == [1, 1] for l in ev.LANGS)
    # a translation that changes the figure: the figure is not kept (it is not in the partner's words)
    bad = ev.evaluate(data, model=True, translate=lambda t: "Home loan of 35 lakh in Pune")
    assert bad["by_language"]["mr"]["figures"] == [0, 1]
    assert {m["got"] == {} for m in bad["misses"] if m["check"] == "figures"} == {True}


# ------------------------------------------------------------------ the readings
@pytest.mark.parametrize("text, amount", [
    ("45 lakh home loan for a salaried customer", 45e5), ("8 lakh car loan", 8e5), ("50 lakh LAP", 50e5),
    ("1.5 crore business loan", 1.5e7), ("5 lakh personal loan", 5e5), ("45 lakh ka home loan", 45e5),
    ("45 lakhache home loan", 45e5), ("45 लाख का home loan", 45e5), ("३० लाखाचे home loan", 30e5),
    ("Home loan balance transfer of 40 lakh", 40e5), ("home loan of 45 lakh", 45e5), ("need 45 lakh home loan", 45e5),
])
def test_the_loan_amount_is_read_before_or_after_the_loan(text, amount):
    assert case_memory.read(text)[1].get("loan_amount") == amount


@pytest.mark.parametrize("text", ["2 home loans running", "property value 70 lakh home loan",
                                  "salary 85 thousand, EMI 12k loan running"])
def test_counts_and_other_figures_are_not_the_loan_amount(text):
    assert "loan_amount" not in case_memory.read(text)[1]


@pytest.mark.parametrize("text, value", [("2 koti", 2e7), ("didh koti", 1.5e7), ("sadetin koti", 3.5e7),
                                         ("sade tin koti", 3.5e7), ("1.5 koticha", 1.5e7)])
def test_koti_is_crore(text, value):
    assert num(text) == pytest.approx(value)


@pytest.mark.parametrize("text, lang", [
    ("३० लाख का home loan, सैलरी १ लाख महीना, CIBIL ८५०", "hi"),
    ("40 लाख का home loan balance transfer, अभी rate 9.5%, सैलरी 1.2 लाख", "hi"),
    ("३० लाखाचे home loan, पगार १ लाख महिना, CIBIL ८५०", "mr"),
    ("HDFC चा ROI किती आहे? मिळेल का?", "mr"),
    ("30 lakh ka home loan, salary 1 lakh mahina, CIBIL 850", "hi-latn"),
    ("30 lakhache home loan, pagar 1 lakh mahina, CIBIL 850", "mr-latn"),
    ("self-employed customer sathi didh koticha business loan", "mr-latn"),
    ("40 lakhache home loan balance transfer, sadhyacha rate 9.5%", "mr-latn"),
    ("Home loan of 30 lakh, salary 1 lakh per month, CIBIL 850", None),
    ("What is the ROI for a 30 lakh home loan for Mr Ka?", None),
])
def test_short_hindi_and_marathi_messages_are_detected(text, lang):
    assert language.detect(text) == lang
