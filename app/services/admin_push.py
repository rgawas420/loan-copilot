"""Instant alerts for the support team: a browser popup (Web Push) when a partner raises a ticket or replies.

Each staff member (admin or Support Manager) turns alerts on per browser, above the support inbox; the browser's push service gives an address, kept in
admin_push_subscriptions. A message is encrypted for that browser, so the push service (Google, Mozilla, Microsoft,
Apple) cannot read it, and the browser's service worker (frontend/public/sw.js) shows it, also when the tab is closed.

Sending runs on its own thread: an alert that fails never affects the ticket, and a browser whose subscription has
ended (404 / 410) is removed. The signing key is made on first use and kept with the support files, so there is
nothing to configure; losing it only means each admin turns alerts on again.
"""
import base64
import json
import logging
import os
import threading
from pathlib import Path
from typing import List
from urllib.parse import urlparse

from app.core.config import get_settings
from app.services.db import iso, now, read, transaction
from app.services.support import SupportError

log = logging.getLogger(__name__)

CONTACT = "https://9paisa.com"                # who to reach about this sender, sent to the push service
TTL_S = 3600                                  # an alert older than this is dropped: the inbox has it anyway
TIMEOUT_S = 10
# The server posts to the address a browser gives, so only the browsers' own push services are accepted.
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")


def _key_file() -> Path:
    """The private signing key (VAPID), made once. Two processes starting together keep the same key: the file is
    written aside and linked into place, which fails for the second."""
    path = Path(get_settings().support_dir) / "push_vapid.pem"
    if path.exists():
        return path
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    path.parent.mkdir(parents=True, exist_ok=True)
    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(pem)
    try:
        tmp.chmod(0o600)
        os.link(tmp, path)
    except FileExistsError:
        pass
    finally:
        tmp.unlink(missing_ok=True)
    return path


def public_key() -> str:
    """The key browsers subscribe with: the uncompressed point, base64url without padding."""
    from cryptography.hazmat.primitives import serialization
    key = serialization.load_pem_private_key(_key_file().read_bytes(), password=None)
    raw = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _allowed(endpoint: str) -> bool:
    u = urlparse(endpoint or "")
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host.endswith(h) if h.startswith(".") else host == h for h in PUSH_HOSTS)


def subscribe(user_id: int, endpoint: str, p256dh: str, auth: str):
    if not _allowed(endpoint):
        raise SupportError("This browser's push address is not one this server sends to.")
    if not p256dh or not auth:
        raise SupportError("This browser did not give its push keys.")
    with transaction() as c:
        c.execute("INSERT INTO admin_push_subscriptions(endpoint, user_id, p256dh, auth, created) VALUES (?,?,?,?,?) "
                  "ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id, p256dh=excluded.p256dh, auth=excluded.auth",
                  (endpoint, user_id, p256dh, auth, iso(now())))


def unsubscribe(user_id: int, endpoint: str):
    with transaction() as c:
        c.execute("DELETE FROM admin_push_subscriptions WHERE endpoint=? AND user_id=?", (endpoint, user_id))


def _rows(user_id=None) -> List[dict]:
    """Subscriptions of people still on the support team: someone removed from it gets no more alerts."""
    q = ("SELECT p.* FROM admin_push_subscriptions p JOIN users u ON u.id=p.user_id "
         "WHERE u.role IN ('admin', 'support_manager') AND u.active=1")
    with read() as c:
        if user_id is None:
            return [dict(r) for r in c.execute(q).fetchall()]
        return [dict(r) for r in c.execute(q + " AND p.user_id=?", (user_id,)).fetchall()]


def _forget(endpoint: str):
    with transaction() as c:
        c.execute("DELETE FROM admin_push_subscriptions WHERE endpoint=?", (endpoint,))


def _send(row: dict, payload: dict) -> bool:
    from pywebpush import WebPushException, webpush
    try:
        webpush({"endpoint": row["endpoint"], "keys": {"p256dh": row["p256dh"], "auth": row["auth"]}},
                data=json.dumps(payload), vapid_private_key=str(_key_file()), vapid_claims={"sub": CONTACT},
                ttl=TTL_S, timeout=TIMEOUT_S, headers={"Urgency": "high"})
        return True
    except WebPushException as e:
        status = getattr(e.response, "status_code", None)
        if status in (404, 410):                  # the browser unsubscribed or was reset
            _forget(row["endpoint"])
        log.warning("Admin alert not delivered: %s", status or type(e).__name__)
    except Exception as e:
        log.warning("Admin alert failed: %s", type(e).__name__)
    return False


def _deliver(rows: List[dict], payload: dict):
    for row in rows:
        _send(row, payload)


def _start(rows: List[dict], payload: dict):
    threading.Thread(target=_deliver, args=(rows, payload), daemon=True, name="admin-push").start()


def notify(title: str, body: str, url: str, tag: str, user_ids=None):
    """Alert every admin's browsers (or only these staff members' with user_ids). Never raises and never waits:
    the partner's request goes on regardless."""
    try:
        rows = _rows()
        if user_ids is not None:
            wanted = {int(u) for u in user_ids}
            rows = [r for r in rows if int(r["user_id"]) in wanted]
        if rows:
            _start(rows, {"title": title, "body": body[:160], "url": url, "tag": tag})
    except Exception as e:
        log.warning("Admin alert not started: %s", type(e).__name__)


def test(user_id: int) -> dict:
    """A test alert to this admin's own browsers, waiting for the result so the screen can say if it went."""
    rows = _rows(user_id)
    payload = {"title": "9paisa support alerts are on", "body": "New tickets will appear like this.",
               "url": "/#/admin/support", "tag": "sup-test"}
    return {"sent": sum(_send(r, payload) for r in rows), "browsers": len(rows)}
