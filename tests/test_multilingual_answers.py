"""Multilingual Stage 3 (MULTILINGUAL_PROMPT.md): answers in the partner's language. The app's own replies come from a
reviewed catalogue (app/assets/language/strings.json) and never change a value; earlier answers are read back in
English; the model is shown the partner's own words; the same case gives the same result in every language."""
import re

import pytest

from app.core.config import get_settings
from app.rag import chat, followup, language, localise, retrieval
from tests.test_case_memory import DOCS, FakeLLM, _ask, _client

ASK_ANSWER = """I can list the bankers to approach once I know a little more.

### Customer Profile
| Field | Details |
|---|---|
| Loan Type | Personal Loan |
| Employment | Not provided |
| Monthly Income | 50k |
| Required Loan | 5 lakh |
| Existing EMI | Not provided |
| Property Location | Not provided |
| Other | net salary is 50k |

### Eligibility Snapshot
Assumptions: 13% interest (app default), existing EMI not provided (none deducted), total EMIs limited to 45%-55% of net monthly income. These are scenarios, not a lender's offer.

| Calculation | 45% EMI limit | 55% EMI limit |
|---|---:|---:|
| Maximum total monthly EMIs | ₹22,500 | ₹27,500 |
| Less existing EMI | Not provided (not deducted) | Not provided (not deducted) |
| Available for the new loan's EMI | ₹22,500 | ₹27,500 |
| Eligibility: 5 years | ₹9.89 lakh | ₹12.09 lakh |

### Needed to list bankers
- the city where the property is or the loan is needed

### Also needed for an accurate eligibility check
- the EMI of the existing loan(s), or 'none'
- the CIBIL score

Reply with these details and I'll match the bankers from the latest RM lists. This is an indicative calculation, not a lender's approval."""

BANKERS = """**Home loan bankers in Pune**

The best 5 of 12 matched bankers: newest RM lists first, one banker per lender before a second. Select **Show more bankers** below for the rest.

### Bankers

| # | Lender | Banker / RM | Phone | Type of loan | Note |
|---|---|---|---|---|---|
| 1 | HDFC Bank | Atul Sadekar [S2] | 98xxxxxx10 | Home Loan | Branch: Baner |
| 2 | Kotak Mahindra Bank | Mangesh Ghorpade [S1] | 98xxxxxx11 | Not stated |  |

**Also check:** Tata Capital, Aavas Financiers

Numbers are as listed in the RM lists; confirm with the banker before sharing them with a customer."""

NOTED = """Noted for Case 2 of 2 (Business Loan · Self-employed):
- Monthly Income: ₹1,00,000
- Existing EMI updated: ₹10,000 → ₹18,000 (the earlier value is kept in the case history and no longer used)
- Not noted, please type again with the figure: Age (the figure could not be matched to your message).

Ask me to calculate eligibility, or any lender question for this case. Still not given: Property Value, Property Type."""


def _figures(text):
    return sorted(re.findall(r"₹[\d,.]+(?: lakh)?|\d+(?:\.\d+)?%|\[S\d+\]|\d{2}x+\d+", text))


@pytest.mark.parametrize("text", [ASK_ANSWER, BANKERS, NOTED])
@pytest.mark.parametrize("lang", localise.LANGS)
def test_app_answers_translate_without_touching_values_and_read_back_exactly(text, lang):
    out = localise.localise(text, lang)
    assert out != text
    assert _figures(out) == _figures(text)                              # every figure and citation unchanged
    for name in ("HDFC Bank", "Atul Sadekar", "Personal Loan", "Business Loan · Self-employed", "Tata Capital"):
        assert (name in out) == (name in text)                          # names and products never translated
    assert "### Bankers" in out if "### Bankers" in text else True     # markers the follow-up reader needs
    assert "**Also check:**" in out if "**Also check:**" in text else True
    assert localise.to_english(out) == text


def test_devanagari_answers_are_in_devanagari():
    out = localise.localise(ASK_ANSWER, "mr")
    assert "थोडी अधिक माहिती" in out and "| कर्जाचा प्रकार | Personal Loan |" in out and "गृहीतके:" in out
    assert "पात्रता: 5 वर्षे" in localise.localise(ASK_ANSWER, "mr")
    assert "| लोन का प्रकार | Personal Loan |" in localise.localise(ASK_ANSWER, "hi")


