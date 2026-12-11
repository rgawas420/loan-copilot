import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import logo from "../assets/logo.png";
import { isDark } from "../theme.js";
import { loadSkinFonts, skinAttr } from "../skin.js";

const BankerRegistration = lazy(() => import("./BankerRegistration.jsx"));

// Screen 1 of the Banking Partner design (BANKING_PARTNER=on): three types with the design's labels (decision 11).
// Without it, the two options and their wording stay exactly as before.
const KINDS_TWO = [["customer", "A customer", "Looking for a loan for myself"],
                   ["partner", "A 9paisa partner", "DSA / channel partner handling customers' loans"]];
const KINDS_THREE = [["customer", "Individual User", "Looking for a loan for myself"],
                     ["partner", "Channel Partner", "DSA / connector handling customers' loans"],
                     ["banker", "Banking Partner", "Bank or NBFC employee: share your products and policies"]];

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
  const [kind, setKind] = useState("");                 // "partner" | "customer", chosen at sign-up
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [bankerOn, setBankerOn] = useState(false);       // BANKING_PARTNER=on: screen 1 offers Banking Partner
  const [banker, setBanker] = useState(null);            // the wizard is open: { credential }
  const [skin, setSkin] = useState(false);               // DESIGN_SKIN=on: the sign-in page has the new look

  useEffect(() => {
    api.authConfig().then((c) => {
      setAllowRegister(c.allow_registration); setGoogleId(c.google_client_id || null);
      setTypesOn(!!c.account_types); setBankerOn(!!c.banking_partner);
      if (c.design_skin) { loadSkinFonts(); setSkin(true); }
      // a registration this browser started carries on after a reload (the draft is on the server)
      if (c.banking_partner) api.bankerApplication().then(() => setBanker({ credential: null })).catch(() => {});
    }).catch(() => {});
  }, []);

  // A Google sign-in that would make a new account before a type was chosen (the Google button on "Welcome back",
  // or on "Create your account" before picking): its token is kept here, the picker shows, and choosing a type
  // finishes the sign-in with the same token (Google's tokens last about an hour).
  const [pendingGoogle, setPendingGoogle] = useState(null);

  const register = mode === "register";
  const askKind = typesOn && (register || !!pendingGoogle);
  const needKind = () => { if (askKind && !kind) { setError("Choose whether you are a customer or a 9paisa partner."); return true; } return false; };

  async function google(credential, chosen = kind) {
    setError("");
    if (chosen === "banker") { setBanker({ credential }); setPendingGoogle(null); return; }   // screens 2-6 follow
    if (typesOn && register && !chosen) {             // sign-up: the type first, then the account
      setPendingGoogle(credential);
      setError("Choose whether you are a customer or a 9paisa partner to finish signing up with Google.");
      return;
    }
    setBusy(true);
    try {
      onAuthed((await api.googleLogin(credential, typesOn && chosen ? chosen : undefined)).user);
      setPendingGoogle(null);
    } catch (err) {
      if (err.code === "account_type_needed") {        // a new Google account on "Welcome back"
        setPendingGoogle(credential);
        setError("This Google account is new here. Choose whether you are a customer or a 9paisa partner to create your account.");
      } else {
        setPendingGoogle(null);
        setError(err.message);
      }
    } finally { setBusy(false); }
  }

  function pickKind(id) {
    setKind(id);
    setError("");
    if (pendingGoogle) google(pendingGoogle, id);      // finish the Google sign-in that was waiting for the type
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
    if (register && form.password.length < 8) { setError("Use at least 8 characters for the password."); return; }
    setBusy(true);
    try {
      const r = register ? await api.register(form.email, form.name, form.password, askKind ? kind : undefined)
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
        {pendingGoogle ? (                                 // a Google sign-up waiting for its type: only the picker
          <>
            <p className="form-error" id="auth-error" role="alert">{busy ? "Please wait…" : error}</p>
            <p className="auth-switch">
              <button type="button" className="link" disabled={busy} onClick={() => switchMode(mode)}>Back</button>
            </p>
          </>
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
      <p className="auth-foot">{bankerOn ? "Loan guidance for customers, channel partners and banking partners." : typesOn ? "Loan guidance for customers and 9paisa partners." : "Indicative lender matching for 9paisa channel partners."} Each account's chats are private.</p>
    </main>
  );
}
