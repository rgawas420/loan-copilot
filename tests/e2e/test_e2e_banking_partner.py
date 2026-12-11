"""E2E: Banking Partners (BANKING_PARTNER_PROMPT.md stage 6) on their own server with BANKING_PARTNER=on and the mock
SMS / email sender (development settings: the mock is refused in production, and the code is shown on the screen).

- A bank employee registers through all 7 screens, an admin approves in Admin > Banking Partners, the banker signs
  in to the portal and sends a newer policy.
- An application sent back for changes (the banker lands on the review, the admin's message on top, to edit and
  submit again), and a rejected one (the status and the reason): nothing else is usable.
- The same registration and portal at 390 px, with no sideways scrolling on any screen."""
import re
import uuid

import httpx
import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import ADMIN, FAILURES, PASSWORD, Env

PDF = b"%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"


@pytest.fixture(scope="module")
def bp_env():
    e = Env(APP_ENV="development", ACCOUNT_TYPES="on", BANKING_PARTNER="on", NOTIFY_SMS_PROVIDER="mock",
            NOTIFY_EMAIL_PROVIDER="mock", GOOGLE_CLIENT_ID="", ALLOW_REGISTRATION="true",
            PUBLIC_BASE_URL="https://9paisa.example")
    yield e
    e.close()


@pytest.fixture
def bp_page(chromium, bp_env, request):
    """Like new_page, on this server; a failing test's pages are saved as screenshots. Page errors fail the test."""
    contexts, pages, errors = [], [], []

    def make(viewport=(1280, 800)):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=bp_env.base)
        ctx.set_default_timeout(15_000)
        contexts.append(ctx)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        pages.append(page)
        return page
    yield make
    if getattr(request.node, "e2e_failed", False):
        FAILURES.mkdir(exist_ok=True)
        for i, p in enumerate(pages):
            try:
                p.screenshot(path=str(FAILURES / f"{request.node.name}-{i}.png"), full_page=True)
            except Exception:
                pass
    for c in contexts:
        c.close()
    assert not errors, errors


def _no_sideways(page, where):
    w = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert w[0] <= w[1], f"sideways scroll on {where}: {w}"


def _sign_in(page, email, password=PASSWORD):
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Continue").click()


def _register(page, tmp_path, name, narrow=False) -> str:
    """Screens 1 to 7 in the browser. Returns the personal email (the sign-in)."""
    check = (lambda where: _no_sideways(page, where)) if narrow else (lambda where: None)
    pdf = tmp_path / "policy-2026.pdf"
    pdf.write_bytes(PDF)
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_role("button", name="Sign up").click()
    page.get_by_text("Banking Partner", exact=True).click()
    check("screen 1")
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_text("Step 1 of 5")).to_be_visible()
    email = f"{name.split()[0].lower()}-{uuid.uuid4().hex[:6]}@example.com"
    page.locator("#ba-name").fill(name)
    page.locator("#ba-mobile").fill(f"9{uuid.uuid4().int % 10**9:09d}")
    page.locator("#ba-email").fill(email)
    page.locator("#ba-work").fill(f"{name.split()[0].lower()}@hdfcbank.com")
    page.locator("#ba-pw").fill(PASSWORD)
    check("screen 2")
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_text("Step 2 of 5")).to_be_visible()
    for box in page.locator(".ba-verify").all():
        box.get_by_role("button", name="Send code").click()
        code = re.search(r"\d{6}", box.locator(".ba-dev").inner_text()).group(0)
        box.locator("input").fill(code)
        box.get_by_role("button", name="Verify").click()
        expect(box.get_by_text("Verified")).to_be_visible()
    check("screen 3")
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_text("Step 3 of 5")).to_be_visible()
    page.locator("#ba-lender").select_option("HDFC Bank")
    page.locator("#ba-desig").select_option("Sales Manager")
    page.locator("#ba-cat").select_option("Home Loan")
    page.locator("#ba-state").select_option("Maharashtra")
    page.locator("#ba-district").fill("Pune")
    page.locator("#ba-city").fill("Pune")
    page.locator("#ba-branch").fill("FC Road branch")
    check("screen 4")
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_text("Step 4 of 5")).to_be_visible()
    page.get_by_role("button", name="Home Loan", exact=True).click()
    page.locator("input[type=file]").set_input_files(str(pdf))
    expect(page.get_by_role("link", name="policy-2026.pdf")).to_be_visible()
    page.locator("#ba-benefits").fill("LTV up to 80%.")
    check("screen 5")
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_text("Step 5 of 5")).to_be_visible()
    page.get_by_label("I am authorised to share these details and this policy with 9paisa.").check()
    check("screen 6")
    page.get_by_role("button", name="Submit", exact=True).click()
    expect(page.get_by_text("Application submitted · Under review")).to_be_visible()
    check("screen 7")
    assert page.get_by_role("button", name="New chat").count() == 0          # nothing usable before approval
    return email


