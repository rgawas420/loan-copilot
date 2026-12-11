"""E2E: Tools (PARTNER_TOOLS_PROMPT.md Stage 6) in the web app on its own server. Every tool starts off; an admin
switches them on and sets the FOIR default in Admin > Tools, and imports one company list and one PIN list. A partner
then opens the Tools page, works out an EMI, checks a company and a PIN code, and runs a CIBIL Check through consent,
OTP and a test payment to the report. The FOIR calculator is read in Hindi (server messages matched by pattern), and
at 390 px no tool page scrolls sideways.

The server runs with APP_ENV=development: the test credit bureau and test payments are refused in production."""
import base64
import os
import re
import uuid

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import FAILURES, Env, sign_in

COMPANIES = "Company Name,Category\nINFOSYS LIMITED,CAT A\nAcme Widgets Pvt Ltd,CAT B\n"
PINS = "PIN Code,City,State,Status,Branch\n411001,Pune,Maharashtra,Serviceable,Pune Camp\n411002,Pune,Maharashtra,Negative,\n"
LENDER = "Zeta Tools Lender"
SWITCHES = {"Tools page": "On", "EMI / FOIR / LTV / DSCR calculators": "On", "Company Category Check (PL)": "On",
            "Bank-wise PIN Code List (PL)": "On", "CIBIL Check (paid)": "On"}


@pytest.fixture(scope="module")
def env():
    e = Env(APP_ENV="development", CIBIL_PROVIDER="mock", PLACES_ENABLED="false", MULTILINGUAL="on",
            BYOK_ENCRYPTION_KEY=base64.urlsafe_b64encode(os.urandom(32)).decode())
    yield e
    e.close()


@pytest.fixture
def pages(chromium, request):
    contexts, made = [], []

    def make(env, viewport=(1280, 900), language=None):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=env.base,
                                   accept_downloads=True)
        ctx.set_default_timeout(15_000)
        if language:
            ctx.add_init_script(f"localStorage.setItem('9paisa-language', '{language}')")
        contexts.append(ctx)
        made.append(ctx.new_page())
        return made[-1]
    yield make
    if getattr(request.node, "e2e_failed", False):
        FAILURES.mkdir(exist_ok=True)
        for i, p in enumerate(made):
            try:
                p.screenshot(path=str(FAILURES / f"{request.node.name}-{i}.png"), full_page=True)
            except Exception:
                pass
    for c in contexts:
        c.close()


def _import(env, csv, list_type):
    q = "?list_type=pin" if list_type == "pin" else ""
    up = env.api.post(f"/api/admin/lender-lists/upload{q}", files={"file": (f"{list_type}.csv", csv.encode())})
    assert up.status_code == 200, up.text
    p = up.json()
    body = {"token": p["token"], "sheet": p["sheet"], "header_row": p["header_row"], "mapping": p["mapping"],
            "lender": LENDER, "kind": "category" if list_type == "company" else "", "list_date": "2026-12-01"}
    if list_type == "pin":
        body["list_type"] = "pin"
    else:
        body["min_salary"] = {"CAT A": "25,000", "CAT B": "35,000"}
    r = env.api.post("/api/admin/lender-lists/import", json=body)
    assert r.status_code == 200, r.text
    a = env.api.post(f"/api/admin/lender-lists/{r.json()['id']}/approve")
    assert a.status_code == 200, a.text


@pytest.fixture(scope="module")
def switched_on(env, chromium):
    """The admin switches every tool on in Admin > Tools (the console, not .env) and sets the FOIR default to 60%."""
    ctx = chromium.new_context(viewport={"width": 1280, "height": 900}, base_url=env.base)
    ctx.set_default_timeout(15_000)
    page = ctx.new_page()
    try:
        sign_in(page, env.account("Tools Admin", role="admin"))
        page.goto("/#/admin/tools")
        expect(page.get_by_role("heading", name="Tools", exact=True).last).to_be_visible()
        for label, value in SWITCHES.items():
            page.get_by_label(label, exact=True).select_option(label=value)
        page.get_by_label(re.compile("Default FOIR limit")).fill("60")
        page.get_by_role("button", name="Save settings").click()
        expect(page.get_by_role("status")).to_contain_text("Saved.")
        page.reload()
        expect(page.get_by_label("Tools page", exact=True)).to_have_value("on")
        expect(page.get_by_text("saved here").first).to_be_visible()
    finally:
        ctx.close()
    _import(env, COMPANIES, "company")
    _import(env, PINS, "pin")
    return True


