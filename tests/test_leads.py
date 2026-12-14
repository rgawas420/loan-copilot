"""Leads CRM (app/services/leads.py, app/api/leads.py, LEADS_CRM_PLAN.md): a General User's case becomes a lead, one
lead case per chat case, the 30-day same-person rule, "Yes, contact me" consent and deletion (Stage 1); then the admin
screens, lender log, owners, enquiries, reports and CSV export (Stages 2-6)."""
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
        c.executescript("DELETE FROM lead_events; DELETE FROM lead_cases; DELETE FROM lead_lenders; DELETE FROM lead_reminders; "
                        "DELETE FROM lead_documents; DELETE FROM leads;")
        c.commit()
    ratelimit._hits.clear()
    pushed = []
    monkeypatch.setattr(admin_push, "notify", lambda *a, **k: pushed.append((*a, k)))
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


# ------------------------------------------------------------------ Stage 2: Admin > Leads
from datetime import date  # noqa: E402

from app.services import notify  # noqa: E402

ADMIN = {"id": 1, "name": "Admin One", "email": "admin@example.com", "role": "admin"}


def _lead(mobile=None, consent=False, **case):
    u = _customer(mobile=mobile)
    lead = leads.capture(u["id"], "new_chat", f"new_chat:{u['id']}:k", {**_info(), **case}, user=u)
    if consent:
        leads.contact_me(lead["id"], u, mobile or "9876543210", consent=True)
    return lead["id"]


def test_list_views_counts_and_search():
    hot = _lead(consent=True)
    cold = _lead(loan_type="Home Loan", city="Pune")
    leads.update(cold, ADMIN, follow_up=(date.today() - timedelta(days=1)).isoformat())
    due = _lead()
    leads.update(due, ADMIN, follow_up=date.today().isoformat())
    gone = _lead()
    leads.update(gone, ADMIN, stage="lost", lost_reason="not_interested")
    c = leads.counts()
    assert (c["open"], c["all"], c["hot"], c["overdue"], c["due"], c["lost"]) == (3, 4, 1, 1, 1, 1)
    assert c["not_asked"] == 2
    ids = lambda **kw: [x["id"] for x in leads.list_(**kw)["leads"]]          # noqa: E731
    assert ids()[0] == hot and gone not in ids() and gone in ids(view="all")   # Hot first; Lost is closed
    assert ids(view="hot") == [hot] and ids(view="overdue") == [cold] and ids(view="due") == [due]
    assert hot not in ids(view="not_asked")
    assert ids(view="all", loan_type="Home Loan") == [cold] and ids(view="all", q="pune") == [cold]
    assert ids(view="all", q=leads.ref(due)) == [due] and ids(view="all", stage="lost") == [gone]
    row = leads.list_()["leads"][0]
    assert row["case"]["loan_type"] == "Commercial Vehicle" and row["case"]["summary"]["eligible"] == "₹24.5 lakh"
    assert "Home Loan" in leads.list_()["loan_types"]


def test_stage_lost_needs_a_reason_and_everything_is_on_the_timeline():
    lid = _lead()
    with pytest.raises(leads.LeadError):
        leads.update(lid, ADMIN, stage="lost")
    with pytest.raises(leads.LeadError):
        leads.update(lid, ADMIN, stage="won")
    with pytest.raises(leads.LeadError):
        leads.update(lid, ADMIN, follow_up="next week")
    leads.update(lid, ADMIN, stage="documents", hot=True, follow_up="2030-01-05")
    out = leads.update(lid, ADMIN, stage="lost", lost_reason="went_elsewhere")
    assert out["stage"] == "lost" and out["lost_reason"] == "went_elsewhere" and out["hot"]
    out = leads.update(lid, ADMIN, stage="contacted")                      # reopened: the reason goes
    assert out["lost_reason"] is None
    kinds = [(e["kind"], e["text"]) for e in out["events"]]
    assert ("stage", "lost:went_elsewhere") in kinds and ("follow_up", "2030-01-05") in kinds and ("hot", "on") in kinds
    assert all(e["by_name"] == "Admin One" for e in out["events"] if e["kind"] != "created")


