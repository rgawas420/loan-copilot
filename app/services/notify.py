"""Sending SMS and email (BANKING_PARTNER_PROMPT.md stage 2; decisions 1 and 3 in BANKING_PARTNER_AUDIT.md).

One interface for both channels:

    send_sms(mobile, template, values)      a 10-digit Indian mobile
    send_email(to, template, values)

Messages come only from the fixed TEMPLATES below, never from free text: an Indian SMS must match its DLT-approved
template word for word, and a fixed text keeps personal data and model output out of messages. A template's version
changes whenever its text does (the DLT template must then be approved again).

Providers (NOTIFY_SMS_PROVIDER, NOTIFY_EMAIL_PROVIDER):
    mock   keeps each message in memory (outbox(), for development and tests). Refused in production.
    smtp   email through any SMTP service (Amazon SES, ZeptoMail, the domain's mail host): SMTP_* settings.
    msg91  SMS through MSG91's Flow API (OTP_AUTH.md). Needs DLT registration done on MSG91: the OTP template's text
           (TEMPLATES["verify_code"]["sms"], with the code as MSG91 variable SMS_OTP_VAR) approved, its flow id in
           SMS_OTP_TEMPLATE_ID and the auth key in SMS_API_KEY. Only the verification-code SMS is registered; other
           SMS templates are refused (their emails still go).

Nothing here logs a message body, a code or a full address: logs show the template, the channel and a masked target.
"""
import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Dict, List

from app.core.config import get_settings

log = logging.getLogger(__name__)

