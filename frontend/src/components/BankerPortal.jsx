import { useCallback, useEffect, useRef, useState } from "react";
import { api, uploadSupportFile } from "../api.js";
import { t, useLanguage } from "../i18n.js";
import Icon from "./Icon.jsx";
import { shortDate } from "./Usage.jsx";

/** The Banking Partner portal (BANKING_PARTNER_PROMPT.md stage 5): an approved banker's home page.
 *  Their profile, the policy in force, a newer policy sent for review, and the history of what they sent. Nothing
 *  they send reaches the Knowledge Base or customers until an admin approves it and then adds it (two clicks). */
const TAG = { pending: "info", approved: "ok", rejected: "off", withdrawn: "" };
const kb = (n) => `${Math.max(1, Math.round((n || 0) / 1024))} KB`;

function Profile({ app, onSaved }) {
  const [edit, setEdit] = useState(false);
  const [name, setName] = useState(app.full_name || "");
  const [work, setWork] = useState(app.work_email || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(e) {
    e.preventDefault();
    setBusy(true); setError("");
    try { onSaved(await api.bankerProfile(name, work), t("Profile saved.")); setEdit(false); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  return (
    <section className="panel dash-panel" aria-labelledby="bp-profile">
      <div className="panel-head"><h2 id="bp-profile"><Icon name="users" size={18} />{t("Your profile")}</h2>
        {!edit && <button className="link small" onClick={() => { setName(app.full_name || ""); setWork(app.work_email || ""); setEdit(true); }}>{t("Edit")}</button>}</div>
      {edit ? (
        <form className="ba-form" onSubmit={save} noValidate>
          <label className="field" htmlFor="bp-name"><span>{t("Full name")}</span>
            <input id="bp-name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>
          <label className="field" htmlFor="bp-work"><span>{t("Official work email")}</span>
            <input id="bp-work" type="email" value={work} maxLength={120} onChange={(e) => setWork(e.target.value)} />
            <small className="ba-hint">{t("Optional.")}</small></label>
          {error && <p className="err" role="alert">{error}</p>}
          <div className="bp-actions">
            <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? t("Please wait…") : t("Save")}</button>
            <button type="button" className="btn" onClick={() => { setEdit(false); setError(""); }}>{t("Cancel")}</button>
          </div>
        </form>
      ) : (
        <dl className="ba-dl">
          <div><dt>{t("Full name")}</dt><dd>{app.full_name}</dd></div>
          <div><dt>{t("Mobile number")}</dt><dd>+91 {app.mobile}</dd></div>
          <div><dt>{t("Personal email")}</dt><dd>{app.personal_email} <small className="muted">({t("your sign-in; cannot be changed")})</small></dd></div>
          <div><dt>{t("Official work email")}</dt><dd>{app.work_email || "—"}</dd></div>
          <div><dt>{t("Bank or NBFC")}</dt><dd>{app.lender === "Other" ? app.lender_other : app.lender}</dd></div>
          <div><dt>{t("Designation")}</dt><dd>{app.designation === "Other" ? app.designation_other : app.designation}</dd></div>
          <div><dt>{t("Branch or office")}</dt><dd>{[app.branch, app.city, app.district, app.state, app.branch_pin].filter(Boolean).join(", ")}</dd></div>
        </dl>
      )}
      {!edit && <MobileChange app={app} onSaved={onSaved} />}
    </section>
  );
}

function MobileChange({ app, onSaved }) {
  const [open, setOpen] = useState(false);
  const [mobile, setMobile] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (fn) => { setBusy(true); setError(""); try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(false); } };
  const reset = () => { setOpen(false); setMobile(""); setCode(""); setSent(null); setError(""); };
  if (!open) return <button className="link small bp-mobile-link" onClick={() => setOpen(true)}>{t("Change mobile number")}</button>;
  return (
    <form className="ba-form bp-mobile" noValidate onSubmit={(e) => {
      e.preventDefault();
      if (!sent) run(async () => setSent(await api.bankerMobileCode(mobile)));
      else run(async () => { onSaved(await api.bankerMobileVerify(mobile, code), t("Mobile number changed.")); reset(); });
    }}>
      <label className="field" htmlFor="bp-mobile"><span>{t("New mobile number")}</span>
        <div className="ba-prefix"><span aria-hidden="true">+91</span>
          <input id="bp-mobile" inputMode="numeric" maxLength={10} value={mobile} disabled={!!sent} autoComplete="tel-national"
                 onChange={(e) => setMobile(e.target.value.replace(/\D/g, ""))} /></div>
        <small className="ba-hint">{t("Your number changes only after you type the code sent to the new number.")}</small></label>
      {sent && (
        <>
          <p className="ba-hint" role="status">{t("A 6-digit code was sent. It is valid for {m} minutes.", { m: Math.round((sent.expires_in || 600) / 60) })}
            {sent.dev_code && <> <b className="ba-dev">{t("Test mode: the code is {code}", { code: sent.dev_code })}</b></>}</p>
          <label className="field" htmlFor="bp-code"><span>{t("Code")}</span>
            <input id="bp-code" inputMode="numeric" maxLength={6} value={code} autoComplete="one-time-code"
                   onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} /></label>
        </>
      )}
      {error && <p className="err" role="alert">{error}</p>}
      <div className="bp-actions">
        <button type="submit" className="btn btn-primary" disabled={busy || (!sent ? mobile.length !== 10 : code.length !== 6)}>
          {busy ? t("Please wait…") : sent ? t("Verify") : t("Send code")}</button>
        <button type="button" className="btn" onClick={reset}>{t("Cancel")}</button>
      </div>
    </form>
  );
}