def test_calls_and_messages_need_consent_notes_do_not():
    lid = _lead()
    assert leads.add_note(lid, ADMIN, "Looks like a good case.")["events"][-1]["kind"] == "note"
    with pytest.raises(leads.LeadError):
        leads.log_call(lid, ADMIN, "answered")
    with pytest.raises(leads.LeadError):
        leads.reply(lid, ADMIN, "Hello")


def test_an_answered_call_makes_a_new_lead_contacted():
    lid = _lead(consent=True)
    with pytest.raises(leads.LeadError):
        leads.log_call(lid, ADMIN, "maybe")
    out = leads.log_call(lid, ADMIN, "no_answer")
    assert out["stage"] == "new" and out["events"][-1]["text"] == "No answer"
    out = leads.log_call(lid, ADMIN, "answered", "Will send bank statements")
    assert out["stage"] == "contacted" and any(e["text"] == "Answered: Will send bank statements" for e in out["events"])


def test_a_message_goes_by_email_and_whatsapp(monkeypatch):
    monkeypatch.setattr(get_settings(), "notify_email_provider", "mock", raising=False)
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda to, t, v: sent.append(("email", to, t, v)) or {})

    def manual(mobile, values):
        raise notify.WhatsAppManual("not set up")
    monkeypatch.setattr(notify, "send_whatsapp", manual)
    lid = _lead(consent=True)
    out = leads.reply(lid, ADMIN, "Please send 6 months of bank statements.")
    assert out["delivery"] == {"email": "sent", "whatsapp": "manual"} and out["stage"] == "contacted"
    assert sent[0][2] == "lead_reply" and sent[0][3]["ref"] == leads.ref(lid)
    out = leads.reply(lid, ADMIN, "Reminder.", send_email=False, send_whatsapp=False)
    assert out["delivery"] == {"email": "off", "whatsapp": "off"} and len(sent) == 1


def test_lead_reply_email_template_renders():
    text = notify._render("lead_reply", "email_body", {"name": "Ravi", "ref": "LD-0001", "reply": "Hi", "link": ""})
    assert "LD-0001" in text and "OTPs" in text


def test_admin_routes_are_for_admins_and_off_answers_404(monkeypatch):
    lid = _lead(consent=True)
    client = TestClient(main.app)
    _register_customer(client)
    assert client.get("/api/admin/leads").status_code == 403
    admin = TestClient(main.app)
    a = _register(admin)
    accounts.update_user(a["id"], -1, role="admin")
    r = admin.get("/api/admin/leads", params={"view": "hot"})
    assert r.status_code == 200 and r.json()["leads"][0]["id"] == lid and r.json()["counts"]["hot"] == 1
    assert admin.get(f"/api/admin/leads/{lid}").json()["source_label"] == "New Chat"
    assert admin.patch(f"/api/admin/leads/{lid}", json={"stage": "lost"}).status_code == 400
    assert admin.patch(f"/api/admin/leads/{lid}", json={"stage": "documents"}).json()["stage"] == "documents"
    assert admin.post(f"/api/admin/leads/{lid}/notes", json={"text": "ok"}).status_code == 200
    assert admin.post(f"/api/admin/leads/{lid}/calls", json={"outcome": "busy"}).status_code == 200
    assert admin.get("/api/admin/leads/999999").status_code == 404
    monkeypatch.setattr(get_settings(), "leads_crm", "off")
    assert admin.get("/api/admin/leads").status_code == 404
    assert admin.get(f"/api/admin/leads/{lid}").status_code == 404


