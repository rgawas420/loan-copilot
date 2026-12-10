import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";

// Admin > Customers > Banking Partners (BANKING_PARTNER_PROMPT.md stage 4), also on the Support desk for Support
// Managers (decision 7: view only, contacts masked, no file). Admins open an application, check the duplicates and
// the work email hint, download the policy, then approve, reject (reason) or ask for changes (message). The banker
// is told by email and SMS. After approving, an admin may add the policy to the Knowledge Base: the normal upload
// in the admin's name, never automatic.

const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
const TONE = { pending: "warn", changes_requested: "warn", approved: "ok", rejected: "off" };
const kb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((n || 0) / 1024))} KB`);
const DECISIONS = [["approved", "Approve"], ["changes_requested", "Ask for changes"], ["rejected", "Reject"]];
const MOVES = { pending: ["approved", "changes_requested", "rejected"], approved: ["rejected"] };
const DONE = { approved: "Approved", changes_requested: "Changes asked for", rejected: "Rejected" };

function Detail({ id, onChanged, onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [act, setAct] = useState(null);                 // the decision being written
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const [folder, setFolder] = useState("");
  const load = useCallback(() => api.adminBanker(id).then((x) => { setD(x); setErr(""); }).catch((e) => setErr(e.message)), [id]);
  useEffect(() => { setD(null); setAct(null); setDone(""); load(); }, [load]);
  useEffect(() => {
    const a = d?.application;
    if (a) setFolder(`Banking Partner Policies/${a.lender === "Other" ? a.lender_other || "" : a.lender || ""}`);
  }, [d]);

  async function decide() {
    setBusy(true); setErr("");
    try {
      const r = await api.adminBankerDecide(id, act, note);
      const n = r.notified || {};
      setDone(`${DONE[act]}. Email: ${n.email}. SMS: ${n.sms}.`);
      setAct(null); setNote("");
      await load(); onChanged();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  async function toKb() {
    setBusy(true); setErr("");
    try {
      const r = await api.adminBankerToKb(id, folder);
      setDone(`Added to the Knowledge Base for checking, in ${r.folder}. Finish it in Knowledge base > Pending.`);
      await load();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  if (err && !d) return <section className="panel"><p className="err" role="alert">{err}</p></section>;
  if (!d) return <section className="panel"><p className="muted">Loading…</p></section>;
  const a = d.application;
  const lender = a.lender === "Other" ? `${a.lender_other} (not in the lender list: map it)` : a.lender;
  const rows = [
    ["Name", a.full_name], ["Mobile", a.mobile && `+91 ${a.mobile}`], ["Personal email (sign-in)", a.personal_email],
    ["Official work email", a.work_email || "—"], ["Sign-in", a.google ? "Google" : "Password"],
    ["Bank or NBFC", lender], ["Designation", a.designation === "Other" ? `${a.designation_other} (Other)` : a.designation],
    ["Loan category", a.loan_category],
    ["Branch", [a.branch, a.city, a.district, a.state, a.branch_pin].filter(Boolean).join(", ")],
    ["Products", (a.products || []).join(", ")], ["Key benefits and eligibility", a.benefits || "—"],
    ["Authorised", a.authorised_at ? when(a.authorised_at) : "—"], ["Submitted", when(a.submitted_at)],
  ];
  const w = d.work_email;
  const moves = d.can_decide ? (MOVES[a.status] || []) : [];
  return (
    <section className="panel ba-detail" aria-labelledby="ba-detail-h">
      <div className="panel-head">
        <h2 id="ba-detail-h">{a.full_name || "Application"} <span className={`tag ${TONE[a.status] || ""}`}>{a.status_label}</span></h2>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      {a.reason && <p className="hint"><b>Reason given:</b> {a.reason}</p>}
      {d.duplicates.length > 0 && (
        <div className="ba-flags" role="note">
          <b>Check before deciding</b>
          <ul>{d.duplicates.map((x, i) => <li key={i}>{x.text}</li>)}</ul>
        </div>
      )}
      {w && w.given && (
        <p className={`ba-domain ${w.matches === true ? "ok" : w.matches === false ? "warn" : ""}`}>
          Work email domain <b>{w.domain}</b>{" "}
          {w.matches === true ? `is one of ${a.lender}'s official domains.`
            : w.matches === false ? `is not one of ${a.lender}'s official domains (${w.known.join(", ")}).`
            : "could not be compared: no official domains known for this lender."}
          {" "}A hint only, never an approval by itself.
        </p>
      )}
      <dl className="ba-dl">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "—"}</dd></div>)}</dl>
      <p className="small">
        Policy: {a.file_name ? (d.can_decide
          ? <a href={api.adminBankerFileUrl(a.id)} target="_blank" rel="noopener noreferrer">{a.file_name}</a>
          : <span>{a.file_name} (admins open the file)</span>) : "none"}
        {a.file_size ? <span className="muted"> · {kb(a.file_size)}</span> : null}
      </p>
      {moves.length > 0 && !act && (
        <div className="row-gap">
          {DECISIONS.filter(([k]) => moves.includes(k)).map(([k, label]) => (
            <button key={k} className={`btn btn-sm ${k === "approved" ? "btn-primary" : "btn-ghost"}`}
                    onClick={() => { setAct(k); setNote(""); setDone(""); }}>
              {a.status === "approved" && k === "rejected" ? "Withdraw approval" : label}
            </button>
          ))}
        </div>
      )}
      {act && (
        <div className="ba-decide">
          {act === "approved" ? <p>Approve: the account opens and {a.full_name} is told by email and SMS.</p> : (
            <label className="ba-note-field">
              <span>{act === "rejected" ? "Reason (the applicant sees this)" : "What to change (the applicant sees this)"}</span>
              <textarea rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} autoFocus />
            </label>
          )}
          <div className="row-gap">
            <button className="btn btn-primary btn-sm" disabled={busy || (act !== "approved" && !note.trim())} onClick={decide}>
              {busy ? "Saving…" : `Confirm: ${DECISIONS.find(([k]) => k === act)[1].toLowerCase()}`}
            </button>
            <button className="link small" onClick={() => setAct(null)}>Cancel</button>
          </div>
        </div>
      )}
      {d.can_decide && a.status === "approved" && a.file_name && (
        <div className="ba-kb">
          <h3>Policy into the Knowledge Base</h3>
          {a.kb_added_at && <p className="small muted">Added {when(a.kb_added_at)} by {a.kb_added_by}. Adding again stages it again.</p>}
          <p className="small">The banker's policy is a claim until checked. Adding it runs the normal Knowledge Base upload in your name; it is
            matched to the lender's existing documents and waits in Knowledge base &gt; Pending like any upload.</p>
          <div className="row-gap">
            <input type="text" value={folder} onChange={(e) => setFolder(e.target.value)} aria-label="Knowledge Base folder" maxLength={200} />
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={toKb}>Add the policy to the Knowledge Base</button>
          </div>
        </div>
      )}
      {done && <p className="ok-msg" role="status">{done}</p>}
      {err && <p className="err" role="alert">{err}</p>}
      <details className="ba-history">
        <summary>History ({d.history.length})</summary>
        <ol>{d.history.map((h, i) => (
          <li key={i}>{when(h.ts)}: {h.from_status || "—"} → {h.to_status}{h.note ? `: ${h.note}` : ""}</li>
        ))}</ol>
      </details>
    </section>
  );
}