function CurrentPolicy({ policy }) {
  const url = policy.source === "update" ? api.bankerPolicyFileUrl(policy.update_id) : api.bankerPortalFileUrl;
  return (
    <section className="panel dash-panel" aria-labelledby="bp-policy">
      <div className="panel-head"><h2 id="bp-policy"><Icon name="file" size={18} />{t("Policy in force")}</h2>
        {policy.since && <span className="muted small">{t("since {d}", { d: shortDate(policy.since) })}</span>}</div>
      <div className="bp-chips">{(policy.products || []).map((p) => <span key={p} className="chip on">{t(p)}</span>)}</div>
      {policy.file_name && (
        <div className="ba-file">
          <a className="ba-file-name" href={url} target="_blank" rel="noreferrer">{policy.file_name}</a>
          <small>{kb(policy.file_size)}</small>
        </div>
      )}
      {policy.benefits && <p className="bp-benefits">{policy.benefits}</p>}
    </section>
  );
}

function SendPolicy({ options, policy, pending, onSent }) {
  const all = options.products;
  const first = all.slice(0, 8).concat(all.includes("Other") ? ["Other"] : []);
  const [open, setOpen] = useState(false);
  const [more, setMore] = useState(() => (policy.products || []).some((p) => !first.includes(p)));
  const [picked, setPicked] = useState(policy.products || []);
  const [benefits, setBenefits] = useState(policy.benefits || "");
  const [file, setFile] = useState(null);
  const [upload, setUpload] = useState(null);         // { progress, abort } while sending
  const [error, setError] = useState("");
  const fileInput = useRef(null);
  const types = options.upload_types.map((x) => `.${x}`).join(",");
  const toggle = (p) => setPicked((x) => (x.includes(p) ? x.filter((y) => y !== p) : [...x, p]));

  function choose(e) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > options.max_upload_mb * 1024 * 1024) {
      setError(t("{name}: larger than {mb} MB.", { name: f.name, mb: options.max_upload_mb }));
      return;
    }
    setError(""); setFile(f);
  }
  function send(e) {
    e.preventDefault();
    setError("");
    const u = uploadSupportFile(api.bankerPolicyPath, file, (p) => setUpload((x) => (x ? { ...x, progress: p } : x)),
                                { products: JSON.stringify(picked), benefits });
    setUpload({ progress: 0, abort: u.abort });
    u.promise.then((r) => { setOpen(false); setFile(null); onSent(r, t("Sent. The 9paisa team will check it.")); })
      .catch((err) => { if (err.name !== "AbortError") setError(err.message); })
      .finally(() => setUpload(null));
  }
  if (!open) {
    return (
      <section className="panel dash-panel" aria-labelledby="bp-send">
        <div className="panel-head"><h2 id="bp-send"><Icon name="plus" size={18} />{t("Send a newer policy")}</h2></div>
        <p className="muted small">{pending
          ? t("You have a policy waiting for review. Sending another replaces it.")
          : t("When your bank changes its policy or products, send the new one here. The 9paisa team checks it first.")}</p>
        <button className="btn btn-primary btn-cta" onClick={() => setOpen(true)}>{t("Send a newer policy")}</button>
      </section>
    );
  }
  return (
    <section className="panel dash-panel" aria-labelledby="bp-send">
      <div className="panel-head"><h2 id="bp-send"><Icon name="plus" size={18} />{t("Send a newer policy")}</h2></div>
      {pending && <p className="ba-note warn">{t("You have a policy waiting for review. Sending another replaces it.")}</p>}
      <form className="ba-form" onSubmit={send} noValidate>
        <fieldset className="ba-chips">
          <legend>{t("Products you handle")}</legend>
          {(more ? all : first).map((p) => (
            <button type="button" key={p} className={`chip${picked.includes(p) ? " on" : ""}`} aria-pressed={picked.includes(p)}
                    onClick={() => toggle(p)}>{t(p)}</button>
          ))}
          {!more && all.length > first.length && <button type="button" className="chip more" onClick={() => setMore(true)}>{t("+ More")}</button>}
        </fieldset>
        <div className="field">
          <span id="bp-file-l">{t("Latest policy")}</span>
          {file ? (
            <div className="ba-file" aria-live="polite">
              <span className="ba-file-name">{file.name}</span>
              {upload ? <>
                <progress max="1" value={upload.progress} aria-labelledby="bp-file-l" />
                <button type="button" className="link" onClick={() => upload.abort()}>{t("Cancel")}</button>
              </> : <button type="button" className="link" onClick={() => setFile(null)}>{t("Remove")}</button>}
            </div>
          ) : (
            <button type="button" className="btn ba-drop" onClick={() => fileInput.current?.click()} aria-describedby="bp-file-h">
              {t("Choose a file")}</button>
          )}
          <small className="ba-hint" id="bp-file-h">{t("PDF, Excel or Word, up to {mb} MB.", { mb: options.max_upload_mb })}</small>
          <input ref={fileInput} type="file" accept={types} hidden onChange={choose} />
        </div>
        <label className="field" htmlFor="bp-benefits"><span>{t("Key benefits and eligibility")}</span>
          <textarea id="bp-benefits" rows={5} maxLength={3000} value={benefits} onChange={(e) => setBenefits(e.target.value)} />
          <small className="ba-hint">{t("Seen only by the 9paisa team. Nothing reaches customers until the team checks it.")}</small></label>
        {error && <p className="err" role="alert">{error}</p>}
        <div className="bp-actions">
          <button type="submit" className="btn btn-primary" disabled={!!upload || !file || !picked.length}>
            {upload ? t("Sending…") : t("Send for review")}</button>
          <button type="button" className="btn" disabled={!!upload} onClick={() => { setOpen(false); setFile(null); setError(""); }}>{t("Cancel")}</button>
        </div>
      </form>
    </section>
  );
}

