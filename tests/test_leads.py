"""Leads CRM Stage 1 (app/services/leads.py, app/api/leads.py, LEADS_CRM_PLAN.md): a General User's case becomes a
lead, one lead case per chat case, the 30-day same-person rule, "Yes, contact me" consent, and deletion."""
import logging
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.api import routes
from app.core import ratelimit
from app.core.config import get_settings
from app.rag import chat
from app.services import accounts, admin_push, leads, source_policy

CARD = {"version": 1, "loan_type": "Commercial Vehicle", "city": "Mumbai", "general": True,
        "amount": {"status": "within", "headline": "₹24.5 lakh", "requested": "₹20 lakh", "text": "Within.",
                   "income_unverified": True},
        "lenders": [{"lender": "Equitas SFB", "rm": None}, {"lender": "Tata Capital", "rm": None}],
        "clear_first": "No ITR filed: ...", "missing": ["CIBIL score"]}
FIELDS = {"loan_type": "Commercial Vehicle", "monthly_income": "120000", "employment": "Self-employed",
          "loan_amount": "2000000"}


@pytest.fixture(autouse=True)
def on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "leads_crm", "on")
    monkeypatch.setattr(s, "account_types", "on")
    with leads.closing(leads._conn()) as c:
        c.executescript("DELETE FROM lead_events; DELETE FROM lead_cases; DELETE FROM leads;")
        c.commit()
    ratelimit._hits.clear()
    pushed = []
    monkeypatch.setattr(admin_push, "notify", lambda *a: pushed.append(a))
    return pushed


def _customer(uid=None, mobile=None, email=None):
    uid = uid or int(uuid.uuid4().int % 10**8) + 10**8
    return {"id": uid, "role": "user", "account_type": "customer", "name": "Ravi K",
            "email": email or f"r{uid}@example.com", "mobile": mobile}


def _info():
    return leads.case_summary_from_card(CARD, FIELDS)


def _n(table):
    with leads.closing(leads._conn()) as c:
        return c.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]


def test_off_records_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "leads_crm", "off")
    u = _customer()
    assert leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u) is None
    assert _n("leads") == 0


def test_admins_mode_still_records():
    leads_mode = get_settings()
    leads_mode.leads_crm = "admins"
    u = _customer()
    assert leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u)["ref"].startswith("LD-")


def test_card_summary_keeps_the_case_not_the_conversation():
    info = _info()
    assert info["loan_type"] == "Commercial Vehicle" and info["city"] == "Mumbai"
    assert info["amount_asked"] == "₹20 lakh" and info["monthly_income"] == "120000"
    assert info["summary"]["lenders"] == ["Equitas SFB", "Tata Capital"]
    assert info["summary"]["income_unverified"] is True and info["summary"]["missing"] == ["CIBIL score"]


def test_one_lead_case_per_chat_case_and_a_follow_up_updates_it():
    u = _customer()
    first = leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u)
    assert first["consented"] is False and first["has_mobile"] is False
    again = leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u)        # nothing changed
    changed = {**_info(), "amount_asked": "₹18 lakh"}
    leads.capture(u["id"], "new_chat", "new_chat:c1:k1", changed, user=u)
    assert again["id"] == first["id"] and _n("leads") == 1 and _n("lead_cases") == 1
    lead = leads.get(first["id"])
    assert [e["kind"] for e in lead["events"]] == ["created", "case_updated"]
    assert lead["cases"][0]["amount_asked"] == "₹18 lakh" and lead["source"] == "new_chat" and lead["stage"] == "new"


def test_a_new_case_within_30_days_joins_the_open_lead():
    u = _customer()
    a = leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u)
    b = leads.capture(u["id"], "find_banks", "find_banks:1:x", {**_info(), "loan_type": "Home Loan"}, user=u)
    assert a["id"] == b["id"] and _n("leads") == 1 and _n("lead_cases") == 2
    assert [e["kind"] for e in leads.get(a["id"])["events"]] == ["created", "case_added"]


