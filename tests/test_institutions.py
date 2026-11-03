"""The financial institution registry (Phase 1, app/services/institutions.py): seeded once from the built-in lender
list, then the admin's; official domains shared with the official-sites list; a page counts as an official source
only on the institution's own domains; admins only; every change recorded."""
import uuid
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.rag import sources
from app.services import accounts, institutions as reg, official_sites


@pytest.fixture(autouse=True)
def fresh_registry():
    """Each test starts from an empty registry (seeded again on first read) and no admin-added sites."""
    reg.init_db()
    with closing(accounts._conn()) as c:
        for t in ("institutions", "institution_sources", "institution_events"):
            c.execute(f"DELETE FROM {t}")
        c.commit()
    for r in official_sites.rows():
        with closing(official_sites._db()) as db:
            db.execute("DELETE FROM kb_official_sites WHERE domain=?", (r["domain"],))
            db.commit()
    sources.reload_admin_sites()
    yield


def _admin():
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"inst-{uuid.uuid4().hex[:8]}@example.com", "name": "A",
                                           "password": "correct-horse"}).json()["user"]
    accounts.update_user(u["id"], -1, role="admin")
    return c, u


def _by_name(c, name):
    return next(i for i in c.get("/api/admin/institutions").json()["institutions"] if i["name"] == name)


def test_the_registry_is_seeded_once_from_the_built_in_list_with_types_to_check():
    c, _ = _admin()
    body = c.get("/api/admin/institutions").json()
    names = {i["name"]: i for i in body["institutions"]}
    assert "HDFC Bank" in names and "Urban Money" not in names
    assert names["State Bank of India"]["type"] == "Public Bank" and names["Canara Bank"]["regulatory_category"] == "Bank"
    assert names["AU Small Finance Bank"]["type"] == "Small Finance Bank"
    assert names["LIC Housing Finance"]["type"] == "HFC" and names["Tata Capital"]["type"] == "Unclassified"
    assert not names["HDFC Bank"]["type_checked"] and names["HDFC Bank"]["domains"] == sources.lender_domains()["HDFC Bank"]
    assert body["stats"]["institutions"] == len(names) and body["stats"]["unchecked_types"] == len(names)
    hdfc = names["HDFC Bank"]["id"]
    c.delete(f"/api/admin/institutions/{hdfc}")
    assert reg.seed() == 0 and "HDFC Bank" not in {i["name"] for i in reg.listing()}       # not brought back


def test_an_admin_adds_and_edits_an_institution_and_every_change_is_recorded():
    c, u = _admin()
    r = c.post("/api/admin/institutions", json={"name": "Example Finance Ltd", "type": "NBFC",
                                                "aliases": "Example Finance, EFL", "frequency": "daily"})
    assert r.status_code == 200, r.text
    inst = r.json()
    assert inst["type"] == "NBFC" and inst["regulatory_category"] == "NBFC" and inst["aliases"] == ["Example Finance", "EFL"]
    assert inst["monitoring"] == "paused" and inst["type_checked"]
    assert c.post("/api/admin/institutions", json={"name": "example finance ltd"}).status_code == 409
    r = c.put(f"/api/admin/institutions/{inst['id']}", json={"monitoring": "active", "name": "Renamed"})
    assert r.json()["monitoring"] == "active" and r.json()["name"] == "Example Finance Ltd"        # the name stays
    events = c.get(f"/api/admin/institutions/{inst['id']}").json()["events"]
    assert [e["action"] for e in events] == ["updated", "created"] and events[0]["by"] == u["email"]
    assert "monitoring: paused -> active" in events[0]["detail"]
    assert c.put(f"/api/admin/institutions/{inst['id']}", json={"type": "Bank of Mars"}).status_code == 400
    assert c.put(f"/api/admin/institutions/{inst['id']}", json={"frequency": "hourly"}).status_code == 400


def test_confirming_a_seeded_type_marks_it_checked():
    c, _ = _admin()
    tata = _by_name(c, "Tata Capital")
    r = c.put(f"/api/admin/institutions/{tata['id']}", json={"type": "NBFC"})
    assert r.json()["type"] == "NBFC" and r.json()["type_checked"] and r.json()["regulatory_category"] == "NBFC"


def test_domains_go_through_the_official_sites_list_with_a_verification_note():
    c, _ = _admin()
    inst = c.post("/api/admin/institutions", json={"name": "Example Finance Ltd", "type": "NBFC"}).json()
    assert c.post(f"/api/admin/institutions/{inst['id']}/domains", json={"domain": "examplefinance.in",
                                                                          "note": "x"}).status_code == 422
    r = c.post(f"/api/admin/institutions/{inst['id']}/domains",
               json={"domain": "https://www.ExampleFinance.in/loans", "note": "From the RBI list of NBFCs"})
    assert r.status_code == 200 and r.json()["domains"] == ["examplefinance.in"]
    assert sources.lender_domains()["Example Finance Ltd"] == ["examplefinance.in"]       # one list for the whole app
    assert sources.web_label("https://examplefinance.in/lap", "Example Finance Ltd") == "Official"
    r = c.post(f"/api/admin/institutions/{inst['id']}/domains", json={"domain": "hdfcbenk.com", "note": "a typo test"})
    assert r.status_code == 400 and "imitation" in r.json()["detail"]
    r = c.post(f"/api/admin/institutions/{inst['id']}/domains/remove",
               json={"domain": "examplefinance.in", "note": "wrong company"})
    assert r.json()["domains"] == [] and "Example Finance Ltd" not in sources.lender_domains()


