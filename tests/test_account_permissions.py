"""Account types, stage 2 (AUTH_ROLES_AUDIT.md): what a partner and a customer (User) may use, on the server."""
import uuid

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document

from app.core import permissions
from app.core.config import get_settings
from app.main import app
from app.rag import bankers, lookup, metering, retrieval
from app.services import accounts, teams, usage
from app.services.knowledge_base import CORPUS


@pytest.fixture
def types_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "on")


def _client(kind="partner", role=None):
    for _ in range(2):                    # a fresh database makes its very first account an admin: take another one
        c = TestClient(app)
        email = f"{kind}-{uuid.uuid4().hex[:8]}@example.com"
        r = c.post("/api/auth/register", json={"email": email, "name": kind.title(), "password": "correct-horse",
                                               "account_type": kind})
        assert r.status_code == 200, r.text
        u = r.json()["user"]
        if u["role"] != "admin":
            break
    if role:
        u = accounts.update_user(u["id"], -1, role=role)
    return c, u


# Partner-only routes, and routes both types use (method, path, body).
PARTNER_ONLY = [("GET", "/api/plans", None), ("GET", "/api/subscription", None), ("GET", "/api/invoices", None),
                ("GET", "/api/usage/history", None), ("GET", "/api/team", None), ("GET", "/api/byok", None),
                ("POST", "/api/bankers/more", {"products": ["Home Loan"], "city": "Pune"}),
                ("POST", "/api/checklist", {"case": {}})]
BOTH = [("POST", "/api/questionnaire/form", {"case": {}}),
        ("GET", "/api/usage/current", None), ("GET", "/api/conversations", None), ("GET", "/api/support/config", None),
        ("GET", "/api/doc-chat/config", None), ("GET", "/api/language", None), ("POST", "/api/questionnaire/next", {"case": {}})]


# every feature a partner can have (all but the Banking Partner's own: application_status, banker_portal)
PARTNER_FEATURES = {f for f, kinds in permissions.FEATURES.items() if permissions.PARTNER in kinds}


def _call(c, method, path, body):
    return c.request(method, path, json=body) if body is not None else c.request(method, path)


def test_the_feature_map_names_every_feature_once_and_a_typo_fails_loudly():
    assert set(permissions.features({"role": "user", "account_type": "partner"})) == PARTNER_FEATURES
    with pytest.raises(KeyError):
        permissions.allowed({"role": "user"}, "bank_compre")
    from app.api.deps import feature_caller, require_feature
    for make in (require_feature, feature_caller):
        with pytest.raises(KeyError):
            make("bank_compre")


def test_switch_off_everyone_keeps_every_feature():
    c, u = _client("customer")
    assert u["account_type"] == "customer"
    me = c.get("/api/auth/me").json()
    assert me["account_types"] is False and set(me["features"]) == PARTNER_FEATURES
    for method, path, body in PARTNER_ONLY:
        assert _call(c, method, path, body).status_code != 403, path
    assert TestClient(app).post("/api/questionnaire/next", json={"case": {}}).status_code != 401   # visitors, as before


def test_switch_on_a_customer_is_refused_partner_features_with_a_clear_reason(types_on):
    c, _ = _client("customer")
    for method, path, body in PARTNER_ONLY:
        r = _call(c, method, path, body)
        assert r.status_code == 403, (path, r.status_code, r.text)
        assert r.json()["detail"]["code"] == "not_for_account"
    for method, path, body in BOTH:
        assert _call(c, method, path, body).status_code not in (401, 403), path
    me = c.get("/api/auth/me").json()
    assert me["account_types"] is True
    assert set(me["features"]) == {"new_chat", "doc_chat", "case_documents", "voice", "support", "tools_calculators",
                                  "tools_knowledge", "tools_cibil",     # CIBIL Check for themselves (Tools decision 2)
                                  "tools_company", "tools_pincode",    # every tool for every type (2026-12-15)
                                  "templates_form"}                     # New Chat "Fill the form" (2026-12-13)


def test_switch_on_a_partner_keeps_everything(types_on):
    c, _ = _client("partner")
    for method, path, body in PARTNER_ONLY + BOTH:
        r = _call(c, method, path, body)
        if path == "/api/bankers/more":       # a Channel Partner's answer lists five bankers, no "Show more" (24dd930)
            assert r.status_code == 403 and "five ranked bankers" in r.text
            continue
        assert r.status_code not in (401, 403), path
    assert set(c.get("/api/auth/me").json()["features"]) == PARTNER_FEATURES


