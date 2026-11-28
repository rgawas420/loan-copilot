"""Amounts written in Devanagari, or with Marathi / Hindi endings, are read at their real value (app/rag/indic_numbers.py).
Before: "25 लाख" was ₹25, "40 lakhacha" ₹40, "85 hazar" ₹85 in case memory, and a Marathi case lost 8 of its 10
details because its translation (figures left in Devanagari) was thrown away."""
from types import SimpleNamespace

import pytest

from app.rag import case_memory, indic_numbers, language
from app.rag import questionnaire as qn
from app.rag.eligibility import num


@pytest.mark.parametrize("text, value", [
    ("25 लाख", 25e5), ("२५ लाख", 25e5), ("२५ लाखावर", 25e5), ("२५ लाखांचे घर", 25e5), ("25 लक्ष", 25e5),
    ("85 हज़ार", 85e3), ("85 हज़ार", 85e3), ("८५ हजार", 85e3), ("८५ हजाराची", 85e3),
    ("1.5 करोड़", 1.5e7), ("1.5 करोड़", 1.5e7), ("1.5 करोड", 1.5e7), ("१.५ कोटी", 1.5e7),
    ("२ कोटी २० लाख", 2.2e7), ("2 करोड़ 20 लाख", 2.2e7), ("५ लाख ५० हजार", 5.5e5),
    ("४५,००,०००", 45e5), ("३०,००,००० रुपये", 30e5), ("१,००,००० रुपये", 1e5), ("७८०", 780),
    ("40 lakhacha flat", 40e5), ("40 lakhanchi", 40e5), ("25 lakhavar", 25e5), ("2 croreche", 2e7),
    ("85 hazar", 85e3), ("85 hazarachi", 85e3), ("5 lakh 50 hazar", 5.5e5),
    # English as before
    ("25 lakh", 25e5), ("5 lakhs", 5e5), ("3 lacs", 3e5), ("2 crores", 2e7), ("1.2 cr", 1.2e7), ("85k", 85e3),
    ("12 LPA", 12e5), ("₹ 12,50,000", 12.5e5), ("85 thousand", 85e3), ("₹50 Lakh", 50e5),
])
def test_amounts(text, value):
    assert num(text) == pytest.approx(value)


def test_text_without_figures_is_unchanged():
    for t in ["HDFC home loan cha ROI kiti aahe?", "ग्राहकाचा पगार चांगला आहे", "lakh rupaye ka sawal", ""]:
        assert indic_numbers.normalise(t) == t


def test_figures():
    assert indic_numbers.figures("कर्ज ३०,००,००० आणि CIBIL ८५०, वय 32.") == ["3000000", "850", "32"]


def test_questionnaire_stores_devanagari_answers_as_read():
    q = {x.key: x for x in qn.ALL_QUESTIONS}
    assert qn.validate(q["loan_amount"], "२५ लाख") == ("25 lakh", None)
    assert qn._check(q["loan_amount"], "25 lakh", {"loan_type": "Home Loan"})[1] is None      # no "₹25 looks low"
    assert qn.validate(q["pin"], "४११००१") == ("411001", None)                                 # was refused
    assert qn.validate(q["cibil"], "७८०") == ("780", None)
    assert qn.validate(q["net_salary"], "85 हज़ार")[0] == "85 thousand"


def test_case_memory_reads_hinglish_and_marathi_units():
    facts, amounts = case_memory.read("customer ki salary 85 hazar hai, 40 lakhacha flat ghyaycha ahe")
    assert amounts["monthly_income"] == 85e3
    assert case_memory.amount_of("२५ लाख") == 25e5
    assert case_memory.amount_of("40 lakhacha") == 40e5


class _FakeLLM:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return SimpleNamespace(content=self.reply)


MARATHI_CASE = ("कर्जाचा प्रकार: व्यावसायिक कर्ज (Business Loan)\n-कर्जाची रक्कम: ३०,००,००० रुपये\n-ठिकाण: रॉयल हॉटेल, पुणे\n"
                "-वय ३२ वर्षे\n-उत्पन्न: सुमारे १,००,००० रुपये (मासिक)\n-सिबिल (CIBIL) स्कोअर: ८५०\n"
                "-तारण: मालमत्ता तारण (NA - अकृषिक मालमत्ता)")
ENGLISH_CASE = ("Loan type: Business Loan\n- Loan amount: 30,00,000 rs\n- Location: Royal Hotel, Pune\n- Age 32 years\n"
                "- Income: about 1,00,000 rs (monthly)\n- CIBIL score: 850\n- Security: property mortgage (NA - अकृषिक)")


@pytest.fixture
def fake_llm(monkeypatch):
    def use(reply):
        llm = _FakeLLM(reply)
        monkeypatch.setattr("app.rag.llm.get_llm", lambda kind="fast", max_tokens=None: llm)
        language._translate.cache_clear()
        return llm
    yield use
    language._translate.cache_clear()


def test_a_marathi_case_is_translated_and_read(fake_llm):
    llm = fake_llm(ENGLISH_CASE)
    out = language.to_english(MARATHI_CASE)
    assert out == ENGLISH_CASE                                  # a Devanagari word left in no longer discards it
    assert "३" not in llm.prompts[0] and "30,00,000 rs" in llm.prompts[0]     # the model gets plain digits
    facts, amounts = case_memory.read(out)
    assert amounts["loan_amount"] == 30e5 and amounts["monthly_income"] == 1e5 and amounts["cibil"] == 850
    assert facts["property_location"] == "Pune" and facts["age"] == "32 years"


def test_a_translation_that_changes_a_figure_is_not_used(fake_llm):
    fake_llm(ENGLISH_CASE.replace("1,00,000", "1,0,000"))      # what the model once did
    assert language.to_english(MARATHI_CASE) == MARATHI_CASE


def test_an_untranslated_reply_is_not_used(fake_llm):
    fake_llm(MARATHI_CASE)
    assert language.to_english(MARATHI_CASE) == MARATHI_CASE
