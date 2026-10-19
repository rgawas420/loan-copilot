"""Official websites admins maintain: added domains become Official (with who verified them and how), a wrong
built-in one can be blocked, imitations are refused, and only admins can change the list."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import sources
from app.services import accounts


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "kb_index_db", tmp_path / "kb.db")
    monkeypatch.setattr(sources, "_admin_sites", None)
    yield
    sources._admin_sites = None


def _client(admin=True):
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"os-{uuid.uuid4().hex[:8]}@example.com", "name": "O",
                                           "password": "correct-horse"}).json()["user"]
    if admin:
        accounts.update_user(u["id"], -1, role="admin")
    return c


def test_an_added_site_is_official_and_a_blocked_one_is_not():
    c = _client()
    assert sources.web_label("https://www.zentrixhfc.in/x") == "Public"
    r = c.post("/api/admin/kb/official-sites", json={"institution": "Zentrix Housing Finance",
                                                     "domain": "https://www.ZentrixHFC.in/loans",
                                                     "note": "From the annual report 2025-26"})
    assert r.status_code == 200 and r.json() == {"institution": "Zentrix Housing Finance", "domain": "zentrixhfc.in"}
    assert sources.web_label("https://www.zentrixhfc.in/x") == "Official"
    assert "zentrixhfc.in" in sources.lender_domains()["Zentrix Housing Finance"]
    row = next(x for x in c.get("/api/admin/kb/official-sites").json()["sites"] if x["domain"] == "zentrixhfc.in")
    assert row["origin"] == "admin" and row["note"] == "From the annual report 2025-26" and row["verified_by"]

    assert c.post("/api/admin/kb/official-sites/block", json={"domain": "hdfc.bank.in", "note": "Not live yet"}).status_code == 200
    assert sources.web_label("https://hdfc.bank.in/x") == "Public"
    assert sources.web_label("https://www.hdfcbank.com/x") == "Official"             # the bank's other domain stays
    assert next(x for x in c.get("/api/admin/kb/official-sites").json()["sites"] if x["domain"] == "hdfc.bank.in")["blocked"]
    assert c.post("/api/admin/kb/official-sites/unblock", json={"domain": "hdfc.bank.in"}).status_code == 200
    assert sources.web_label("https://hdfc.bank.in/x") == "Official"


def test_imitations_bad_domains_and_missing_notes_are_refused():
    c = _client()
    post = lambda **b: c.post("/api/admin/kb/official-sites", json={"institution": "HDFC Bank", "note": "checked", **b})
    assert "imitation of hdfcbank.com" in post(domain="hdfcbank-loans.in").json()["detail"]
    assert post(domain="10.0.0.1").status_code == 400
    assert post(domain="user@hdfcbank.com").status_code == 400
    assert c.post("/api/admin/kb/official-sites", json={"institution": "X", "domain": "x-finance.in", "note": ""}).status_code == 400
    plain = _client(admin=False)
    assert plain.get("/api/admin/kb/official-sites").status_code == 403
    assert plain.post("/api/admin/kb/official-sites", json={"institution": "A", "domain": "a.in", "note": "trust me"}).status_code == 403
