"""Voice v2 stage 5 (VOICE_V2_PLAN.md): voice history. A voice chat is an ordinary chat; what voice adds is one row per
voice session (length, spoken questions, language, loan type), recorded and read only by the chat's owner (not a
teammate, not another team), deleted with the chat and the account, and shown only with VOICE_V2 on."""
import json
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.services import billing, teams
from app.services.db import transaction
from tests.test_voice_service import _user

STATES_JS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "voice" / "states.js"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "voice_assistant", "on")
    monkeypatch.setattr(s, "voice_assistant_only", "")
    monkeypatch.setattr(s, "voice_v2", "on")


def _chat(c, title="Home loan for Pune flat", spoken="What LTV does HDFC give on a resale flat?"):
    data = {"messages": [{"id": "u1", "role": "user", "text": spoken, "mode": "kb", "via": "voice"},
                         {"id": "a1", "role": "assistant", "kind": "answer", "text": "Up to 80 percent."}]}
    r = c.post("/api/conversations", json={"title": title, "data": data})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _record(c, cid, seconds=125.4, turns=3, language="hi", loan_type="Home Loan"):
    return c.post("/api/voice/sessions", json={"conversation_id": cid, "seconds": seconds, "turns": turns,
                                               "language": language, "loan_type": loan_type})


def _list(c, **params):
    r = c.get("/api/conversations", params=params)
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["conversations"]}


def _rows(user_id):
    with transaction() as db:
        return [dict(r) for r in db.execute("SELECT * FROM voice_sessions WHERE user_id=?", (user_id,))]


def test_a_voice_session_marks_the_chat_and_adds_up():
    c, _ = _user(minutes=60)
    voice_chat, typed_chat = _chat(c), _chat(c, "Typed only")
    r = _record(c, voice_chat)
    assert r.status_code == 200, r.text
    assert r.json()["voice"] == {"sessions": 1, "seconds": 125.4, "turns": 3, "language": "hi",
                                 "loan_type": "Home Loan", "last": r.json()["voice"]["last"]}
    _record(c, voice_chat, seconds=30, turns=1, language="mr", loan_type="")
    listed = _list(c)
    v = listed[voice_chat]["voice"]
    assert (v["sessions"], v["seconds"], v["turns"], v["language"], v["loan_type"]) == (2, 155.4, 4, "mr", "Home Loan")
    assert listed[typed_chat]["voice"] is None                          # every chat says whether it is a voice chat


def test_the_voice_filter_and_search_find_spoken_words():
    c, _ = _user(minutes=60)
    voice_chat, typed_chat = _chat(c), _chat(c, "Typed only", spoken="Car loan for a used Swift")
    _record(c, voice_chat)
    assert set(_list(c, voice="true")) == {voice_chat}
    assert set(_list(c, q="resale flat")) == {voice_chat}                # the spoken question is the chat's text
    assert set(_list(c, q="swift", voice="true")) == set()
    assert typed_chat in _list(c)


def test_nothing_is_kept_when_nothing_was_said_and_values_are_checked():
    c, u = _user(minutes=60)
    cid = _chat(c)
    assert _record(c, cid, turns=0).json() == {"voice": None}
    assert _rows(u["id"]) == []
    assert _record(c, cid, seconds=-1).status_code == 422
    assert _record(c, cid, language="fr").status_code == 422
    assert _record(c, cid, turns=-2).status_code == 422
    assert _record(c, cid, seconds=86_400 * 2).status_code == 422
    assert _record(c, cid, seconds=50_000).json()["voice"]["seconds"] == 4 * 3600   # a forgotten tab: capped


def test_only_the_owner_records_and_sees_a_chats_voice_history():
    owner_c, owner = _user(minutes=60)
    cid = _chat(owner_c)
    _record(owner_c, cid)
    other_c, other = _user(minutes=60)                                   # another account (another team)
    assert _record(other_c, cid).status_code == 404                      # "not found", never "forbidden"
    assert cid not in _list(other_c) and cid not in _list(other_c, voice="true")
    assert other_c.get(f"/api/conversations/{cid}").status_code == 404
    assert _rows(other["id"]) == []
    assert len(_rows(owner["id"])) == 1


def test_a_teammate_cannot_record_or_see_another_members_voice_chat():
    owner_c, owner = _user(minutes=60)
    plan = billing.save_plan({"name": f"T{uuid.uuid4().hex[:6]}", "price_minor": 99_900, "token_limit": 100_000,
                              "requests_per_minute": 1000, "max_concurrent": 100, "voice_minutes": 60, "seats": 3})
    billing.assign_plan(owner["id"], plan["id"])
    member_c, member = _user()
    teams.add_member(owner["id"], member["email"])
    owner_chat, member_chat = _chat(owner_c), _chat(member_c, "Member's chat")
    _record(owner_c, owner_chat)
    assert _record(member_c, owner_chat).status_code == 404              # the team owner's chat: not the member's
    assert owner_chat not in _list(member_c, voice="true")
    assert _record(member_c, member_chat).status_code == 200             # their own chat: yes
    assert member_chat not in _list(owner_c, voice="true")               # and the owner does not see it


def test_deleting_the_chat_or_the_account_deletes_its_voice_history():
    c, u = _user(minutes=60)
    keep, gone = _chat(c), _chat(c, "To delete")
    _record(c, keep)
    _record(c, gone)
    assert c.delete(f"/api/conversations/{gone}").status_code == 200
    assert {r["conversation_id"] for r in _rows(u["id"])} == {keep}
    c.put("/api/voice/settings", json={"rate": 1.2})
    from app.services import accounts
    accounts.delete_user(u["id"], actor_id=-1)                           # deleted by an admin
    assert _rows(u["id"]) == []
    with transaction() as db:                                            # the stage 2 settings go with the account too
        assert db.execute("SELECT 1 FROM voice_prefs WHERE user_id=?", (u["id"],)).fetchone() is None


def test_with_voice_v2_off_nothing_is_recorded_or_shown(monkeypatch):
    c, _ = _user(minutes=60)
    cid = _chat(c)
    _record(c, cid)
    monkeypatch.setattr(get_settings(), "voice_v2", "off")
    assert _record(c, cid).status_code == 404
    assert "voice" not in _list(c)[cid]                                  # v1: the list exactly as before
    monkeypatch.setattr(get_settings(), "voice_assistant", "off")
    assert "voice" not in _list(c)[cid]


def test_the_history_line_says_length_language_and_loan_type():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    cases = [{"turns": 3, "seconds": 252.4, "language": "hi", "loan_type": "Home Loan"},
             {"turns": 1, "seconds": 9, "language": "en", "loan_type": ""},
             {"turns": 2, "seconds": 61, "language": "mr-latn", "loan_type": "Car Loan"}]
    script = (f"import {{ historyText }} from {json.dumps(STATES_JS.as_uri())};"
              f"console.log(JSON.stringify({json.dumps(cases)}.map(historyText).concat([historyText(null)])));")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60,
                         encoding="utf-8")
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["Voice · 3 questions · 4:12 · हिंदी · Home Loan", "Voice · 1 question · 0:09",
                                      "Voice · 2 questions · 1:01 · Marathi (English letters) · Car Loan", ""]