# ------------------------------------------------------------------ Stage 3: lender log, documents, suggested stage
def test_lender_log_statuses_amounts_and_the_suggested_stage():
    lid = _lead(consent=True)
    out = leads.add_lender(lid, ADMIN, "Tata Capital", "2026-12-10", "Logged via DSA desk")
    assert out["lenders"][0]["status"] == "pending" and out["lenders"][0]["login_date"] == "2026-12-10"
    assert out["suggested_stage"] == "logged_in"
    with pytest.raises(leads.LeadError):
        leads.add_lender(lid, ADMIN, "tata capital")                       # already logged in there
    with pytest.raises(leads.LeadError):
        leads.add_lender(lid, ADMIN, "AU SFB", "soon")
    row = out["lenders"][0]["id"]
    with pytest.raises(leads.LeadError):
        leads.update_lender(lid, row, ADMIN, status="sanctioned")          # no amount
    with pytest.raises(leads.LeadError):
        leads.update_lender(lid, row, ADMIN, status="approved")
    with pytest.raises(leads.NotFound):
        leads.update_lender(lid, 999999, ADMIN, status="query")
    out = leads.update_lender(lid, row, ADMIN, status="sanctioned", amount=1800000)
    assert out["lenders"][0]["amount_sanctioned"] == 1800000 and out["suggested_stage"] == "sanctioned"
    assert any(e["kind"] == "lender_status" and "Sanctioned" in e["text"] and "18" in e["text"] for e in out["events"])
    out = leads.update(lid, ADMIN, stage="sanctioned")
    assert out["suggested_stage"] is None                                  # nothing further yet
    out = leads.update_lender(lid, row, ADMIN, status="disbursed")         # keeps the sanctioned amount
    assert out["lenders"][0]["amount_sanctioned"] == 1800000 and out["suggested_stage"] == "disbursed"
    leads.update(lid, ADMIN, stage="disbursed")
    assert leads._admin_get(lid)["suggested_stage"] is None                # closed: the team decides
    out = leads.remove_lender(lid, row, ADMIN)
    assert out["lenders"] == [] and out["events"][-1]["kind"] == "lender_removed"


def test_withdrawn_only_does_not_suggest_logged_in_and_lost_never_suggests():
    lid = _lead()
    row = leads.add_lender(lid, ADMIN, "AU SFB")["lenders"][0]["id"]
    assert leads.update_lender(lid, row, ADMIN, status="withdrawn")["suggested_stage"] is None
    leads.update(lid, ADMIN, stage="lost", lost_reason="other")
    leads.update_lender(lid, row, ADMIN, status="sanctioned", amount=100000)
    assert leads._admin_get(lid)["suggested_stage"] is None


def test_documents_follow_the_loan_type_and_employment_checklist():
    lid = _lead(employment="Salaried", loan_type="Home Loan")
    docs = leads._admin_get(lid)["documents"]
    items = [i["item"] for g in docs["groups"] for i in g["items"]]
    assert docs["total"] == len(items) > 3 and docs["received"] == 0
    assert any("Salary slips" in i for i in items) and not any("ITR with computation" in i for i in items)
    se = leads._admin_get(_lead(employment="Self-employed"))["documents"]
    assert any("ITR with computation" in i["item"] for g in se["groups"] for i in g["items"])
    out = leads.tick_document(lid, ADMIN, items[0], True)
    assert out["documents"]["received"] == 1 and out["events"][-1]["text"] == f"Received: {items[0]}"
    out = leads.tick_document(lid, ADMIN, items[0], False)
    assert out["documents"]["received"] == 0
    for i in items:
        out = leads.tick_document(lid, ADMIN, i, True)
    assert out["suggested_stage"] == "documents"
    out = leads.tick_document(lid, ADMIN, "Old sanction letter", True)       # not on the list: kept under Other
    assert out["documents"]["groups"][-1]["group"] == "Other"


def test_profile_mapping():
    assert leads._profile_of("Salaried") == "Salaried"
    assert leads._profile_of("Self-employed") == "Self-Employed Business"
    assert leads._profile_of("Self-Employed Professional") == "Self-Employed Professional"
    assert leads._profile_of("") is None


def test_lender_routes_and_deletion_removes_the_log(monkeypatch):
    client = TestClient(main.app)
    user = _register_customer(client)
    lid = leads.capture(user["id"], "new_chat", "new_chat:c9:k", _info(), user=accounts.get_user(user["id"]))["id"]
    admin = TestClient(main.app)
    a = _register(admin)
    accounts.update_user(a["id"], -1, role="admin")
    r = admin.post(f"/api/admin/leads/{lid}/lenders", json={"lender": "Equitas SFB"})
    assert r.status_code == 200
    row = r.json()["lenders"][0]["id"]
    assert admin.patch(f"/api/admin/leads/{lid}/lenders/{row}", json={"status": "sanctioned"}).status_code == 400
    assert admin.patch(f"/api/admin/leads/{lid}/lenders/{row}", json={"status": "query"}).json()["lenders"][0]["status"] == "query"
    item = r.json()["documents"]["groups"][0]["items"][0]["item"]
    assert admin.put(f"/api/admin/leads/{lid}/documents", json={"item": item}).json()["documents"]["received"] == 1
    assert client.post(f"/api/admin/leads/{lid}/lenders", json={"lender": "X Bank"}).status_code == 403
    accounts.delete_user(user["id"], -1)
    assert _n("lead_lenders") == 0 and _n("lead_documents") == 0