# name -> {version, sms (DLT text, {#var#} = a value), email_subject, email_body}. Values: {code}, {minutes}.
TEMPLATES: Dict[str, dict] = {
    "verify_code": {
        "version": 1,
        "sms": "{code} is your 9paisa verification code. It is valid for {minutes} minutes. Do not share it with "
               "anyone. - 9paisa",
        "email_subject": "Your 9paisa verification code",
        "email_body": "Your 9paisa verification code is {code}.\n\nIt is valid for {minutes} minutes. Do not share "
                      "it with anyone, including 9paisa staff.\n\nIf you did not ask for this code, ignore this "
                      "email.\n\n9paisa Loan Copilot",
    },
    # Banking Partner decisions (BANKING_PARTNER_PROMPT.md stage 4). The SMS never carries the admin's words (DLT
    # needs fixed text); the email does. Values: {name}, {reason}, {link} (the sign-in line, or empty).
    "banker_approved": {
        "version": 1,
        "sms": "Your 9paisa Banking Partner account is approved. Sign in with your personal email. - 9paisa",
        "email_subject": "Your 9paisa Banking Partner account is approved",
        "email_body": "Dear {name},\n\nYour Banking Partner application has been approved. You can now sign in with "
                      "your personal email.{link}\n\n9paisa Loan Copilot",
    },
    "banker_changes": {
        "version": 1,
        "sms": "The 9paisa team has asked for changes to your Banking Partner application. Sign in to see them. "
               "- 9paisa",
        "email_subject": "Changes needed in your 9paisa Banking Partner application",
        "email_body": "Dear {name},\n\nThe 9paisa team checked your Banking Partner application and needs a few "
                      "changes:\n\n{reason}\n\nSign in, edit your application and submit it again.{link}\n\n"
                      "9paisa Loan Copilot",
    },
    "banker_rejected": {
        "version": 1,
        "sms": "Your 9paisa Banking Partner application was not approved. Sign in to see the reason. - 9paisa",
        "email_subject": "Your 9paisa Banking Partner application",
        "email_body": "Dear {name},\n\nYour Banking Partner application was not approved.\n\nReason: {reason}\n\n"
                      "If you think this is a mistake, reply through Help & Support or contact the 9paisa team."
                      "{link}\n\n9paisa Loan Copilot",
    },
    # A newer policy from an approved Banking Partner (stage 5): email only. Values: {name}, {file}, {reason}.
    "banker_policy_approved": {
        "version": 1,
        "email_subject": "Your policy update was accepted",
        "email_body": "Dear {name},\n\nThe 9paisa team accepted your policy update ({file}). It is now the policy "
                      "shown in your Banking Partner portal.\n\n9paisa Loan Copilot",
    },
    "banker_policy_rejected": {
        "version": 1,
        "email_subject": "Your policy update was not accepted",
        "email_body": "Dear {name},\n\nThe 9paisa team did not accept your policy update ({file}).\n\nReason: "
                      "{reason}\n\nYou can send a corrected version from your Banking Partner portal.\n\n"
                      "9paisa Loan Copilot",
    },
    # Channel Partner decisions (CHANNEL_PARTNER_AUDIT.md decision D10): email only for now (SMS needs DLT).
    # Values: {name}, {reason}, {link} (the sign-in line, or empty).
    "partner_approved": {
        "version": 1,
        "email_subject": "Your 9paisa Channel Partner account is active",
        "email_body": "Dear {name},\n\nThe 9paisa team has approved your Channel Partner account. Partner features "
                      "are open now: sign in to start.{link}\n\n9paisa Loan Copilot",
    },
    "partner_changes": {
        "version": 1,
        "email_subject": "Changes needed in your 9paisa Channel Partner application",
        "email_body": "Dear {name},\n\nThe 9paisa team checked your Channel Partner application and needs a few "
                      "changes:\n\n{reason}\n\nSign in, update your details and send them again.{link}\n\n"
                      "9paisa Loan Copilot",
    },
    "partner_rejected": {
        "version": 2,
        "email_subject": "Your 9paisa Channel Partner application",
        "email_body": "Dear {name},\n\nYour Channel Partner application was not approved.\n\nReason: {reason}\n\n"
                      "You can apply again after 30 days. An application not sent again within 90 days is closed and "
                      "its details are removed.\n\n"
                      "If you think this is a mistake, reply through Help & Support or contact the 9paisa team."
                      "{link}\n\n9paisa Loan Copilot",
    },
    # Loan Health enquiries (app/services/enquiries.py): the team's reply, in its own words. Email only.
    # Values: {name}, {ref}, {reply}, {link} (the line with the private enquiry link, or empty).
    "enquiry_reply": {
        "version": 1,
        "email_subject": "Reply to your 9paisa enquiry {ref}",
        "email_body": "Dear {name},\n\nThe 9paisa team has replied to your enquiry {ref}:\n\n{reply}{link}\n\n"
                      "9paisa does not ask for OTPs, passwords or advance fees.\n\n9paisa",
    },
    # Leads CRM (app/services/leads.py): the team's message about a General User's loan request. Email only.
    # Values: {name}, {ref}, {reply}, {link} (empty until the "My loan requests" page exists).
    "lead_reply": {
        "version": 1,
        "email_subject": "About your 9paisa loan request {ref}",
        "email_body": "Dear {name},\n\nThe 9paisa team about your loan request {ref}:\n\n{reply}{link}\n\n"
                      "9paisa does not ask for OTPs, passwords or advance fees.\n\n9paisa",
    },
}

_outbox: List[dict] = []
_lock = threading.Lock()


class NotifyError(Exception):
    """The message could not be sent (not set up, refused, or the provider failed): the text is for the screen."""


def _mask(target: str) -> str:
    t = (target or "").strip()
    if "@" in t:
        user, domain = t.split("@", 1)
        return f"{user[:1]}***@{domain}"
    return f"{t[:2]}xxxxx{t[-3:]}" if len(t) >= 6 else "xxx"


def _render(template: str, part: str, values: dict) -> str:
    t = TEMPLATES.get(template)
    if not t or part not in t:
        raise NotifyError(f"Unknown message template: {template}.")
    return t[part].format_map(_Blank(values))


class _Blank(dict):
    """A template value not given is left empty (the SMS texts use fewer values than the emails)."""
    def __missing__(self, key):
        return ""


