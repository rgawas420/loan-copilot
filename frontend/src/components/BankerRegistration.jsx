import { useCallback, useEffect, useRef, useState } from "react";
import { api, uploadSupportFile } from "../api.js";
import { t, useLanguage } from "../i18n.js";
import logo from "../assets/logo.png";
import BankerPolicyAnswers from "./BankerPolicyAnswers.jsx";

/** Banking Partner registration (BANKING_PARTNER_PROMPT.md stage 3): screens 2 to 7 of the design.
 *  The draft lives on the server (an httpOnly cookie holds its key), so a reload carries on where it stopped; every
 *  field is checked there and the messages come back from it. Screen 1 (the type) is the sign-up picker.
 *
 *  credential: a Google ID token from screen 1 (decision 2: sign in with Google, no password, the Google email
 *  needs no code). user: the signed-in account (a banker under review, or an admin trying it). */
const STEPS = ["", "", "Personal and login details", "Contact verification", "Bank and professional details",
               "Products and policy", "Review and submit"];
const LAST = 6;

const blankPro = { lender: "", lender_other: "", designation: "", designation_other: "", loan_category: "",
                   branch_pin: "", state: "", district: "", city: "", branch: "" };

function Field({ label, hint, children, id }) {
  return (
    <label className="field" htmlFor={id}>
      <span>{label}</span>
      {children}
      {hint && <small className="ba-hint">{hint}</small>}
    </label>
  );
}

