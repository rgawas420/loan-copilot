"""Multilingual Stage 4 (MULTILINGUAL_PROMPT.md): the questionnaire in Hindi and Marathi. Questions, options and
messages come from the draft catalogue (app/assets/language/questions.json); answers in any language and script reach
the same stored case as English, so the rules engine sees the same customer."""
import json
import re
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import localise
from app.rag import questionnaire as qn
from app.rag.questionnaire import NeedsConfirm, apply_answer, next_question

# English answer per key; each language's form of the same answer (words, Devanagari digits, translated labels)
EN = {"loan_type": "Home Loan", "loan_amount": "45 lakh", "pin": "411001", "age": "34", "cibil": "780",
      "net_salary": "1.5 lakh", "gross_salary": "2 lakh", "agreement_value": "70 lakh", "own_contribution": "25 lakh",
      "market_value": "70 lakh", "existing_emi": "0", "prop_pin": "411001", "current_job_years": "5",
      "total_exp_years": "5", "name": "Rahul Test", "mobile": "9876500000", "employer": "Infosys",
      "designation": "Senior Engineer", "salary_bank": "HDFC Bank", "builder": "Kolte Patil"}
FORMS = {
    "mr": {"loan_amount": "पंचेचाळीस लाख", "pin": "४११००१", "age": "चौतीस", "cibil": "७८०", "net_salary": "दीड लाख",
           "gross_salary": "दोन लाख", "agreement_value": "सत्तर लाख", "own_contribution": "पंचवीस लाख",
           "market_value": "सत्तर लाख", "prop_pin": "४११००१", "current_job_years": "पाच वर्षे", "total_exp_years": "५"},
    "hi": {"loan_amount": "पैंतालीस लाख", "pin": "४११००१", "age": "चौंतीस", "cibil": "७८०", "net_salary": "डेढ़ लाख",
           "gross_salary": "दो लाख", "agreement_value": "सत्तर लाख", "own_contribution": "पच्चीस लाख",
           "market_value": "सत्तर लाख", "prop_pin": "411001", "current_job_years": "पांच साल", "total_exp_years": "5"},
    "hi-latn": {"loan_amount": "paintalis lakh", "age": "chauntis", "net_salary": "dedh lakh", "gross_salary": "do lakh",
                "agreement_value": "sattar lakh", "own_contribution": "pachchees lakh", "market_value": "sattar lakh",
                "current_job_years": "paanch saal"},
    "mr-latn": {"loan_amount": "panchechalis lakh", "age": "chautis", "net_salary": "didh lakh",
                "gross_salary": "don lakh", "agreement_value": "sattar lakh", "own_contribution": "pachvis lakh",
                "market_value": "sattar lakh", "current_job_years": "pach varshe"},
}
YES_NO = {"mr": ("हो", "नाही"), "hi": ("हाँ", "नहीं"), "hi-latn": ("haan", "nahi"), "mr-latn": ("ho", "nahi")}
PREFER = ["No", "Salaried", "Ready Possession", "Resale", "Flat", "Normal", "Bank Transfer", "NA"]


def _answer(q, lang):
    if q.key in EN:
        return (FORMS.get(lang, {}).get(q.key) or EN[q.key]) if lang else EN[q.key]
    opts = q.options or []
    if opts:
        pick = next((o for o in PREFER if o in opts), opts[0])
        if lang and pick in ("Yes", "No"):
            return YES_NO[lang][0 if pick == "Yes" else 1]
        return localise.ui(pick, lang) if lang else pick           # the label the partner sees, in their language
    kind = qn.kind_of(q)
    return {"money": "0" if "emi" in q.key else "10 lakh", "count": "0", "years": "5", "age": "34", "pin": "411001",
            "mobile": "9876500000", "months": "60", "months_long": "240", "date": "15-03-2026", "year": "2020",
            "percent": "10", "money_list": "40 lakh / 45 lakh"}.get(kind.replace("_dk", ""), "Test")


def walk(lang=None, limit=90):
    case = {}
    for _ in range(limit):
        q = next_question(case)
        if q is None:
            return case
        value = _answer(q, lang)
        new, err = apply_answer(dict(case), q.key, value, False, False)
        if isinstance(err, NeedsConfirm):
            new, err = apply_answer(dict(case), q.key, value, False, True)
        assert not err, (lang, q.key, value, err)
        case = new
    raise AssertionError("the questionnaire did not finish")


@pytest.mark.parametrize("lang", ["mr", "hi", "hi-latn", "mr-latn"])
def test_a_case_answered_in_any_language_is_the_same_case(lang):
    english = walk(None)
    other = walk(lang)
    assert english["loan_type"] == "Home Loan" and len(english) > 15
    for k in english:
        a, b = english[k], other.get(k)
        if qn.kind_of(next((q for q in qn.ALL_QUESTIONS if q.key == k), qn.Q(k, ""))) == "money" or k in FORMS["mr"]:
            from app.rag.eligibility import num
            assert num(a) == num(b), (lang, k, a, b)          # stored as read: "पंचेचाळीस लाख" -> "45 lakh"
        else:
            assert a == b, (lang, k, a, b)                     # options canonical, names as typed


def test_the_rules_engine_sees_the_same_customer():
    from app.rag.rules import match
    english = walk(None)
    for lang in ("mr", "hi-latn"):
        got = match(walk(lang))
        want = match(english)
        key = lambda rs: [(r["program_id"], r["status"], r.get("max_loan")) for r in rs]
        assert want and key(got) == key(want)


