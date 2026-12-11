"""E2E: New Chat and Document Chat look exactly as before the design refresh (DESIGN_REFRESH.md), with the new look
switched on. Takes the 12 reference shots again with DESIGN_SKIN=on (light and dark, desktop and phone; New Chat empty
and with an answer, Document Chat empty) and compares them with tests/e2e/baselines/chat-look.

If a change to the chat screens is intended, re-take the references with the switch OFF:
    python tests/e2e/capture_chat_look.py            (writes into tests/e2e/baselines/chat-look)
and commit them with the change. Never re-take them with the switch on: that would accept a leak of the new look.
Slow (about two minutes): it starts its own server."""
from tests.e2e.capture_chat_look import ROOT, main as capture
from tests.e2e.compare_chat_look import compare

BASELINES = ROOT / "tests" / "e2e" / "baselines" / "chat-look"


def test_chats_unchanged_with_the_new_look_on(tmp_path):
    capture(tmp_path, skin=True)
    problems = compare(tmp_path, BASELINES)
    assert not problems, "New Chat / Document Chat changed with DESIGN_SKIN=on:\n" + "\n".join(problems) + \
        f"\nnew shots: {tmp_path}"