export default function BankerRegistration({ credential = null, user = null, onExit, onSubmitted, onLogout }) {
  useLanguage();
  const [cfg, setCfg] = useState(null);
  const [app, setApp] = useState(null);
  const [step, setStep] = useState(2);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState("");
  const top = useRef(null);

  const take = useCallback((r, goTo) => {
    const a = r.application;
    setApp(a);
    if (goTo) setStep(goTo);
    return a;
  }, []);

  // Start, or carry on: a banker's own application, else this browser's draft, else a new one
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const c = await api.bankerConfig();
        if (!live) return;
        setCfg(c);
        let r = null;
        if (!credential) {
          try { r = await api.bankerApplication(); } catch (e) { if (e.status !== 404) throw e; }
        }
        if (!r) r = await api.bankerStart(credential);
        if (!live) return;
        const a = r.application;
        setApp(a);
        setStep(a.editable ? Math.min(Math.max(a.step || 2, 2), LAST) : 7);
      } catch (e) { if (live) setLoadError(e.message); }
    })();
    return () => { live = false; };
  }, [credential]);

  useEffect(() => { top.current?.focus(); setError(""); }, [step]);

  async function run(fn) {
    setError(""); setBusy(true);
    try { return await fn(); } catch (e) { setError(e.message); return null; } finally { setBusy(false); }
  }

  if (loadError) {
    return (
      <div className="ba-card">
        <p className="form-error" role="alert">{loadError}</p>
        {onExit && <button type="button" className="btn" onClick={onExit}>{t("Back")}</button>}
        {onLogout && <button type="button" className="btn" onClick={onLogout}>{t("Sign out")}</button>}
      </div>
    );
  }
  if (!app || !cfg) return <div className="ba-card" aria-busy="true"><p className="muted">{t("Please wait…")}</p></div>;

  const props = { app, cfg, busy, run, take, setStep, setError };
  return (
    <div className="ba-card">
      <header className="ba-head">
        <img src={logo} alt="9paisa" width="44" height="44" />
        <div>
          <h1 tabIndex={-1} ref={top}>{step === 7 ? t("Application status") : t("Banking Partner registration")}</h1>
          {step <= LAST && <p className="ba-step">{t("Step {n} of {total}", { n: step - 1, total: LAST - 1 })} · {t(STEPS[step])}</p>}
        </div>
      </header>
      {step <= LAST && (
        <ol className="ba-progress" aria-hidden="true">
          {[2, 3, 4, 5, 6].map((n) => <li key={n} className={n < step ? "done" : n === step ? "on" : ""} />)}
        </ol>
      )}
      {app.status === "changes_requested" && step <= LAST && app.reason && (
        <div className="ba-note warn" role="note"><b>{t("Changes requested")}:</b> {app.reason}</div>
      )}
      {step === 2 && <Contacts {...props} />}
      {step === 3 && <Verify {...props} />}
      {step === 4 && <Professional {...props} />}
      {step === 5 && <Products {...props} />}
      {step === 6 && <Review {...props} onSubmitted={onSubmitted} />}
      {step === 7 && <Status app={app} user={user} onEdit={() => setStep(2)} onLogout={onLogout} />}
      <p className="form-error" role="alert" id="ba-error">{error}</p>
      {step <= LAST && (
        <div className="ba-foot">
          {step > 2 ? <button type="button" className="link" disabled={busy} onClick={() => setStep(step - 1)}>{t("Back")}</button>
                    : onExit ? <button type="button" className="link" disabled={busy} onClick={onExit}>{t("Back")}</button> : <span />}
          {onLogout && <button type="button" className="link" onClick={onLogout}>{t("Sign out")}</button>}
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- screen 2 */
function Contacts({ app, busy, run, take }) {
  const [f, setF] = useState({ full_name: app.full_name || "", mobile: app.mobile || "",
                               personal_email: app.personal_email || "", work_email: app.work_email || "", password: "" });
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: k === "mobile" ? e.target.value.replace(/\D/g, "").slice(0, 10) : e.target.value }));
  const needPassword = !app.google && !app.has_account;
  async function next(e) {
    e.preventDefault();
    await run(async () => take(await api.bankerContacts({ ...f, password: f.password || null }), 3));
  }
  return (
    <form onSubmit={next} noValidate className="ba-form">
      <Field label={t("Full name")} id="ba-name">
        <input id="ba-name" autoComplete="name" maxLength={80} required value={f.full_name} onChange={set("full_name")} />
      </Field>
      <Field label={t("Mobile number")} id="ba-mobile">
        <div className="ba-prefix"><span aria-hidden="true">+91</span>
          <input id="ba-mobile" type="tel" inputMode="numeric" autoComplete="tel-national" required pattern="[6-9][0-9]{9}"
                 maxLength={10} value={f.mobile} onChange={set("mobile")} aria-label={t("10-digit mobile number")} />
        </div>
      </Field>
      <Field label={t("Personal email (your sign-in)")} id="ba-email"
             hint={app.has_account ? t("This is your sign-in and cannot be changed here.") : app.google ? t("Your Google email needs no code.") : null}>
        <input id="ba-email" type="email" autoComplete="email" autoCapitalize="none" spellCheck={false} maxLength={254}
               required readOnly={app.has_account} value={f.personal_email} onChange={set("personal_email")} />
      </Field>
      <Field label={t("Official work email (optional)")} id="ba-work" hint={t("Checked for format only. We never send to it.")}>
        <input id="ba-work" type="email" autoCapitalize="none" spellCheck={false} maxLength={254}
               value={f.work_email} onChange={set("work_email")} />
      </Field>
      {needPassword && (
        <Field label={t("Password")} id="ba-pw"
               hint={app.has_password ? t("A password is set. Leave this empty to keep it.") : t("At least 8 characters. You will sign in with your personal email and this password.")}>
          <input id="ba-pw" type="password" autoComplete="new-password" minLength={8} maxLength={200}
                 value={f.password} onChange={set("password")} />
        </Field>
      )}
      <button type="submit" className="btn btn-primary btn-cta btn-block" disabled={busy}>{busy ? t("Please wait…") : t("Continue")}</button>
    </form>
  );
}