# ------------------------------------------------------------------ Stage 4: owners, Support Managers, reminders
def _staff_client(role):
    client = TestClient(main.app)
    u = _register(client)
    accounts.update_user(u["id"], -1, role=role)
    return client, accounts.get_user(u["id"])


def test_support_managers_need_on_and_see_only_their_own_and_unassigned(monkeypatch):
    sm_client, sm = _staff_client("support_manager")
    _, other = _staff_client("support_manager")
    mine, theirs, free = _lead(), _lead(), _lead()
    leads.assign(mine, ADMIN | {"role": "admin"}, sm["id"])
    leads.assign(theirs, ADMIN | {"role": "admin"}, other["id"])
    monkeypatch.setattr(get_settings(), "leads_crm", "admins")
    assert sm_client.get("/api/admin/leads").status_code == 403
    monkeypatch.setattr(get_settings(), "leads_crm", "on")
    r = sm_client.get("/api/admin/leads").json()
    assert {x["id"] for x in r["leads"]} == {mine, free} and r["me"]["admin"] is False
    assert r["counts"]["open"] == 2 and r["counts"]["mine"] == 1 and r["counts"]["unassigned"] == 1
    assert [s["id"] for s in r["staff"]] == [sm["id"]]                          # no team list for a Support Manager
    assert sm_client.get(f"/api/admin/leads/{theirs}").status_code == 404
    assert sm_client.post(f"/api/admin/leads/{theirs}/notes", json={"text": "x"}).status_code == 404
    assert sm_client.post(f"/api/admin/leads/{mine}/notes", json={"text": "x"}).status_code == 200
    assert [x["id"] for x in sm_client.get("/api/admin/leads", params={"owner": "me"}).json()["leads"]] == [mine]
    assert [x["id"] for x in sm_client.get("/api/admin/leads", params={"owner": "none"}).json()["leads"]] == [free]


def test_assignment_rules_and_alert(on, monkeypatch):
    monkeypatch.setattr(get_settings(), "leads_crm", "on")
    _, admin = _staff_client("admin")
    _, sm = _staff_client("support_manager")
    _, sm2 = _staff_client("support_manager")
    lid = _lead()
    with pytest.raises(leads.LeadError):
        leads.assign(lid, admin, 999999)                                         # not on the team
    out = leads.assign(lid, admin, sm["id"])
    assert out["owner_id"] == sm["id"] and out["owner_name"] and out["events"][-1]["kind"] == "assigned"
    assert on[-1][0] == "A lead was assigned to you" and on[-1][-1] == {"user_ids": [sm["id"]]}
    with pytest.raises(leads.NotFound):
        leads.assign(lid, sm2, sm2["id"])                                       # someone else's lead
    with pytest.raises(leads.LeadError):
        leads.assign(lid, sm, sm2["id"])                                        # only admins give leads away
    assert leads.assign(lid, sm, None)["owner_id"] is None                       # hand back
    n = len(on)
    assert leads.assign(lid, sm2, sm2["id"])["owner_id"] == sm2["id"]            # take an unassigned lead
    assert len(on) == n                                                          # no alert to yourself
    assert leads.list_(viewer=admin, owner=str(sm2["id"]))["leads"][0]["owner_name"]


def test_hot_alert_goes_to_the_owner_or_the_leads_team(on, monkeypatch):
    monkeypatch.setattr(get_settings(), "leads_crm", "admins")
    _, admin = _staff_client("admin")
    _, sm = _staff_client("support_manager")
    u = _customer()
    lid = leads.capture(u["id"], "new_chat", "new_chat:h:1", _info(), user=u)["id"]
    leads.contact_me(lid, u, "9876543210", consent=True)
    assert admin["id"] in on[-1][-1]["user_ids"] and sm["id"] not in on[-1][-1]["user_ids"]   # admins mode
    u2 = _customer()
    lid2 = leads.capture(u2["id"], "new_chat", "new_chat:h:2", _info(), user=u2)["id"]
    leads.assign(lid2, admin, sm["id"])
    leads.contact_me(lid2, u2, "9876543211", consent=True)
    assert on[-1][-1] == {"user_ids": [sm["id"]]}


