"""End-to-end tests: the built web app (frontend/dist) in a hidden Chromium, against the real server started like the
Dockerfile with production settings and a fake model (tests/system/harness.py). Accounts are created the production
way: the first admin by an operator script, everyone else from the Admin console API.

Needs Playwright (pip install playwright; python -m playwright install chromium) and a current frontend build
(npm run build in frontend/). Run: pytest tests/e2e (about 3 minutes, most of it the server's start-up)."""
import re
import shutil
import tempfile
import uuid
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
from playwright.sync_api import Page, expect, sync_playwright  # noqa: E402

from tests.system.harness import ROOT, SEED_ADMIN, Browser, FakeOpenAI, Server, server_env  # noqa: E402

PASSWORD = "E2e-Pass-2026"
ADMIN = "admin@example.com"


def pytest_collection_modifyitems(items):
    for item in items:
        if "tests/e2e" in item.nodeid.replace("\\", "/"):
            item.add_marker(pytest.mark.e2e)


class Env:
    """The server, the fake model and the admin's API session (for creating accounts quickly)."""

    def __init__(self, **settings):
        if not (ROOT / "frontend" / "dist" / "index.html").exists():
            pytest.skip("No frontend build: run npm run build in frontend/")
        self.data = Path(tempfile.mkdtemp(prefix="ume2e-"))
        self.fake = FakeOpenAI()
        # every login comes from 127.0.0.1 here, so the per-IP sign-in limit (10 a minute in production) is raised
        self.server = Server(self.data, server_env(self.data, self.fake, **{"AUTH_RATE_LIMIT_PER_MIN": 1000,
                                                                            "RATE_LIMIT_PER_MIN": 100, **settings}))
        try:
            self.server.start()
            self.server.run_script(SEED_ADMIN.format(email=ADMIN, password=PASSWORD))
            self.api = Browser(self.server.base)
            self.api.login(ADMIN, PASSWORD)
            r = self.api.post("/api/admin/billing/plans", json={"name": "E2E Partner", "price": 0,
                                                                "token_limit": 50_000_000, "requests_per_minute": 1000,
                                                                "max_concurrent": 20})
            self.plan_id = r.json()["plan"]["id"]
        except BaseException:
            self.close()
            raise

    @property
    def base(self):
        return self.server.base

    def account(self, name="Partner", role=None, free=False) -> str:
        email = f"{re.sub(r'[^a-z]+', '.', name.lower()).strip('.')}-{uuid.uuid4().hex[:6]}@example.com"
        u = self.api.post("/api/admin/users", json={"email": email, "name": name, "password": PASSWORD}).json()["user"]
        if role:
            self.api.patch(f"/api/admin/users/{u['id']}", json={"role": role})
        if not free:
            self.api.post(f"/api/admin/billing/users/{u['id']}/plan", json={"plan_id": self.plan_id})
        return email

    def close(self):
        self.server.stop()
        self.fake.close()
        shutil.rmtree(self.data, ignore_errors=True)


@pytest.fixture(scope="session")
def env():
    e = Env()
    yield e
    e.close()


@pytest.fixture(scope="session")
def playwright_driver():
    """The one Playwright of the session (a thread can run only one): tests that need a browser launched with their
    own flags (the voice tests' fake microphone) launch it from here."""
    with sync_playwright() as p:
        yield p


@pytest.fixture(scope="session")
def chromium(playwright_driver):
    browser = playwright_driver.chromium.launch()
    yield browser
    browser.close()


FAILURES = Path(tempfile.gettempdir()) / "ume2e-failures"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.when == "call":
        item.e2e_failed = rep.failed


@pytest.fixture
def new_page(chromium, env, request):
    """A fresh browser (own cookies and storage) per call; all are closed after the test. When the test fails, each
    page is saved as a screenshot in %TEMP%/ume2e-failures/<test>-<n>.png (the path is printed)."""
    contexts, pages = [], []

    def make(viewport=(1280, 800)) -> Page:
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, accept_downloads=True,
                                   base_url=env.base)
        ctx.set_default_timeout(15_000)
        contexts.append(ctx)
        pages.append(ctx.new_page())
        return pages[-1]
    yield make
    if getattr(request.node, "e2e_failed", False):
        FAILURES.mkdir(exist_ok=True)
        for i, p in enumerate(pages):
            path = FAILURES / f"{request.node.name}-{i}.png"
            try:
                p.screenshot(path=str(path), full_page=True)
                print(f"\nscreenshot: {path}")
            except Exception:
                pass
    for c in contexts:
        c.close()


@pytest.fixture(autouse=True)
def _fake_model_reset(request):
    if "env" in request.fixturenames:
        request.getfixturevalue("env").fake.reset()
    yield


def sign_in(page: Page, email: str, password: str = PASSWORD):
    # The first page of a newly launched browser (the voice tests launch their own) took up to 10 s to fire "load"
    # late in a full run, close to the 15-20 s default timeout. The fill below waits for the form anyway, so only
    # wait for the HTML here, with room to spare.
    # "/" itself is the public Marketplace; /sign-in is the app's sign-in (then the default page, as before)
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name="How can I help you?")).to_be_visible(timeout=30_000)


def user_menu(page: Page, name: str):
    page.get_by_role("button", name=re.compile(re.escape(name))).last.click()


# A salaried home-loan customer who fits Sample Lender A: question text (a fragment) -> what the partner types.
# Read from the screen one question at a time, so a change in the order of questions does not break the test.
HOME_LOAN = [
    ("How much loan", "45 lakh"), ("residential PIN", "411001"), ("customer's age", "34"),
    ("customer profile", "Salaried"), ("CIBIL score", "780"), ("overdue or DPD", "No"),
    ("settled or written off", "No"), ("total monthly EMI", "0"), ("purpose of the Home Loan", "Resale"),
    ("property PIN", "411001"), ("agreement/purchase value", "70 lakh"), ("Ready Possession or Under", "Ready Possession"),
    ("legal category", "NA"), ("net/in-hand salary", "1,50,000"), ("customer's name", "Rahul Test"),
    ("mobile number", "9876500000"), ("How urgent", "Normal"), ("type of property", "Flat"),
    ("own contribution", "25 lakh"), ("builder/project", "Kolte Patil"), ("RERA", "No"),
    ("company/employer", "Infosys"), ("designation", "Senior Engineer"), ("gross salary", "1,80,000"),
    ("receives the salary", "HDFC Bank"), ("current company (years)", "5"), ("total work experience", "5"),
]


def current_question(page: Page) -> str:
    return page.locator(".msg.kind-question .q-text").last.inner_text()


def answer_all(page: Page, answers=HOME_LOAN, limit=60) -> int:
    """Answer each question shown until the app offers "Find suitable banks". Returns how many were answered."""
    find = page.get_by_role("button", name="Find suitable banks")
    for n in range(limit):
        if find.count() and find.first.is_visible():
            return n
        q = current_question(page)
        value = next((v for frag, v in answers if frag.lower() in q.lower()), None)
        assert value is not None, f"no answer prepared for: {q}"
        before = page.locator(".msg.kind-question").count()
        box = page.locator("#composer-input")
        box.fill(value)
        box.press("Enter")
        page.wait_for_function(
            "([n]) => document.querySelectorAll('.msg.kind-question').length > n || "
            "[...document.querySelectorAll('button')].some(b => b.textContent.trim() === 'Find suitable banks')",
            arg=[before])
    raise AssertionError(f"still asking after {limit} answers")