/* ---------------------------------------------------------------- screen 3 */
function CodeBox({ channel, label, target, verified, cfg, run, take }) {
  const [sent, setSent] = useState(null);           // the last send's reply
  const [code, setCode] = useState("");
  const [wait, setWait] = useState(0);
  useEffect(() => {
    if (wait <= 0) return undefined;
    const id = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(id);
  }, [wait]);
  async function send() {
    const r = await run(() => api.bankerSendCode(channel));
    if (r) { setSent(r); setCode(""); setWait(30); }
  }
  async function check(e) {
    e.preventDefault();
    await run(async () => take(await api.bankerVerify(channel, code)));
  }
  const id = `ba-code-${channel}`;
  return (
    <section className={`ba-verify${verified ? " ok" : ""}`} aria-labelledby={`${id}-h`}>
      <h2 id={`${id}-h`}>{label}</h2>
      <p className="ba-target">{target}</p>
      {verified ? <p className="ba-ok" role="status">✓ {t("Verified")}</p> : (
        <form onSubmit={check} noValidate>
          {sent && (
            <p className="ba-hint" role="status">
              {t("A 6-digit code was sent. It is valid for {m} minutes.", { m: cfg.code_minutes || 10 })}
              {sent.dev_code && <> <b className="ba-dev">{t("Test mode: the code is {code}", { code: sent.dev_code })}</b></>}
            </p>
          )}
          {sent && (
            <div className="ba-code-row">
              <input id={id} inputMode="numeric" autoComplete="one-time-code" maxLength={6} pattern="[0-9]{6}"
                     aria-label={t("6-digit code for {what}", { what: label })} value={code}
                     onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} />
              <button type="submit" className="btn btn-primary" disabled={code.length !== 6}>{t("Verify")}</button>
            </div>
          )}
          <button type="button" className="btn" disabled={wait > 0} onClick={send}>
            {sent ? (wait > 0 ? t("Send again in {s}s", { s: wait }) : t("Send again")) : t("Send code")}
          </button>
        </form>
      )}
    </section>
  );
}

function Verify({ app, cfg, busy, run, take, setStep }) {
  const ready = cfg.notify || {};
  const both = app.mobile_verified && app.email_verified;
  return (
    <div className="ba-form">
      {ready.test_mode && <p className="ba-note">{t("Test mode: no real SMS or email is sent; the code shows on this screen.")}</p>}
      {(!ready.sms && !app.mobile_verified) && <p className="ba-note warn">{t("SMS sending is not set up yet. Try again later.")}</p>}
      <CodeBox channel="sms" label={t("Mobile number")} target={`+91 ${app.mobile || ""}`} verified={app.mobile_verified}
               cfg={cfg} run={run} take={take} />
      <CodeBox channel="email" label={t("Personal email")} target={app.personal_email || ""} verified={app.email_verified}
               cfg={cfg} run={run} take={take} />
      <p className="ba-hint">
        <button type="button" className="link" onClick={() => setStep(2)}>{t("Change mobile or email")}</button>
        {" "}{t("(a changed contact needs a new code)")}
      </p>
      <button type="button" className="btn btn-primary btn-cta btn-block" disabled={busy || !both} onClick={() => setStep(4)}>
        {t("Continue")}
      </button>
    </div>
  );
}

