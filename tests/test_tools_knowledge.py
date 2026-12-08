"""Tools > 9paisa Knowledge Series (PARTNER_TOOLS_PROMPT.md Stage 2): the starter drafts, admin writing, translation,
approval and versions, what readers see, the loans-only notice, the switches and permissions."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import knowledge_seed
from app.services import accounts, knowledge


def _client(role=None, kind="partner"):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"kn-{uuid.uuid4().hex[:8]}@example.com", "name": "K",
                                           "password": "correct-horse", "account_type": kind})
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    if role:
        accounts.update_user(u["id"], -1, role=role)
    return c


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    monkeypatch.setattr(get_settings(), "tool_knowledge", "on")


def _lesson(admin, slug):
    return next(x for x in admin.get("/api/admin/knowledge").json()["lessons"] if x["slug"] == slug)


# ------------------------------------------------------------------ starter lessons
def test_starter_lessons_are_loans_only_drafts_loaded_once():
    assert len(knowledge_seed.LESSONS) == 20 and len({x["slug"] for x in knowledge_seed.LESSONS}) == 20
    for x in knowledge_seed.LESSONS:
        assert x["topic"] in knowledge_seed.TOPICS and x["level"] in knowledge.LEVELS
        assert set(x["tools"]) <= set(knowledge.CALCULATORS)
        assert 3 <= len(x["title"]) <= 120 and len(x["summary"]) <= 300 and 200 < len(x["body"]) < 20000
        assert not knowledge._OFF_TOPIC.search(x["title"])
    assert knowledge.load_seed() == 0                               # already loaded at start-up: nothing added
    stored = {x["slug"]: x for x in knowledge.list_admin()}
    assert {x["slug"] for x in knowledge_seed.LESSONS} <= set(stored)
    assert stored["foir"]["status"] in ("draft", "published", "hidden")


def test_drafts_are_never_shown_to_readers():
    seeded = {x["slug"] for x in knowledge_seed.LESSONS}
    drafts = {x["slug"] for x in knowledge.list_admin() if x["status"] == "draft"}
    shown = {x["slug"] for x in knowledge.public_list()["lessons"]}
    assert not (drafts & shown) and (seeded - drafts) >= (shown & seeded)


def test_the_emi_lesson_quotes_the_apps_own_figures():
    from app.rag.eligibility import emi
    body = next(x for x in knowledge_seed.LESSONS if x["slug"] == "emi-tenure")["body"]
    assert f"₹{round(emi(2_500_000, 9.5, 10)):,}" in body and "₹23,303" in body


# ------------------------------------------------------------------ admin flow
def test_write_translate_approve_edit_hide(on):
    admin, reader = _client("admin"), _client()
    new = admin.post("/api/admin/knowledge", json={"topic": "Loan basics", "level": "Basic", "tools": ["emi"], "texts": {
        "en": {"title": "Processing fees explained", "summary": "What the fee is.",
               "body": "A **processing fee** is charged by the lender to assess the loan application."}}})
    assert new.status_code == 200, new.text
    lid, slug = new.json()["id"], new.json()["slug"]
    assert slug == "processing-fees-explained" and new.json()["status"] == "draft"
    assert reader.get(f"/api/tools/knowledge/{slug}").status_code == 404           # a draft is not readable

    v1 = admin.post(f"/api/admin/knowledge/{lid}/approve").json()
    assert v1["status"] == "published" and v1["version"] == 1 and not v1["changed"]
    got = reader.get(f"/api/tools/knowledge/{slug}", params={"lang": "hi"}).json()
    assert got["title"] == "Processing fees explained" and got["lang"] == "en"        # no Hindi yet: English

    edit = admin.put(f"/api/admin/knowledge/{lid}", json={"texts": {
        "en": {"title": "Processing fees", "summary": "What the fee is.", "body": "Changed text that readers must not see yet."},
        "hi": {"title": "प्रोसेसिंग फ़ीस", "summary": "", "body": "प्रोसेसिंग फ़ीस लेंडर लोन आवेदन की जाँच के लिए लेता है।"}}})
    assert edit.status_code == 200 and edit.json()["changed"] and edit.json()["languages"] == ["en", "hi"]
    assert reader.get(f"/api/tools/knowledge/{slug}").json()["title"] == "Processing fees explained"  # still v1
    assert admin.get(f"/api/admin/knowledge/{lid}/preview").json()["title"] == "Processing fees"

    v2 = admin.post(f"/api/admin/knowledge/{lid}/approve").json()
    assert v2["version"] == 2 and not v2["changed"]
    assert reader.get(f"/api/tools/knowledge/{slug}", params={"lang": "hi"}).json()["title"] == "प्रोसेसिंग फ़ीस"
    assert reader.get(f"/api/tools/knowledge/{slug}", params={"lang": "mr"}).json()["lang"] == "en"
    hist = admin.get(f"/api/admin/knowledge/{lid}/versions").json()["versions"]
    assert [h["version"] for h in hist] == [2, 1]
    assert hist[1]["snapshot"]["texts"]["en"]["title"] == "Processing fees explained"

    assert admin.post(f"/api/admin/knowledge/{lid}/hide").json()["status"] == "hidden"
    assert reader.get(f"/api/tools/knowledge/{slug}").status_code == 404
    assert admin.post(f"/api/admin/knowledge/{lid}/show").json()["status"] == "published"
    assert admin.delete(f"/api/admin/knowledge/{lid}").status_code == 422             # published: hide, never delete
    acts = {a["action"] for a in admin.get("/api/admin/activity").json()["activity"]}
    assert {"knowledge_created", "knowledge_edited", "knowledge_approved", "knowledge_hidden"} <= acts


def test_bad_input_and_draft_delete_stays_deleted(on):
    admin = _client("admin")
    bad = admin.post("/api/admin/knowledge", json={"topic": "Stocks", "level": "Expert", "tools": ["sip"],
                                                   "texts": {"en": {"title": "x", "body": "short"}, "ta": None}})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "lesson_input"
    assert admin.post("/api/admin/knowledge", json={"topic": "Loan basics", "level": "Basic", "texts": {}}).status_code == 422
    d = admin.post("/api/admin/knowledge", json={"topic": "Loan types", "level": "Basic", "texts": {
        "en": {"title": "A draft to delete", "body": "This draft will be deleted by the admin."}}}).json()
    assert admin.put(f"/api/admin/knowledge/{d['id']}", json={"texts": {"en": None}}).status_code == 422
    assert admin.post(f"/api/admin/knowledge/{d['id']}/show").status_code == 422      # never approved
    assert admin.delete(f"/api/admin/knowledge/{d['id']}").status_code == 200
    assert admin.put(f"/api/admin/knowledge/{d['id']}", json={"level": "Basic"}).status_code == 404
    seeded = _lesson(admin, "gold-loan")
    if seeded["status"] == "draft":
        assert admin.delete(f"/api/admin/knowledge/{seeded['id']}").status_code == 200
        knowledge.load_seed()
        assert "gold-loan" not in {x["slug"] for x in knowledge.list_admin()}         # not brought back


def test_reorder(on):
    admin = _client("admin")
    ids = [x["id"] for x in admin.get("/api/admin/knowledge").json()["lessons"]]
    flipped = admin.post("/api/admin/knowledge/reorder", json={"ids": ids[::-1]}).json()["lessons"]
    assert [x["id"] for x in flipped] == ids[::-1]
    assert admin.post("/api/admin/knowledge/reorder", json={"ids": [ids[0], ids[0]]}).status_code == 422
    admin.post("/api/admin/knowledge/reorder", json={"ids": ids})


# ------------------------------------------------------------------ readers
def test_list_search_topics_and_loans_only_notice(on):
    admin, reader = _client("admin"), _client()
    for slug in ("foir", "ltv", "cibil-score"):
        admin.post(f"/api/admin/knowledge/{_lesson(admin, slug)['id']}/approve")
    data = reader.get("/api/tools/knowledge").json()
    slugs = [x["slug"] for x in data["lessons"]]
    assert {"foir", "ltv", "cibil-score"} <= set(slugs) and "body" not in data["lessons"][0]
    assert data["topics"][0] == "Credit score"                                         # the series' own order
    assert [x["slug"] for x in reader.get("/api/tools/knowledge", params={"q": "margin money"}).json()["lessons"]] == ["ltv"]
    off = reader.get("/api/tools/knowledge", params={"q": "best crypto to buy"}).json()
    assert off["lessons"] == [] and off["notice"] == knowledge.LOANS_ONLY
    assert reader.get("/api/tools/knowledge", params={"q": "zzzz"}).json()["notice"] == ""
    lesson = reader.get("/api/tools/knowledge/foir").json()
    assert lesson["tools"] == ["foir"] and "FOIR" in lesson["body"]


def test_switches_and_access(monkeypatch):
    reader, admin = _client(), _client("admin")
    assert reader.get("/api/tools/knowledge").status_code == 404                       # all off
    assert admin.get("/api/admin/knowledge").status_code == 404
    assert admin.get("/api/admin/knowledge/status").json()["mode"] == "off"
    assert reader.get("/api/admin/knowledge/status").status_code == 403
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    monkeypatch.setattr(get_settings(), "tool_knowledge", "admin")
    assert all(t["id"] != "knowledge" for t in reader.get("/api/tools").json()["tools"])
    assert reader.get("/api/tools/knowledge").status_code == 404
    k = next(t for t in admin.get("/api/tools").json()["tools"] if t["id"] == "knowledge")
    assert k["preview"] is True and admin.get("/api/tools/knowledge").status_code == 200
    assert reader.post("/api/admin/knowledge", json={}).status_code == 403
    monkeypatch.setattr(get_settings(), "tool_knowledge", "on")
    assert any(t["id"] == "knowledge" for t in reader.get("/api/tools").json()["tools"])
    monkeypatch.setattr(get_settings(), "account_types", "on")
    customer = _client(kind="customer")
    assert customer.get("/api/tools/knowledge").status_code == 200