def test_the_follow_up_reader_reads_a_translated_answer_like_the_english_one():
    for lang in localise.LANGS:
        assert followup.read_table(localise.localise(ASK_ANSWER, lang)) == followup.read_table(ASK_ANSWER)
        assert followup.read_lenders(localise.localise(BANKERS, lang)) == followup.read_lenders(BANKERS)
    assert followup.read_lenders(BANKERS) == (["HDFC Bank", "Kotak Mahindra Bank"], ["Tata Capital", "Aavas Financiers"])


def test_the_catalogue_is_complete_and_unambiguous():
    for e in localise.catalogue():
        assert e.get("hi") and e.get("mr"), e["en"]                     # Devanagari always; English letters may keep it
        assert e["status"] in ("draft", "approved")
        names = set(re.findall(r"\{(\w+)\}", e["en"]))
        for lang in localise.LANGS:
            if e.get(lang):
                assert set(re.findall(r"\{(\w+)\}", e[lang])) == names, (lang, e["en"])
    for lang in localise.LANGS:
        seen = {}
        for e in localise.catalogue():
            if e.get(lang) and e[lang] != e["en"]:
                assert seen.setdefault(e[lang], e["en"]) == e["en"], (lang, e[lang])


def test_english_is_unchanged():
    assert localise.localise(ASK_ANSWER, None) == ASK_ANSWER and localise.to_english(ASK_ANSWER) == ASK_ANSWER


def test_the_model_sees_the_partners_own_words():
    rule = language.rules("mr-latn", "HDFC home loan cha ROI kiti aahe?")
    assert "HDFC home loan cha ROI kiti aahe?" in rule and "not in English" in rule
    assert "lender's English wording" not in rule                            # quoting only with MULTILINGUAL on
    assert "lender's English wording" in language.rules("mr", None, quote=True)
    assert language.rules(None, "anything") == ""
    assert '"### Bankers"' in language.rules("hi")                         # markers kept in English


# ------------------------------------------------------------------ through the chat
@pytest.fixture
def stubbed(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    english = {
        "customer cha pagar 2 lakh ahe": "The customer's salary is 2 lakh.",
        "ग्राहकाचा पगार 2 लाख आहे": "The customer's salary is 2 lakh.",
        "customer ki salary 2 lakh hai": "The customer's salary is 2 lakh.",
        "ग्राहक की सैलरी 2 लाख है": "The customer's salary is 2 lakh.",
    }
    monkeypatch.setattr(language, "_translate", lambda q: english.get(q, q))
    return llm


LAP = "Self-employed customer in Pune needs LAP of 50 lakh"


@pytest.mark.parametrize("lang, message, expect", [
    ("mr-latn", "customer cha pagar 2 lakh ahe", "Case 1 (LAP · Self-employed · Pune) sathi note kele:"),
    ("mr", "ग्राहकाचा पगार 2 लाख आहे", "केस 1 (LAP · Self-employed · Pune) साठी नोंदवले:"),
    ("hi-latn", "customer ki salary 2 lakh hai", "Case 1 (LAP · Self-employed · Pune) ke liye note kiya:"),
    ("hi", "ग्राहक की सैलरी 2 लाख है", "केस 1 (LAP · Self-employed · Pune) के लिए दर्ज किया:"),
])
def test_the_same_details_are_noted_alike_in_every_language(stubbed, monkeypatch, lang, message, expect):
    monkeypatch.setattr(get_settings(), "multilingual", "on")
    monkeypatch.setattr(get_settings(), "multilingual_only", "")
    c, _, cid = _client()
    _ask(c, cid, LAP)
    hist = [{"role": "user", "text": LAP}, {"role": "assistant", "text": "Bank A [S1]."}]
    ev = _ask(c, cid, message, hist)
    text = "".join(p for k, p in ev if k == "token")
    assert text.startswith(expect), text
    assert "₹2,00,000" in text                                             # the same value as in English
    assert dict(ev)["case"]["updated"] == ["Monthly Income"]


def test_with_the_switch_off_the_app_replies_stay_english(stubbed, monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "off")
    c, _, cid = _client()
    _ask(c, cid, LAP)
    ev = _ask(c, cid, "customer cha pagar 2 lakh ahe", [{"role": "user", "text": LAP},
                                                        {"role": "assistant", "text": "Bank A [S1]."}])
    text = "".join(p for k, p in ev if k == "token")
    assert text.startswith("Noted for Case 1 (LAP · Self-employed · Pune):") and "₹2,00,000" in text
