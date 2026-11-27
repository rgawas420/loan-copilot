"""Voice stage 5: New Chat by voice gives the same case and the same lender result as typing (VOICE_ASSISTANT_PROMPT
section 5, stage 5). For every loan type the questionnaire is walked twice through the real routes: once with what a
partner types, once with what voice sends after the read-back (app/rag/speech_text.readback) of what was said, in the
form the speech service writes it ("45,00,000", "411 001", "pata nahi"). The stored case and the rules-engine result
must be identical. No model: the rules engine matches without one."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.rag.questionnaire import LOAN_TYPES
from app.rag.speech_text import readback

# kind -> (typed, as the speech service writes it)
FORMS = {
    "money": ("45 lakh", "45,00,000"), "money_dk": ("Do Not Know", "pata nahi"), "count_dk": ("Do Not Know", "I don't know"),
    "money_list": ("40 lakh / 45 lakh", "40 lakh / 45 lakh"), "pin": ("411001", "411 001"),
    "mobile": ("9876500000", "98765 00000"), "cibil": ("780", "780"), "age": ("34", "34 years"),
    "years": ("5", "5 years"), "count": ("1", "1"), "percent": ("8.5", "8.5 percent"), "year": ("2021", "2021"),
    "date": ("15-03-2026", "15-03-2026"), "months": ("60", "60 months"), "months_long": ("240", "240 months"),
    "text": ("Test answer", "Test answer"),
}
LIMIT = 90


def _client():
    c = TestClient(app)
    c.post("/api/auth/register", json={"email": f"vnc-{uuid.uuid4().hex[:8]}@example.com", "name": "V",
                                       "password": "correct-horse"})
    return c


def _answer(c, case, key, value):
    r = c.post("/api/questionnaire/answer", json={"case": case, "key": key, "value": value})
    if r.status_code == 422 and isinstance(r.json()["detail"], dict) and r.json()["detail"].get("code") == "confirm_answer":
        r = c.post("/api/questionnaire/answer", json={"case": case, "key": key, "value": value, "confirm": True})
    assert r.status_code == 200, (key, value, r.text)
    return r.json()


def _same(a, b) -> bool:
    """Equal, or the same figures: every amount in the answer parses to the same number."""
    if a == b:
        return True
    from app.rag.eligibility import num, num_list
    if isinstance(a, str) and isinstance(b, str):
        la, lb = num_list(a) or [], num_list(b) or []
        if la and la == lb:
            return True
        return num(a) is not None and num(a) == num(b)
    return False


def _walk(c, loan_type, spoken: bool):
    """(case, answers sent) after answering every question."""
    r = c.post("/api/questionnaire/next", json={"case": {}}).json()
    sent = []
    for _ in range(LIMIT):
        q = r.get("question")
        if not q:
            return r["case"], sent
        kind = q.get("kind") or "text"
        if q["key"] == "loan_type":
            value = loan_type
        elif kind in ("choice", "multi"):
            value = q["options"][0]                      # a chip: the same tap either way (multi is ticked on screen)
        else:
            typed, said = FORMS.get(kind, FORMS["text"])
            if kind == "money_list":                      # as many amounts as the question lists (its placeholder)
                n = max(2, (q.get("placeholder") or "").count("/") + 1)
                typed = said = " / ".join(f"{10 + i} lakh" for i in range(n))
            value = typed
            if spoken:
                rb = readback(said, q, r["case"].get("loan_type"))
                assert rb["problem"] is None and rb["value"] is not None, (q["key"], kind, said, rb)
                if kind not in ("text",):
                    assert rb["confirm"], (q["key"], kind)  # every spoken figure is read back first
                value = rb["value"]
        sent.append((q["key"], value))
        r = _answer(c, r["case"], q["key"], value)
    raise AssertionError(f"{loan_type}: still asking after {LIMIT} answers")


def _new_flow_types():
    from app.core.config import get_settings
    s = get_settings()
    before = (s.new_questionnaire, s.new_loan_types)
    s.new_questionnaire, s.new_loan_types = "on", "on"
    try:
        q = TestClient(app).post("/api/questionnaire/next", json={"case": {}}).json()["question"]
        return list(q["options"]) if q and q["key"] == "loan_type" else []
    finally:
        s.new_questionnaire, s.new_loan_types = before


@pytest.mark.parametrize("loan_type", _new_flow_types())
def test_the_new_category_questionnaire_by_voice_equals_typed(loan_type, monkeypatch):
    """The same proof with NEW_QUESTIONNAIRE and NEW_LOAN_TYPES on (built, not yet switched on in production)."""
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "new_questionnaire", "on")
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")
    test_a_case_by_voice_equals_the_case_typed(loan_type)


@pytest.mark.parametrize("loan_type", LOAN_TYPES)
def test_a_case_by_voice_equals_the_case_typed(loan_type):
    c = _client()
    typed_case, typed_sent = _walk(c, loan_type, spoken=False)
    voice_case, voice_sent = _walk(c, loan_type, spoken=True)
    assert [k for k, _ in voice_sent] == [k for k, _ in typed_sent]          # the same questions, in the same order
    assert voice_case.keys() == typed_case.keys()
    for k, typed_v in typed_case.items():                # an answer is kept as written ("45 lakh" / "45,00,000"):
        assert _same(voice_case[k], typed_v), (k, voice_case[k], typed_v)    # the same value, figure by figure
    typed = c.post("/api/recommend", json={"case": typed_case}).json()
    voice = c.post("/api/recommend", json={"case": voice_case}).json()
    for k in ("status", "top_lender", "program", "indicative_eligibility", "missing_fields"):
        assert voice.get(k) == typed.get(k), (loan_type, k)