def test_same_mobile_on_another_account_joins_the_lead():
    a = leads.capture(1, "new_chat", "new_chat:c1:k1", _info(), user=_customer(1, mobile="9876543210"))
    b = leads.capture(2, "new_chat", "new_chat:c2:k1", _info(), user=_customer(2, mobile="+91 98765 43210"))
    assert a["id"] == b["id"]


def test_a_closed_or_old_lead_starts_a_new_one():
    u = _customer()
    a = leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u)
    with leads.closing(leads._conn()) as c:
        c.execute("UPDATE leads SET stage='lost' WHERE id=?", (a["id"],))
        c.commit()
    b = leads.capture(u["id"], "new_chat", "new_chat:c2:k1", _info(), user=u)
    assert b["id"] != a["id"]
    old = (datetime.now(timezone.utc) - timedelta(days=leads.SAME_PERSON_DAYS + 5)).isoformat(timespec="seconds")
    with leads.closing(leads._conn()) as c:
        c.execute("UPDATE leads SET updated=? WHERE id=?", (old, b["id"]))
        c.commit()
    d = leads.capture(u["id"], "new_chat", "new_chat:c3:k1", _info(), user=u)
    assert d["id"] not in (a["id"], b["id"]) and _n("leads") == 3


@pytest.mark.parametrize("user", [
    {"id": 7, "role": "user", "account_type": "partner"},
    {"id": 8, "role": "admin", "account_type": "customer"},
    {"id": 9, "role": "support_manager", "account_type": "customer"},
    {"id": 10, "role": "user", "account_type": "banker"},
])
def test_partners_bankers_and_staff_are_never_leads(user):
    assert leads.capture(user["id"], "new_chat", "new_chat:c1:k1", _info(), user=user) is None
    assert _n("leads") == 0


def test_without_a_conversation_nothing_is_recorded():
    u = _customer()
    assert leads.chat_case_key(None, "k1") == ""
    assert leads.capture(u["id"], "new_chat", "", _info(), user=u) is None


def test_a_what_if_records_nothing_and_finds_the_existing_lead():
    u = _customer()
    assert leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u, record=False) is None
    a = leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u)
    b = leads.capture(u["id"], "new_chat", "new_chat:c1:k1", {**_info(), "amount_asked": "₹40 lakh"}, user=u, record=False)
    assert b["id"] == a["id"] and leads.get(a["id"])["cases"][0]["amount_asked"] == "₹20 lakh"


def test_contact_me_needs_consent_and_a_mobile_kept_on_the_lead(on):
    u = _customer()
    lead = leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u)
    with pytest.raises(leads.LeadError):
        leads.contact_me(lead["id"], u, "9876543210", consent=False)
    with pytest.raises(leads.LeadError):
        leads.contact_me(lead["id"], u, "12345", consent=True)
    with pytest.raises(leads.NotFound):
        leads.contact_me(lead["id"], _customer(), "9876543210", consent=True)       # someone else's lead
    out = leads.contact_me(lead["id"], u, "+91 98765 43210", consent=True)
    assert out["consented"] and out["has_mobile"]
    again = leads.contact_me(lead["id"], u, "", consent=True)                    # pressed twice
    full = leads.get(lead["id"])
    assert again["consented"] and full["hot"] and full["mobile"] == "9876543210"
    assert full["consent_version"] == leads.CONSENT_VERSION and full["consent_at"]
    assert [e["kind"] for e in full["events"]].count("consent") == 1
    assert len(on) == 1 and "LD-" in on[0][1] and "Commercial Vehicle, Mumbai" in on[0][1]
    assert "Ravi" not in str(on) and "9876543210" not in str(on)            # the alert holds no personal data


def test_an_account_mobile_is_used_without_asking():
    u = _customer(mobile="9123456780")
    lead = leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u)
    assert lead["has_mobile"]
    assert leads.contact_me(lead["id"], u, "", consent=True)["consented"]


