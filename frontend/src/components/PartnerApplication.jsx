import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { t, useLanguage } from "../i18n.js";
import Icon from "./Icon.jsx";
import SignUpDetails, { cleanMobile, MOBILE_RE, PIN_RE } from "./SignUpDetails.jsx";

// A Channel Partner applicant's Home (CHANNEL_PARTNER_APPROVAL_PROMPT.md stage 4): the status of their application,
// what happens next, the 9paisa team's message or reason, their details (editable while waiting or when changes
// were asked), and sending it again. Partner features open only when an admin approves (the server decides; this
// page only shows it). mode="apply": a General User applying to be a Channel Partner (decision D8).

const when = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" }) : "");
const NEXT = {
  pending: "The 9paisa team is checking your details. This usually takes one or two working days. We will email you when your account is approved; partner features open then.",
  changes_requested: "The 9paisa team needs a few changes before approving. Update your details below and send them again.",
  rejected: "Your application was not approved. You can ask the 9paisa team about it through Help & Support.",
};
const TONE = { pending: "warn", changes_requested: "warn", rejected: "off", approved: "ok" };

function detailsForm(app) {
  const d = app?.details || {};
  return { mobile: app?.mobile || "", pin: d.pin || "", city: d.city || "", district: d.district || "", state: d.state || "",
           firm_name: d.firm_name || "", referred_by: d.referred_by || "" };
}

function Details({ app, apply, busy, onSave, error, setError }) {
  const [form, setForm] = useState(() => detailsForm(app));
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const needMobile = !app?.mobile;
  function submit(e) {
    e.preventDefault();
    setError("");
    if (needMobile && !MOBILE_RE.test(cleanMobile(form.mobile))) { setError(t("Enter your 10-digit mobile number.")); return; }
    if (!PIN_RE.test(form.pin)) { setError(t("Enter your 6-digit PIN code.")); return; }
    const body = { ...form, mobile: needMobile ? cleanMobile(form.mobile) : undefined };
    Object.keys(body).forEach((k) => { if (typeof body[k] === "string") body[k] = body[k].trim(); if (body[k] === "") delete body[k]; });
    onSave(body);
  }
  const invalid = error ? { "aria-invalid": true, "aria-describedby": "cp-error" } : {};
  return (
    <form onSubmit={submit} noValidate className="cp-form">
      {needMobile && <SignUpDetails form={form} set={set} setForm={setForm} applicant invalid={invalid} idPrefix="cp" part="mobile" tr={t} />}
      <SignUpDetails form={form} set={set} setForm={setForm} applicant invalid={invalid} idPrefix="cp" part="partner" tr={t} />
      <p className="form-error" id="cp-error" role="alert">{error}</p>
      <button type="submit" className="btn btn-primary btn-cta" disabled={busy}>
        {busy ? t("Please wait…") : apply ? t("Apply to be a Channel Partner") : t("Save details")}
      </button>
    </form>
  );
}

