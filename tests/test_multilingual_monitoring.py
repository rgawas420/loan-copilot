"""Multilingual Stage 8 (MULTILINGUAL_PROMPT.md): admin views. Answer monitoring shows the answer's language and the
English the app worked from; usage and cost are reported per answer language."""
import uuid
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.rag import metering
from app.services import answer_log, multilingual, usage
from app.services.db import iso, now, transaction


@pytest.fixture
def ml_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "on")
    monkeypatch.setattr(get_settings(), "multilingual_only", "")


def _user():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    return c.post("/api/auth/register", json={"email": f"mlm-{uuid.uuid4().hex[:8]}@example.com", "name": "MLM",
                                              "password": "correct-horse"}).json()["user"]


def _request(feature: str = "chat") -> usage.Reservation:
    """An open AI request as reserve() leaves it (no plan: the ledger row counts no allowance)."""
    rid = uuid.uuid4().hex[:24]
    t = now()
    with transaction() as c:
        c.execute("INSERT INTO ai_requests(id, user_id, feature, reserved_tokens, status, created, expires) "
                  "VALUES (?,?,?,?,?,?,?)", (rid, None, feature, 0, "reserved", iso(t), iso(t + timedelta(minutes=5))))
    return usage.Reservation(rid, None, feature, 0)


def _language_of(rid: str):
    with transaction() as c:
        return c.execute("SELECT language FROM ai_requests WHERE id=?", (rid,)).fetchone()["language"]


# ------------------------------------------------------------------ the request's language
@pytest.mark.parametrize("text, lang", [
    ("ग्राहकाचा पगार ८५ हजार आहे, किती लोन मिळेल?", "mr"),
    ("customer ki salary 85k hai, kitna loan milega?", "hi-latn"),
    ("What is the processing fee for SBI home loan?", "en"),
])
def test_the_answer_language_is_noted_on_the_metered_request(ml_on, text, lang):
    u = _user()
    res = _request()
    with metering.metered(metering.Meter(res)):
        multilingual.for_answer(text, u["id"], f"c-{uuid.uuid4().hex[:6]}")
    assert _language_of(res.id) == lang


def test_a_short_reply_is_noted_in_the_conversations_language(ml_on):
    u = _user()
    cid = f"c-{uuid.uuid4().hex[:6]}"
    multilingual.for_answer("ग्राहकाचा पगार ८५ हजार आहे, किती लोन मिळेल?", u["id"], cid)
    res = _request()
    with metering.metered(metering.Meter(res)):
        multilingual.for_answer("25 lakh", u["id"], cid)
    assert _language_of(res.id) == "mr"


def test_with_the_switch_off_the_messages_own_language_is_noted(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "off")
    res = _request()
    with metering.metered(metering.Meter(res)):
        multilingual.for_answer("customer ki salary 85k hai, kitna loan milega?", None, None)
    assert _language_of(res.id) == "hi-latn"