/* ---------------------------------------------------------------- screen 4 */
function Professional({ app, cfg, busy, run, take }) {
  const o = cfg.options;
  const [f, setF] = useState(() => {
    const v = { ...blankPro };
    Object.keys(v).forEach((k) => { if (app[k]) v[k] = app[k]; });
    return v;
  });
  const [pinNote, setPinNote] = useState("");
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  async function pin(e) {
    const v = e.target.value.replace(/\D/g, "").slice(0, 6);
    setF((x) => ({ ...x, branch_pin: v }));
    setPinNote("");
    if (v.length !== 6) return;
    try {
      const p = await api.bankerPin(v);
      if (!p.found) { setPinNote(t("PIN code not found: fill in the place below.")); return; }
      setF((x) => ({ ...x, city: p.city || x.city, district: p.district || x.district, state: p.state || x.state }));
      setPinNote(t("Filled from the PIN code. Correct it if needed."));
    } catch { setPinNote(""); }
  }
  async function next(e) {
    e.preventDefault();
    await run(async () => take(await api.bankerProfessional(f), 5));
  }
  return (
    <form onSubmit={next} noValidate className="ba-form">
      <Field label={t("Bank or NBFC")} id="ba-lender">
        <select id="ba-lender" required value={f.lender} onChange={set("lender")}>
          <option value="">{t("Choose…")}</option>
          {o.lenders.map((l) => <option key={l} value={l}>{l}</option>)}
          <option value="Other">{t("Other (type the name)")}</option>
        </select>
      </Field>
      {f.lender === "Other" && (
        <Field label={t("Name of your bank or NBFC")} id="ba-lender-other">
          <input id="ba-lender-other" maxLength={120} value={f.lender_other} onChange={set("lender_other")} />
        </Field>
      )}
      <Field label={t("Designation")} id="ba-desig">
        <select id="ba-desig" required value={f.designation} onChange={set("designation")}>
          <option value="">{t("Choose…")}</option>
          {o.designations.map((d) => <option key={d} value={d}>{t(d)}</option>)}
        </select>
      </Field>
      {f.designation === "Other" && (
        <Field label={t("Your designation")} id="ba-desig-other">
          <input id="ba-desig-other" maxLength={120} value={f.designation_other} onChange={set("designation_other")} />
        </Field>
      )}
      <Field label={t("Loan category / department")} id="ba-cat">
        <select id="ba-cat" required value={f.loan_category} onChange={set("loan_category")}>
          <option value="">{t("Choose…")}</option>
          {o.products.map((p) => <option key={p} value={p}>{t(p)}</option>)}
        </select>
      </Field>
      <Field label={t("Branch PIN code")} id="ba-pin" hint={pinNote || t("Fills the city, district and state.")}>
        <input id="ba-pin" inputMode="numeric" maxLength={6} value={f.branch_pin} onChange={pin} autoComplete="postal-code" />
      </Field>
      <Field label={t("Working state")} id="ba-state">
        <select id="ba-state" required value={f.state} onChange={set("state")}>
          <option value="">{t("Choose…")}</option>
          {o.states.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </Field>
      <div className="ba-two">
        <Field label={t("District")} id="ba-district">
          <input id="ba-district" maxLength={80} value={f.district} onChange={set("district")} />
        </Field>
        <Field label={t("City")} id="ba-city">
          <input id="ba-city" maxLength={80} required value={f.city} onChange={set("city")} />
        </Field>
      </div>
      <Field label={t("Branch or office")} id="ba-branch">
        <input id="ba-branch" maxLength={160} required value={f.branch} onChange={set("branch")} />
      </Field>
      <button type="submit" className="btn btn-primary btn-cta btn-block" disabled={busy}>{busy ? t("Please wait…") : t("Continue")}</button>
    </form>
  );
}

/* ---------------------------------------------------------------- screen 5 */
function Products({ app, cfg, busy, run, take, setError }) {
  const all = cfg.options.products;
  const first = all.slice(0, 8).concat(all.includes("Other") ? ["Other"] : []);
  const [more, setMore] = useState(() => (app.products || []).some((p) => !first.includes(p)));
  const [picked, setPicked] = useState(app.products || []);
  const [benefits, setBenefits] = useState(app.benefits || "");
  const [answers, setAnswers] = useState(app.policy_answers || {});
  const [upload, setUpload] = useState(null);         // { name, progress, abort }
  const fileInput = useRef(null);
  const shown = more ? all : first;
  const toggle = (p) => setPicked((x) => (x.includes(p) ? x.filter((y) => y !== p) : [...x, p]));
  const types = cfg.options.upload_types.map((x) => `.${x}`).join(",");
  const questions = (cfg.options.policy_questions || []).filter(({ products }) =>
    !products.length || products.some((product) => picked.includes(product)));
  const commonQuestions = questions.filter(({ products }) => !products.length);
  const productQuestions = questions.filter(({ products }) => products.length);

  function changeAnswer(id, field, value) {
    setAnswers((previous) => ({ ...previous, [id]: { ...previous[id], [field]: value } }));
  }

  function questionFields({ id, label }) {
    return (
      <fieldset key={id} className="ba-policy-question">
        <legend>{id}. {t(label)}</legend>
        <div className="ba-policy-fields">
          {[["response", "Banker’s response"], ["exceptions", "Conditions or exceptions"]].map(([field, name]) => (
            <label className="field" key={field}>
              <span>{t(name)}</span>
              <textarea rows={3} maxLength={cfg.options.policy_answer_max_length} value={answers[id]?.[field] || ""}
                        onChange={(event) => changeAnswer(id, field, event.target.value)} />
            </label>
          ))}
        </div>
      </fieldset>
    );
  }

  function choose(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > cfg.options.max_upload_mb * 1024 * 1024) {
      setError(t("{name}: larger than {mb} MB.", { name: file.name, mb: cfg.options.max_upload_mb }));
      return;
    }
    setError("");
    const u = uploadSupportFile(api.bankerFileUrl, file, (p) => setUpload((x) => (x ? { ...x, progress: p } : x)));
    setUpload({ name: file.name, progress: 0, abort: u.abort });
    u.promise.then((r) => take(r)).catch((err) => { if (err.name !== "AbortError") setError(err.message); })
      .finally(() => setUpload(null));
  }
  async function next(e) {
    e.preventDefault();
    const applicableAnswers = Object.fromEntries(questions.filter(({ id }) => answers[id])
      .map(({ id }) => [id, answers[id]]));
    await run(async () => take(await api.bankerProducts(picked, benefits, applicableAnswers), 6));
  }
  return (
    <form onSubmit={next} noValidate className="ba-form">
      <fieldset className="ba-chips">
        <legend>{t("Products you handle")}</legend>
        {shown.map((p) => (
          <button type="button" key={p} className={`chip${picked.includes(p) ? " on" : ""}`} aria-pressed={picked.includes(p)}
                  onClick={() => toggle(p)}>{t(p)}</button>
        ))}
        {!more && all.length > first.length && (
          <button type="button" className="chip more" onClick={() => setMore(true)}>{t("+ More")}</button>
        )}
      </fieldset>
      <div className="field">
        <span id="ba-file-l">{t("Latest policy")}</span>
        {upload ? (
          <div className="ba-file" aria-live="polite">
            <span className="ba-file-name">{upload.name}</span>
            <progress max="1" value={upload.progress} aria-labelledby="ba-file-l" />
            <button type="button" className="link" onClick={() => upload.abort()}>{t("Cancel")}</button>
          </div>
        ) : app.file_name ? (
          <div className="ba-file">
            <a className="ba-file-name" href={api.bankerFileUrl} target="_blank" rel="noreferrer">{app.file_name}</a>
            <small>{Math.max(1, Math.round((app.file_size || 0) / 1024))} KB</small>
            <button type="button" className="link" disabled={busy}
                    onClick={() => run(async () => take(await api.bankerRemoveFile()))}>{t("Remove")}</button>
          </div>
        ) : (
          <button type="button" className="btn ba-drop" onClick={() => fileInput.current?.click()} aria-describedby="ba-file-h">
            {t("Choose a file")}
          </button>
        )}
        <small className="ba-hint" id="ba-file-h">{t("PDF, Excel or Word, up to {mb} MB.", { mb: cfg.options.max_upload_mb })}</small>
        <input ref={fileInput} type="file" accept={types} hidden onChange={choose} />
      </div>
      <Field label={t("Key benefits and eligibility")} id="ba-benefits"
             hint={t("Seen only by the 9paisa team. Nothing reaches customers until the team checks it.")}>
        <textarea id="ba-benefits" rows={5} maxLength={3000} value={benefits} onChange={(e) => setBenefits(e.target.value)} />
      </Field>
      {questions.length > 0 && (
        <details className="ba-review ba-policy-review">
          <summary>{t("Credit policy questionnaire")} <span className="muted">{t("Optional")}</span></summary>
          <p className="ba-hint">{t("Answer the common questions once. Add product details for the loans you handle.")}</p>
          <h2>{t("Common questions")}</h2>
          {commonQuestions.map(questionFields)}
          {productQuestions.length > 0 && (
            <>
              <h2>{t("Questions for selected products")}</h2>
              {productQuestions.map(questionFields)}
            </>
          )}
        </details>
      )}
      <button type="submit" className="btn btn-primary btn-cta btn-block" disabled={busy || !!upload || !app.file_name || !picked.length}>
        {busy ? t("Please wait…") : t("Continue")}
      </button>
    </form>
  );
}

