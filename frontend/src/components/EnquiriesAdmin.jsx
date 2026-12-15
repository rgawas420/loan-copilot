import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { when } from "./ReviewParts.jsx";
import "./enquiries-admin.css";

// Admin > Customers > Enquiries (app/services/enquiries.py): "Talk to a loan expert" requests from the Loan Health
// pages. Open one, call or WhatsApp the visitor, keep internal notes, set a follow-up date and the status, and write
// a reply: the visitor sees it on their private link, and it is emailed too when email sending is set up.

const STATUS = { new: "New", contacted: "Contacted", follow_up: "Follow-up", resolved: "Resolved", closed: "Closed" };
const TONE = { new: "warn", contacted: "", follow_up: "warn", resolved: "ok", closed: "off" };
const inr = (n) => (n ? `₹${Number(n).toLocaleString("en-IN")}` : "");
const waLink = (mobile, text) => `https://wa.me/91${mobile}?text=${encodeURIComponent(text)}`;
const today = () => new Date().toISOString().slice(0, 10);
const day = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");

function Event({ e, partner }) {
  const by = e.by_name ? ` · ${e.by_name}` : "";
  if (e.kind === "reply") return <li className="eqa-ev eqa-reply"><span>{when(e.ts)}{by} · {partner ? "Reply to the partner · Help & Support" : `Reply to the customer${e.emailed ? " · emailed" : ""}`}</span><p>{e.text}</p></li>;
  if (e.kind === "note") return <li className="eqa-ev eqa-note"><span>{when(e.ts)}{by} · Internal note</span><p>{e.text}</p></li>;
  if (e.kind === "status") return <li className="eqa-ev eqa-meta"><span>{when(e.ts)}{by} · Status: {STATUS[e.text] || e.text}</span></li>;
  return <li className="eqa-ev eqa-meta"><span>{when(e.ts)}{by} · {e.text ? `Follow-up set for ${day(e.text)}` : "Follow-up date cleared"}</span></li>;
}

