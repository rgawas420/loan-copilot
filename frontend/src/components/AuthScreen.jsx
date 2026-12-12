import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import logo from "../assets/logo.png";
import { isDark } from "../theme.js";
import { loadSkinFonts, skinAttr } from "../skin.js";

const BankerRegistration = lazy(() => import("./BankerRegistration.jsx"));

// The account types (CHANNEL_PARTNER_AUDIT.md decision D1: "General User" everywhere). Banking Partner only when
// BANKING_PARTNER=on (screen 1 of its design).
const KINDS_TWO = [["customer", "General User", "Looking for a loan for myself"],
                   ["partner", "Channel Partner", "DSA / connector handling customers' loans"]];
const KINDS_THREE = [...KINDS_TWO,
                     ["banker", "Banking Partner", "Bank or NBFC employee: share your products and policies"]];

const MOBILE_RE = /^[6-9]\d{9}$/;
/** "+91 98765 43210" -> "9876543210" (the server stores the same 10 digits). */
const cleanMobile = (v) => { let d = (v || "").replace(/\D/g, ""); if (d.length === 12 && d.startsWith("91")) d = d.slice(2); else if (d.length === 11 && d.startsWith("0")) d = d.slice(1); return d; };
const EMPTY = { name: "", email: "", password: "", mobile: "", pin: "", city: "", district: "", state: "", firm_name: "", referred_by: "" };
const PARTNER_FIELDS = ["pin", "city", "district", "state", "firm_name", "referred_by"];

/** The mobile on every sign-up, and a Channel Partner applicant's PIN, place, firm and referrer (PARTNER_APPROVAL=on).
 *  Used by the sign-up form and by the step a new Google account goes through. */
function SignUpDetails({ form, set, setForm, applicant, invalid, idPrefix = "su", part = "all" }) {
  const [pinNote, setPinNote] = useState("");
  async function pin(e) {
    const v = e.target.value.replace(/\D/g, "").slice(0, 6);
    setForm((f) => ({ ...f, pin: v }));
    setPinNote("");
    if (v.length !== 6) return;
    try {
      const p = await api.pin(v);
      setForm((f) => ({ ...f, city: p.city || f.city, district: p.district || f.district, state: p.state || f.state }));
      setPinNote("Filled from the PIN code. Correct it if needed.");
    } catch { setPinNote("PIN code not found: type your city and state."); }
  }
  return (
    <>
      {part !== "partner" && (
      <label className="field" htmlFor={`${idPrefix}-mobile`}>
        <span>Mobile number</span>
        <div className="ba-prefix"><span aria-hidden="true">+91</span>
          <input id={`${idPrefix}-mobile`} type="tel" inputMode="numeric" autoComplete="tel-national" required maxLength={14}
                 value={form.mobile} onChange={set("mobile")} aria-label="10-digit mobile number" {...invalid} />
        </div>
      </label>
      )}
      {applicant && part !== "mobile" && (
        <>
          <label className="field">
            <span>PIN code</span>
            <input inputMode="numeric" autoComplete="postal-code" required maxLength={6} value={form.pin} onChange={pin} {...invalid} />
          </label>
          {pinNote && <p className="field-hint">{pinNote}</p>}
          {(form.pin.length === 6 || form.city || form.state) && (
            <div className="ba-two">
              <label className="field"><span>City</span>
                <input autoComplete="address-level2" maxLength={80} value={form.city} onChange={set("city")} /></label>
              <label className="field"><span>State</span>
                <input autoComplete="address-level1" maxLength={60} value={form.state} onChange={set("state")} /></label>
            </div>
          )}
          <label className="field">
            <span>Firm or business name <small className="muted">(optional)</small></span>
            <input autoComplete="organization" maxLength={120} value={form.firm_name} onChange={set("firm_name")} />
          </label>
          <label className="field">
            <span>Referred by <small className="muted">(optional)</small></span>
            <input maxLength={120} value={form.referred_by} onChange={set("referred_by")} />
          </label>
        </>
      )}
    </>
  );
}