def test_switch_on_staff_keep_everything_whatever_their_type(types_on):
    for role in ("admin", "support_manager"):
        c, u = _client("customer", role)
        assert permissions.features(u) == sorted(PARTNER_FEATURES)
        assert c.get("/api/plans").status_code != 403


def test_switch_on_visitors_must_log_in_for_the_ai_routes(types_on):
    anon = TestClient(app)
    for path, body in (("/api/questionnaire/next", {"case": {}}), ("/api/questionnaire/answer", {"case": {}, "answer": "x"}),
                       ("/api/intake", {"text": "home loan"}), ("/api/recommend", {"case": {}}),
                       ("/api/chat", {"question": "hi"}), ("/api/kb/ask", {"question": "hi"}),
                       ("/api/questionnaire/form", {"case": {}})):
        assert anon.post(path, json=body).status_code in (401, 422), path   # 422: the body is read first


def test_the_type_change_by_an_admin_applies_on_the_next_request(types_on):
    admin, staff = _client("partner", "admin")
    c, u = _client("partner")
    assert c.get("/api/plans").status_code != 403
    r = admin.patch(f"/api/admin/users/{u['id']}", json={"account_type": "customer"})
    assert r.status_code == 200 and r.json()["user"]["account_type"] == "customer"
    assert c.get("/api/plans").status_code == 403
    assert admin.patch(f"/api/admin/users/{u['id']}", json={"account_type": "borrower"}).status_code == 422
    log = admin.get(f"/api/admin/activity?user_id={staff['id']}").json()["activity"]
    assert any("type=customer" in (a.get("detail") or "") for a in log)


def test_sign_up_type_is_checked_and_auth_config_says_when_to_ask(types_on):
    r = TestClient(app).post("/api/auth/register", json={"email": f"x-{uuid.uuid4().hex[:6]}@example.com", "name": "X",
                                                         "password": "correct-horse", "account_type": "admin"})
    assert r.status_code == 422
    assert TestClient(app).get("/api/auth/config").json()["account_types"] is True


def _as(user):
    return metering.metered(metering.Meter(usage.Reservation("test", user["id"], "chat", 0)))


def test_a_customers_answers_get_no_rm_contacts_or_partner_sheets(types_on):
    _, customer = _client("customer")
    _, partner = _client("partner")
    with _as(customer):
        m = bankers.find("Home Loan", "Pune")
        assert m.hidden and not m.top and bankers.answer(m) == bankers.HIDDEN and m.table() == bankers.HIDDEN
        assert lookup.find("HDFC home loan payout grid", ["HDFC Bank"], ["Home Loan"]) is None
        assert not metering.shows("bank_compare")
    with _as(partner):
        assert not bankers.find("Home Loan", "Pune").hidden
        assert metering.shows("rm_contacts") and metering.shows("partner_documents")
    assert metering.account_type() == "partner"           # no request in context: nothing is hidden


def test_retrieval_drops_partner_documents_for_a_customer_only(types_on, monkeypatch):
    monkeypatch.setattr(retrieval, "_active", lambda: None)
    monkeypatch.setattr(retrieval, "_authority", lambda: {"Kotak grid.pdf": {"category": "Payout", "priority": 50}})
    _, customer = _client("customer")
    _, partner = _client("partner")
    names = ["HDFC home loan policy.pdf", "Pune RM list Nov.xlsx", "Kotak grid.pdf", "LAP code book.xlsx",
             "Company list cat A.xlsx"]

    def run(user):
        cands = {n: retrieval.Candidate(doc=Document(page_content="x", metadata={"source": n, "corpus": CORPUS}), key=n)
                 for n in names}
        plan = retrieval.Plan(question="q", standalone="q", queries=["q"])
        with _as(user):
            retrieval.apply_filters(plan, cands)
        return {n for n, c in cands.items() if not c.dropped}
    assert run(customer) == {"HDFC home loan policy.pdf"}
    assert run(partner) == set(names)


def test_a_customer_cannot_be_added_to_a_partner_team(types_on):
    _, owner = _client("partner")
    _, customer = _client("customer")
    with pytest.raises(teams.TeamError, match="General User account"):
        teams.add_member(owner["id"], customer["email"])