function Detail({ id, onChanged, onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [text, setText] = useState("");
  const [mode, setMode] = useState("reply");            // reply | note
  const [email, setEmail] = useState(true);
  const [whatsapp, setWhatsapp] = useState(true);
  const [manualWa, setManualWa] = useState("");         // a reply still to send from the admin's own WhatsApp
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const load = useCallback(() => api.adminEnquiry(id).then((x) => { setD(x); setErr(""); }).catch((e) => setErr(e.message)), [id]);
  useEffect(() => { setD(null); setDone(""); setText(""); setManualWa(""); load(); }, [load]);

  async function run(fn, message) {
    setBusy(true); setErr(""); setDone("");
    try {
      const r = await fn();
      setD(r);
      setDone(message(r));
      onChanged();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  const send = () => {
    const sent = text;
    return run(() => (mode === "reply" ? api.adminEnquiryReply(id, text, email, whatsapp) : api.adminEnquiryNote(id, text)), (r) => {
      setText("");
      if (mode === "note") return "Note saved.";
      const dl = r.delivery || {};
      if (dl.support) return "Sent to the partner's Help & Support inbox.";
      setManualWa(dl.whatsapp === "manual" ? `Hello ${r.name}, the 9paisa team about your enquiry ${r.ref}:\n\n${sent}${r.link ? `\n\nAll replies: ${r.link}` : ""}` : "");
      const said = { sent: "sent", off: "not sent", manual: "send it from your own WhatsApp with the button below" };
      const part = (label, v) => `${label}: ${said[v] || `not sent (${String(v).replace(/^failed: /, "")})`}`;
      return `Reply saved on the customer's link. ${part("Email", dl.email)}. ${part("WhatsApp", dl.whatsapp)}.`;
    });
  };
  const update = (body) => run(() => api.adminEnquiryUpdate(id, body), () => "Saved.");

  if (err && !d) return <section className="panel"><p className="err" role="alert">{err}</p></section>;
  if (!d) return <section className="panel"><p className="muted">Loading…</p></section>;
  const partner = d.kind === "partner";
  const wa = waLink(d.mobile, `Hello ${d.name}, this is the 9paisa team about your enquiry ${d.ref}.` + (mode === "reply" && text ? `\n\n${text}` : ""));
  return (
    <section className="panel ba-detail eqa-detail" aria-labelledby="eqa-h">
      <div className="panel-head">
        <h2 id="eqa-h">{d.ref} · {d.name} <span className={`tag ${TONE[d.status] || ""}`}>{STATUS[d.status]}</span>
          {partner && <span className="tag eqa-cp">Channel Partner</span>}</h2>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      <div className="eqa-contact">
        {d.mobile && <a className="btn btn-primary btn-sm" href={`tel:+91${d.mobile}`}>Call +91 {d.mobile}</a>}
        {d.mobile && <a className="btn btn-ghost btn-sm" href={wa} target="_blank" rel="noreferrer">WhatsApp</a>}
        <a className="btn btn-ghost btn-sm" href={`mailto:${d.email}?subject=${encodeURIComponent(`Your 9paisa enquiry ${d.ref}`)}`}>Email</a>
      </div>
      <dl className="ba-dl">
        <div><dt>Received</dt><dd>{when(d.created)}</dd></div>
        <div><dt>Topic</dt><dd>{d.topic_label}</dd></div>
        <div><dt>Email</dt><dd>{d.email}</dd></div>
        {partner && <div><dt>Client</dt><dd>{d.client_name || "—"}{d.loan_amount ? ` · ${inr(d.loan_amount)}` : ""}</dd></div>}
        {partner && <div><dt>Help &amp; Support</dt><dd>{d.support_id ? <a href={`#/admin/support/${d.support_id}`}>Open the conversation</a> : "Opens with your first reply"}</dd></div>}
        {d.company && <div><dt>Business</dt><dd>{d.company}</dd></div>}
        <div><dt>Page</dt><dd className="small">{d.page || "—"}</dd></div>
        <div><dt>Consent</dt><dd className="small">Given {when(d.consent_at)} (version {d.consent_version})</dd></div>
      </dl>
      <blockquote className="eqa-msg">{d.message}</blockquote>

      <div className="eqa-controls">
        <label>Status
          <select value={d.status} disabled={busy} onChange={(e) => update({ status: e.target.value })}>
            {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label>Follow up on
          <input type="date" value={d.follow_up || ""} min={today()} disabled={busy} onChange={(e) => update({ follow_up: e.target.value })} />
        </label>
        {d.follow_up && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => update({ follow_up: "" })}>Clear date</button>}
      </div>

      <div className="eqa-write">
        <div className="eqa-tabs" role="tablist">
          <button role="tab" aria-selected={mode === "reply"} className={mode === "reply" ? "on" : ""} onClick={() => setMode("reply")}>{partner ? "Reply to partner" : "Reply to customer"}</button>
          <button role="tab" aria-selected={mode === "note"} className={mode === "note" ? "on" : ""} onClick={() => setMode("note")}>Internal note</button>
        </div>
        <textarea rows={5} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)}
          placeholder={mode === "reply" ? `The solution in plain words: what is wrong and what to do next. ${partner ? "The partner" : "The customer"} sees this.` : "Only admins see notes: call outcomes, what you checked."} />
        <div className="row-gap">
          {mode === "reply" && !partner && <>
            <label className="small"><input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} /> Email</label>
            <label className="small"><input type="checkbox" checked={whatsapp} onChange={(e) => setWhatsapp(e.target.checked)} /> WhatsApp</label>
          </>}
          <button className="btn btn-primary btn-sm" disabled={busy || !text.trim()} onClick={send}>{mode === "reply" ? "Send reply" : "Save note"}</button>
        </div>
        {mode === "reply" && (partner
          ? <p className="hint">Goes to the partner's <b>Help &amp; Support</b> inbox in 9paisa, where they can answer back. No email or WhatsApp.</p>
          : <p className="hint">Goes by email and WhatsApp, and stays on the customer's private link{d.link ? "" : " (set PUBLIC_BASE_URL to include it in messages)"}. Never ask for OTPs, passwords or fees.</p>)}
      </div>
      {done && <p className="ok-msg" role="status">{done}</p>}
      {manualWa && <p className="eqa-wa"><a className="btn btn-primary btn-sm" href={waLink(d.mobile, manualWa)} target="_blank" rel="noreferrer"
        onClick={() => setManualWa("")}>Send this reply on WhatsApp</a> <span className="small muted">Opens your WhatsApp with the reply typed in. Automatic sending needs the WhatsApp Business API (ENQUIRIES.md).</span></p>}
      {err && <p className="err" role="alert">{err}</p>}

      <h3 className="eqa-h3">History</h3>
      {d.events.length ? <ol className="eqa-timeline">{[...d.events].reverse().map((e) => <Event key={e.id} e={e} partner={partner} />)}</ol>
        : <p className="muted small">Nothing yet.</p>}
    </section>
  );
}

export default function EnquiriesAdmin() {
  const [status, setStatus] = useState("open");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);
  const latest = useRef(0);
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.adminEnquiries(status, q.trim(), kind).then((d) => { if (n === latest.current) { setData(d); setError(""); } })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, [status, q, kind]);
  useEffect(() => { const t = setTimeout(load, q ? 300 : 0); return () => clearTimeout(t); }, [load, q]);
  const c = data?.counts || {};
  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Enquiries {c.new > 0 && <span className="count">{c.new} new</span>}</h2>
          <select value={status} onChange={(e) => { setStatus(e.target.value); setOpen(null); }} aria-label="Status">
            <option value="open">Open ({c.open ?? 0})</option>
            <option value="due">Follow-up due ({c.due ?? 0})</option>
            {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v} ({c[k] ?? 0})</option>)}
            <option value="all">All ({c.all ?? 0})</option>
          </select>
          <select value={kind} onChange={(e) => { setKind(e.target.value); setOpen(null); }} aria-label="Sender">
            <option value="">Everyone</option>
            <option value="general">General users ({c.open_general ?? 0} open)</option>
            <option value="partner">Channel Partners ({c.open_partner ?? 0} open)</option>
          </select>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="EQ-0001, name, email, mobile, problem"
                 aria-label="Search enquiries" maxLength={80} />
          <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
        </div>
        <p className="hint">"Talk to a loan expert" requests from the Credit Health pages. General users get your reply by email and
          WhatsApp (and on their private link); Channel Partners get it in their Help &amp; Support inbox.</p>
        {error && <p className="err" role="alert">{error}</p>}
        {data && (data.enquiries.length === 0 ? <p className="empty">Nothing here.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Received</th><th>Customer</th><th>Topic</th><th>Problem</th><th>Status</th></tr></thead>
              <tbody>{data.enquiries.map((x) => (
                <tr key={x.id} className={open === x.id ? "on" : ""}>
                  <td className="small nowrap" data-label="Received">{when(x.created)}<div className="muted">{x.ref}</div></td>
                  <td data-label="Customer"><button className="link" onClick={() => setOpen(x.id)}>{x.name}</button>
                    {x.kind === "partner" && <span className="tag eqa-cp">Channel Partner</span>}
                    <div className="small muted">{x.mobile ? `+91 ${x.mobile} · ` : ""}{x.email}</div>
                    {x.client_name && <div className="small">Client: {x.client_name}{x.loan_amount ? ` · ${inr(x.loan_amount)}` : ""}</div>}</td>
                  <td className="small" data-label="Topic">{x.topic_label}{x.company && <div className="muted">{x.company}</div>}</td>
                  <td className="small eqa-snip" data-label="Problem">{x.message}</td>
                  <td className="small" data-label="Status"><span className={`tag ${TONE[x.status] || ""}`}>{STATUS[x.status]}</span>
                    {x.follow_up && <div className={x.follow_up <= today() ? "err" : "muted"}>Follow up {day(x.follow_up)}</div>}</td>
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
