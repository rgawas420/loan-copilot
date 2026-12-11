"""E2E: how New Chat and Document Chat look, with the design switch off and on (DESIGN_REFRESH.md).

12 shots each time (light and dark, desktop and phone; New Chat empty and with an answer, Document Chat empty):
  - DESIGN_SKIN=off: exactly the original look, tests/e2e/baselines/chat-look. This is what switching the new look
    off returns to, so it must never drift.
  - DESIGN_SKIN=on: the chats' new look (skin-pb.css Stage 6), tests/e2e/baselines/chat-look-skin.

If a change to the chat screens is intended, re-take the matching references and commit them with the change:
    python tests/e2e/capture_chat_look.py                                          (off: baselines/chat-look)
    python tests/e2e/capture_chat_look.py tests/e2e/baselines/chat-look-skin --skin (on)
Slow (about two minutes each): every capture starts its own server."""
import subprocess
import sys

import pytest

from tests.e2e.capture_chat_look import ROOT
from tests.e2e.compare_chat_look import compare

BASELINES = {False: ROOT / "tests" / "e2e" / "baselines" / "chat-look",
             True: ROOT / "tests" / "e2e" / "baselines" / "chat-look-skin"}


@pytest.mark.parametrize("skin", [False, True], ids=["switch-off", "switch-on"])
def test_chat_look(tmp_path, skin):
    # Its own process: the capture uses Playwright's sync API, which refuses to run inside the event loop the
    # suite's Playwright fixtures leave running.
    args = [sys.executable, str(ROOT / "tests" / "e2e" / "capture_chat_look.py"), str(tmp_path)] + (["--skin"] if skin else [])
    run = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=900)
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-4000:]
    problems = compare(tmp_path, BASELINES[skin])
    assert not problems, f"New Chat / Document Chat look changed (DESIGN_SKIN={'on' if skin else 'off'}):\n" + \
        "\n".join(problems) + f"\nnew shots: {tmp_path}"