function History({ updates, onWithdraw, busy }) {
  return (
    <section className="panel dash-panel" aria-labelledby="bp-history">
      <div className="panel-head"><h2 id="bp-history"><Icon name="archive" size={18} />{t("Policies you sent")}</h2></div>
      {!updates.length ? <p className="muted small">{t("Nothing sent since your approval.")}</p> : (
        <ul className="bp-history">
          {updates.map((u) => (
            <li key={u.id}>
              <div className="bp-history-head">
                {u.status === "withdrawn" ? <span className="muted">{u.file_name}</span>   /* its file is deleted */
                  : <a href={api.bankerPolicyFileUrl(u.id)} target="_blank" rel="noreferrer">{u.file_name}</a>}
                <span className={`tag ${TAG[u.status] || ""}`}>{t(u.status_label)}</span>
              </div>
              <small className="muted">{shortDate(u.created)} · {(u.products || []).map((p) => t(p)).join(", ")}</small>
              {u.status === "rejected" && u.reason && <p className="bp-reason"><b>{t("Reason")}:</b> {u.reason}</p>}
              {u.status === "pending" && (
                <button className="link small" disabled={busy} onClick={() => onWithdraw(u.id)}>{t("Withdraw")}</button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function BankerPortal({ user, sidebarOpen, onOpenSidebar, go, hasTools }) {
  useLanguage();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.bankerPortal().then((r) => { setData(r); setError(""); }).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const saved = (r, msg) => { setData((d) => ({ ...d, application: r.application })); setNotice(msg); };
  const sent = (_r, msg) => { setNotice(msg); load(); };
  async function withdraw(id) {
    if (!window.confirm(t("Withdraw this policy? The 9paisa team will not review it."))) return;
    setBusy(true);
    try { await api.bankerPolicyWithdraw(id); setNotice(t("Withdrawn.")); await load(); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  const first = ((data?.application?.full_name || user.name || "").split(" ")[0]);
  const pending = data?.updates?.some((u) => u.status === "pending");
  return (
    <div className="chat-main admin-main">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label={t("Open sidebar")} onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">{t("Home")}</h1>
      </header>
      <div className="admin-scroll">
        <div className="admin-wrap dash">
          <section className="dash-hello">
            <h2>{first ? `${t("Hello")}, ${first}` : t("Hello")}</h2>
            <p className="muted">{t("Your Banking Partner account: keep your products and policy up to date for the 9paisa team.")}</p>
          </section>
          {notice && <p className="ba-note" role="status">{notice}</p>}
          {error && <p className="err" role="alert">{error}</p>}
          {!data ? (!error && <p className="muted" role="status">{t("Please wait…")}</p>) : (
            <>
              <div className="dash-grid">
                <CurrentPolicy policy={data.policy} />
                <SendPolicy key={data.updates.length} options={data.options} policy={data.policy} pending={pending} onSent={sent} />
              </div>
              <div className="dash-grid">
                <History updates={data.updates} onWithdraw={withdraw} busy={busy} />
                <Profile app={data.application} onSaved={saved} />
              </div>
            </>
          )}
          <div className="dash-actions">
            <button type="button" className="dash-action" onClick={() => go("#/support")}>
              <span className="dash-action-icon" aria-hidden="true"><Icon name="chat" size={20} /></span>
              <span><b>{t("Help & Support")}</b><small>{t("Write to the 9paisa team")}</small></span>
            </button>
            {hasTools && (
              <button type="button" className="dash-action" onClick={() => go("#/tools")}>
                <span className="dash-action-icon" aria-hidden="true"><Icon name="calc" size={20} /></span>
                <span><b>{t("Tools")}</b><small>{t("EMI, FOIR, LTV and DSCR calculators")}</small></span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