def providers() -> dict:
    s = get_settings()
    return {"sms": (s.notify_sms_provider or "mock").strip().lower(),
            "email": (s.notify_email_provider or "mock").strip().lower()}


def ready() -> dict:
    """Whether each channel can send here: {"sms": bool, "email": bool, "test_mode": bool}. The mock counts as
    ready only outside production."""
    s, p = get_settings(), providers()
    prod = s.app_env == "production"
    email_ok = (p["email"] == "mock" and not prod) or (
        p["email"] == "smtp" and bool(s.smtp_host and s.smtp_from))
    sms_ok = (p["sms"] == "mock" and not prod) or (
        p["sms"] == "msg91" and bool(s.sms_api_key and s.sms_otp_template_id))
    return {"sms": sms_ok, "email": email_ok, "test_mode": "mock" in p.values() and not prod}


def _refuse_mock_in_production(channel: str):
    if get_settings().app_env == "production":
        raise NotifyError(f"{'SMS' if channel == 'sms' else 'Email'} sending is not set up yet.")


def _keep(channel: str, to: str, template: str, text: str, subject: str = ""):
    with _lock:
        _outbox.append({"channel": channel, "to": to, "template": template, "text": text, "subject": subject})
        del _outbox[:-200]


def outbox() -> List[dict]:
    """The mock's messages (development and tests only)."""
    with _lock:
        return list(_outbox)


def clear_outbox():
    with _lock:
        _outbox.clear()


# ------------------------------------------------------------------ SMS
def send_sms(mobile: str, template: str, values: dict) -> dict:
    text = _render(template, "sms", values)
    provider = providers()["sms"]
    if provider == "mock":
        _refuse_mock_in_production("sms")
        _keep("sms", mobile, template, text)
        log.info("notify: sms %s to %s (mock)", template, _mask(mobile))
        return {"provider": "mock"}
    if provider == "msg91":
        return _msg91(mobile, template, values)
    raise NotifyError("SMS sending is not set up yet.")


MSG91_FLOW_URL = "https://control.msg91.com/api/v5/flow"


def _msg91(mobile: str, template: str, values: dict) -> dict:
    """One SMS through MSG91's Flow API. The text itself is the DLT-approved template held by MSG91: only the values
    travel (the code and its minutes). Raises NotifyError; never logs the code or the full number."""
    import httpx
    s = get_settings()
    flow = s.sms_otp_template_id if template == "verify_code" else ""
    if not (s.sms_api_key and flow):
        raise NotifyError("SMS sending is not set up yet.")
    digits = "".join(ch for ch in str(mobile) if ch.isdigit())[-10:]
    body = {"template_id": flow, "short_url": "0",
            "recipients": [{"mobiles": "91" + digits, (s.sms_otp_var or "otp"): str(values.get("code", "")),
                            "minutes": str(values.get("minutes", ""))}]}
    try:
        r = httpx.post(MSG91_FLOW_URL, json=body, timeout=15,
                       headers={"authkey": s.sms_api_key, "accept": "application/json", "content-type": "application/json"})
        ok = r.status_code < 300 and (r.json() or {}).get("type") == "success"
    except (httpx.HTTPError, ValueError) as e:
        log.warning("notify: sms %s to %s failed: %s", template, _mask(digits), type(e).__name__)
        raise NotifyError("The SMS could not be sent. Try again in a minute.")
    if not ok:
        log.warning("notify: sms %s to %s refused by msg91 (HTTP %s)", template, _mask(digits), r.status_code)
        raise NotifyError("The SMS could not be sent. Try again in a minute.")
    log.info("notify: sms %s to %s (msg91)", template, _mask(digits))
    return {"provider": "msg91"}


# ------------------------------------------------------------------ WhatsApp (enquiry replies only)
class WhatsAppManual(NotifyError):
    """No WhatsApp provider here: the admin sends the message from their own WhatsApp (a wa.me link)."""


