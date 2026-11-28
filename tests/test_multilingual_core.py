"""Multilingual Stage 1 (MULTILINGUAL_PROMPT.md): number words, short answers, detection, the conversation's language,
the account's preference, the switch, the API and the answer log."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import indic_number_words as words, indic_numbers, indic_words, language
from app.rag import questionnaire as qn
from app.rag.eligibility import num, unknown_answer
from app.services import multilingual


# ------------------------------------------------------------------ number words
@pytest.mark.parametrize("text, value", [
    # Hindi / Marathi in English letters
    ("pachchees lakh", 25e5), ("pachees lakh", 25e5), ("pacchis lakh", 25e5), ("pachvis lakh", 25e5),
    ("pannas hazar", 5e4), ("pachas hazar", 5e4), ("chalis lakh", 40e5), ("ek lakh", 1e5), ("do lakh", 2e5),
    ("don lakh", 2e5), ("teen crore", 3e7), ("das hazar", 1e4), ("sattar lakh", 70e5), ("satara lakh", 17e5),
    ("dedh lakh", 1.5e5), ("dedh crore", 1.5e7), ("sava lakh", 1.25e5), ("savva lakh", 1.25e5),
    ("sava do lakh", 2.25e5), ("adhai lakh", 2.5e5), ("saade teen lakh", 3.5e5), ("paune do lakh", 1.75e5),
    ("saade 3 lakh", 3.5e5), ("paanch sau", 500), ("5 sau", 500), ("pachchees hazarachi", 25e3),
    # Devanagari, Hindi and Marathi
    ("पच्चीस लाख", 25e5), ("पंचवीस लाख", 25e5), ("पचास हज़ार", 5e4), ("पन्नास हजार", 5e4), ("एक लाख", 1e5),
    ("दोन लाख", 2e5), ("दो लाख", 2e5), ("दहा हजार", 1e4), ("सत्तर लाख", 70e5), ("सतरा लाख", 17e5),
    ("डेढ़ करोड़", 1.5e7), ("दीड कोटी", 1.5e7), ("सव्वा लाख", 1.25e5), ("अडीच लाख", 2.5e5), ("ढाई लाख", 2.5e5),
    ("साडेतीन लाख", 3.5e5), ("साढ़े तीन लाख", 3.5e5), ("पाचशे", 500), ("पांच सौ", 500), ("पचासी हज़ार", 85e3),
    ("पंच्याऐंशी हजार", 85e3), ("चौतीस", 34), ("चौंतीस", 34), ("chauntis", 34), ("बत्तीस वर्षे", 32),
])
def test_number_words(text, value):
    assert num(text) == pytest.approx(value)


@pytest.mark.parametrize("text", ["do", "car", "Saha", "teen", "sat", "bar", "tin", "NA", "No", "nil", "Salaried",
                                  "HDFC Bank", "Do Not Know", "Not Checked", "ek customer", "एक customer"])
def test_everyday_words_and_names_are_not_numbers(text):
    assert num(text) is None


@pytest.mark.parametrize("text, out", [
    ("customer cha pagar pachchees hazar ahe", "customer cha pagar 25 thousand ahe"),
    ("मला दोन लाख पाहिजे", "मला 2 lakh पाहिजे"),
    ("उम्र चौंतीस साल", "उम्र 34 साल"),
    ("saade teen lakh ka loan", "3.5 lakh ka loan"),
    ("do years ago", "do years ago"),                           # English: "do" is not a number before "years"
    ("car loan lakh", "car loan lakh"),
    ("Saha Enterprises", "Saha Enterprises"),                   # a name, never a figure
    ("एक customer आहे", "एक customer आहे"),                     # not before a unit: left as written
])
def test_number_words_change_only_before_a_unit(text, out):
    assert indic_numbers.normalise(text) == out


def test_skeleton_collisions_are_resolved_by_exact_spelling():
    assert words.word_value("सतरा") == 17 and words.word_value("सत्तर") == 70
    assert words.word_value("satara") == 17 and words.word_value("sattar") == 70
    # no other two numbers share a key: every Hindi and Marathi word 1-100 reads as its own number
    for table in (words.HI, words.MR):
        for n, w in enumerate(table, 1):
            assert words.word_value(w) == n, w


def test_questionnaire_answers_in_words():
    q = {x.key: x for x in qn.ALL_QUESTIONS}
    assert qn.validate(q["loan_amount"], "pachchees lakh") == ("25 lakh", None)
    assert qn.validate(q["loan_amount"], "पंचवीस लाख") == ("25 lakh", None)
    assert qn.validate(q["age"], "chauntis") == ("34", None)
    assert qn.validate(q["age"], "चौतीस वर्षे") == ("34", None)
    assert qn.validate(q["name"], "Saha")[0] == "Saha"                  # a name stays a name


# ------------------------------------------------------------------ figures traced to the partner's words
def test_traceable():
    assert indic_numbers.traceable("₹25,00,000", "customer la pachchees lakh pahije")
    assert indic_numbers.traceable(2_500_000, "कर्ज २५ लाख")
    assert indic_numbers.traceable("85 thousand", "पगार पचासी हज़ार")
    assert not indic_numbers.traceable("₹2,50,000", "customer la pachchees lakh pahije")
    assert not indic_numbers.traceable(100_000, "उत्पन्न १,०,००० (मासिक)")          # "1,0,000" is 10,000
    assert not indic_numbers.traceable(100_000, "income 10,000 a month")
    assert indic_numbers.traceable(0, "EMI 0") and not indic_numbers.traceable(None, "EMI 0")


# ------------------------------------------------------------------ short answers
@pytest.mark.parametrize("text, kind", [
    ("हो", "yes"), ("होय", "yes"), ("हाँ", "yes"), ("हां जी", "yes"), ("haan", "yes"), ("ho", "yes"),
    ("बरोबर आहे", "yes"), ("नाही", "no"), ("नहीं", "no"), ("nako", "no"), ("नको", "no"), ("nahi hai", "no"),
    ("माहित नाही", "dont_know"), ("माहीत नाही", "dont_know"), ("पता नहीं", "dont_know"), ("malum nahi", "dont_know"),
    ("mahit nahi", "dont_know"), ("ठाऊक नाही", "dont_know"), ("check nahi kela", "not_checked"),
    ("चेक नाही केला", "not_checked"), ("Salaried", None), ("25 lakh", None),
])
def test_answer_kinds(text, kind):
    assert indic_words.answer_kind(text) == kind


def test_options_and_unknowns_in_every_form():
    yn, ynd = ["Yes", "No"], ["Yes", "No", "Do Not Know"]
    assert qn.match_option(yn, "हो") == "Yes" and qn.match_option(yn, "नाही") == "No"
    assert qn.match_option(yn, "नहीं") == "No" and qn.match_option(yn, "nako") == "No"
    assert qn.match_option(ynd, "माहित नाही") == "Do Not Know" and qn.match_option(ynd, "पता नहीं") == "Do Not Know"
    assert qn.match_option(yn, "माहित नाही") is None                          # no such option: asked again
    assert unknown_answer("माहित नाही") and unknown_answer("malum nahi") and not unknown_answer("हो")
    cibil = next(x for x in qn.ALL_QUESTIONS if x.key == "cibil")
    assert qn.validate(cibil, "चेक नाही केला") == ("Not Checked", None)


def test_glossary_is_a_reviewable_draft():
    terms = indic_words.glossary()
    assert len(terms) >= 40 and all(t["status"] in ("draft", "approved") for t in terms)
    assert indic_words.term("हप्ता")["english"] == "EMI" and indic_words.term("pagar")["english"] == "salary"
    found = [t["english"] for t in indic_words.find_terms("customer cha pagar 85 hazar, hapta 18000 chalu ahe")]
    assert "salary" in found and "EMI" in found


# ------------------------------------------------------------------ detection
@pytest.mark.parametrize("text, lang", [
    ("personal loan ke liye kaunse documents chahiye?", "hi-latn"),
    ("personal loan sathi konte documents lagtat?", "mr-latn"),
    ("pagar 85000 ani EMI 30000 asel tar FOIR kiti?", "mr-latn"),
    ("aadhich 18000 cha hapta chalu ahe, loan hoil ka?", "mr-latn"),
    ("customer ki salary 85k hai, kitna loan milega?", "hi-latn"),
    ("ग्राहकाचा पगार ८५ हजार आहे, किती लोन मिळेल?", "mr"),
    ("ग्राहक की सैलरी 85 हज़ार है, कितना लोन मिलेगा?", "hi"),
    ("What is the HDFC home loan ROI for salaried?", None),
    ("Is the customer eligible for a PL of 10 lakh?", None),
    ("Show me bounced cheques in the statement", None),
    ("HDFC balance transfer policy give me in marathi", "mr"),
    ("Hindi mein batao HDFC ka ROI", "hi"),
])
def test_detection(text, lang):
    assert language.detect(text) == lang


@pytest.mark.parametrize("text, asked", [("answer in English please", "en"), ("मराठीत सांगा", "mr"),
                                         ("Hindi mein batao", "hi"), ("हिंदी में बताइए", "hi"),
                                         ("english madhe sang", "en"), ("what is the ROI?", None)])
def test_asked_for(text, asked):
    assert language.asked_for(text) == asked


@pytest.mark.parametrize("text, neutral", [
    ("25 lakh", True), ("780", True), ("411001", True), ("हो", True), ("haan", True), ("Salaried", True),
    ("Ready Possession", True), ("Kolte Patil", True), ("Do Not Know", True), ("", True),
    ("page 30", True), ("processing fee?", True), ("ok thanks", True),
    ("What is HDFC ROI?", False), ("Is it eligible?", False), ("answer in English", False), ("Which banks give LAP in Nashik for commercial property", False),
    ("ग्राहकाचा पगार ८५ हजार आहे", False),
])
def test_neutral_replies(text, neutral):
    assert language.is_neutral(text) == neutral


# ------------------------------------------------------------------ the conversation's language
def _account(role="user"):
    for _ in range(3):
        c = TestClient(app)
        u = c.post("/api/auth/register", json={"email": f"ml-{uuid.uuid4().hex[:8]}@example.com", "name": "ML",
                                               "password": "correct-horse"}).json()["user"]
        if u["role"] == role or role == "any":
            return c, u
    raise AssertionError("could not make the account")


@pytest.fixture
def ml_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "on")
    monkeypatch.setattr(get_settings(), "multilingual_only", "")


def test_a_marathi_conversation_keeps_its_language_for_short_replies(ml_on):
    _, u = _account()
    cid = f"c-{uuid.uuid4().hex[:6]}"
    d = multilingual.for_answer("ग्राहकाचा पगार ८५ हजार आहे, किती लोन मिळेल?", u["id"], cid)
    assert d.language == "mr" and d.translate
    for reply in ("25 lakh", "हो", "780", "Salaried", "Ready Possession"):
        d = multilingual.for_answer(reply, u["id"], cid)
        assert (d.language, d.source, d.translate) == ("mr", "conversation", False), reply
    d = multilingual.for_answer("answer in English please", u["id"], cid)
    assert d.language is None and d.source == "asked" and d.switched
    assert multilingual.for_answer("25 lakh", u["id"], cid).language is None          # English now
    d = multilingual.for_answer("customer cha pagar 85 hazar ahe, kiti loan milel?", u["id"], cid)
    assert d.language == "mr-latn" and d.switched                                      # the partner's script


def test_the_switch_off_behaves_as_before(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "off")
    _, u = _account()
    cid = f"c-{uuid.uuid4().hex[:6]}"
    multilingual.for_answer("ग्राहकाचा पगार ८५ हजार आहे", u["id"], cid)
    d = multilingual.for_answer("25 lakh", u["id"], cid)
    assert d.language is None and multilingual.conversation_language(u["id"], cid) is None


def test_shadow_decides_and_logs_but_answers_as_before(monkeypatch, caplog):
    monkeypatch.setattr(get_settings(), "multilingual", "shadow")
    _, u = _account()
    cid = f"c-{uuid.uuid4().hex[:6]}"
    multilingual.for_answer("ग्राहकाचा पगार ८५ हजार आहे", u["id"], cid)
    with caplog.at_level("INFO"):
        d = multilingual.for_answer("25 lakh", u["id"], cid)
    assert d.language is None and d.notes["shadow"] == "mr" and "would answer in mr" in caplog.text


def test_rollout_list(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "on")
    _, u = _account()
    monkeypatch.setattr(get_settings(), "multilingual_only", "admins")
    assert not multilingual.allowed(u)
    monkeypatch.setattr(get_settings(), "multilingual_only", u["email"])
    assert multilingual.allowed(u)


def test_preference_starts_a_new_conversation_and_is_per_account(ml_on):
    _, u = _account()
    _, other = _account()
    multilingual.set_preference(u["id"], "mr")
    d = multilingual.for_answer("25 lakh", u["id"], "new-chat")
    assert d.language == "mr" and d.source == "preference"
    assert multilingual.for_answer("25 lakh", other["id"], "new-chat").language is None
    # what the partner writes still wins over the preference
    assert multilingual.for_answer("What is HDFC ROI for salaried?", u["id"], "new-chat-2").language is None
    with pytest.raises(ValueError):
        multilingual.set_preference(u["id"], "fr")


def test_a_conversations_language_belongs_to_its_owner_and_is_deleted_with_it(ml_on):
    c, u = _account()
    _, other = _account()
    conv = c.post("/api/conversations", json={"title": "Marathi case"}).json()
    multilingual.for_answer("ग्राहकाचा पगार ८५ हजार आहे", u["id"], conv["id"])
    assert multilingual.conversation_language(u["id"], conv["id"])["language"] == "mr"
    assert multilingual.conversation_language(other["id"], conv["id"]) is None
    assert multilingual.for_answer("25 lakh", other["id"], conv["id"]).language is None
    assert c.delete(f"/api/conversations/{conv['id']}").status_code == 200
    assert multilingual.conversation_language(u["id"], conv["id"]) is None


# ------------------------------------------------------------------ API
def test_language_api(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "off")
    c, u = _account()
    r = c.get("/api/language").json()
    assert r["available"] is False and r["mode"] == "off"
    assert c.put("/api/language", json={"language": "mr"}).status_code == 404
    monkeypatch.setattr(get_settings(), "multilingual", "on")
    monkeypatch.setattr(get_settings(), "multilingual_only", "")
    r = c.get("/api/language").json()
    assert r["available"] and r["preference"] == "auto"
    assert [o["value"] for o in r["options"]] == ["auto", "en", "hi", "mr"]
    assert c.put("/api/language", json={"language": "mr"}).json() == {"preference": "mr"}
    assert c.get("/api/language").json()["preference"] == "mr"
    assert c.put("/api/language", json={"language": "fr"}).status_code == 422
    multilingual.for_answer("customer ki salary 85k hai, kitna loan milega?", u["id"], "conv-api")
    assert c.get("/api/language", params={"conversation_id": "conv-api"}).json()["conversation"]["language"] == "hi-latn"
    assert TestClient(app).get("/api/language").status_code == 401
    assert TestClient(app).get("/api/health").json()["multilingual"] == "on"


# ------------------------------------------------------------------ answer log
def test_the_answer_log_keeps_the_answer_language_and_the_english(ml_on, monkeypatch):
    from app.services import answer_log
    from app.services.db import transaction
    _, u = _account()
    monkeypatch.setattr(answer_log, "should_log", lambda uid, source: True)
    monkeypatch.setattr(answer_log, "_maybe_judge", lambda *a: None)
    q = "ग्राहकाचा पगार ८५ हजार आहे, किती लोन मिळेल?"
    d = multilingual.for_answer(q, u["id"], "conv-log")
    d.notes["english"] = "The customer's salary is 85 thousand, how much loan will they get?"
    rid = answer_log.record(u, "chat", "answer", q, "उत्तर", conversation_id="conv-log", message_id="m1")
    with transaction() as c:
        row = dict(c.execute("SELECT language, answer_language, working_text, language_source FROM answer_log "
                             "WHERE id=?", (rid,)).fetchone())
    assert row == {"language": "mr", "answer_language": "mr", "language_source": "message",
                   "working_text": "The customer's salary is 85 thousand, how much loan will they get?"}