const GSI_SRC = "https://accounts.google.com/gsi/client";
let gsiLoading = null;

/** Google Identity Services, loaded once and only when Google sign-in is set up. */
function loadGsi() {
  if (window.google?.accounts?.id) return Promise.resolve(window.google);
  gsiLoading = gsiLoading || new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = GSI_SRC; s.async = true; s.defer = true;
    s.onload = () => resolve(window.google);
    s.onerror = () => { gsiLoading = null; reject(new Error("Google sign-in could not be loaded.")); };
    document.head.appendChild(s);
  });
  return gsiLoading;
}

/** Google's own "Continue with Google" button (its branding rules require Google's rendering). The ID token it
 *  returns goes to /api/auth/google, which signs in to the same account system as the form below. */
function GoogleButton({ clientId, register, disabled, onCredential, onError }) {
  const box = useRef(null);
  const latest = useRef(onCredential);
  latest.current = onCredential;
  useEffect(() => {
    let live = true;
    loadGsi().then((google) => {
      if (!live || !box.current) return;
      google.accounts.id.initialize({ client_id: clientId, callback: (r) => latest.current(r.credential),
                                      ux_mode: "popup", cancel_on_tap_outside: true });
      box.current.innerHTML = "";
      google.accounts.id.renderButton(box.current, {
        type: "standard", size: "large", shape: "pill", logo_alignment: "center",
        theme: isDark() ? "filled_black" : "outline", text: register ? "signup_with" : "continue_with",
        width: Math.min(380, box.current.offsetWidth || 380),
      });
    }).catch((e) => live && onError(e.message));
    return () => { live = false; };
  }, [clientId, register, onError]);
  return <div ref={box} className={`google-btn${disabled ? " busy" : ""}`} aria-busy={disabled || undefined} />;
}

