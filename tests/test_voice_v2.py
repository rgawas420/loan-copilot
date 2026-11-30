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


def _moves(pairs):
    """canGo(from, to) for each pair, evaluated by Node on the real states.js."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    script = (f"import {{ canGo, STATES, label }} from {json.dumps(STATES_JS.as_uri())};"
              f"const pairs = {json.dumps(pairs)};"
              "console.log(JSON.stringify({ok: pairs.map(([a, b]) => canGo(a, b)), states: STATES,"
              " labels: Object.fromEntries(STATES.map((s) => [s, label(s)]))}));")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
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
]
REFUSED = [
    ("off", "speaking"), ("off", "listening"), ("off", "error"), ("off", "paused"), ("paused", "hearing"),
    ("paused", "transcribing"), ("paused", "confirming"), ("listening", "starting"), ("speaking", "starting"),
    ("listening", "interrupted"), ("hearing", "interrupted"), ("nonsense", "listening"), ("listening", "nonsense"),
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
