"""The rules regression suite after a policy change (KNOWLEDGE_GAPS_AUDIT.md decision 7; acceptance 8).

When admin-approved policy facts change the lender rules, or a verification request is published, the rules golden
cases (tests/test_golden_cases.py), their coverage check (tests/test_golden_coverage.py) and the lender status cases
(tests/test_golden_status_cases.py) run in the background:
the rules engine only, no model call, no cost. A new rule that breaks a realistic case shows up on the Knowledge
gaps screen (latest()) instead of in a partner's answer. The user gave a standing permission for this one suite;
every other golden run (they call the model) still needs asking.

One run at a time: a change during a run asks for one more run after it. Nothing runs with KNOWLEDGE_GAPS=off, or
where the tests are not installed (a server without the tests folder records "skipped").
"""
import logging
import subprocess
import sys
import threading
from pathlib import Path
from typing import List, Optional

from app.services.db import iso, now, read, transaction

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
SUITE = ["tests/test_golden_cases.py", "tests/test_golden_coverage.py", "tests/test_golden_status_cases.py"]
TIMEOUT = 900

SCHEMA = """
CREATE TABLE IF NOT EXISTS kg_regression_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, trigger TEXT NOT NULL,
    status TEXT NOT NULL, started TEXT NOT NULL, finished TEXT, passed INTEGER, failed INTEGER, summary TEXT);
"""
_lock = threading.Lock()
_again: List[str] = []
_running = False


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def on() -> bool:
    from app.intelligence import lender_status
    return lender_status.mode() != "off"


def start(trigger: str) -> bool:
    """Run the suite in the background for this change (or once more after the run in progress). Never raises."""
    global _running
    if not on():
        return False
    try:
        with _lock:
            if _running:
                _again.append(trigger)
                return True
            _running = True
        threading.Thread(target=_loop, args=(trigger,), name="rules-regression", daemon=True).start()
        return True
    except Exception:
        log.exception("Could not start the rules regression suite")
        with _lock:
            _running = False
        return False


def _loop(trigger: str):
    global _running
    while True:
        try:
            run(trigger)
        except Exception:
            log.exception("Rules regression suite failed to run")
        with _lock:
            if not _again:
                _running = False
                return
            trigger = "; ".join(dict.fromkeys(_again))[:300]
            _again.clear()


def _parse(out: str) -> tuple:
    import re
    passed = sum(int(n) for n in re.findall(r"(\d+) passed", out))
    failed = sum(int(n) for n in re.findall(r"(\d+) (?:failed|error)", out))
    return passed, failed


def run(trigger: str) -> dict:
    """One run, in this thread: recorded, and returned."""
    t = iso(now())
    with transaction() as c:
        rid = c.execute("INSERT INTO kg_regression_runs(trigger, status, started) VALUES (?, 'running', ?)",
                        (trigger[:300], t)).lastrowid
    files = [f for f in SUITE if (ROOT / f).is_file()]
    if len(files) != len(SUITE):
        status, passed, failed, summary = "skipped", None, None, "The tests are not installed on this server."
    else:
        try:
            p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files], cwd=ROOT,
                               capture_output=True, text=True, timeout=TIMEOUT)
            passed, failed = _parse(p.stdout)
            status = "passed" if p.returncode == 0 else "failed"
            lines = [l for l in p.stdout.splitlines() if l.startswith("FAILED") or "passed" in l or "failed" in l]
            summary = "\n".join(lines[-25:])[:4000]
        except subprocess.TimeoutExpired:
            status, passed, failed, summary = "failed", None, None, f"Did not finish in {TIMEOUT // 60} minutes."
    with transaction() as c:
        c.execute("UPDATE kg_regression_runs SET status=?, finished=?, passed=?, failed=?, summary=? WHERE id=?",
                  (status, iso(now()), passed, failed, summary, rid))
    if status == "failed":
        log.warning("Rules regression suite failed after %s: %s", trigger, summary.splitlines()[-1:] if summary else "")
    return latest() or {}


def history(n: int = 10) -> List[dict]:
    with read() as c:
        return [dict(r) for r in c.execute("SELECT * FROM kg_regression_runs ORDER BY id DESC LIMIT ?", (n,))]


def latest() -> Optional[dict]:
    rows = history(1)
    return rows[0] if rows else None