export default function AuthScreen({ onAuthed }) {
  const [mode, setMode] = useState("login");
  const [allowRegister, setAllowRegister] = useState(true);
  const [googleId, setGoogleId] = useState(null);
  const [typesOn, setTypesOn] = useState(false);        // ACCOUNT_TYPES=on: sign-up asks partner or customer
  const [approvalOn, setApprovalOn] = useState(false);  // PARTNER_APPROVAL=on: a Channel Partner applies and waits
  const [kind, setKind] = useState("");                 // "partner" | "customer", chosen at sign-up
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [bankerOn, setBankerOn] = useState(false);       // BANKING_PARTNER=on: screen 1 offers Banking Partner
  const [banker, setBanker] = useState(null);            // the wizard is open: { credential }
  const [skin, setSkin] = useState(false);               // DESIGN_SKIN=on: the sign-in page has the new look

  useEffect(() => {
    api.authConfig().then((c) => {
      setAllowRegister(c.allow_registration); setGoogleId(c.google_client_id || null);
      setTypesOn(!!c.account_types); setBankerOn(!!c.banking_partner); setApprovalOn(!!c.partner_approval);
      if (c.design_skin) { loadSkinFonts(); setSkin(true); }
      // a registration this browser started carries on after a reload (the draft is on the server)
      if (c.banking_partner) api.bankerApplication().then(() => setBanker({ credential: null })).catch(() => {});
    }).catch(() => {});
  }, []);

  // A Google sign-in that would make a new account without everything a sign-up asks (the type, the mobile, a
  // Channel Partner applicant's PIN): nothing is made, its token is kept here, the details step shows, and "Create
  // account" finishes the sign-in with the same token (Google's tokens last about an hour). An existing account
  // signs straight in.
  const [pendingGoogle, setPendingGoogle] = useState(null);

  const register = mode === "register";
  const askKind = typesOn && (register || !!pendingGoogle);
  const applicant = approvalOn && kind === "partner";
  const kindWords = bankerOn ? "an account type" : "General User or Channel Partner";
  const needKind = () => { if (askKind && !kind) { setError(`Choose ${kindWords}.`); return true; } return false; };

  /** What to send besides the login: always the mobile, and an applicant's details. */
  function details() {
    const d = { mobile: cleanMobile(form.mobile) };
    if (applicant) PARTNER_FIELDS.forEach((k) => { if (form[k].trim()) d[k] = form[k].trim(); });
    return d;
  }
  /** The details are complete and well formed, else the error to show (and false). */
  function detailsOk() {
    if (!MOBILE_RE.test(cleanMobile(form.mobile))) { setError("Enter your 10-digit mobile number."); return false; }
    if (applicant && !/^[1-9]\d{5}$/.test(form.pin)) { setError("Enter your 6-digit PIN code."); return false; }
    return true;
  }
  const NEEDS = {
    account_type_needed: `This Google account is new here. Choose ${kindWords}, and enter your mobile number, to create your account.`,
    mobile_needed: "This Google account is new here. Enter your mobile number to create your account.",
    partner_details_needed: "Enter your PIN code to apply as a Channel Partner.",
  };

  async function google(credential, chosen = kind, withDetails = null) {
    setError("");
    if (chosen === "banker") { setBanker({ credential }); setPendingGoogle(null); return; }   // screens 2-6 follow
    // The sign-up screen with everything already filled sends it along; otherwise a new account comes back with
    // a 409 naming what is missing, and the details step asks for it.
    const filled = withDetails || (register && MOBILE_RE.test(cleanMobile(form.mobile))
                                   && (!applicant || /^[1-9]\d{5}$/.test(form.pin)) ? details() : {});
    setBusy(true);
    try {
      onAuthed((await api.googleLogin(credential, typesOn && chosen ? chosen : undefined, filled)).user);
      setPendingGoogle(null);
    } catch (err) {
      if (NEEDS[err.code]) {
        setPendingGoogle(credential);
        setError(NEEDS[err.code]);
      } else if (withDetails && err.status !== 401) {    // the details step stays open to correct a detail
        setError(err.message);
      } else {
        setPendingGoogle(null);
        setError(err.message);
      }
    } finally { setBusy(false); }
  }

  function finishGoogle(e) {
    e.preventDefault();
    setError("");
    if (needKind() || !detailsOk()) return;
    google(pendingGoogle, kind, details());
  }

  function pickKind(id) {
    setKind(id);
    setError("");
    if (pendingGoogle && id === "banker") google(pendingGoogle, id);   // the Banking Partner wizard takes over
  }

  if (banker) {
    return (
      <main className="auth" data-skin={skinAttr(skin)}>
        <Suspense fallback={<div className="splash"><span className="logo xl" aria-hidden="true"></span></div>}>
          <BankerRegistration credential={banker.credential}
                              onExit={() => { setBanker(null); setKind("banker"); setMode("register"); }}
                              onSubmitted={(a) => onAuthed({ email: a.personal_email })} />
        </Suspense>
      </main>
    );
  }
  const bankerPicked = register && kind === "banker";

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setError("");
    if (needKind()) return;
    if (register && !detailsOk()) return;
    if (register && form.password.length < 8) { setError("Use at least 8 characters for the password."); return; }
    setBusy(true);
    try {
      const r = register ? await api.register(form.email, form.name, form.password, askKind ? kind : undefined, details())
                         : await api.login(form.email, form.password);
      onAuthed(r.user);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  function switchMode(m) { setMode(m); setError(""); setPendingGoogle(null); }
  // The error below the form describes the fields; focusing on load would open a phone's keyboard over the page.
  const invalid = error ? { "aria-invalid": true, "aria-describedby": "auth-error" } : {};
  const finePointer = window.matchMedia?.("(pointer: fine)").matches ?? true;

  return (
    <main className="auth" data-skin={skinAttr(skin)}>
      <div className="auth-card">
        <img className="auth-logo" src={logo} alt="9paisa" width="120" height="120" />
        <h1>{register || pendingGoogle ? "Create your account" : "Welcome back"}</h1>
        <p className="auth-sub">9paisa Loan Copilot</p>
        {askKind && (
          <fieldset className="kind-pick">
            <legend>I am</legend>
            {(bankerOn ? KINDS_THREE : KINDS_TWO).map(([id, label, hint]) => (
              <label key={id} className={`kind-option${kind === id ? " on" : ""}`}>
                <input type="radio" name="account-kind" value={id} checked={kind === id}
                       disabled={busy} onChange={() => pickKind(id)} />
                <span><b>{label}</b><small>{hint}</small></span>
              </label>
            ))}
          </fieldset>
        )}
        {applicant && <p className="field-hint auth-check">The 9paisa team checks every Channel Partner before partner features open. We will email you when your account is approved.</p>}
        {pendingGoogle ? (                                 // a new Google account: the type, the mobile, an applicant's details
          <form onSubmit={finishGoogle} noValidate>
            {kind !== "banker" && <SignUpDetails form={form} set={set} setForm={setForm} applicant={applicant} invalid={invalid} idPrefix="gd" />}
            <p className="form-error" id="auth-error" role="alert">{error}</p>
            <button type="submit" className="btn btn-primary btn-cta btn-block" disabled={busy}>
              {busy ? "Please wait…" : "Create account"}
            </button>
            <p className="auth-switch">
              <button type="button" className="link" disabled={busy} onClick={() => switchMode(mode)}>Back</button>
            </p>
          </form>
        ) : <>
        {googleId && (
          <>
            <GoogleButton clientId={googleId} register={register} disabled={busy} onCredential={google} onError={setError} />
            <p className="auth-or" aria-hidden="true"><span>or</span></p>
          </>
        )}
        {bankerPicked ? (
          <div className="auth-banker">
            <p className="field-hint">{googleId ? "Continue with Google above, or register with your email and a password." : "Register with your personal email and a password."} The 9paisa team checks every Banking Partner before the account can be used.</p>
            <p className="form-error" id="auth-error" role="alert">{error}</p>
            <button type="button" className="btn btn-primary btn-cta btn-block" onClick={() => setBanker({ credential: null })}>Continue</button>
          </div>
        ) : (
        <form onSubmit={submit} noValidate>
          {register && (
            <label className="field">
              <span>Name</span>
              <input type="text" autoComplete="name" required maxLength={80} value={form.name} onChange={set("name")} {...invalid} />
            </label>
          )}
          {register && <SignUpDetails form={form} set={set} setForm={setForm} applicant={applicant} invalid={invalid} part="mobile" />}
          <label className="field">
            <span>Email address</span>
            <input type="email" autoComplete="email" autoCapitalize="none" spellCheck={false} required maxLength={200}
                   value={form.email} onChange={set("email")} autoFocus={finePointer} {...invalid} />
          </label>
          <label className="field">
            <span>Password</span>
            <input type="password" autoComplete={register ? "new-password" : "current-password"} required
                   minLength={register ? 8 : undefined} maxLength={200} value={form.password} onChange={set("password")} {...invalid} />
          </label>
          {register && <p className="field-hint">At least 8 characters.</p>}
          {register && <SignUpDetails form={form} set={set} setForm={setForm} applicant={applicant} invalid={invalid} part="partner" />}
          <p className="form-error" id="auth-error" role="alert">{error}</p>
          <button type="submit" className="btn btn-primary btn-cta btn-block" disabled={busy}>
            {busy ? "Please wait…" : register ? "Create account" : "Continue"}
          </button>
        </form>
        )}
        {allowRegister ? (
          <p className="auth-switch">
            {register ? "Already have an account? " : "Don't have an account? "}
            <button type="button" className="link" onClick={() => switchMode(register ? "login" : "register")}>
              {register ? "Log in" : "Sign up"}
            </button>
          </p>
        ) : !register && <p className="auth-switch muted">Sign-up is closed. Ask an administrator for an account.</p>}
        </>}
      </div>
      <p className="auth-foot">{bankerOn ? "Loan guidance for customers, channel partners and banking partners." : typesOn ? "Loan guidance for customers and channel partners." : "Indicative lender matching for 9paisa channel partners."} Each account's chats are private.</p>
    </main>
  );
}
