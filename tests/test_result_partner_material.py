"""A "Find suitable banks" result never carries partner-only material to other accounts: RM names and numbers,
UM codes and payout (2026-12-14 fix: the RM block was added outside the metered run, where every request counts as
a partner's, so a customer's result could carry RM contacts)."""
import pytest

import app.api.routes as routes
from app.core.config import get_settings
from app.services import source_policy

RESULT = {"top_lender": "Sample Bank", "status": "Strong Match", "banker_rm": "Sample RM", "mobile": "9800000001",
          "urban_money_code": "UM-1", "commercial": {"payout_rows": [{"value": "1%"}], "net_revenue": []},
          "rm_contacts": {"city": "Pune", "lenders": [{"lender": "Sample Bank", "bankers": [{"name": "Sample RM"}]}]},
          "decision": {"lenders": []}, "summary": "Fits."}
PARTNER = {"id": 1, "role": "user", "account_type": "partner", "review_status": "approved"}
ADMIN = {"id": 2, "role": "admin"}
CUSTOMER = {"id": 3, "role": "user", "account_type": "customer"}
BANKER = {"id": 4, "role": "user", "account_type": "banker"}
PENDING = {"id": 5, "role": "user", "account_type": "partner", "review_status": "pending"}
PARTNER_ONLY = ("rm_contacts", "banker_rm", "mobile", "decision", "urban_money_code", "commercial")


@pytest.fixture(autouse=True)
def types_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "on")


@pytest.mark.parametrize("user", [CUSTOMER, BANKER, PENDING], ids=["customer", "banker", "pending partner"])
def test_others_get_no_partner_material(user):
    out = source_policy.result_for(user, RESULT)
    assert not set(PARTNER_ONLY) & set(out) and out["contacts_hidden"] is True
    assert out["top_lender"] == "Sample Bank" and out["summary"] == "Fits."      # the rest of the result stays
    assert "rm_contacts" in RESULT                                               # the input is not changed


@pytest.mark.parametrize("user", [PARTNER, ADMIN], ids=["partner", "admin"])
def test_partners_and_staff_keep_everything(user):
    out = source_policy.result_for(user, RESULT)
    assert set(PARTNER_ONLY) <= set(out) and "contacts_hidden" not in out


def test_switch_off_everyone_is_a_partner_as_before(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "off")
    assert set(PARTNER_ONLY) <= set(source_policy.result_for(CUSTOMER, RESULT))


def test_a_saved_chat_is_filtered_too():
    data = {"messages": [{"role": "assistant", "kind": "result", "result": dict(RESULT)}], "result": dict(RESULT)}
    out = source_policy.conversation_for(CUSTOMER, data)
    assert not set(PARTNER_ONLY) & set(out["messages"][0]["result"])
    assert not set(PARTNER_ONLY) & set(out["result"])


def test_no_rm_lookup_for_a_customer(monkeypatch):
    from app.rag import result_bankers
    called = []
    monkeypatch.setattr(result_bankers, "for_result", lambda r, c: called.append(1) or {"lenders": []})
    r = {"top_lender": "Sample Bank"}
    routes._with_rms(r, {"loan_type": "Home Loan"}, CUSTOMER)
    assert not called and "rm_contacts" not in r
    routes._with_rms(r, {"loan_type": "Home Loan"}, PARTNER)
    assert called and "rm_contacts" in r