def test_no_request_in_context_and_a_failing_tag_never_break_the_answer(ml_on, monkeypatch):
    assert multilingual.for_answer("loan kitna milega?", None, None).language == "hi-latn"
    monkeypatch.setattr(usage, "transaction", lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    with metering.metered(metering.Meter(usage.Reservation("missing", None, "chat", 0))):
        assert multilingual.for_answer("loan kitna milega?", None, None).language == "hi-latn"


# ------------------------------------------------------------------ cost per language
def test_usage_and_cost_are_reported_per_answer_language(ml_on):
    since = iso(now() - timedelta(minutes=1))
    fx = 90.0
    with transaction() as c:
        before = {r["language"]: r for r in usage.by_language(c, since, fx)}
    made = {"mr": 2, "en": 1}
    for lang, n in made.items():
        for _ in range(n):
            res = _request("chat" if lang == "mr" else "doc_chat")
            usage.tag_language(res.id, lang)
            usage.record(res, provider="openai", model="gpt-5-mini", input_tokens=4000, output_tokens=1000,
                         purpose="answer")
            usage.record(res, provider="openai", model="gpt-5-mini", input_tokens=500, output_tokens=100,
                         purpose="query_rewrite")
    other = _request("intake")                           # not an answer: never in the language report
    usage.tag_language(other.id, "hi")
    usage.record(other, provider="openai", model="gpt-5-mini", input_tokens=900, output_tokens=100, purpose="intake")
    with transaction() as c:
        after = {r["language"]: r for r in usage.by_language(c, since, fx)}
    for lang, n in made.items():
        b = before.get(lang, {"answers": 0, "calls": 0, "total_tokens": 0, "cost_inr": 0})
        a = after[lang]
        assert a["answers"] - b["answers"] == n
        assert a["calls"] - b["calls"] == 2 * n
        assert a["total_tokens"] - b["total_tokens"] == 5600 * n
        assert a["cost_inr"] > b["cost_inr"]
        assert a["cost_per_answer_inr"] == pytest.approx(a["cost_inr"] / a["answers"], abs=0.01)
    assert after.get("hi", {"answers": 0})["answers"] == before.get("hi", {"answers": 0})["answers"]


def test_the_billing_overview_carries_the_language_table():
    res = _request()
    usage.tag_language(res.id, "mr-latn")
    usage.record(res, provider="openai", model="gpt-5-mini", input_tokens=100, output_tokens=50, purpose="answer")
    rows = {r["language"]: r for r in usage.admin_overview()["languages"]}
    assert rows["mr-latn"]["answers"] >= 1 and set(rows["mr-latn"]) == {
        "language", "answers", "calls", "total_tokens", "cost_inr", "cost_per_answer_inr"}


# ------------------------------------------------------------------ answer monitoring
@pytest.fixture
def logged(ml_on, monkeypatch):
    monkeypatch.setattr(answer_log, "should_log", lambda uid, source: True)
    monkeypatch.setattr(answer_log, "_maybe_judge", lambda *a: None)
    u = _user()
    cid = f"c-{uuid.uuid4().hex[:6]}"
    q = "ग्राहकाचा पगार ८५ हजार आहे, किती लोन मिळेल?"
    d = multilingual.for_answer(q, u["id"], cid)
    marker = uuid.uuid4().hex[:8]
    d.notes["english"] = f"The customer's salary is 85 thousand, how much loan will they get? {marker}"
    rid = answer_log.record(u, "chat", "answer", q, "उत्तर", conversation_id=cid, message_id="m1")
    return {"user": u, "id": rid, "marker": marker}


def test_the_answer_list_shows_and_filters_by_answer_language(logged):
    uid = logged["user"]["id"]
    items = answer_log.answers({"user_id": uid, "answer_language": "mr"})["items"]
    assert [r["id"] for r in items] == [logged["id"]]
    assert items[0]["answer_language"] == "mr" and items[0]["language"] == "mr"
    assert answer_log.answers({"user_id": uid, "answer_language": "hi"})["items"] == []


def test_an_english_search_finds_a_marathi_question_by_its_english(logged):
    items = answer_log.answers({"q": logged["marker"]})["items"]
    assert [r["id"] for r in items] == [logged["id"]]


def test_the_answer_detail_has_the_english_worked_from(logged):
    d = answer_log.answer(logged["id"], {"id": logged["user"]["id"], "name": "Admin"})
    assert d["answer_language"] == "mr" and d["language_source"] == "message"
    assert d["working_text"].startswith("The customer's salary is 85 thousand")


def test_the_overview_breaks_answers_down_by_answer_language(logged):
    rows = {r["name"]: r for r in answer_log.overview(1)["by"]["answer_language"]}
    assert rows["mr"]["answers"] >= 1


def test_the_csv_export_has_the_answer_language(logged):
    csv = answer_log.export_csv({"user_id": logged["user"]["id"]}, {"id": logged["user"]["id"], "name": "Admin"})
    head, row = csv.splitlines()[:2]
    assert "answer_language" in head.split(",")
    assert row.split(",")[head.split(",").index("answer_language")] == "mr"