def test_failure_is_logged_without_personal_data(monkeypatch, caplog):
    u = _customer(mobile="9123456780")
    monkeypatch.setattr(leads, "_capture", lambda *a: (_ for _ in ()).throw(RuntimeError("db down")))
    with caplog.at_level(logging.ERROR):
        assert leads.capture(u["id"], "new_chat", "new_chat:c1:k1", _info(), user=u) is None
    assert "Lead capture failed" in caplog.text and "9123456780" not in caplog.text and "Ravi" not in caplog.text


def test_chat_adds_the_lead_to_a_general_users_card(monkeypatch):
    u = _customer()
    monkeypatch.setattr(leads, "_account", lambda uid: u)
    monkeypatch.setattr(chat, "_conversation_id", lambda: "conv-1")

    class Case:
        id = "case-9"

    class Memory:
        case = Case()

    class Prof:
        fields = FIELDS

    lead = chat._lead_for(CARD, Prof(), Memory(), u["id"])
    assert lead and leads.get(lead["id"])["cases"][0]["conversation_id"] == "conv-1"
    with leads.closing(leads._conn()) as c:
        assert c.execute("SELECT case_key FROM lead_cases").fetchone()["case_key"] == "new_chat:conv-1:case-9"
    assert chat._lead_for({**CARD, "scenario": "if income were 2 lakh"}, Prof(), Memory(), u["id"])["id"] == lead["id"]


def test_find_banks_result_gets_a_lead_for_customers_only():
    result = {"top_lender": "Tata Capital", "status": "Suitable", "eligibility_calc": {"indicative_max_loan": 2450000},
              "alternative_lenders": [{"lender": "AU SFB"}], "missing_fields": ["cibil_score"]}
    case = {"loan_type": "Commercial Vehicle", "monthly_income": 120000, "loan_amount": 2000000}
    u = _customer()
    routes._with_lead(result, case, u, "form-1")
    assert result["lead"]["ref"].startswith("LD-")
    kept = source_policy.result_for(u, result)
    assert kept["lead"] == result["lead"]
    summary = leads.get(result["lead"]["id"])["cases"][0]["summary"]
    assert summary["lenders"] == ["Tata Capital", "AU SFB"] and summary["missing"] == ["cibil score"]
    partner = {"top_lender": "Tata Capital"}
    routes._with_lead(partner, case, {"id": 5, "role": "user", "account_type": "partner"}, "form-2")
    assert "lead" not in partner


def _register_customer(client):
    """A customer account (the first account of an empty database becomes the admin: register past it)."""
    user = _register(client)
    while user["role"] == "admin":
        client.cookies.clear()
        user = _register(client)
    return user


def _register(client):
    r = client.post("/api/auth/register", json={"email": f"ld-{uuid.uuid4().hex[:8]}@example.com", "name": "Ravi K",
                                                "password": "correct-horse", "account_type": "customer"})
    assert r.status_code == 200, r.text
    return r.json()["user"]


def test_contact_route_and_deleting_the_account_deletes_its_leads(monkeypatch):
    client = TestClient(main.app)
    user = _register_customer(client)
    full = accounts.get_user(user["id"])
    lead = leads.capture(user["id"], "new_chat", "new_chat:c1:k1", _info(), user=full)
    assert lead
    assert client.post(f"/api/leads/{lead['id']}/contact", json={}).status_code == 400            # no consent
    r = client.post(f"/api/leads/{lead['id']}/contact", json={"consent": True})     # the account's own mobile
    assert r.status_code == 200 and r.json()["consented"] and r.json()["has_mobile"]
    assert leads.get(lead["id"])["mobile"] == full["mobile"]
    assert client.get("/api/leads/mine").json()["leads"][0]["id"] == lead["id"]
    other = TestClient(main.app)
    _register_customer(other)
    assert other.post(f"/api/leads/{lead['id']}/contact", json={"consent": True}).status_code == 404
    monkeypatch.setattr(get_settings(), "leads_crm", "off")
    assert client.post(f"/api/leads/{lead['id']}/contact", json={"consent": True}).status_code == 404
    accounts.delete_user(user["id"], -1)
    assert _n("leads") == 0 and _n("lead_cases") == 0 and _n("lead_events") == 0
