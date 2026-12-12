import { useState } from "react";
import { api } from "../api.js";
import { t } from "../i18n.js";
import { cleanMobile, MOBILE_RE } from "./SignUpDetails.jsx";

// Notices floating over the workspace (CHANNEL_PARTNER_APPROVAL_PROMPT.md stage 4):
// - once, after an admin approves a Channel Partner: "your partner account is active" (keyed on the approval time,
//   so a later approval shows it again);
// - an account with no mobile (made before every sign-up asked for one): add it, or Skip and be asked again after
//   7 days (decision D5). Never blocks anything.

const SKIP_DAYS = 7;
const key = (name, id) => `9p-${name}-${id}`;
const read = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode: shown again next time */ } };

function Welcome({ user, approvedAt, go }) {
  const k = key("partner-active", user.id);
  const [shown, setShown] = useState(() => read(k) !== approvedAt);
  if (!shown) return null;
  const close = () => { write(k, approvedAt); setShown(false); };
  return (
    <div className="acct-notice ok" role="status">
      <p><b>{t("Your Channel Partner account is active.")}</b> {t("Partner features are open now: start a new case for your customer.")}</p>
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" onClick={() => { close(); go("#/"); }}>{t("New case")}</button>
        <button className="link small" onClick={close}>{t("Dismiss")}</button>
      </div>
    </div>
  );
}

function AddMobile({ user }) {
  const k = key("mobile-skip", user.id);
  const [shown, setShown] = useState(() => {
    const at = Number(read(k) || 0);
    return !at || Date.now() - at > SKIP_DAYS * 86400000;
  });
  const [mobile, setMobile] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!shown) return null;
  async function save(e) {
    e.preventDefault();
    const m = cleanMobile(mobile);
    if (!MOBILE_RE.test(m)) { setError(t("Enter your 10-digit mobile number.")); return; }
    setBusy(true); setError("");
    try { await api.setMobile(m); setShown(false); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  return (
    <form className="acct-notice" onSubmit={save} noValidate aria-labelledby="add-mobile-h">
      <p id="add-mobile-h"><b>{t("Add your mobile number")}</b> {t("so the 9paisa team can reach you about your account.")}</p>
      <div className="row-gap">
        <div className="ba-prefix"><span aria-hidden="true">+91</span>
          <input type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={14} value={mobile}
                 onChange={(e) => setMobile(e.target.value)} aria-label={t("10-digit mobile number")}
                 aria-invalid={error ? true : undefined} aria-describedby={error ? "add-mobile-err" : undefined} />
        </div>
        <button className="btn btn-primary btn-sm" type="submit" disabled={busy}>{busy ? t("Please wait…") : t("Save")}</button>
        <button className="link small" type="button" onClick={() => { write(k, String(Date.now())); setShown(false); }}>{t("Skip")}</button>
      </div>
      {error && <p className="err" id="add-mobile-err" role="alert">{error}</p>}
    </form>
  );
}

export default function AccountNotices({ user, access, go }) {
  return (
    <div className="acct-notices">
      {access?.kind === "partner" && access?.approvedAt && <Welcome user={user} approvedAt={access.approvedAt} go={go} />}
      {!user.mobile && <AddMobile user={user} />}
    </div>
  );
}