def test_daily_reminders_per_owner_once_a_day(on):
    _, admin = _staff_client("admin")
    _, sm = _staff_client("support_manager")
    a, b, c, closed = _lead(), _lead(), _lead(), _lead()
    leads.assign(a, admin, sm["id"])
    leads.assign(b, admin, sm["id"])
    leads.update(a, admin, follow_up="2026-12-20")
    leads.update(b, admin, follow_up="2026-12-18")
    leads.update(c, admin, follow_up="2026-12-01")
    leads.update(closed, admin, follow_up="2026-12-01")
    leads.update(closed, admin, stage="lost", lost_reason="other")
    assert leads.reminders("2026-12-20") == {sm["id"]: {"due": 1, "overdue": 1}, None: {"due": 0, "overdue": 1}}
    on.clear()
    assert leads.send_reminders("2026-12-20") == 2
    by = {tuple(x[-1]["user_ids"]): x[1] for x in on}
    assert by[(sm["id"],)] == "1 due today and 1 overdue" and admin["id"] in next(k for k in by if k != (sm["id"],))
    assert leads.send_reminders("2026-12-20") == 0                               # already sent today


def test_lead_reminders_thread_is_not_started_in_tests():
    assert get_settings().app_env == "test" or leads._reminder_thread is None or leads._reminder_thread.is_alive()


# ------------------------------------------------------------------ Stage 5: enquiries into Leads, "My loan requests"
from app.services import enquiries  # noqa: E402

EQ = {"name": "Asha Rao", "email": "asha@example.com", "mobile": "9876500000", "topic": "rejection",
      "message": "My personal loan was rejected last week and I do not know why.", "consent": True}


@pytest.fixture
def no_enquiries():
    with enquiries.closing(enquiries._conn()) as c:
        c.executescript("DELETE FROM enquiry_events; DELETE FROM enquiries;")
        c.commit()


def test_a_visitors_enquiry_becomes_a_hot_consented_lead(no_enquiries):
    saved = enquiries.create(dict(EQ))
    rows = leads.list_(view="all")["leads"]
    assert len(rows) == 1
    lead = leads._admin_get(rows[0]["id"])
    assert lead["source"] == "enquiry" and lead["user_id"] is None and lead["hot"] and lead["consented"]
    assert lead["consent_source"] == "enquiry" and lead["mobile"] == "9876500000"
    case = lead["cases"][0]
    assert case["case_key"] == f"enquiry:{saved['id']}" and case["summary"]["topic"] == "My loan was rejected"
    assert case["summary"]["enquiry_ref"] == saved["ref"]
    assert any(e["kind"] == "consent" and saved["ref"] in e["text"] for e in lead["events"])


def test_the_enquirys_own_replies_and_notes_show_on_the_lead(no_enquiries, monkeypatch):
    monkeypatch.setattr(notify, "send_email", lambda *a: {})
    saved = enquiries.create(dict(EQ))
    enquiries.add_note(saved["id"], ADMIN, "Called, no answer.")
    enquiries.reply(saved["id"], ADMIN, "Wait 3 months before applying again.", send_whatsapp=False)
    lid = leads.list_(view="all")["leads"][0]["id"]
    kinds = [e["kind"] for e in leads._admin_get(lid)["events"]]
    assert "enquiry_note" in kinds and "enquiry_reply" in kinds and "enquiry_status" in kinds
    assert kinds.index("created") < kinds.index("enquiry_note")                 # in time order


def test_an_enquiry_and_a_chat_case_from_the_same_person_share_a_lead(no_enquiries):
    enquiries.create(dict(EQ))
    u = _customer(mobile="9876500000")
    lead = leads.capture(u["id"], "new_chat", "new_chat:x:1", _info(), user=u)
    assert _n("leads") == 1 and len(leads.get(lead["id"])["cases"]) == 2