def _api_banker(env, name) -> dict:
    """A submitted application made through the API (the paths that do not need the screens again)."""
    c = httpx.Client(base_url=env.base, headers={"Origin": env.base})
    ok = lambda r: (r.raise_for_status(), r.json())[1]  # noqa: E731
    first = name.split()[0].lower()
    ok(c.post("/api/banker/start", json={}))
    ok(c.put("/api/banker/contacts", json={"full_name": name, "mobile": f"9{uuid.uuid4().int % 10**9:09d}",
                                            "personal_email": f"{first}-{uuid.uuid4().hex[:6]}@example.com",
                                            "work_email": f"{first}@hdfcbank.com", "password": PASSWORD}))
    for ch in ("sms", "email"):
        code = ok(c.post("/api/banker/code", json={"channel": ch}))["dev_code"]
        ok(c.post("/api/banker/verify", json={"channel": ch, "code": code}))
    ok(c.put("/api/banker/professional", json={"lender": "HDFC Bank", "designation": "Sales Manager",
                                               "loan_category": "Home Loan", "state": "Maharashtra", "city": "Pune",
                                               "branch": "FC Road", "district": "Pune", "branch_pin": "411004"}))
    ok(c.put("/api/banker/products", json={"products": ["Home Loan"], "benefits": "LTV up to 80%."}))
    ok(c.post("/api/banker/file", files={"file": ("policy.pdf", PDF, "application/pdf")}))
    app = ok(c.post("/api/banker/submit", json={"authorised": True}))["application"]
    c.close()
    return app


def _decide(env, name, status, note=""):
    apps = env.api.get("/api/admin/bankers?status=").json()["applications"]
    app_id = next(a["id"] for a in apps if a["full_name"] == name)
    r = env.api.post(f"/api/admin/bankers/{app_id}/decision", json={"status": status, "note": note})
    assert r.status_code == 200, r.text


def test_register_approve_and_portal(bp_env, bp_page, tmp_path):
    name = f"Bina {uuid.uuid4().hex[:4]} Banker"
    page = bp_page()
    email = _register(page, tmp_path, name)

    admin = bp_page()
    _sign_in(admin, ADMIN)
    expect(admin.get_by_role("heading", name=re.compile("^Hello"))).to_be_visible(timeout=30_000)
    admin.goto("/#/admin/bankers", wait_until="domcontentloaded")
    admin.get_by_role("button", name=name).click()
    admin.get_by_role("button", name="Approve", exact=True).click()
    admin.get_by_role("button", name="Confirm: approve").click()
    expect(admin.get_by_text("Approved. Email: sent. SMS: sent.")).to_be_visible()

    page.reload(wait_until="domcontentloaded")                              # approved: the portal is Home
    expect(page.get_by_role("heading", name="Policy in force")).to_be_visible(timeout=30_000)
    expect(page.get_by_role("link", name="policy-2026.pdf")).to_be_visible()
    assert page.get_by_role("button", name="New chat").count() == 0
    page.goto("/copilot", wait_until="domcontentloaded")                         # no New Chat for a banker
    page.wait_for_function("() => location.hash === '#/home'")

    newer = tmp_path / "policy-2027.pdf"
    newer.write_bytes(PDF)
    page.get_by_role("button", name="Send a newer policy").click()
    with page.expect_file_chooser() as fc:
        page.get_by_role("button", name="Choose a file").click()
    fc.value.set_files(str(newer))
    page.get_by_role("button", name="Send for review").click()
    expect(page.get_by_text("Sent. The 9paisa team will check it.")).to_be_visible()
    expect(page.get_by_text("Waiting for the 9paisa team", exact=True)).to_be_visible()

    admin.reload(wait_until="domcontentloaded")
    updates = admin.locator("section", has=admin.get_by_role("heading", name=re.compile("^Policy updates")))
    expect(updates.get_by_text(name)).to_be_visible()
    updates.get_by_role("button", name="Approve", exact=True).click()
    updates.get_by_role("button", name="Confirm: approve").click()
    expect(updates.get_by_text("Approved. Email: sent.")).to_be_visible()

    page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("link", name="policy-2027.pdf").first).to_be_visible()
    expect(page.locator(".bp-history .tag", has_text="Approved")).to_be_visible()

    # the sign-in is the personal email and the screen-2 password
    page.context.clear_cookies()
    _sign_in(page, email)
    expect(page.get_by_role("heading", name="Policy in force")).to_be_visible(timeout=30_000)


@pytest.mark.parametrize("status,note,shown", [
    ("changes_requested", "Upload the 2026 policy, please.", "Changes requested:"),
    ("rejected", "We work only with branch staff for now.", "Your application was not approved."),
])
def test_changes_requested_and_rejected(bp_env, bp_page, status, note, shown):
    name = f"Asha {uuid.uuid4().hex[:4]} Banker"
    app = _api_banker(bp_env, name)
    _decide(bp_env, name, status, note)
    page = bp_page()
    _sign_in(page, app["personal_email"])
    expect(page.get_by_text(shown)).to_be_visible(timeout=30_000)
    expect(page.get_by_text(note)).to_be_visible()
    assert page.get_by_role("heading", name="Policy in force").count() == 0
    assert page.get_by_role("button", name="New chat").count() == 0
    if status == "changes_requested":                                   # straight back to the review, to edit
        expect(page.get_by_role("button", name="Submit again")).to_be_visible()
        expect(page.get_by_role("button", name="Edit Products and policy")).to_be_visible()


def test_phone_390(bp_env, bp_page, tmp_path):
    name = f"Chitra {uuid.uuid4().hex[:4]} Banker"
    page = bp_page((390, 844))
    _register(page, tmp_path, name, narrow=True)
    _decide(bp_env, name, "approved")
    page.reload(wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Policy in force")).to_be_visible(timeout=30_000)
    _no_sideways(page, "the portal")
    page.get_by_role("button", name="Send a newer policy").click()
    _no_sideways(page, "the newer-policy form")