export default function PartnerApplication({ user, mode = "status", sidebarOpen, onOpenSidebar, onChanged, go }) {
  useLanguage();
  const apply = mode === "apply";
  const [app, setApp] = useState(null);
  const [error, setError] = useState("");
  const [formError, setFormError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const load = useCallback(() => (apply ? Promise.resolve(setApp({ mobile: user.mobile, details: {} }))
    : api.partnerApplication().then((a) => { setApp(a); setError(""); }).catch((e) => setError(e.message))), [apply, user.mobile]);
  useEffect(() => { load(); }, [load]);

  async function run(fn, done) {
    setBusy(true); setFormError(""); setNotice("");
    try { const a = await fn(); setApp(a); setEditing(false); setNotice(done); onChanged?.(); }
    catch (e) { setFormError(e.message); }
    finally { setBusy(false); }
  }
  const save = (body) => run(() => (apply ? api.partnerApply(body) : api.partnerUpdate(body)),
                             apply ? t("Application sent. The 9paisa team will check it.") : t("Details saved."));
  const resubmit = () => run(() => api.partnerResubmit(), t("Sent again. The 9paisa team will check it."));

  const first = (user.name || "").split(" ")[0];
  return (
    <div className="chat-main admin-main">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label={t("Open sidebar")} onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">{apply ? t("Become a Channel Partner") : t("Home")}</h1>
      </header>
      <div className="admin-scroll">
        <div className="admin-wrap dash cp-page">
          <section className="dash-hello">
            <h2>{first ? `${t("Hello")}, ${first}` : t("Hello")}</h2>
            <p className="muted">{apply
              ? t("Handle your customers' loans with 9paisa. Tell us where you work; the 9paisa team checks every Channel Partner before partner features open.")
              : t("Your Channel Partner application")}</p>
          </section>
          {notice && <p className="ba-note" role="status">{notice}</p>}
          {error && <p className="err" role="alert">{error}</p>}
          {!app ? (!error && <p className="muted" role="status">{t("Please wait…")}</p>) : apply ? (
            <section className="panel">
              <Details app={app} apply busy={busy} onSave={save} error={formError} setError={setFormError} />
            </section>
          ) : (
            <>
              <section className="panel cp-status" aria-labelledby="cp-status-h">
                <h3 id="cp-status-h">{t("Status")}: <span className={`tag ${TONE[app.status] || ""}`}>{t(app.status_label)}</span></h3>
                <p className="small muted">{t("Applied on {date}", { date: when(app.applied) })}</p>
                <p>{t(NEXT[app.status] || "")}</p>
                {app.note && (
                  <p className="ba-note warn"><b>{app.status === "rejected" ? t("Reason") : t("What to change")}:</b> {app.note}</p>
                )}
                {app.status === "rejected" && app.expires_on && (
                  <p className="small muted">{app.back_to_general_user
                    ? t("If you do not apply again, this account goes back to a General User account on {date}.", { date: when(app.expires_on) })
                    : t("If you do not apply again, this account and its details are deleted on {date}.", { date: when(app.expires_on) })}</p>
                )}
                {app.status === "rejected" && app.reapply_on && !app.can_reapply && (
                  <p className="small">{t("You can apply again from {date}.", { date: when(app.reapply_on) })}</p>
                )}
                <div className="row-gap">
                  {app.can_resubmit && (
                    <button className="btn btn-primary btn-sm" disabled={busy} onClick={resubmit}>
                      {app.status === "rejected" ? t("Apply again") : t("Send again")}
                    </button>
                  )}
                  <button className="btn btn-ghost btn-sm" onClick={() => go("#/support")}>{t("Help & Support")}</button>
                </div>
                {formError && !editing && <p className="err" role="alert">{formError}</p>}
              </section>
              <section className="panel" aria-labelledby="cp-details-h">
                <div className="panel-head">
                  <h3 id="cp-details-h">{t("Your details")}</h3>
                  {app.can_edit && !editing && <button className="btn btn-ghost btn-sm" onClick={() => setEditing(true)}>{t("Edit")}</button>}
                </div>
                {editing ? (
                  <Details app={app} busy={busy} onSave={save} error={formError} setError={setFormError} />
                ) : (
                  <dl className="ba-dl">
                    {[[t("Name"), app.name], [t("Email"), app.email], [t("Mobile number"), app.mobile ? `+91 ${app.mobile}` : "—"],
                      [t("PIN code"), app.details.pin], [t("Place"), [app.details.city, app.details.state].filter(Boolean).join(", ")],
                      [t("Firm or business name"), app.details.firm_name], [t("Referred by"), app.details.referred_by],
                      ...(app.team ? [[t("Team"), t("{team}: you join it when approved", { team: app.team })]] : [])]
                      .map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "—"}</dd></div>)}
                  </dl>
                )}
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