def test_partner_and_staff_enquiries_are_not_leads(no_enquiries):
    partner = {"id": 777001, "role": "user", "account_type": "partner", "name": "A Partner",
               "email": "p@example.com", "mobile": "9876500000"}
    assert enquiries.create({**EQ, "client_name": "Client", "loan_amount": "500000"}, partner)["kind"] == "partner"
    _, admin = _staff_client("admin")
    enquiries.create(dict(EQ), admin)
    assert _n("leads") == 0


def test_off_then_backfill_once(no_enquiries, monkeypatch):
    monkeypatch.setattr(get_settings(), "leads_crm", "off")
    enquiries.create(dict(EQ))
    enquiries.create({**EQ, "mobile": "9876511111", "email": "b@example.com"})
    assert _n("leads") == 0
    monkeypatch.setattr(get_settings(), "leads_crm", "on")
    assert leads.backfill_enquiries() == 2 and leads.backfill_enquiries() == 0
    assert _n("lead_cases") == 2


def test_my_loan_requests_shows_simple_stages_and_never_internal_details(monkeypatch):
    client = TestClient(main.app)
    user = _register_customer(client)
    full = accounts.get_user(user["id"])
    lid = leads.capture(user["id"], "new_chat", "new_chat:m:1", _info(), user=full)["id"]
    leads.add_note(lid, ADMIN, "Internal: income looks inflated")
    leads.assign(lid, ADMIN, None)
    row = leads.add_lender(lid, ADMIN, "Tata Capital")["lenders"][0]["id"]
    leads.update_lender(lid, row, ADMIN, status="sanctioned", amount=1800000)
    w = leads.add_lender(lid, ADMIN, "AU SFB")["lenders"][1]["id"]
    leads.update_lender(lid, w, ADMIN, status="withdrawn")
    leads.update(lid, ADMIN, stage="sanctioned")
    r = client.get("/api/leads/mine").json()
    assert r["on"] is True and len(r["leads"]) == 1
    mine = r["leads"][0]
    assert mine["stage_label"] == "Sanctioned" and mine["cases"][0]["loan_type"] == "Commercial Vehicle"
    assert mine["lenders"] == [{"lender": "Tata Capital", "status": "Sanctioned", "amount": "₹18.00 lakh"}]
    text = str(mine)
    for secret in ("Internal", "owner", "hot", "events", "lost_reason", "note", "email"):
        assert secret not in text
    leads.update(lid, ADMIN, stage="lost", lost_reason="not_eligible")
    assert client.get("/api/leads/mine").json()["leads"][0]["stage_label"] == "Closed"
    assert "not_eligible" not in str(client.get("/api/leads/mine").json())
    other = TestClient(main.app)
    _register_customer(other)
    assert other.get("/api/leads/mine").json()["leads"] == []
    monkeypatch.setattr(get_settings(), "leads_crm", "off")
    assert client.get("/api/leads/mine").json() == {"leads": [], "on": False}


def test_messages_link_to_my_loan_requests_or_the_enquiry_link(no_enquiries, monkeypatch):
    monkeypatch.setattr(get_settings(), "public_base_url", "https://9paisa.example")
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda to, t, v: sent.append(v) or {})
    monkeypatch.setattr(notify, "send_whatsapp", lambda m, v: sent.append(v) or {})
    lid = _lead(consent=True)
    leads.reply(lid, ADMIN, "Hello")
    assert "https://9paisa.example/copilot#/requests" in sent[0]["link"] and sent[1]["link"] == "https://9paisa.example/copilot#/requests"
    enquiries.create({**EQ, "mobile": "9876522222", "email": "c@example.com"})
    visitor = [x for x in leads.list_(view="all")["leads"] if x["source"] == "enquiry"][0]["id"]
    sent.clear()
    leads.reply(visitor, ADMIN, "Hello")
    assert "/marketplace/loan-health?enquiry=" in sent[0]["link"]


