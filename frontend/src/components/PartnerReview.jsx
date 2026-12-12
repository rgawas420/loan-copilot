import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { DecisionBox, DECISIONS, TONE, when } from "./ReviewParts.jsx";

// Admin > Customers > Channel Partners (CHANNEL_PARTNER_APPROVAL_PROMPT.md stage 3), also on the Support desk for
// Support Managers (decision D7: view only, contacts masked). A Channel Partner who signed up while PARTNER_APPROVAL
// is on waits here with no partner feature until an admin approves. Admins open an applicant, read the hints, then
// approve, ask for changes (message) or reject (reason); the applicant is emailed. Deactivate stops sign-in at once.

const MOVES = { pending: ["approved", "changes_requested", "rejected"], changes_requested: ["approved", "rejected"],
                approved: ["rejected"] };
const DONE = { approved: "Approved", changes_requested: "Changes asked for", rejected: "Rejected" };
const STEP = { pending: "Applied", changes_requested: "Changes asked for", approved: "Approved", rejected: "Rejected",
               deactivated: "Deactivated", reactivated: "Reactivated" };

function Detail({ id, onChanged, onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [act, setAct] = useState(null);                 // the decision being written
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const load = useCallback(() => api.adminPartner(id).then((x) => { setD(x); setErr(""); }).catch((e) => setErr(e.message)), [id]);
  useEffect(() => { setD(null); setAct(null); setDone(""); load(); }, [load]);

  async function run(fn, message) {
    setBusy(true); setErr("");
    try {
      const r = await fn();
      setDone(message(r));
      setAct(null); setNote("");
      await load(); onChanged();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  const decide = () => run(() => api.adminPartnerDecide(id, act, note),
                           (r) => `${DONE[act]}. ${r.notified?.email === "sent" ? "Email sent." : `Email not sent: ${r.notified?.email || "unknown"}`}`
                                  + (r.joined_team ? ` Joined the team "${r.joined_team}".` : ""));
  const toggle = (active) => run(() => api.adminPartnerActive(id, active),
                                 () => (active ? "Reactivated: they can sign in again." : "Deactivated: signed out everywhere and cannot sign in."));

  if (err && !d) return <section className="panel"><p className="err" role="alert">{err}</p></section>;
  if (!d) return <section className="panel"><p className="muted">Loading…</p></section>;
  const a = d.application;
  const rows = [
    ["Name", a.name], ["Mobile", a.mobile && `+91 ${a.mobile}`],
    ["Email (sign-in)", <>{a.email} <span className="muted small">{a.email_verified ? (a.google ? "· checked by Google" : "· verified by code") : "· not verified"}</span></>],
    ["Firm or business", a.firm_name || "—"], ["Referred by", a.referred_by || "—"],
    ["Place", [a.city, a.district, a.state, a.pin].filter(Boolean).join(", ")],
    ["Applied", when(a.applied)], ["Account", a.active ? "Active" : "Deactivated"],
    ...(a.team ? [["Team", `Wants to join "${a.team}": seated when you approve`]] : []),   // decision D6
  ];
  const moves = d.can_decide ? (MOVES[a.status] || []) : [];
  return (
    <section className="panel ba-detail" aria-labelledby="cp-detail-h">
      <div className="panel-head">
        <h2 id="cp-detail-h">{a.name} <span className={`tag ${TONE[a.status] || ""}`}>{a.status_label}</span>
          {!a.active && <span className="tag off">Deactivated</span>}</h2>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      {a.note && <p className="hint"><b>{a.status === "rejected" ? "Reason given" : "Changes asked for"}:</b> {a.note}</p>}
      {d.duplicates.length > 0 && (
        <div className="ba-flags" role="note">
          <b>Check before deciding</b>
          <ul>{d.duplicates.map((x, i) => <li key={i}>{x.text}</li>)}</ul>
        </div>
      )}
      <dl className="ba-dl">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "—"}</dd></div>)}</dl>
      {d.can_decide && !act && (
        <div className="row-gap">
          {DECISIONS.filter(([k]) => moves.includes(k)).map(([k, label]) => (
            <button key={k} className={`btn btn-sm ${k === "approved" ? "btn-primary" : "btn-ghost"}`}
                    onClick={() => { setAct(k); setNote(""); setDone(""); }}>
              {a.status === "approved" && k === "rejected" ? "Withdraw approval" : label}
            </button>
          ))}
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => toggle(!a.active)}>
            {a.active ? "Deactivate" : "Reactivate"}
          </button>
        </div>
      )}
      {act && <DecisionBox act={act} note={note} setNote={setNote} busy={busy} onConfirm={decide} onCancel={() => setAct(null)}
                           approveText={`Approve: partner features open for ${a.name} from their next page, and they are told by email.`} />}
      {done && <p className="ok-msg" role="status">{done}</p>}
      {err && <p className="err" role="alert">{err}</p>}
      <details className="ba-history">
        <summary>History ({d.history.length})</summary>
        <ol>{d.history.map((h, i) => (
          <li key={i}>{when(h.ts)}: {STEP[h.to] || h.to} by {h.by}{h.note ? `: ${h.note}` : ""}</li>
        ))}</ol>
      </details>
    </section>
  );
}