/* ---------------------------------------------------------------- screen 6 */
function Review({ app, busy, run, take, setStep, onSubmitted }) {
  const [ok, setOk] = useState(false);                 // the authorisation starts unticked
  const other = (v, o) => (v === "Other" && o ? `${o} (${t("Other")})` : v);
  const sections = [
    [2, t("Personal and login details"), [[t("Full name"), app.full_name], [t("Mobile number"), `+91 ${app.mobile || ""}`],
      [t("Personal email"), app.personal_email], [t("Official work email"), app.work_email || "—"],
      [t("Sign in with"), app.google ? "Google" : t("Password")]]],
    [3, t("Contact verification"), [[t("Mobile number"), app.mobile_verified ? t("Verified") : t("Not verified")],
      [t("Personal email"), app.email_verified ? t("Verified") : t("Not verified")]]],
    [4, t("Bank and professional details"), [[t("Bank or NBFC"), other(app.lender, app.lender_other)],
      [t("Designation"), other(app.designation, app.designation_other)], [t("Loan category / department"), app.loan_category],
      [t("Branch or office"), [app.branch, app.city, app.district, app.state, app.branch_pin].filter(Boolean).join(", ")]]],
    [5, t("Products and policy"), [[t("Products"), (app.products || []).join(", ")], [t("Latest policy"), app.file_name],
      [t("Key benefits and eligibility"), app.benefits || "—"]]],
  ];
  const missing = Object.keys(app.missing || {}).length > 0;
  async function submit(e) {
    e.preventDefault();
    const r = await run(() => api.bankerSubmit(ok));
    if (r) { take(r, 7); onSubmitted?.(r.application); }
  }
  return (
    <form onSubmit={submit} noValidate className="ba-form">
      {sections.map(([n, title, rows]) => (
        <section className="ba-review" key={n} aria-labelledby={`ba-rev-${n}`}>
          <div className="ba-review-head">
            <h2 id={`ba-rev-${n}`}>{title}</h2>
            <button type="button" className="link" onClick={() => setStep(n)} aria-label={t("Edit {what}", { what: title })}>{t("Edit")}</button>
          </div>
          <dl>{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "—"}</dd></div>)}</dl>
        </section>
      ))}
      <BankerPolicyAnswers answers={app.answered_policy_questions} />
      <label className="ba-consent">
        <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />
        <span>{t("I am authorised to share these details and this policy with 9paisa.")}</span>
      </label>
      {missing && <p className="ba-note warn">{t("Some steps are not complete yet. Use Edit to finish them.")}</p>}
      <button type="submit" className="btn btn-primary btn-cta btn-block" disabled={busy || !ok || missing}>
        {busy ? t("Please wait…") : app.status === "changes_requested" ? t("Submit again") : t("Submit")}
      </button>
    </form>
  );
}

