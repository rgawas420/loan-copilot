"""Voice v2 stage 1 (VOICE_V2_PLAN.md): the VOICE_V2 switch reaches the app through /api/voice/config, and the state
machine in frontend/src/voice/states.js allows every move v1 makes and refuses the ones that make no sense. The
browser behaviour itself (screen, pause, mute, replay, transcript) is in tests/e2e/test_e2e_voice_v2.py."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.config import get_settings
from tests.test_voice_service import _user

STATES_JS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "voice" / "states.js"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "voice_assistant", "on")
    monkeypatch.setattr(s, "voice_assistant_only", "")


@pytest.mark.parametrize("flag,expected", [("off", False), ("on", True), (" ON ", True), ("shadow", False)])
def test_the_switch_reaches_the_app(monkeypatch, flag, expected):
    monkeypatch.setattr(get_settings(), "voice_v2", flag)
    c, _ = _user(minutes=60)
    assert c.get("/api/voice/config").json()["v2"] is expected


# ------------------------------------------------------------------ stage 2: the account's voice settings
def test_settings_start_at_the_defaults_and_ride_with_the_config(monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_v2", "on")
    c, _ = _user(minutes=60)
    got = c.get("/api/voice/settings").json()
    assert got["settings"] == got["defaults"]
    assert got["settings"]["rate"] == 1.0 and got["settings"]["auto_listen"] is True and got["settings"]["idle_stop_s"] == 0
    assert c.get("/api/voice/config").json()["prefs"] == got["settings"]
    monkeypatch.setattr(get_settings(), "voice_v2", "off")
    assert c.get("/api/voice/config").json()["prefs"] is None              # v1: nothing new reaches the app


def test_settings_are_saved_per_account_and_validated_whole(monkeypatch):
    c, _ = _user(minutes=60)
    r = c.put("/api/voice/settings", json={"rate": 1.25, "volume": 0.5, "auto_listen": False, "idle_stop_s": 120})
    assert r.status_code == 200, r.text
    s = c.get("/api/voice/settings").json()["settings"]
    assert (s["rate"], s["volume"], s["auto_listen"], s["idle_stop_s"]) == (1.25, 0.5, False, 120)
    other, _ = _user(minutes=60)
    assert other.get("/api/voice/settings").json()["settings"]["rate"] == 1.0   # another account: its own
    for bad in ({"rate": 3}, {"volume": -1}, {"idle_stop_s": 10}, {"idle_stop_s": 5000}, {"autoplay": "yes"},
                {"rate": 1.1, "speaker": "nobody"}, {"rate": True}):
        assert c.put("/api/voice/settings", json=bad).status_code == 422, bad
    assert c.get("/api/voice/settings").json()["settings"]["rate"] == 1.25     # a refused change stores nothing


def test_only_offered_paid_voices_can_be_chosen(monkeypatch):
    s = get_settings()
    c, _ = _user(minutes=60)
    monkeypatch.setattr(s, "sarvam_api_key", "")                            # no paid voice: none to offer
    got = c.get("/api/voice/settings").json()
    assert got["speakers"] == [] and got["premium_voice"] is False
    assert c.put("/api/voice/settings", json={"speaker": "priya"}).status_code == 422
    monkeypatch.setattr(s, "sarvam_api_key", "test-key")
    monkeypatch.setattr(s, "voice_tts_provider", "sarvam")
    monkeypatch.setattr(s, "voice_tts_speakers", "priya,rahul")
    assert c.get("/api/voice/settings").json()["speakers"] == ["priya", "rahul"]
    assert c.put("/api/voice/settings", json={"speaker": "rahul"}).json()["settings"]["speaker"] == "rahul"
    assert c.put("/api/voice/settings", json={"speaker": None}).json()["settings"]["speaker"] is None   # back to default


def test_settings_need_voice_and_a_login(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    assert TestClient(app).get("/api/voice/settings").status_code == 401
    c, _ = _user(minutes=60)
    monkeypatch.setattr(get_settings(), "voice_assistant", "off")
    assert c.get("/api/voice/settings").status_code == 404
    assert c.put("/api/voice/settings", json={"rate": 1.2}).status_code == 404


def _moves(pairs):
    """canGo(from, to) for each pair, evaluated by Node on the real states.js."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    script = (f"import {{ canGo, STATES, label }} from {json.dumps(STATES_JS.as_uri())};"
              f"const pairs = {json.dumps(pairs)};"
              "console.log(JSON.stringify({ok: pairs.map(([a, b]) => canGo(a, b)), states: STATES,"
              " labels: Object.fromEntries(STATES.map((s) => [s, label(s)]))}));")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60,
                         encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