def test_partner_uses_every_tool(env, pages, switched_on):
    page = pages(env)
    sign_in(page, env.account("Tools Partner"))
    page.goto("/#/tools")
    for name in ("EMI Calculator", "Company Category Check", "Bank-wise PIN Code List", "CIBIL Check"):
        expect(page.get_by_text(name, exact=True).first).to_be_visible()

    # EMI: the server's figure, the same as New Chat's formula
    page.goto("/#/tools/emi")
    page.locator("#tool-amount").fill("10 lakh")          # each field also has a slider with the same label
    page.locator("#tool-rate").fill("9")
    page.locator("#tool-tenure").fill("5")
    page.get_by_role("button", name="Calculate").click()
    expect(page.locator(".tool-result .tool-headline")).to_contain_text("₹20,758")

    # FOIR: the admin's 60% default is the hint and the limit used
    page.goto("/#/tools/foir")
    expect(page.get_by_placeholder("60 if blank")).to_be_visible()

    # Company: the lender's category and its minimum salary
    page.goto("/#/tools/company")
    page.get_by_label("Company name").fill("Infosys Ltd")
    page.get_by_label(re.compile("Take-home salary")).fill("30,000")
    page.get_by_role("button", name="Check", exact=True).click()
    table = page.locator(".co-table")
    expect(table).to_contain_text(LENDER)
    expect(table).to_contain_text("CAT A")
    expect(table).to_contain_text("Meets the minimum")

    # PIN: a negative-area PIN for the lender; never "not serviceable" for a lender without a list
    page.goto("/#/tools/pincode")
    page.get_by_label("PIN code", exact=True).fill("411002")
    page.get_by_role("button", name="Check", exact=True).click()
    expect(page.locator(".pn-table")).to_contain_text("Negative area")
    expect(page.locator(".tool-result")).not_to_contain_text("not serviceable")

    # CIBIL: consent, OTP, test payment, then the report
    page.goto("/#/tools/cibil")
    page.get_by_label("Full name (as on PAN)").fill("Ravi Kumar Sharma")
    page.get_by_label("PAN", exact=True).fill(f"ABCDE{uuid.uuid4().int % 10000:04d}F")
    page.get_by_label("Date of birth").fill("1988-04-12")
    page.get_by_label("Mobile (gets the OTP)").fill("9876543210")
    page.get_by_role("button", name="Continue").click()
    expect(page.locator(".cb-consent")).to_contain_text("I authorise 9paisa")
    page.get_by_label("The customer has read this and agrees.").check()
    page.get_by_role("button", name="Send OTP").click()
    otp = page.get_by_text(re.compile(r"Test OTP: \d+"))
    expect(otp).to_be_visible()
    code = re.search(r"Test OTP: (\d+)", otp.inner_text()).group(1)
    page.get_by_label("OTP the customer received").fill(code)
    page.get_by_role("button", name="Verify OTP").click()
    expect(page.locator(".cb-price")).to_contain_text("GST @ 18%")
    page.get_by_role("button", name=re.compile(r"^Pay .* \(test\)$")).click()
    expect(page.get_by_role("heading", name="What lenders will notice")).to_be_visible(timeout=30_000)
    expect(page.locator(".cb-dial")).to_be_visible()
    expect(page.locator(".cb-step .tool-headline")).to_contain_text("Report ready")


def test_admin_sees_the_pull_masked(env, pages, switched_on):
    """After the partner's check (the test above): Admin > Tools lists it masked, with the month's figures."""
    page = pages(env)
    sign_in(page, env.account("Tools Auditor", role="admin"))
    page.goto("/#/admin/tools")
    section = page.locator("section", has=page.get_by_role("heading", name="CIBIL Check pulls"))
    expect(section).to_contain_text("Report ready")
    expect(section).to_contain_text(re.compile(r"R\*+ K\*+ S\*+ · XXXXXX\d{3}F · XXXXXX3210"))   # masked, never in full
    expect(section).to_contain_text("₹118")
    expect(section).not_to_contain_text("Ravi")
    expect(section).not_to_contain_text("ABCDE")


def test_foir_in_hindi(env, pages, switched_on):
    from tests.e2e.conftest import PASSWORD
    from tests.system.harness import Browser
    email = env.account("Hindi Partner")
    api = Browser(env.base)                   # the account's own preference: the app applies it after signing in
    api.login(email, PASSWORD)
    assert api.request("PUT", "/api/language", json={"language": "hi"}).status_code == 200
    page = pages(env, language="hi")
    sign_in_hi(page, email)
    page.goto("/#/tools/foir")
    page.get_by_label("मासिक आय", exact=True).fill("1 lakh")
    page.get_by_role("button", name="हिसाब करें").click()
    result = page.locator(".tool-result")
    expect(result).to_contain_text("नई EMI की गुंजाइश")
    expect(result).to_contain_text("कोई मौजूदा EMI नहीं भरी")                     # a server warning, translated
    page.get_by_text("हिसाब कैसे हुआ").click()
    expect(result).to_contain_text("FOIR सीमा 60% बाज़ार का आम आँकड़ा है")          # matched by pattern, 60% kept
    # a bad amount: the server's problem in Hindi, both halves ("{label}: ...")
    page.get_by_label("मासिक आय", exact=True).fill("abc")
    page.get_by_role("button", name="हिसाब करें").click()
    expect(page.get_by_role("alert")).to_contain_text("मासिक आय: संख्या लिखें")


def sign_in_hi(page, email):
    """sign_in() waits for the English home heading; the Hindi screens show their own."""
    from tests.e2e.conftest import PASSWORD
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.locator("input[type=email]").fill(email)
    page.locator("input[type=password]").fill(PASSWORD)
    page.locator("form button[type=submit]").first.click()
    expect(page.locator("#composer-input")).to_be_visible(timeout=30_000)


@pytest.mark.parametrize("tool", ["", "emi", "foir", "ltv", "dscr", "company", "pincode", "cibil"])
def test_no_tool_scrolls_sideways_on_a_phone(env, pages, switched_on, tool):
    page = pages(env, viewport=(390, 844))
    sign_in(page, env.account("Phone Partner"))
    page.goto(f"/#/tools/{tool}" if tool else "/#/tools")
    expect(page.locator(".tool-card, .tool-form").first).to_be_visible()
    if tool == "emi":
        page.get_by_role("button", name="Calculate").click()
        expect(page.locator(".tool-result")).to_be_visible()
    wide = page.evaluate("() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth")
    assert wide <= 1, f"#/tools/{tool} scrolls sideways by {wide}px at 390 px"
