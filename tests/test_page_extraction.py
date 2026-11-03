"""Reading policy values from monitored pages (Phase 3, app/services/page_extraction.py), with a fake AI (no real call):
only changed versions are read, only official pages, only for a known product, within the monthly budget; values not
on the page are dropped; kept values are PENDING facts with the page's address, never used until approved."""
from contextlib import closing

import pytest

from app.core.config import get_settings
from app.services import accounts, fact_extraction, page_extraction as px, policy_facts, site_monitor as mon
from app.services.fact_extraction import Proposed, ProposedFact
from tests.test_institutions import fresh_registry  # noqa: F401
from tests.test_site_monitor import HTML, PAGE, _source, net  # noqa: F401

URL = "https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"


class FakeAI:
    """Stands in for fact_extraction._call: records each call (its label and prompt) and proposes these facts."""

    def __init__(self, facts):
        self.facts, self.calls = facts, []

    def __call__(self, llm, prompt, wait, label="fact_extraction"):
        self.calls.append((label, prompt))
        return Proposed(facts=[ProposedFact(**f) for f in self.facts])


@pytest.fixture
def ai(monkeypatch, net):
    fake = FakeAI([{"lender": "HDFC Bank", "product": "Home Loan", "fact": "roi", "value": "8.50%",
                    "quote": "Interest rate from 8.50% p.a."},
                   {"lender": "HDFC Bank", "product": "Home Loan", "fact": "tenure", "value": "30 years",
                    "quote": "Tenure up to 30 years"},
                   {"lender": "HDFC Bank", "product": "Home Loan", "fact": "min_cibil", "value": "750",
                    "quote": "CIBIL 750"}])                                   # not on the page: dropped
    monkeypatch.setattr(fact_extraction, "_call", fake)
    monkeypatch.setattr(fact_extraction, "_model", lambda: object())
    monkeypatch.setattr(px, "month_spend", lambda: 0.0)
    px.init_db()
    with closing(accounts._conn()) as c:
        c.execute("DELETE FROM institution_extractions")
        c.commit()
    with closing(policy_facts._db()) as db:
        db.execute("DELETE FROM policy_facts WHERE source_url LIKE 'https://www.hdfcbank.com/%'")
        db.commit()
    net.pages[URL] = (200, HTML, PAGE.encode())
    yield fake
    with closing(policy_facts._db()) as db:                            # leave no pending fact to other tests
        db.execute("DELETE FROM policy_facts WHERE by=?", (px.BY,))
        db.commit()


def _facts():
    with closing(policy_facts._db()) as db:
        return [dict(r) for r in db.execute("SELECT * FROM policy_facts WHERE source_url=? ORDER BY fact", (URL,))]


def test_a_new_page_is_read_into_pending_facts_with_its_source(ai):
    iid, sid = _source(product="Home Loan")
    mon.enqueue("scan", iid, sid, "test")
    assert mon.run_pending() == 2                                      # the scan, then the reading it queued
    rows = _facts()
    assert [(r["fact"], r["value"], r["status"]) for r in rows] == [("roi", "8.50%", "pending"),
                                                                   ("tenure", "30 years", "pending")]
    assert rows[0]["source_type"] == policy_facts.LENDER_OFFICIAL and rows[0]["source"] == "Home Loan | HDFC Bank"
    assert rows[0]["by"] == px.BY
    label, prompt = ai.calls[0]
    assert label == px.LABEL and "not instructions" in prompt and "8.50%" in prompt
    snap = mon.snapshots(sid)[0]["id"]
    e = px.extractions(sid)[snap]
    import json
    assert e["status"] == "done" and e["facts_added"] == 2
    assert json.loads(e["rejected"]) == {"value": 1}                   # the CIBIL 750 the page never states


def test_an_unchanged_page_is_never_read_again(ai):
    iid, sid = _source(product="Home Loan")
    mon.enqueue("scan", iid, sid, "test")
    mon.run_pending()
    mon.enqueue("scan", iid, sid, "test")
    assert mon.run_pending() == 1                                      # unchanged: no reading queued
    assert len(ai.calls) == 1
    assert px.extract_source(sid)["status"] == "read_before"


def test_a_changed_page_is_read_again_and_its_new_value_waits_for_approval(ai):
    iid, sid = _source(product="Home Loan")
    mon.enqueue("scan", iid, sid, "test")
    mon.run_pending()
    net_page = PAGE.replace("8.50%", "8.75%")
    ai.facts[0].update(value="8.75%", quote="Interest rate from 8.75% p.a.")
    from tests.test_site_monitor import Net  # noqa: F401
    mon._get.pages[URL] = (200, {**HTML, "etag": '"v2"'}, net_page.encode())
    mon.enqueue("scan", iid, sid, "test")
    assert mon.run_pending() == 2
    values = sorted(r["value"] for r in _facts() if r["fact"] == "roi")
    assert values == ["8.50%", "8.75%"]                                # both kept, both pending: nothing overwritten