export default function PartnerReview({ initialOpen = null }) {
  const [status, setStatus] = useState("pending");
  const [q, setQ] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(initialOpen);
  const latest = useRef(0);
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.adminPartners(status, q.trim()).then((d) => { if (n === latest.current) { setData(d); setError(""); } })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, [status, q]);
  useEffect(() => { const t = setTimeout(load, q ? 300 : 0); return () => clearTimeout(t); }, [load, q]);
  const c = data?.counts || {};
  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Channel Partners {c.pending > 0 && <span className="count">{c.pending} waiting</span>}</h2>
          <select value={status} onChange={(e) => { setStatus(e.target.value); setOpen(null); }} aria-label="Status">
            <option value="pending">Under review ({c.pending ?? 0})</option>
            <option value="changes_requested">Changes requested ({c.changes_requested ?? 0})</option>
            <option value="approved">Approved ({c.approved ?? 0})</option>
            <option value="rejected">Rejected ({c.rejected ?? 0})</option>
            <option value="">All</option>
          </select>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, email, mobile, firm, city"
                 aria-label="Search applicants" maxLength={80} />
          <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
        </div>
        <p className="hint">Channel Partners who signed up and wait for the 9paisa team. Until an admin approves they see only their
          application and Help &amp; Support: no partner feature, no RM contacts or payout sheets.
          {data && !data.approval_on && " Partner approval is switched off: new partners are approved at sign-up; those already here still wait for a decision."}
          {data && !data.can_decide && " You can look; admins decide."}</p>
        {error && <p className="err" role="alert">{error}</p>}
        {data && (data.applications.length === 0 ? <p className="empty">Nothing here.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Applied</th><th>Applicant</th><th>Firm</th><th>Location</th><th>Status</th></tr></thead>
              <tbody>{data.applications.map((x) => (
                <tr key={x.user_id} className={open === x.user_id ? "on" : ""}>
                  <td className="small nowrap" data-label="Applied">{when(x.applied)}
                    {x.waiting_days != null && <div className={x.waiting_days >= 3 ? "err" : "muted"}>{x.waiting_days === 0 ? "today" : `${x.waiting_days} days waiting`}</div>}</td>
                  <td data-label="Applicant"><button className="link" onClick={() => setOpen(x.user_id)}>{x.name}</button>
                    <div className="small muted">{x.mobile ? `+91 ${x.mobile} · ` : ""}{x.email}</div></td>
                  <td className="small" data-label="Firm">{x.firm_name || "—"}
                    {x.team && <div className="muted">Wants to join team "{x.team}"</div>}</td>
                  <td className="small" data-label="Location">{[x.city, x.state].filter(Boolean).join(", ") || "—"}</td>
                  <td className="small" data-label="Status"><span className={`tag ${TONE[x.status] || ""}`}>{x.status_label}</span>
                    {!x.active && <span className="tag off">Deactivated</span>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ))}
      </section>
      {open && <Detail id={open} onChanged={load} onClose={() => setOpen(null)} />}
    </>
  );
}