const UTONE = { pending: "warn", approved: "ok", rejected: "off" };

/** Newer policies approved bankers sent from their portal (stage 5): approve (it becomes their policy in force) or
 *  reject with a reason the banker sees; then, as with the first policy, an admin may add it to the Knowledge Base. */
function PolicyUpdates() {
  const [status, setStatus] = useState("pending");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [act, setAct] = useState(null);                 // { id, to } being written
  const [note, setNote] = useState("");
  const [folder, setFolder] = useState({});             // update id -> folder typed
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const latest = useRef(0);
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.adminBankerUpdates(status).then((d) => { if (n === latest.current) { setData(d); setError(""); } })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, [status]);
  useEffect(() => { load(); }, [load]);
  async function decide() {
    setBusy(true); setError("");
    try {
      const r = await api.adminBankerUpdateDecide(act.id, act.to, note);
      setDone(`${act.to === "approved" ? "Approved" : "Rejected"}. Email: ${r.notified?.email}.`);
      setAct(null); setNote("");
      await load();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function toKb(u) {
    setBusy(true); setError("");
    try {
      const r = await api.adminBankerUpdateToKb(u.id, folder[u.id] ?? `Banking Partner Policies/${u.lender || ""}`);
      setDone(`Added to the Knowledge Base for checking, in ${r.folder}. Finish it in Knowledge base > Pending.`);
      await load();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  const c = data?.counts || {};
  return (
    <section className="panel" aria-labelledby="ba-upd-h">
      <div className="panel-head">
        <h2 id="ba-upd-h">Policy updates {c.pending > 0 && <span className="count">{c.pending} waiting</span>}</h2>
        <select value={status} onChange={(e) => { setStatus(e.target.value); setAct(null); setDone(""); }} aria-label="Update status">
          <option value="pending">Waiting ({c.pending ?? 0})</option>
          <option value="approved">Approved ({c.approved ?? 0})</option>
          <option value="rejected">Rejected ({c.rejected ?? 0})</option>
          <option value="">All</option>
        </select>
      </div>
      <p className="hint">Newer policies sent by approved Banking Partners. Approving makes it their policy in force; it reaches the
        Knowledge Base only when you add it.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {done && <p className="ok-msg" role="status">{done}</p>}
      {data && (data.updates.length === 0 ? <p className="empty">Nothing here.</p> : (
        <ul className="ba-updates">{data.updates.map((u) => (
          <li key={u.id}>
            <div className="ba-upd-head">
              <b>{u.full_name}</b><span className="small muted">{u.lender}{u.city ? ` · ${u.city}` : ""} · {when(u.created)}</span>
              <span className={`tag ${UTONE[u.status] || ""}`}>{u.status_label}</span>
            </div>
            <p className="small">
              {data.can_decide ? <a href={api.adminBankerUpdateFileUrl(u.id)} target="_blank" rel="noopener noreferrer">{u.file_name}</a>
                : <span>{u.file_name} (admins open the file)</span>}
              <span className="muted"> · {kb(u.file_size)} · {(u.products || []).join(", ")}</span></p>
            {u.benefits && <p className="small ba-upd-benefits">{u.benefits}</p>}
            {u.reason && <p className="hint"><b>Reason given:</b> {u.reason}</p>}
            {data.can_decide && u.status === "pending" && (act?.id === u.id ? (
              <div className="ba-decide">
                {act.to === "approved" ? <p>Approve: it becomes {u.full_name}'s policy in force and they are told by email.</p> : (
                  <label className="ba-note-field"><span>Reason (the banker sees this)</span>
                    <textarea rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} autoFocus /></label>
                )}
                <div className="row-gap">
                  <button className="btn btn-primary btn-sm" disabled={busy || (act.to === "rejected" && !note.trim())} onClick={decide}>
                    {busy ? "Saving…" : act.to === "approved" ? "Confirm: approve" : "Confirm: reject"}</button>
                  <button className="link small" onClick={() => setAct(null)}>Cancel</button>
                </div>
              </div>
            ) : (
              <div className="row-gap">
                <button className="btn btn-primary btn-sm" onClick={() => { setAct({ id: u.id, to: "approved" }); setNote(""); setDone(""); }}>Approve</button>
                <button className="btn btn-ghost btn-sm" onClick={() => { setAct({ id: u.id, to: "rejected" }); setNote(""); setDone(""); }}>Reject</button>
              </div>
            ))}
            {data.can_decide && u.status === "approved" && (
              <div className="row-gap">
                {u.kb_added_at && <span className="small muted">Added {when(u.kb_added_at)} by {u.kb_added_by}.</span>}
                <input type="text" value={folder[u.id] ?? `Banking Partner Policies/${u.lender || ""}`} maxLength={200}
                       aria-label="Knowledge Base folder" onChange={(e) => setFolder((f) => ({ ...f, [u.id]: e.target.value }))} />
                <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => toKb(u)}>Add to the Knowledge Base</button>
              </div>
            )}
          </li>
        ))}</ul>
      ))}
    </section>
  );
}