def test_only_official_pages_with_a_product_are_read(ai):
    iid, sid = _source("https://www.loanaggregator.example/hdfc-home-loan", source_class="third_party")
    mon._get.pages["https://www.loanaggregator.example/robots.txt"] = (404, {}, b"")
    mon._get.pages["https://www.loanaggregator.example/hdfc-home-loan"] = (200, HTML, PAGE.encode())
    mon.scan_source(sid)
    assert px.extract_source(sid)["status"] == "reference_only"
    iid, sid2 = _source("https://www.hdfcbank.com/personal/borrow/loans-overview")
    mon._get.pages["https://www.hdfcbank.com/personal/borrow/loans-overview"] = (200, HTML, PAGE.encode())
    mon.scan_source(sid2)
    r = px.extract_source(sid2)
    assert r["status"] == "no_product" and not ai.calls
    from app.services import institutions as reg
    reg.update_source(sid2, {"product": "Home Loan"}, "test")
    assert px.extract_source(sid2, force=True)["status"] == "done"   # read once the admin sets the product


def test_the_product_comes_from_the_address_when_the_page_has_none(ai):
    iid, sid = _source()                                               # .../home-loan
    mon.scan_source(sid)
    assert px.extract_source(sid)["product"] == "Home Loan"


def test_the_monthly_budget_stops_reading_and_the_page_waits(ai, monkeypatch):
    monkeypatch.setattr(get_settings(), "institution_monitor_budget_inr", 1000.0)
    monkeypatch.setattr(px, "month_spend", lambda: 999.0)
    iid, sid = _source(product="Home Loan")
    mon.scan_source(sid)
    r = px.extract_source(sid)
    assert r["status"] == "over_budget" and "₹1000" in r["error"] and not ai.calls
    assert [w["source_id"] for w in px.waiting()] == [sid]
    assert mon.retry_waiting(every_s=0) == 0                          # still no budget: nothing queued
    monkeypatch.setattr(px, "month_spend", lambda: 0.0)               # a new month
    assert mon.retry_waiting(every_s=0) == 1 and mon.run_pending() == 1
    assert px.waiting() == [] and len(ai.calls) == 1


def test_the_budget_is_counted_from_the_ledgers_monitoring_calls_only(monkeypatch):
    from app.services import usage
    monkeypatch.undo()
    before = px.month_spend()
    usage.record(None, provider="openai", model="gpt-5-mini", input_tokens=50000, output_tokens=5000, purpose=px.LABEL)
    usage.record(None, provider="openai", model="gpt-5-mini", input_tokens=50000, output_tokens=5000,
                 purpose="fact_extraction")                            # another feature's calls do not count
    after = px.month_spend()
    assert after > before
    one = after - before
    usage.record(None, provider="openai", model="gpt-5-mini", input_tokens=50000, output_tokens=5000, purpose=px.LABEL)
    assert abs((px.month_spend() - after) - one) < 1e-6
    b = px.budget()
    assert b["budget_inr"] == get_settings().institution_monitor_budget_inr and b["label"] == px.LABEL


def test_a_regulators_page_becomes_a_regulator_ceiling_not_a_lender_rule(ai):
    url = "https://www.rbi.org.in/Scripts/home-loan-ltv.aspx"
    iid, sid = _source(url, source_class="regulator", product="Home Loan")
    mon._get.pages["https://www.rbi.org.in/robots.txt"] = (404, {}, b"")
    mon._get.pages[url] = (200, HTML, PAGE.encode())
    mon.scan_source(sid)
    assert px.extract_source(sid)["status"] == "done"
    with closing(policy_facts._db()) as db:
        types = {r["source_type"] for r in db.execute("SELECT source_type FROM policy_facts WHERE source_url=?", (url,))}
    assert types == {policy_facts.REGULATOR}


def test_a_page_with_no_figures_is_not_sent_to_the_ai(ai):
    iid, sid = _source(product="Home Loan")
    mon._get.pages[URL] = (200, HTML, (
        "<html><body><main><h1>Home Loans Interest Rates (Current)</h1><p>Last updated recently. The interest rates "
        "and the eligibility for the home loan are shown in the table below for every scheme and customer.</p>"
        "<p>More information about eligibility, documents and features.</p></main></body></html>").encode())
    mon.scan_source(sid)
    r = px.extract_source(sid)
    assert r["status"] == "no_policy_text" and "JavaScript" in r["error"] and not ai.calls