# ------------------------------------------------------------------ Stage 6: reports and CSV export
def test_report_funnel_counts_reached_stages_and_lenders():
    a, b, c_, d = _lead(consent=True), _lead(city="Pune"), _lead(), _lead(consent=True)
    adm = ADMIN | {"role": "admin"}
    leads.update(a, adm, stage="sanctioned")
    leads.add_lender(a, adm, "Tata Capital")
    row = leads.lenders(a)[0]["id"]
    leads.update_lender(a, row, adm, status="disbursed", amount=1800000)
    leads.update(a, adm, stage="disbursed")
    leads.update(b, adm, stage="sanctioned")                        # sanctioned, then lost: still counts as sanctioned
    leads.update(b, adm, stage="lost", lost_reason="went_elsewhere")
    leads.update(c_, adm, stage="lost", lost_reason="not_reachable")
    leads.log_call(d, adm, "answered")
    r = leads.report(adm, "all")
    funnel = {f["stage"]: f["n"] for f in r["funnel"]}
    assert r["total"] == 4 and funnel["new"] == 4 and funnel["sanctioned"] == 2 and funnel["disbursed"] == 1
    assert funnel["contacted"] == 3 and r["conversion"] == 25.0 and r["lost_total"] == 2
    assert {x["key"]: x["n"] for x in r["lost_reasons"]} == {"went_elsewhere": 1, "not_reachable": 1}
    assert r["lost_reasons"][0]["label"] in ("Went elsewhere", "Not reachable")
    assert {x["key"]: x["n"] for x in r["by_city"]} == {"Mumbai": 3, "Pune": 1}
    assert r["by_source"] == [{"key": "new_chat", "label": "New Chat", "n": 4}]
    tata = r["lenders"][0]
    assert tata["lender"] == "Tata Capital" and tata["disbursed_amount"] == 1800000 and tata["sanctioned"] == 1
    fc = r["first_contact"]
    assert fc["contacted"] == 1 and fc["median_hours"] is not None and fc["waiting"] == 0    # a: consented, never called (closed)


def test_report_follow_ups_per_owner_period_and_scope(monkeypatch):
    sm_client, sm = _staff_client("support_manager")
    adm = ADMIN | {"role": "admin"}
    mine, other = _lead(), _lead()
    leads.assign(mine, adm, sm["id"])
    yesterday = (datetime.now().date() - timedelta(days=1)).isoformat()
    leads.update(mine, adm, follow_up=yesterday)
    leads.update(other, adm, follow_up=yesterday)
    r = leads.report(adm, "all")
    owners = {o["label"]: o for o in r["follow_ups"]}
    assert owners["Unassigned"]["overdue"] == 1 and sum(o["overdue"] for o in r["follow_ups"]) == 2
    old = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat(timespec="seconds")
    with leads.closing(leads._conn()) as c:
        c.execute("UPDATE leads SET created=? WHERE id=?", (old, other))
        c.commit()
    assert leads.report(adm, "90")["total"] == 1 and leads.report(adm, "365")["total"] == 2
    assert leads.report(adm, "bogus")["period"] == "90"
    assert sm_client.get("/api/admin/leads/report", params={"period": "all"}).json()["total"] == 2   # own + unassigned
    _, admin2 = _staff_client("admin")
    leads.assign(other, adm, admin2["id"])
    assert sm_client.get("/api/admin/leads/report", params={"period": "all"}).json()["total"] == 1


def test_csv_export_is_admin_only_safe_and_recorded(monkeypatch):
    lid = _lead(consent=True)
    with leads.closing(leads._conn()) as c:
        c.execute("UPDATE leads SET name=? WHERE id=?", ("=HYPERLINK(\"x\")", lid))
        c.commit()
    sm_client, _ = _staff_client("support_manager")
    assert sm_client.get("/api/admin/leads/export.csv").status_code == 403
    admin, adm = _staff_client("admin")
    r = admin.get("/api/admin/leads/export.csv", params={"view": "all"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    text = r.content.decode("utf-8-sig")
    lines = text.strip().splitlines()
    assert lines[0].startswith("Lead,Created") and len(lines) == 2
    assert "'=HYPERLINK" in lines[1] and leads.ref(lid) in lines[1]
    ev = [e for e in leads.get(lid)["events"] if e["kind"] == "exported"]
    assert len(ev) == 1 and ev[0]["by_user"] == adm["id"]
    with pytest.raises(leads.LeadError):
        leads.export_csv({"id": 1, "role": "support_manager"})
    monkeypatch.setattr(get_settings(), "leads_crm", "off")
    assert admin.get("/api/admin/leads/export.csv").status_code == 404
    assert admin.get("/api/admin/leads/report").status_code == 404