@pytest.mark.parametrize("label, option, options", [
    ("नोकरी", "Salaried", ["Salaried", "Self-Employed Professional", "Self-Employed Business"]),
    ("dhanda", "Self-Employed Business", ["Salaried", "Self-Employed Professional", "Self-Employed Business"]),
    ("doctor", "Self-Employed Professional", ["Salaried", "Self-Employed Professional", "Self-Employed Business"]),
    ("तयार आहे", "Ready Possession", ["Ready Possession", "Under Construction"]),
    ("बांधकाम चालू आहे", "Under Construction", ["Ready Possession", "Under Construction"]),
    ("under construction hai", "Under Construction", ["Ready Possession", "Under Construction"]),
])
def test_answers_in_any_language_map_to_the_option(label, option, options):
    assert qn.match_option(options, label) == option


def test_every_translated_option_label_maps_back_to_its_option():
    for q in qn.ALL_QUESTIONS:
        for o in q.options or []:
            for lang in localise.LANGS:
                shown = localise.ui(o, lang)
                if shown != o:
                    assert qn.match_option(q.options, shown) == o, (q.key, o, lang, shown)


@pytest.mark.parametrize("value", ["HDFC Bank", "Rina", "Saha", "xyz"])
def test_what_maps_to_nothing_is_asked_again(value):
    assert qn.match_option(["Salaried", "Self-Employed Professional", "Self-Employed Business"], value) is None


# ------------------------------------------------------------------ the catalogue
def test_the_catalogue_lines_keep_placeholders_digits_and_script():
    entries = localise.questions_catalogue()
    assert len(entries) > 1000
    for e in entries:
        names = set(re.findall(r"\{\w+\}", e["en"]))
        assert e.get("status") in ("draft", "approved")
        for lang in localise.LANGS:
            t = e.get(lang)
            if not t:
                continue
            assert set(re.findall(r"\{\w+\}", t)) == names, (lang, e["en"])
            if lang.endswith("-latn"):
                # Latin script: no Devanagari, and nothing non-ASCII but ₹, · or punctuation the English line has too
                # (the 9PAISA template headings use an en dash: "ABB – Last 6 Months")
                odd = {ch for ch in t if not ch.isascii() and ch not in "₹·" and ch not in e["en"]}
                assert not re.search(r"[ऀ-ॿ]", t) and not odd, (lang, t, odd)
            else:
                assert not re.search(r"्(?=[\s.,;:!?)\"'।]|$)|य़", t), (lang, t)


def test_questions_and_messages_translate():
    assert localise.ui("What is the customer profile?", "mr") == "ग्राहकाची प्रोफाइल काय आहे?"
    assert localise.ui("17 more questions to answer before lenders can be matched. Every question is required.",
                       "mr").startswith("अजून 17 प्रश्न बाकी आहेत")
    assert "18" in localise.ui("Age must be between 18 and 80 years, e.g. 35.", "hi")
    assert localise.ui("HDFC Bank", "mr") == "HDFC Bank"                     # a name is never translated
    assert localise.ui("What is the customer profile?", None) == "What is the customer profile?"


# ------------------------------------------------------------------ API
def _client():
    for _ in range(3):
        c = TestClient(app)
        u = c.post("/api/auth/register", json={"email": f"q-{uuid.uuid4().hex[:8]}@example.com", "name": "Q",
                                               "password": "correct-horse"}).json()["user"]
        if u["role"] != "admin":
            return c
    return c


CASE = {"loan_type": "Home Loan", "loan_amount": "45 lakh", "pin": "411001", "age": "34"}


def test_api_in_marathi(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "on")
    monkeypatch.setattr(get_settings(), "multilingual_only", "")
    c = _client()
    r = c.post("/api/questionnaire/next", json={"case": CASE, "language": "mr"}).json()
    q = r["question"]
    assert q["key"] == "profile" and q["text"] == "ग्राहकाची प्रोफाइल काय आहे?"
    assert q["options"] == ["Salaried", "Self-Employed Professional", "Self-Employed Business"]   # values unchanged
    assert len(q["option_labels"]) == 3 and r["language"] == "mr" and "अजून" in r["message"]
    # an answer typed in Marathi: mapped to the option, and the next question comes in Marathi without being asked
    r = c.post("/api/questionnaire/answer", json={"case": CASE, "key": "profile", "value": "नोकरी"}).json()
    assert r["case"]["profile"] == "Salaried" and r["language"] == "mr"
    # an error in Marathi
    r = c.post("/api/questionnaire/answer", json={"case": CASE, "key": "profile", "value": "xyz", "language": "mr"})
    assert r.status_code == 422 and "एक निवडा" in json.dumps(r.json(), ensure_ascii=False)


def test_api_with_the_switch_off_is_english(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "off")
    c = _client()
    r = c.post("/api/questionnaire/next", json={"case": CASE, "language": "mr"}).json()
    assert r["question"]["text"] == "What is the customer profile?" and "option_labels" not in r["question"]
    r = c.post("/api/questionnaire/answer", json={"case": CASE, "key": "profile", "value": "नोकरी"}).json()
    assert r["case"]["profile"] == "Salaried"                  # the answer is still understood
    assert "language" not in r


@pytest.mark.parametrize("loan_type", ["Personal Loan", "LAP", "Business Loan", "Car Loan"])
@pytest.mark.parametrize("lang", ["mr", "hi"])
def test_other_loan_types_reach_the_same_case(loan_type, lang, monkeypatch):
    monkeypatch.setitem(EN, "loan_type", loan_type)
    english, other = walk(None), walk(lang)
    from app.rag.eligibility import num
    assert english["loan_type"] in (loan_type, "New Car")              # "Car Loan" is stored as New Car
    for k, a in english.items():
        b = other.get(k)
        assert a == b or (num(a) is not None and num(a) == num(b)), (loan_type, lang, k, a, b)