/* ---------------------------------------------------------------- screen 7 */
function Status({ app, user, onEdit, onLogout }) {
  const s = app.status;
  const text = {
    pending: t("Thank you. The 9paisa team is checking your details. You will be told by email and SMS once your account is approved."),
    changes_requested: t("The 9paisa team asked for changes. Edit your application and submit it again."),
    approved: t("Your account is approved."),
    rejected: t("Your application was not approved."),
    draft: t("Your application is not submitted yet."),
  }[s];
  return (
    <div className="ba-status">
      <div className={`ba-badge ${s}`} role="status">
        {s === "pending" ? `${t("Application submitted")} · ${t("Under review")}` : t(app.status_label)}
      </div>
      <p>{text}</p>
      {app.reason && (s === "changes_requested" || s === "rejected") && (
        <p className="ba-note warn"><b>{t("Reason")}:</b> {app.reason}</p>
      )}
      <dl className="ba-review">
        <div><dt>{t("Name")}</dt><dd>{app.full_name}</dd></div>
        <div><dt>{t("Bank or NBFC")}</dt><dd>{app.lender === "Other" ? app.lender_other : app.lender}</dd></div>
        {app.submitted_at && <div><dt>{t("Submitted")}</dt><dd>{new Date(app.submitted_at).toLocaleString()}</dd></div>}
        {user && <div><dt>{t("Sign-in")}</dt><dd>{user.email}</dd></div>}
      </dl>
      {s === "changes_requested" && <button type="button" className="btn btn-primary btn-cta btn-block" onClick={onEdit}>{t("Edit application")}</button>}
      {onLogout && <button type="button" className="btn btn-block" onClick={onLogout}>{t("Sign out")}</button>}
    </div>
  );
}
