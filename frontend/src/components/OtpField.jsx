import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { cleanMobile, MOBILE_RE } from "./SignUpDetails.jsx";

// One contact checked with a one-time code (OTP_AUTH.md): the email or mobile, "Get OTP", the 6-digit code, then
// "Verified". mode="signup" hands the proof token up (onVerified); mode="login" hands the code up (onCode) so the
// sign-in screen can sign in with it. The test sender (development only) returns the code: it is shown as a hint.

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/;
const RESEND_S = 30;

export function contactOk(channel, value) {
  return channel === "sms" ? MOBILE_RE.test(cleanMobile(value)) : EMAIL_RE.test((value || "").trim());
}
export const contactValue = (channel, value) => (channel === "sms" ? cleanMobile(value) : (value || "").trim().toLowerCase());

export default function OtpField({ channel, id, label, value, onChange, purpose = "signup", verified, onVerified,
                                   onCode, disabled, hint }) {
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [wait, setWait] = useState(0);
  const codeRef = useRef(null);
  const sms = channel === "sms";
  const what = sms ? "mobile number" : "email";

  useEffect(() => {
    if (!wait) return undefined;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  async function send() {
    setError(""); setNote("");
    if (!contactOk(channel, value)) { setError(sms ? "Enter your 10-digit mobile number." : "Enter a valid email address."); return; }
    setBusy(true);
    try {
      const r = await api.otpSend(channel, contactValue(channel, value), purpose);
      setSent(true); setCode(""); setWait(RESEND_S);
      const to = sms ? `+91 ${contactValue(channel, value)}` : contactValue(channel, value);   // in full: the box may cut it
      setNote(`We sent a 6-digit code to ${to}. It is valid for ${Math.round((r.expires_in || 600) / 60)} minutes.`
              + (r.dev_code ? ` Test code: ${r.dev_code} (test sender: nothing was sent).` : ""));
      setTimeout(() => codeRef.current?.focus(), 0);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  async function check() {
    setError("");
    if (!/^\d{6}$/.test(code)) { setError("Enter the 6-digit code."); return; }
    if (purpose === "login") { onCode?.(code); return; }
    setBusy(true);
    try {
      const r = await api.otpVerify(channel, contactValue(channel, value), code);
      onVerified(r.token, contactValue(channel, value));
      setSent(false); setNote("");
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  function change() { onVerified?.(null, null); setSent(false); setCode(""); setNote(""); setError(""); }

  const errId = `${id}-err`;
  const invalid = error ? { "aria-invalid": true, "aria-describedby": errId } : {};
  const contactInput = (
    <input id={id} type={sms ? "tel" : "email"} inputMode={sms ? "numeric" : "email"}
           autoComplete={sms ? "tel-national" : "email"} autoCapitalize="none" spellCheck={false}
           maxLength={sms ? 14 : 200} value={value} disabled={disabled || verified || (sent && busy)}
           placeholder={sms ? "Mobile number" : "Email address"}
           onChange={(e) => { onChange(e.target.value); if (sent) { setSent(false); setNote(""); } }} {...invalid} />
  );
  return (
    <div className="otp-field">
      <label className="field" htmlFor={id}>
        <span>{label}</span>
        <div className="otp-row">
          {sms ? <div className="ba-prefix"><span aria-hidden="true">+91</span>{contactInput}</div> : contactInput}
          {verified ? (
            <span className="otp-done"><span className="tag ok">Verified</span>
              <button type="button" className="link small" disabled={disabled} onClick={change}>Change</button></span>
          ) : (
            <button type="button" className="btn btn-ghost otp-btn" disabled={disabled || busy || wait > 0} onClick={send}>
              {sent ? (wait ? `Resend in ${wait}s` : "Resend OTP") : "Get OTP"}
            </button>
          )}
        </div>
      </label>
      {hint && !sent && !verified && <p className="field-hint">{hint}</p>}
      {sent && !verified && (
        <div className="otp-code">
          <label className="sr-only" htmlFor={`${id}-code`}>{`Code sent to your ${what}`}</label>
          <input id={`${id}-code`} ref={codeRef} inputMode="numeric" autoComplete="one-time-code" maxLength={6}
                 placeholder="6-digit code" value={code} disabled={disabled}
                 onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                 onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); check(); } }} {...invalid} />
          <button type="button" className="btn btn-primary otp-btn" disabled={disabled || busy} onClick={check}>
            {busy ? "Please wait…" : purpose === "login" ? "Log in" : "Verify"}
          </button>
        </div>
      )}
      {note && <p className="field-hint" role="status">{note}</p>}
      {error && <p className="form-error" id={errId} role="alert">{error}</p>}
    </div>
  );
}