def test_a_page_is_an_official_source_only_on_the_institutions_own_domains():
    c, _ = _admin()
    hdfc = _by_name(c, "HDFC Bank")
    ok = c.post(f"/api/admin/institutions/{hdfc['id']}/sources",
                json={"url": "https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan", "kind": "product_page",
                      "source_class": "official_website", "product": "Home Loan"})
    assert ok.status_code == 200 and ok.json()["source_list"][0]["product"] == "Home Loan"
    bad = c.post(f"/api/admin/institutions/{hdfc['id']}/sources",
                 json={"url": "https://www.loanaggregator.example/hdfc-home-loan", "source_class": "official_website"})
    assert bad.status_code == 400 and "not one of HDFC Bank's official domains" in bad.json()["detail"]
    ref = c.post(f"/api/admin/institutions/{hdfc['id']}/sources",
                 json={"url": "https://www.loanaggregator.example/hdfc-home-loan", "source_class": "third_party"})
    assert ref.status_code == 200                                         # kept, but only as a reference
    rbi = c.post(f"/api/admin/institutions/{hdfc['id']}/sources",
                 json={"url": "https://www.rbi.org.in/Scripts/NotificationUser.aspx", "source_class": "regulator"})
    assert rbi.status_code == 200
    for url in ("http://www.hdfcbank.com/x", "https://10.0.0.1/rates", "https://user@hdfcbank.com/x"):
        assert c.post(f"/api/admin/institutions/{hdfc['id']}/sources",
                      json={"url": url, "source_class": "official_website"}).status_code == 400, url
    dup = c.post(f"/api/admin/institutions/{hdfc['id']}/sources",
                 json={"url": "https://www.hdfcbank.com/personal/borrow/popular-loans/home-loan"})
    assert dup.status_code == 409


def test_a_source_can_be_paused_reclassified_only_when_allowed_and_removed():
    c, _ = _admin()
    hdfc = _by_name(c, "HDFC Bank")
    src = c.post(f"/api/admin/institutions/{hdfc['id']}/sources",
                 json={"url": "https://www.loanaggregator.example/hdfc", "source_class": "third_party"}).json()["source_list"][0]
    r = c.put(f"/api/admin/institutions/sources/{src['id']}", json={"source_class": "official_website"})
    assert r.status_code == 400                                           # a third-party page cannot become official
    r = c.put(f"/api/admin/institutions/sources/{src['id']}", json={"status": "paused", "frequency": "monthly"})
    assert r.json()["source_list"][0]["status"] == "paused" and r.json()["source_list"][0]["frequency"] == "monthly"
    r = c.delete(f"/api/admin/institutions/sources/{src['id']}")
    assert r.json()["source_list"] == []
    actions = [e["action"] for e in c.get(f"/api/admin/institutions/{hdfc['id']}").json()["events"]]
    assert actions[:3] == ["source_removed", "source_updated", "source_added"]


def test_only_admins_reach_the_registry():
    c = TestClient(app)
    c.post("/api/auth/register", json={"email": f"user-{uuid.uuid4().hex[:8]}@example.com", "name": "U",
                                       "password": "correct-horse"})
    assert c.get("/api/admin/institutions").status_code in (401, 403)
    assert c.post("/api/admin/institutions", json={"name": "Sneaky Bank"}).status_code in (401, 403)
    assert TestClient(app).get("/api/admin/institutions").status_code == 401


def test_deleting_an_institution_keeps_its_domains_official_and_its_history():
    c, _ = _admin()
    inst = c.post("/api/admin/institutions", json={"name": "Example Finance Ltd", "type": "NBFC"}).json()
    c.post(f"/api/admin/institutions/{inst['id']}/domains", json={"domain": "examplefinance.in", "note": "From the RBI list"})
    c.post(f"/api/admin/institutions/{inst['id']}/sources", json={"url": "https://examplefinance.in/lap"})
    assert c.delete(f"/api/admin/institutions/{inst['id']}").status_code == 200
    assert c.get(f"/api/admin/institutions/{inst['id']}").status_code == 404
    assert "Example Finance Ltd" in sources.lender_domains()
    with closing(accounts._conn()) as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM institution_sources WHERE institution_id=?",
                            (inst["id"],)).fetchone()["n"] == 0
        assert conn.execute("SELECT action FROM institution_events WHERE institution_id=? ORDER BY at DESC LIMIT 1",
                            (inst["id"],)).fetchone()["action"] == "deleted"
