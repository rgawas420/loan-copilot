"""System: the running server under failure and load. A model provider outage, the production per-minute limits
(per user, per IP behind the proxy, logins), and many partners asking at once while the server stays responsive."""
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from tests.system.harness import ANSWER, sse
from tests.system.test_system_journey import QUESTION, _ask


def _open_requests(system, user_id):
    out = system.server.run_script(
        "from app.services.db import read\n"
        f"with read() as c: print(c.execute(\"SELECT COUNT(*) FROM ai_requests WHERE user_id={int(user_id)} "
        "AND status='reserved'\").fetchone()[0])")
    return int(out.strip().splitlines()[-1])


def test_a_provider_outage_is_a_clean_message_and_the_server_recovers(system):
    p, user = system.partner("Outage Partner")
    conv = p.post("/api/conversations", json={"title": "x"}).json()
    system.fake.fail = True
    started = time.time()
    ev = _ask(p, conv["id"], "m-down")
    took = time.time() - started
    kinds = [k for k, _ in ev]
    text = str(ev)
    assert "error" in kinds and "done" not in kinds[:-1]
    assert "exploded" not in text and "Traceback" not in text and "sk-system-test" not in text
    assert took < 60                                                         # retries are bounded
    assert _open_requests(system, user["id"]) == 0                          # the reservation was released
    system.fake.fail = False
    ok = _ask(p, conv["id"], "m-up")
    assert "".join(d for k, d in ok if k == "token").strip() == ANSWER
    assert "Traceback" not in system.server.text().split("upstream exploded")[0][-2000:]


def _roomy_plan(system, *user_ids):
    """The default Free plan (10,000 tokens a period) runs out after 2-3 questions, before any per-minute limit:
    an admin gives these accounts a large allowance, so only the rate limit can refuse them."""
    r = system.admin.post("/api/admin/billing/plans", json={
        "name": f"Roomy {time.time_ns() % 10**6}", "price": 0, "token_limit": 50_000_000, "requests_per_minute": 1000,
        "max_concurrent": 50})
    assert r.status_code == 200, r.text
    for uid in user_ids:
        assert system.admin.post(f"/api/admin/billing/users/{uid}/plan",
                                 json={"plan_id": r.json()["plan"]["id"]}).status_code == 200


def test_the_default_free_plan_allows_only_a_few_questions(system):
    """Recorded, not a rule: with ~1,300 tokens a model call and 2-3 calls a question, 10,000 tokens is 2-3
    questions a period. Production's own plans may differ (admins edit them)."""
    p, _ = system.partner("Free Partner")
    codes = [p.post("/api/kb/ask", json={"question": QUESTION}).status_code for _ in range(6)]
    assert codes[0] == 200 and 402 in codes, codes
    print(f"\nFree plan: {codes.count(200)} questions before 402")


def test_ai_requests_are_limited_per_user_per_minute(system):
    p, user = system.partner("Busy Partner")
    other, quiet = system.partner("Quiet Partner")
    _roomy_plan(system, user["id"], quiet["id"])
    codes = [p.post("/api/kb/ask", json={"question": QUESTION}).status_code for _ in range(14)]
    assert codes[:12] == [200] * 12 and 429 in codes[12:], codes           # RATE_LIMIT_PER_MIN=12
    assert other.post("/api/kb/ask", json={"question": QUESTION}).status_code == 200   # another user: unaffected


def test_visitors_are_limited_per_ip_behind_the_proxy(system):
    """The anonymous allowance is one daily pool for all visitors (by design); it is raised here so that only the
    per-IP rate limit can refuse."""
    before = system.admin.get("/api/admin/billing/settings").json()["settings"]["anonymous_daily_tokens"]
    system.admin.request("PUT", "/api/admin/billing/settings", json={"anonymous_daily_tokens": 50_000_000})
    try:
        a = system.browser(ip="203.0.113.7")
        codes = [a.post("/api/kb/ask", json={"question": QUESTION}).status_code for _ in range(14)]
        assert codes[0] == 200 and 429 in codes and 402 not in codes, codes
        b = system.browser(ip="203.0.113.8")                                 # X-Forwarded-For is trusted (proxy)
        assert b.post("/api/kb/ask", json={"question": QUESTION}).status_code == 200
    finally:
        system.admin.request("PUT", "/api/admin/billing/settings", json={"anonymous_daily_tokens": before})


def test_password_guessing_is_slowed(system):
    g = system.browser(ip="198.51.100.9")
    codes = [g.post("/api/auth/login", json={"email": "admin@example.com", "password": f"guess-{i}"}).status_code
             for i in range(12)]
    assert codes[0] == 401 and 429 in codes, codes                         # AUTH_RATE_LIMIT_PER_MIN=10
    assert system.browser(ip="198.51.100.10").post(
        "/api/auth/login", json={"email": "admin@example.com", "password": "nope"}).status_code == 401


def test_many_partners_at_once_each_get_their_own_answer_and_health_stays_fast(system):
    system.fake.delay = 1.0                                                  # a provider taking a second per call
    partners = [system.partner(f"Load {i}") for i in range(20)]
    _roomy_plan(system, *[u["id"] for _, u in partners])
    convs = [p.post("/api/conversations", json={"title": f"c{i}"}).json()["id"] for i, (p, _) in enumerate(partners)]
    health, stop = [], threading.Event()

    def probe():                       # one kept-alive connection, like a monitor (a new client costs ~0.4 s here)
        with httpx.Client(base_url=system.base, timeout=10) as c:
            while not stop.is_set():
                t = time.time()
                r = c.get("/api/health")
                health.append((r.status_code, time.time() - t))
                time.sleep(0.2)

    def ask(i):
        p, _ = partners[i]
        t = time.time()
        r = p.post("/api/chat/stream", json={"mode": "kb", "question": QUESTION, "conversation_id": convs[i],
                                             "message_id": f"load-{i}"})
        ev = sse(r.text)
        return r.status_code, "".join(d for k, d in ev if k == "token").strip(), [k for k, _ in ev], time.time() - t

    th = threading.Thread(target=probe)
    th.start()
    started = time.time()
    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(ask, range(20)))
    wall = time.time() - started
    stop.set()
    th.join()

    assert all(code == 200 and text == ANSWER and kinds[-1] == "done" for code, text, kinds, _ in results), results
    assert wall < 30, f"20 answers took {wall:.1f}s"                         # in parallel, not one after another
    assert all(code == 200 for code, _ in health)
    lat = sorted(t for _, t in health)
    assert statistics.median(lat) < 0.5 and lat[-1] < 3, lat
    print(f"\n20 parallel answers: {wall:.1f}s wall; each {min(r[3] for r in results):.1f}-"
          f"{max(r[3] for r in results):.1f}s; health median {statistics.median(lat) * 1000:.0f} ms, "
          f"max {lat[-1] * 1000:.0f} ms over {len(lat)} probes")