# Every move v1's useVoice.js makes (each setState call and where it can be reached from), plus v2's own.
V1_MOVES = [
    ("off", "starting"), ("starting", "listening"), ("starting", "thinking"), ("starting", "off"),
    ("listening", "hearing"), ("listening", "transcribing"), ("listening", "thinking"), ("listening", "speaking"),
    ("hearing", "transcribing"), ("transcribing", "listening"), ("transcribing", "confirming"),
    ("transcribing", "speaking"), ("transcribing", "thinking"), ("thinking", "speaking"), ("thinking", "listening"),
    ("thinking", "hearing"), ("speaking", "listening"), ("speaking", "confirming"), ("speaking", "thinking"),
    ("speaking", "hearing"), ("confirming", "thinking"), ("confirming", "speaking"), ("confirming", "hearing"),
    ("confirming", "transcribing"), ("speaking", "off"), ("hearing", "off"), ("thinking", "off"),
]
V2_MOVES = [
    ("speaking", "interrupted"), ("thinking", "interrupted"), ("interrupted", "transcribing"),
    ("listening", "paused"), ("speaking", "paused"), ("thinking", "paused"), ("paused", "listening"),
    ("paused", "thinking"), ("paused", "off"), ("transcribing", "error"), ("error", "listening"),
    ("error", "hearing"), ("error", "speaking"), ("error", "off"),
    # Resume while a read-back waits for yes / no (refused in stage 1: the screen stayed on "Paused")
    ("paused", "confirming"),
    # stage 3: the network drops from any live state, and comes back to the lost recording or where voice was
    ("listening", "reconnecting"), ("transcribing", "reconnecting"), ("thinking", "reconnecting"),
    ("speaking", "reconnecting"), ("paused", "reconnecting"), ("reconnecting", "transcribing"),
    ("reconnecting", "listening"), ("reconnecting", "thinking"), ("reconnecting", "confirming"),
    ("reconnecting", "paused"), ("reconnecting", "off"), ("transcribing", "error"),
]
REFUSED = [
    ("off", "speaking"), ("off", "listening"), ("off", "error"), ("off", "paused"), ("paused", "hearing"),
    ("paused", "transcribing"), ("listening", "starting"), ("speaking", "starting"),
    ("listening", "interrupted"), ("hearing", "interrupted"), ("nonsense", "listening"), ("listening", "nonsense"),
    ("off", "reconnecting"), ("starting", "reconnecting"), ("reconnecting", "speaking"), ("reconnecting", "hearing"),
]


def test_every_v1_and_v2_move_is_allowed():
    got = _moves(V1_MOVES + V2_MOVES)["ok"]
    bad = [p for p, ok in zip(V1_MOVES + V2_MOVES, got) if not ok]
    assert not bad, f"refused but needed: {bad}"


def test_moves_that_make_no_sense_are_refused():
    got = _moves(REFUSED)["ok"]
    bad = [p for p, ok in zip(REFUSED, got) if ok]
    assert not bad, f"allowed but should not be: {bad}"


def test_end_and_error_reach_every_state_and_every_state_has_a_label():
    r = _moves([])
    states = r["states"]
    pairs = [(s, "off") for s in states] + [(s, "error") for s in states if s != "off"]
    assert all(_moves(pairs)["ok"])
    assert all(r["labels"][s] for s in states if s != "off")


# ------------------------------------------------------------------ stage 3: response ids, acknowledgement, network
SESSION_JS = STATES_JS.with_name("session.js")
PHRASES_JS = STATES_JS.with_name("phrases.js")


