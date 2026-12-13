"""Admin > Traffic (app/services/traffic.py, app/api/traffic.py): page views, visitors without cookies or stored IPs,
sources and devices, signed-in accounts, the Google Analytics ID and the TRAFFIC switch."""
import uuid

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.core.config import get_settings
from app.services import accounts, traffic

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "traffic", "on")
    with traffic.closing(traffic._conn()) as c:
        c.executescript("DELETE FROM traffic_hits; DELETE FROM traffic_salts; DELETE FROM traffic_settings;")
        c.commit()
    traffic._settings_cache["data"] = None


def _client(admin=False):
    c = TestClient(main.app, headers={"user-agent": CHROME})
    r = c.post("/api/auth/register", json={"email": f"tr-{uuid.uuid4().hex[:8]}@example.com", "name": "Asha Rao",
                                           "password": "correct-horse", "account_type": "customer"})
    u = r.json()["user"]
    accounts.update_user(u["id"], -1, role="admin" if admin else "user")    # the first account is made an admin
    return c, u


def test_helpers_classify_pages_sources_and_devices():
    assert traffic.clean_path("/marketplace/learn/?utm_source=x") == "/marketplace/learn"
    assert traffic.clean_path("/copilot#/c/8f2a-1") == "/copilot#/c"
    assert traffic.clean_path("/") == "/"
    for bad in ("https://evil.example/", "//evil.example", "/api/auth/me", ""):
        assert traffic.clean_path(bad) is None
    assert traffic.source_of("https://www.google.co.in/", "9paisa.com")["source"] == "Google"
    assert traffic.source_of("https://l.facebook.com/x", "9paisa.com") == {"source": "Facebook", "ref_host": "l.facebook.com"}
    assert traffic.source_of("https://9paisa.com/marketplace", "www.9paisa.com")["source"] == "Internal"
    assert traffic.source_of("", "9paisa.com")["source"] == "Direct"
    assert traffic.source_of("https://blog.example.org/p", "9paisa.com") == {"source": "blog.example.org", "ref_host": "blog.example.org"}
    assert traffic.source_of("https://www.google.com/", "9paisa.com", utm_source="whatsapp")["source"] == "WhatsApp"
    assert traffic.device_of(IPHONE) == {"device": "Phone", "browser": "Safari", "os": "iOS"}
    assert traffic.device_of(CHROME) == {"device": "Desktop", "browser": "Chrome", "os": "Windows"}
    assert traffic.is_bot("Googlebot/2.1 (+http://www.google.com/bot.html)") and traffic.is_bot("")


def test_beacon_counts_visitors_once_a_day_without_cookies_or_ips():
    c = TestClient(main.app, headers={"user-agent": CHROME})
    r = c.post("/api/traffic/hit", json={"path": "/", "referrer": "https://www.google.com/", "tz": "Asia/Kolkata", "lang": "en-IN"})
    assert r.status_code == 200 and r.json() == {"ga": ""}
    assert "set-cookie" not in r.headers
    c.post("/api/traffic/hit", json={"path": "/marketplace/learn", "referrer": "http://testserver/"})
    TestClient(main.app, headers={"user-agent": IPHONE}).post("/api/traffic/hit", json={"path": "/", "width": 390})
    TestClient(main.app, headers={"user-agent": "Googlebot/2.1"}).post("/api/traffic/hit", json={"path": "/"})
    with traffic.closing(traffic._conn()) as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM traffic_hits ORDER BY id").fetchall()]
    assert len(rows) == 3                                         # the crawler is not counted
    assert rows[0]["visitor"] == rows[1]["visitor"] != rows[2]["visitor"]
    assert "testclient" not in str(rows) and all(len(r["visitor"]) == 20 for r in rows)    # no IP stored
    s = traffic.summary(7)
    assert s["totals"]["views"] == 3 and s["totals"]["visitors"] == 2 and s["totals"]["accounts"] == 0
    assert {"name": "Google", "visitors": 1} in s["sources"] and {"name": "Direct", "visitors": 1} in s["sources"]
    assert {p["name"] for p in s["pages"]} == {"/", "/marketplace/learn"}
    assert {d["name"] for d in s["devices"]} == {"Desktop", "Phone"}
    assert s["series"][-1]["views"] == 3 and len(s["series"]) == 7
    assert s["live"]["visitors"] == 2


def test_switch_off_records_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "traffic", "off")
    TestClient(main.app, headers={"user-agent": CHROME}).post("/api/traffic/hit", json={"path": "/"})
    assert traffic.summary(7)["totals"]["views"] == 0


def test_signed_in_accounts_are_listed_and_admins_left_out_by_default():
    admin, a = _client(admin=True)                                # first: the only admin cannot be demoted
    user, u = _client()
    user.post("/api/traffic/hit", json={"path": "/marketplace/home-loan"})
    user.post("/api/traffic/hit", json={"path": "/copilot#/home"})
    admin.post("/api/traffic/hit", json={"path": "/copilot#/admin"})
    listed = admin.get("/api/admin/traffic/accounts?days=7").json()["accounts"]
    assert [x["id"] for x in listed] == [u["id"]]
    assert listed[0]["views"] == 2 and listed[0]["last_page"] == "/copilot#/home" and listed[0]["name"] == "Asha Rao"
    with_admins = admin.get("/api/admin/traffic/accounts?days=7&admins=true").json()["accounts"]
    assert {x["id"] for x in with_admins} == {u["id"], a["id"]}
    one = admin.get(f"/api/admin/traffic/accounts/{u['id']}").json()
    assert [v["path"] for v in one["visits"]] == ["/copilot#/home", "/marketplace/home-loan"]
    assert admin.get("/api/admin/traffic/summary?days=7").json()["totals"]["accounts"] == 1
    assert admin.get("/api/admin/traffic/accounts/999999").status_code == 404
    assert user.get("/api/admin/traffic/summary").status_code == 403         # admins only
    assert TestClient(main.app).get("/api/admin/traffic/accounts").status_code == 401


def test_google_analytics_id_is_checked_and_returned_by_the_beacon():
    admin, _ = _client(admin=True)
    assert admin.put("/api/admin/traffic/settings", json={"ga_id": "UA-1234-1"}).status_code == 400
    r = admin.put("/api/admin/traffic/settings", json={"ga_id": " g-ab12cd34ef "})
    assert r.status_code == 200 and r.json()["ga_id"] == "G-AB12CD34EF" and r.json()["enabled"] is True
    hit = TestClient(main.app, headers={"user-agent": CHROME}).post("/api/traffic/hit", json={"path": "/"})
    assert hit.json() == {"ga": "G-AB12CD34EF"}


def test_tag_manager_id_or_a_pasted_snippet_is_accepted():
    admin, _ = _client(admin=True)
    snippet = ('<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-TZZZX85W"></script>\n'
               "<script>window.dataLayer = window.dataLayer || []; function gtag(){dataLayer.push(arguments);} "
               "gtag('js', new Date());</script>")
    r = admin.put("/api/admin/traffic/settings", json={"ga_id": snippet})
    assert r.status_code == 200 and r.json()["ga_id"] == "GTM-TZZZX85W"
    assert admin.put("/api/admin/traffic/settings", json={"ga_id": "gtm-ab12cd"}).json()["ga_id"] == "GTM-AB12CD"
    assert admin.put("/api/admin/traffic/settings", json={"ga_id": "<script>nothing here</script>"}).status_code == 400
    assert admin.put("/api/admin/traffic/settings", json={"ga_id": ""}).json()["ga_id"] == ""
