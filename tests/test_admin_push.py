"""Instant support alerts: browsers subscribe through admins only, a partner's ticket or reply alerts every admin's
browsers, nothing else does, personal details stay out of the popup, and a failed alert never touches the ticket.
The push service is replaced by a fake: no test reaches the network."""
import base64
import json
from types import SimpleNamespace

import pytest
import pywebpush

from app.core.config import get_settings
from app.services import accounts, admin_push
from tests.test_support import _admin, _new, _user

CHROME = "https://fcm.googleapis.com/fcm/send/abc"
EDGE = "https://wns2-sg2p.notify.windows.com/w/?token=abc"


def _sub(endpoint=CHROME):
    return {"endpoint": endpoint, "keys": {"p256dh": "key", "auth": "secret"}}


@pytest.fixture
def pushed(tmp_path, monkeypatch):
    """What reached the push service; alerts are sent at once instead of on a thread."""
    monkeypatch.setattr(get_settings(), "support_dir", tmp_path / "support")
    monkeypatch.setattr(admin_push, "_start", admin_push._deliver)
    out = []
    monkeypatch.setattr(pywebpush, "webpush", lambda info, data=None, **k: out.append((info["endpoint"], json.loads(data), k)))
    with admin_push.transaction() as c:
        c.execute("DELETE FROM admin_push_subscriptions")
    return out


def test_the_key_is_made_once_and_is_a_valid_point(pushed):
    key = admin_push.public_key()
    raw = base64.urlsafe_b64decode(key + "=" * (-len(key) % 4))
    assert len(raw) == 65 and raw[0] == 4 and admin_push.public_key() == key


def test_only_admins_subscribe_and_only_to_real_push_services(pushed):
    a, _ = _admin()
    p, _ = _user()
    assert p.get("/api/admin/support/push").status_code == 403
    assert p.post("/api/admin/support/push/subscribe", json=_sub()).status_code == 403
    assert a.get("/api/admin/support/push").json()["public_key"]
    assert a.post("/api/admin/support/push/subscribe", json=_sub()).status_code == 200
    assert a.post("/api/admin/support/push/subscribe", json=_sub(EDGE)).status_code == 200
    for bad in ("https://evil.example/push", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.example/x",
                "https://169.254.169.254/latest", "https://localhost/x"):
        assert a.post("/api/admin/support/push/subscribe", json=_sub(bad)).status_code == 400, bad
    assert len(admin_push._rows()) == 2


def test_a_new_ticket_and_a_partners_reply_alert_the_admins_and_nothing_else_does(pushed):
    a, _ = _admin()
    a.post("/api/admin/support/push/subscribe", json=_sub())
    p, _ = _user("Asha")
    conv = _new(p, "Which bank funds schools?", "other")
    assert len(pushed) == 1
    endpoint, body, k = pushed[0]
    assert endpoint == CHROME and body["title"] == f"New ticket {conv['number']}"
    assert body["body"] == "Asha: Which bank funds schools?"
    assert body["url"] == f"/#/admin/support/{conv['id']}" and body["tag"] == f"sup-{conv['id']}"
    assert k["headers"]["Urgency"] == "high" and k["vapid_claims"]["sub"].startswith("https://")

    a.post(f"/api/admin/support/conversations/{conv['id']}/messages", json={"text": "Looking into it"})
    a.post(f"/api/admin/support/conversations/{conv['id']}/messages", json={"text": "note", "internal": True})
    assert len(pushed) == 1                                        # the team's own messages alert nobody
    p.post(f"/api/support/conversations/{conv['id']}/messages", json={"text": "Any update?"})
    assert len(pushed) == 2 and pushed[1][1]["title"] == f"New message on {conv['number']}"
    assert pushed[1][1]["tag"] == f"sup-{conv['id']}"              # the same popup is replaced, not stacked


def test_personal_details_stay_out_of_the_popup(pushed):
    a, _ = _admin()
    a.post("/api/admin/support/push/subscribe", json=_sub())
    p, _ = _user("Asha")
    _new(p, "Customer PAN ABCDE1234F mobile 9876543210 please check", "other")
    text = pushed[0][1]["body"]
    assert "ABCDE1234F" not in text and "9876543210" not in text and "[PAN]" in text


def test_a_failed_alert_never_touches_the_ticket_and_an_ended_browser_is_removed(pushed, monkeypatch):
    a, _ = _admin()
    a.post("/api/admin/support/push/subscribe", json=_sub())
    a.post("/api/admin/support/push/subscribe", json=_sub(EDGE))
    p, _ = _user()

    def gone(info, **k):
        if info["endpoint"] == CHROME:
            raise pywebpush.WebPushException("gone", response=SimpleNamespace(status_code=410, text="gone"))
        raise pywebpush.WebPushException("busy", response=SimpleNamespace(status_code=503, text="busy"))
    monkeypatch.setattr(pywebpush, "webpush", gone)
    assert _new(p, "still saved", "other")["number"]
    assert [r["endpoint"] for r in admin_push._rows()] == [EDGE]   # 410 removed; a temporary 503 stays

    monkeypatch.setattr(admin_push, "_rows", lambda *a: 1 / 0)     # even a broken alert path
    assert _new(p, "still saved too", "other")["number"]


def test_a_former_admin_gets_no_alerts_and_turning_off_works(pushed):
    a, au = _admin()
    a.post("/api/admin/support/push/subscribe", json=_sub())
    other, _ = _user("Other")
    assert a.post("/api/admin/support/push/test").json() == {"sent": 1, "browsers": 1}
    assert "alerts are on" in pushed[-1][1]["title"]
    accounts.update_user(au["id"], -1, role="user")
    assert admin_push._rows() == []
    accounts.update_user(au["id"], -1, role="admin")
    assert len(admin_push._rows()) == 1
    assert a.post("/api/admin/support/push/unsubscribe", json={"endpoint": CHROME}).status_code == 200
    assert admin_push._rows() == []
