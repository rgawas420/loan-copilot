"""System: voice against the real server (VOICE_ASSISTANT_PROMPT.md stage 3). Voice is off on the shared server (as in
production until switched on); a short-lived server with it on checks listening over real HTTP; and an answer stopped
mid-stream, as a voice interruption stops it, is billed only for what was received."""
import time

import httpx

from tests.system.harness import SEED_ADMIN, TRANSCRIPT, Browser, FakeOpenAI, Server, server_env
from tests.system.test_system_journey import QUESTION
from tests.system.test_system_resilience import _roomy_plan

ADMIN, PASSWORD = "admin@example.com", "correct-horse-battery"
WEBM = b"\x1aE\xdf\xa3" + b"\x00" * 4000          # looks like a small WebM file; the fake never decodes it


def _sql(server, query):
    out = server.run_script("from app.services.db import read\n"
                            f"with read() as c: print([tuple(r) for r in c.execute({query!r}).fetchall()])")
    return eval(out.strip().splitlines()[-1])                            # noqa: S307 (our own printed list)


def test_voice_is_off_unless_switched_on(system):
    p, _ = system.partner("Voice Off Partner")
    assert p.get("/api/voice/config").status_code == 404
    r = p.post("/api/voice/transcribe", files={"file": ("s.webm", WEBM, "audio/webm")})
    assert r.status_code == 404
    assert not system.fake.transcriptions                                # nothing reached a provider


def test_a_stopped_answer_is_billed_only_for_what_was_received(system):
    """An interruption stops the answer with the chat's own Stop (the browser hangs up). The server must stop
    reading the provider (so a real provider stops generating), settle the request as stopped, and record only the
    words received, as an estimate."""
    p, user = system.partner("Barge In Partner")
    _roomy_plan(system, user["id"])
    conv = p.post("/api/conversations", json={"title": "Stopped"}).json()
    system.fake.word_delay = 0.4                                         # about 6 s for the whole answer
    headers = {**p.headers, "Cookie": f"um_session={p.cookie}"}
    body = {"mode": "kb", "question": QUESTION, "conversation_id": conv["id"], "message_id": "m-stop"}
    tokens = 0
    with httpx.Client(base_url=system.base, timeout=60) as h:
        with h.stream("POST", "/api/chat/stream", json=body, headers=headers) as r:
            assert r.status_code == 200
            for line in r.iter_lines():
                if line == "event: token":
                    tokens += 1
                    if tokens == 2:
                        break                                            # the partner started talking: Stop
    stopped_at, seen = time.time(), []
    while time.time() < stopped_at + 45:
        status = _sql(system.server, f"SELECT status FROM ai_requests WHERE user_id={user['id']} AND message_id='m-stop'")
        seen.append((round(time.time() - stopped_at, 1), status, system.fake.streams_cut, system.fake.streams_finished))
        if status and status[0][0] != "reserved":
            break
        time.sleep(0.5)
    assert status == [("stopped",)], (seen[::4], seen[-1], system.server.tail(30))
    # the provider stream was cut. The fake only sees the cut on its next write (one word_delay later), and the
    # server can settle the request as stopped before that, so wait for it to notice.
    f, waited = system.fake, 0
    while f.streams_cut + f.streams_finished == 0 and waited < 40:
        time.sleep(0.25)
        waited += 1
    assert f.streams_cut == 1 and f.streams_finished == 0, (f.streams_cut, f.streams_finished, seen[-3:])
    rows = _sql(system.server, "SELECT l.request_status, l.usage_source, l.output_tokens FROM usage_ledger l JOIN "
                               f"ai_requests a ON a.id=l.request_id WHERE a.message_id='m-stop' AND a.user_id={user['id']} "
                               "AND l.purpose='answer'")
    assert len(rows) == 1, rows
    st, source, out_tokens = rows[0]
    assert (st, source) == ("stopped", "estimated")
    assert 0 < out_tokens < 80                                           # a few words, not the provider's full 80


def test_listening_over_http_with_voice_on():
    """A server started with VOICE_ASSISTANT=on: one utterance becomes text through the (fake) Groq endpoint, is
    metered on the plan's voice minutes, and the plan with no minutes is refused."""
    import shutil
    import tempfile
    from pathlib import Path
    data = Path(tempfile.mkdtemp(prefix="umvoice-"))
    fake = FakeOpenAI()
    server = Server(data, server_env(data, fake, VOICE_ASSISTANT="on", WARMUP="false", KB_SYNC_ON_STARTUP="false"))
    try:
        server.start(kb=False)
        server.run_script(SEED_ADMIN.format(email=ADMIN, password=PASSWORD))
        admin = Browser(server.base, "10.8.0.1")
        admin.login(ADMIN, PASSWORD)
        email = "voice.partner@example.com"
        uid = admin.post("/api/admin/users", json={"email": email, "name": "Voice", "password": PASSWORD}).json()["user"]["id"]
        p = Browser(server.base, "10.8.0.2")
        p.login(email, PASSWORD)

        assert p.get("/api/voice/config").json()["in_plan"] is False                 # the Free plan: no voice
        r = p.post("/api/voice/transcribe", files={"file": ("s.webm", WEBM, "audio/webm")}, data={"seconds": "3"})
        assert r.status_code == 402 and r.json()["detail"]["code"] == "voice_not_in_plan"
        assert not fake.transcriptions

        plan = admin.post("/api/admin/billing/plans", json={"name": "Voice Plan", "price": 0, "token_limit": 1_000_000,
                                                            "requests_per_minute": 1000, "max_concurrent": 10,
                                                            "voice_minutes": 5}).json()["plan"]
        assert plan["voice_minutes"] == 5
        assert admin.post(f"/api/admin/billing/users/{uid}/plan", json={"plan_id": plan["id"]}).status_code == 200
        r = p.post("/api/voice/transcribe", files={"file": ("s.webm", WEBM, "audio/webm;codecs=opus")},
                   data={"seconds": "3"})
        assert r.status_code == 200, r.text
        assert r.json() == {"text": TRANSCRIPT, "seconds": 3.0, "provider": "groq", "warning": None}
        assert fake.transcriptions == [{"bytes": fake.transcriptions[0]["bytes"], "model": "whisper-large-v3"}]
        cfg = p.get("/api/voice/config").json()
        assert (cfg["minutes"], cfg["used_seconds"], cfg["premium_voice"]) == (5, 3.0, False)
        assert p.post("/api/voice/speak", json={"text": "Hello"}).json()["detail"]["code"] == "use_browser_voice"
        rows = _sql(server, f"SELECT feature, purpose, unit, units, total_tokens FROM usage_ledger WHERE user_id={uid}")
        assert rows == [("voice", "speech_to_text", "audio_s", 3.0, 0)]
        assert "What is the maximum" not in server.text()                            # no transcript in the logs
    finally:
        server.stop()
        fake.close()
        shutil.rmtree(data, ignore_errors=True)