def _node(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60,
                         encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_a_result_for_a_talked_over_or_ended_turn_is_stale():
    """The stale-chunk rule: a transcript / read-back / speech result is used only while its session and turn are
    still the current ones."""
    r = _node(f"import {{ Ids }} from {json.dumps(SESSION_JS.as_uri())};"
              "const ids = new Ids(); const out = {};"
              "ids.newSession(); const a = ids.now(); out.fresh = ids.fresh(a);"
              "ids.newTurn(); out.afterTalk = ids.fresh(a); out.sameSessionAfterTalk = ids.sameSession(a);"
              "const b = ids.now(); ids.newSession(); out.afterEnd = ids.fresh(b); out.sameSessionAfterEnd = ids.sameSession(b);"
              "ids.newSession(); out.afterRestart = ids.fresh(b); out.none = ids.fresh(null);"
              "console.log(JSON.stringify(out));")
    assert r == {"fresh": True, "afterTalk": False, "sameSessionAfterTalk": True, "afterEnd": False,
                 "sameSessionAfterEnd": False, "afterRestart": False, "none": False}


ACKS = [
    ({"mode": "kb", "text": "What LTV does Sample Lender A give for home loans?"}, "ackPolicy"),
    ({"mode": "kb", "text": "Who is the RM for HDFC in Pune?"}, "ackBankers"),
    ({"mode": "kb", "text": "Give me the contact number of the Axis banker"}, "ackBankers"),
    ({"mode": "kb", "text": "Which lenders are best for a self-employed doctor?"}, "ackBanks"),
    ({"mode": "kb", "text": "home loan ke liye bank batao"}, "ackBanks"),
    ({"mode": "kb", "text": "find suitable banks", "find": True}, "ackBanks"),
    ({"mode": "ask", "text": "What if CIBIL is 720?"}, "ackResult"),
    ({"mode": "describe", "text": "Salaried, 34, wants 45 lakh"}, "ackCase"),
    ({"mode": "doc", "text": "What is the average bank balance?"}, "ackDoc"),
    ({"mode": "answer", "text": "25 lakh"}, None),                       # the questionnaire goes on at once
]


def test_the_acknowledgement_matches_the_route_and_exists_in_every_language():
    script = (f"import {{ ackKey }} from {json.dumps(SESSION_JS.as_uri())};"
              f"import {{ phrase }} from {json.dumps(PHRASES_JS.as_uri())};"
              f"const cases = {json.dumps([c for c, _ in ACKS])};"
              "const keys = cases.map((c) => ackKey(c));"
              "const langs = [null, 'hi', 'hi-latn', 'mr', 'mr-latn'];"
              "const words = Object.fromEntries(keys.filter(Boolean).map((k) => [k, langs.map((l) => phrase(k, l))]));"
              "console.log(JSON.stringify({ keys, words }));")
    r = _node(script)
    assert r["keys"] == [k for _, k in ACKS]
    for key, said in r["words"].items():
        assert all(said) and len(set(said)) == 5, (key, said)          # every language its own words


def test_only_a_network_failure_is_retried():
    r = _node(f"import {{ networkFailed, RETRY_MS }} from {json.dumps(SESSION_JS.as_uri())};"
              "const http = Object.assign(new Error('Too many'), { status: 429 });"
              "const abort = new Error('x'); abort.name = 'AbortError';"
              "const marked = Object.assign(new Error('The connection was interrupted.'), { network: true });"
              "console.log(JSON.stringify({ retry: RETRY_MS, got: ["
              " networkFailed(new TypeError('Failed to fetch')), networkFailed(new TypeError('Load failed')),"
              " networkFailed(new TypeError('NetworkError when attempting to fetch resource.')), networkFailed(marked),"
              " networkFailed(http), networkFailed(abort), networkFailed(new TypeError(\"x is undefined\")),"
              " networkFailed(new Error('boom')), networkFailed(null)] }));")
    assert r["got"] == [True, True, True, True, False, False, False, False, False]
    assert len(r["retry"]) >= 2 and r["retry"] == sorted(r["retry"])
