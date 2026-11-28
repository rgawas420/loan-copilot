"""Multilingual Stage 2 (MULTILINGUAL_PROMPT.md): what a partner writes in any language reaches the same case details
and routes as English; a figure read from a translation is stored only when it is in the partner's own words."""
from types import SimpleNamespace

import pytest

from app.rag import case_memory, indic_words, language, spelling


@pytest.mark.parametrize("text, facts", [
    ("hapta 18000", {"existing_emi": 18000}),
    ("pagar 85 hazar ahe", {"monthly_income": 85000}),
    ("customer cha pagar pachchees hazar, hapta 18000 chalu ahe", {"monthly_income": 25000, "existing_emi": 18000}),
    ("पगार ८५ हजार, हप्ता १८०००", {"monthly_income": 85000, "existing_emi": 18000}),
    ("tyacha pagarachi 50k aahe", {"monthly_income": 50000}),
    ("ग्राहकाचा पगार पंचवीस हजार", {"monthly_income": 25000}),
    ("salary 85k, kist 12000 chal rahi hai", {"monthly_income": 85000, "existing_emi": 12000}),
    ("vay 34, cibil 780", {"age": 34, "cibil": 780}),
    ("An installment of 18000 is already running", {"existing_emi": 18000}),
])
def test_partner_words_reach_the_case_fields(text, facts):
    _, amounts = case_memory.read(text)
    assert {k: amounts.get(k) for k in facts} == facts


def test_english_is_unchanged_by_the_glossary():
    for t in ["What is the processing fee for HDFC home loan?", "Salaried, 34, CIBIL 780, needs 45 lakh home loan",
              "balance transfer from ICICI with top up", "Show bounced cheques in the bank statement"]:
        assert indic_words.english_terms(t) == t


def test_routes_see_the_english_terms():
    assert spelling.fix("hapta kiti?") == "EMI kiti?"
    assert "salary" in spelling.fix("पगाराचा तपशील") and "EMI" in spelling.fix("haptyacha")


def _resolution(text, original):
    res = case_memory.resolve(text)
    res.original = original
    return res


def test_a_figure_the_translation_changed_is_not_stored():
    # the model once turned "१,००,०००" into "१,०,०००": here a translation gives 10,000 for the partner's 1 lakh
    res = _resolution("Customer salary is 10,000 a month, CIBIL 850", "ग्राहकाचा पगार १,००,००० महिना, सिबिल ८५०")
    res.commit()
    assert "monthly_income" not in res.case.facts and res.case.facts.get("cibil") == "850"
    assert res.untraced == ["monthly_income"]
    assert "Not noted, please type again with the figure: Monthly Income" in res.noted_reply()


def test_figures_in_the_partners_words_are_stored():
    res = _resolution("Customer salary is 85 thousand, EMI 18000, CIBIL 780",
                      "customer cha pagar pachyaanshi hazar, hapta 18000, CIBIL 780")
    res.commit()
    assert res.case.facts["monthly_income"] == "₹85,000" and res.case.facts["existing_emi"] == "₹18,000"
    assert not res.untraced


def test_english_messages_are_not_checked():
    res = case_memory.resolve("Customer salary is 85 thousand")
    res.commit()
    assert res.case.facts["monthly_income"] == "₹85,000" and not res.untraced


def test_the_translator_gets_the_glossary(monkeypatch):
    seen = []
    llm = SimpleNamespace(invoke=lambda p: seen.append(p) or SimpleNamespace(content="EMI of 18000 is running"))
    monkeypatch.setattr("app.rag.llm.get_llm", lambda kind="fast", max_tokens=None: llm)
    language._translate.cache_clear()
    try:
        assert language.to_english("aadhich 18000 cha hapta chalu ahe") == "EMI of 18000 is running"
    finally:
        language._translate.cache_clear()
    assert "hapta" in seen[0] and "= EMI" in seen[0] and "= salary" in seen[0]