WHATSAPP_API = "https://graph.facebook.com/v21.0/{number_id}/messages"


def _wa_param(text: str, limit: int) -> dict:
    # Meta refuses template values with new lines, tabs or more than 4 spaces in a row
    return {"type": "text", "text": " ".join(str(text or "").split())[:limit] or "-"}


def send_whatsapp(mobile: str, values: dict) -> dict:
    """The enquiry reply on WhatsApp. values: name, ref, reply, link. Raises WhatsAppManual when no provider is set up
    (NOTIFY_WHATSAPP_PROVIDER=link, the default), NotifyError when sending fails. Never logs the text or the number."""
    s = get_settings()
    provider = (s.notify_whatsapp_provider or "link").strip().lower()
    digits = "".join(ch for ch in str(mobile) if ch.isdigit())[-10:]
    if provider == "mock":
        _refuse_mock_in_production("whatsapp")
        _keep("whatsapp", digits, "enquiry_reply", values.get("reply", ""))
        return {"provider": "mock"}
    if provider != "meta" or not (s.whatsapp_token and s.whatsapp_phone_number_id):
        raise WhatsAppManual("WhatsApp sending is not set up: send it from your own WhatsApp.")
    import httpx
    body = {"messaging_product": "whatsapp", "to": "91" + digits, "type": "template",
            "template": {"name": s.whatsapp_reply_template or "enquiry_reply",
                         "language": {"code": s.whatsapp_template_language or "en"},
                         "components": [{"type": "body", "parameters": [
                             _wa_param(values.get("name"), 60), _wa_param(values.get("ref"), 20),
                             _wa_param(values.get("reply"), 900), _wa_param(values.get("link") or "-", 200)]}]}}
    try:
        r = httpx.post(WHATSAPP_API.format(number_id=s.whatsapp_phone_number_id), json=body, timeout=15,
                       headers={"Authorization": f"Bearer {s.whatsapp_token}"})
    except httpx.HTTPError as e:
        log.warning("notify: whatsapp to %s failed: %s", _mask(digits), type(e).__name__)
        raise NotifyError("The WhatsApp message could not be sent. Try again in a minute.")
    if r.status_code >= 300:
        log.warning("notify: whatsapp to %s refused by Meta (HTTP %s)", _mask(digits), r.status_code)
        raise NotifyError("WhatsApp refused the message (is the template approved?).")
    log.info("notify: whatsapp enquiry_reply to %s (meta)", _mask(digits))
    return {"provider": "meta"}


# ------------------------------------------------------------------ email
def send_email(to: str, template: str, values: dict) -> dict:
    subject = _render(template, "email_subject", values)
    body = _render(template, "email_body", values)
    provider = providers()["email"]
    if provider == "mock":
        _refuse_mock_in_production("email")
        _keep("email", to, template, body, subject)
        log.info("notify: email %s to %s (mock)", template, _mask(to))
        return {"provider": "mock"}
    if provider == "smtp":
        return _smtp(to, subject, body, template)
    raise NotifyError("Email sending is not set up yet.")


def _smtp(to: str, subject: str, body: str, template: str) -> dict:
    s = get_settings()
    if not (s.smtp_host and s.smtp_from):
        raise NotifyError("Email sending is not set up yet.")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg["Message-ID"] = make_msgid(domain=s.smtp_from.rsplit("@", 1)[-1].strip(" >") or None)
    msg.set_content(body)
    try:
        if (s.smtp_security or "starttls").lower() == "ssl":
            server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=15, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15)
        with server:
            if (s.smtp_security or "starttls").lower() != "ssl":
                server.starttls(context=ssl.create_default_context())
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password)
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        log.warning("notify: email %s to %s failed: %s", template, _mask(to), type(e).__name__)
        raise NotifyError("The email could not be sent. Try again in a minute.")
    log.info("notify: email %s to %s (smtp)", template, _mask(to))
    return {"provider": "smtp"}
