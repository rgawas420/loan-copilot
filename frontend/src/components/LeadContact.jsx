import { useState } from "react";
import { api } from "../api.js";
import { t as tr } from "../i18n.js";

// "Yes, contact me" (LEADS_CRM, app/services/leads.py): a General User agrees that the 9paisa team may contact them
// about this loan request. Asks for the mobile only when the account has none; the number stays on the request.
const CONSENT = "I agree that the 9paisa team may contact me about this loan request by call, WhatsApp or email. "
  + "I can withdraw this consent at any time.";

export default function LeadContact({ lead }) {
  const [done, setDone] = useState(!!lead?.consented);
  const [open, setOpen] = useState(false);
  const [agree, setAgree] = useState(false);
  const [mobile, setMobile] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!lead?.id) return null;

  if (done) {
    return (
      <p className="lead-done" role="status">
        {tr("Thank you. The 9paisa team will contact you about this request")} <span className="muted">({lead.ref})</span>
      </p>
    );
  }

  const send = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.leadContact(lead.id, { consent: agree, mobile });
      setDone(true);
    } catch (err) {
      setError(err?.message || tr("Could not send. Try again."));
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <div className="lead-ask">
        <button type="button" className="btn btn-primary btn-sm" onClick={() => setOpen(true)}>{tr("Yes, contact me")}</button>
        <span className="muted">{tr("The 9paisa team calls you about this loan.")}</span>
      </div>
    );
  }

  return (
    <form className="lead-form" onSubmit={send}>
      {!lead.has_mobile && (
        <label className="lead-field">
          <span>{tr("Mobile number")}</span>
          <input type="tel" inputMode="numeric" autoComplete="tel" maxLength={14} value={mobile}
                 onChange={(e) => setMobile(e.target.value)} placeholder="98XXXXXXXX" required />
        </label>
      )}
      <label className="lead-consent">
        <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
        <span>{tr(CONSENT)}</span>
      </label>
      {error && <p className="lead-error" role="alert">{error}</p>}
      <div className="lead-buttons">
        <button type="submit" className="btn btn-primary btn-sm" disabled={!agree || busy}>
          {busy ? tr("Sending…") : tr("Send")}
        </button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(false)} disabled={busy}>{tr("Cancel")}</button>
      </div>
    </form>
  );
}
