"""The RMs on a "Find suitable banks" result (app/rag/result_bankers.py): the suggested lender and the next suitable
ones, the case's city from its place / district / PIN, names and numbers only from the RM lists (a fake directory
here), and the /api/recommend result carrying them."""
import pytest
from fastapi.testclient import TestClient

from app.rag import bankers, result_bankers
from app.services import banker_directory, places

CITIES = {"pune": "Pune", "solapur": "Solapur", "mumbai": "Mumbai"}
LISTED = {("Pune", "L&T Finance"): [("Asha Kulkarni", "9800000101", "Sales Manager", "Kothrud")],
          ("Pune", "HDFC Bank"): [("Ravi Patil", "9800000102", "", ""), ("Neha Joshi", "98000001", "RM", "")],
          ("Solapur", "L&T Finance"): [("Kiran Rao", "9800000103", "", "Solapur")]}
RESULT = {"top_lender": "L&T Finance", "status": "Possible - Credit Check Required",
          "alternative_lenders": [{"lender": "HDFC Bank", "status": "Strong Match"},
                                  {"lender": "Axis Bank", "status": "Not Suitable"},
                                  {"lender": "Tata Capital", "status": "Possible - Credit Check Required"},
                                  {"lender": "Bajaj Finance", "status": "Strong Match"}]}


@pytest.fixture
def fake(monkeypatch):
    calls = []

    def known_city(text):
        t = (text or "").lower()
        return next((v for k, v in CITIES.items() if k in t), "")

    def find(loan_type, city, lenders=None, exclude=None, top=5):
        calls.append((loan_type, city, tuple(lenders or ()), top))
        rows = LISTED.get((city, (lenders or [""])[0]), [])[:top]
        return bankers.Match(loan_type=loan_type, city=city, top=[
            bankers.Banker(lender=lenders[0], name=n, phone=p, match="Strong", path="rm.xlsx", title="RM list",
                           recency=202611, priority=1, designation=d, branch=b) for n, p, d, b in rows])
    monkeypatch.setattr(result_bankers, "_directory_ready", lambda: True)
    monkeypatch.setattr(banker_directory, "known_city", known_city)
    monkeypatch.setattr(banker_directory, "canonical_lender", lambda n: (n, True))
    monkeypatch.setattr(bankers, "find", find)
    monkeypatch.setattr(places, "district", lambda name: {"mohol": "Solapur"}.get((name or "").lower()))
    monkeypatch.setattr(places, "pin_place", lambda pin: {"411001": {"city": "Pune City", "district": "Pune"},
                                                          "413213": {"city": "Mohol", "district": "Solapur"}}.get(pin))
    return calls


def test_the_suggested_lender_and_the_next_suitable_ones_with_their_rms(fake):
    c = result_bankers.for_result(RESULT, {"loan_type": "Personal Loan", "location": "Pune"})
    assert (c["city"], c["note"], c["ask"]) == ("Pune", "", "")
    assert [(l["lender"], l["suggested"]) for l in c["lenders"]] == [
        ("L&T Finance", True), ("HDFC Bank", False), ("Tata Capital", False)]     # never a "Not Suitable" one; 3 at most
    lt, hdfc, tata = c["lenders"]
    assert lt["bankers"][0] == {"name": "Asha Kulkarni", "phone": "9800000101", "designation": "Sales Manager",
                                "branch": "Kothrud", "match": "Strong", "listed": "Nov 2026", "check": ""}
    assert [b["name"] for b in hdfc["bankers"]] == ["Ravi Patil", "Neha Joshi"]
    assert hdfc["bankers"][1]["check"] == "verify number"                          # not 10 digits: flagged, kept
    assert tata["bankers"] == []                                                   # none listed: none invented
    assert all(call[:2] == ("Personal Loan", "Pune") and call[3] == 2 for call in fake)


def test_a_town_the_rm_lists_do_not_name_is_searched_as_its_district(fake):
    c = result_bankers.for_result(RESULT, {"loan_type": "Personal Loan", "property_location": "Mohol"})
    assert c["city"] == "Solapur" and "Mohol" in c["note"] and "Solapur" in c["note"]
    assert c["lenders"][0]["bankers"][0]["name"] == "Kiran Rao"


@pytest.mark.parametrize("case,city", [({"pin": "411001"}, "Pune"), ({"prop_pin": "413213", "pin": "411001"}, "Solapur")])
def test_without_a_place_the_pin_gives_the_city(fake, case, city):
    c = result_bankers.for_result(RESULT, {"loan_type": "Personal Loan", **case})
    assert c["city"] == city and c["lenders"][0]["bankers"]


def test_no_place_and_no_pin_asks_for_the_city_and_lists_no_one(fake):
    c = result_bankers.for_result(RESULT, {"loan_type": "Personal Loan"})
    assert c["city"] == "" and "city or PIN" in c["ask"] and all(not l["bankers"] for l in c["lenders"])
    assert fake == []                                                              # nothing searched without a city


def test_no_lender_no_directory_or_a_failure_means_no_rm_block(fake, monkeypatch):
    assert result_bankers.for_result({"top_lender": None}, {"location": "Pune"}) is None
    monkeypatch.setattr(result_bankers, "_directory_ready", lambda: False)
    assert result_bankers.for_result(RESULT, {"location": "Pune", "pin": "411001"}) is None and fake == []
    monkeypatch.setattr(result_bankers, "_directory_ready", lambda: True)
    monkeypatch.setattr(bankers, "find", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert result_bankers.for_result(RESULT, {"location": "Pune"}) is None


def test_the_recommendation_result_carries_the_rms(fake, monkeypatch):
    from app.main import app
    from app.rag import workflow
    monkeypatch.setattr(workflow, "run_recommendation", lambda case: {**RESULT, "trace": [], "evidence_source": "x"})
    from app.services import billing, usage                # earlier tests may have used up today's visitor allowance
    real = billing.get_settings_all
    monkeypatch.setattr(usage.billing, "get_settings_all",
                        lambda *a, **k: {**real(*a, **k), "anonymous_daily_tokens": 10 ** 12})
    r = TestClient(app).post("/api/recommend", json={"case": {"loan_type": "Personal Loan", "location": "Pune",
                                                              "pin": "411001"}})
    assert r.status_code == 200, r.text
    rm = r.json()["rm_contacts"]
    assert rm["city"] == "Pune" and rm["lenders"][0]["bankers"][0]["phone"] == "9800000101"