export default function BankerReview() {
  const [status, setStatus] = useState("pending");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);
  const latest = useRef(0);
  const shown = useRef(status);
  shown.current = status;
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.adminBankers(shown.current).then((d) => { if (n === latest.current) { setData(d); setError(""); } })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, []);
  useEffect(() => { load(); }, [status, load]);
  const c = data?.counts || {};
  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Banking Partners {c.pending > 0 && <span className="count">{c.pending} waiting</span>}</h2>
          <select value={status} onChange={(e) => { setStatus(e.target.value); setOpen(null); }} aria-label="Status">
            <option value="pending">Under review ({c.pending ?? 0})</option>
            <option value="changes_requested">Changes requested ({c.changes_requested ?? 0})</option>
            <option value="approved">Approved ({c.approved ?? 0})</option>
            <option value="rejected">Rejected ({c.rejected ?? 0})</option>
            <option value="">All</option>
          </select>
          <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
        </div>
        <p className="hint">Bank and NBFC employees who registered as Banking Partners. Nothing they send is used in answers; their
          account opens only when an admin approves.{data && !data.can_decide && " You can look; admins decide."}
          {data?.can_decide && data.mode === "admin" && <> Registration is admins-only now: <a href="#/banker-apply">try it</a>.</>}</p>
        {error && <p className="err" role="alert">{error}</p>}
        {data && (data.applications.length === 0 ? <p className="empty">Nothing here.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Submitted</th><th>Applicant</th><th>Bank and role</th><th>Location</th><th>Products</th><th>Status</th></tr></thead>
              <tbody>{data.applications.map((x) => (
                <tr key={x.id} className={open === x.id ? "on" : ""}>
                  <td className="small nowrap">{when(x.submitted_at)}
                    {x.days_waiting != null && <div className={x.days_waiting >= 3 ? "err" : "muted"}>{x.days_waiting === 0 ? "today" : `${x.days_waiting} days waiting`}</div>}</td>
                  <td><button className="link" onClick={() => setOpen(x.id)}>{x.full_name}</button>
                    <div className="small muted">{x.mobile} · {x.personal_email}</div></td>
                  <td className="small">{x.lender}<div className="muted">{x.designation}</div></td>
                  <td className="small">{[x.city, x.state].filter(Boolean).join(", ")}</td>
                  <td className="small">{(x.products || []).join(", ")}</td>
                  <td className="small"><span className={`tag ${TONE[x.status] || ""}`}>{x.status_label}</span></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ))}
      </section>
      {open && <Detail id={open} onChanged={load} onClose={() => setOpen(null)} />}
      <PolicyUpdates />
    </>
  );
}
