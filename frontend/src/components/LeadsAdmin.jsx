import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { when } from "./ReviewParts.jsx";
import "./enquiries-admin.css";
import "./leads-admin.css";

// Admin > Customers > Leads (app/services/leads.py, LEADS_CRM_PLAN.md): General Users' loan requests from New Chat
// and "Find suitable banks". Open one, see the case the app worked out, call or WhatsApp the person once they have
// agreed to be contacted, log the call, send a message by email / WhatsApp, keep internal notes, set the stage and
// the next follow-up.

const STAGE = { new: "New", contacted: "Contacted", documents: "Documents collected", logged_in: "Logged in",
  sanctioned: "Sanctioned", disbursed: "Disbursed", lost: "Lost" };
const TONE = { new: "warn", contacted: "", documents: "", logged_in: "", sanctioned: "ok", disbursed: "ok", lost: "off" };
const CASE_LABEL = (c) => (c?.source === "enquiry" ? (c.summary?.topic || "Enquiry") : (c?.loan_type || "Loan"));
const VIEWS = [["open", "Open"], ["hot", "Hot"], ["due", "Follow-up today"], ["overdue", "Overdue"],
  ["not_asked", "Not asked to contact"], ["all", "All"]];
const waLink = (mobile, text) => `https://wa.me/91${mobile}?text=${encodeURIComponent(text)}`;
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const day = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");

function followTone(f) {
  if (!f) return "";
  const t = today();
  return f < t ? "err" : f === t ? "lda-due" : "muted";
}

function Event({ e, lost }) {
  const by = e.by_name ? ` · ${e.by_name}` : "";
  const head = (t) => <span>{when(e.ts)}{by} · {t}</span>;
  switch (e.kind) {
    case "reply": return <li className="eqa-ev eqa-reply">{head("Message to the customer")}<p>{e.text}</p></li>;
    case "note": return <li className="eqa-ev eqa-note">{head("Internal note")}<p>{e.text}</p></li>;
    case "call": return <li className="eqa-ev lda-call">{head("Call")}<p>{e.text}</p></li>;
    case "stage": {
      const [s, why] = String(e.text).split(":");
      return <li className="eqa-ev eqa-meta">{head(`Stage: ${STAGE[s] || s}${why ? ` (${lost[why] || why})` : ""}`)}</li>;
    }
    case "follow_up": return <li className="eqa-ev eqa-meta">{head(e.text ? `Follow-up set for ${day(e.text)}` : "Follow-up date cleared")}</li>;
    case "hot": return <li className="eqa-ev eqa-meta">{head(e.text === "on" ? "Marked Hot" : "Hot removed")}</li>;
    case "consent": return <li className="eqa-ev eqa-meta lda-consent-ev">{head("Asked to be contacted (\"Yes, contact me\")")}</li>;
    case "created": return <li className="eqa-ev eqa-meta">{head(`Lead created from ${e.text}`)}</li>;
    case "case_added": return <li className="eqa-ev eqa-meta">{head(`Another case added from ${e.text}`)}</li>;
    case "case_updated": return <li className="eqa-ev eqa-meta">{head("Case details updated in the chat")}</li>;
    case "lender_added": return <li className="eqa-ev eqa-meta">{head(`Logged in with ${e.text}`)}</li>;
    case "lender_status": return <li className="eqa-ev eqa-meta lda-lender-ev">{head(e.text)}</li>;
    case "lender_removed": return <li className="eqa-ev eqa-meta">{head(`${e.text} removed from the lender log`)}</li>;
    case "document": return <li className="eqa-ev eqa-meta">{head(e.text)}</li>;
    case "enquiry_reply": return <li className="eqa-ev eqa-reply">{head(`Reply on enquiry ${e.enquiry}`)}<p>{e.text}</p></li>;
    case "enquiry_note": return <li className="eqa-ev eqa-note">{head(`Note on enquiry ${e.enquiry}`)}<p>{e.text}</p></li>;
    case "enquiry_status": return <li className="eqa-ev eqa-meta">{head(`Enquiry ${e.enquiry} status: ${e.text}`)}</li>;
    case "enquiry_follow_up": return <li className="eqa-ev eqa-meta">{head(`Enquiry ${e.enquiry} follow-up ${e.text ? day(e.text) : "cleared"}`)}</li>;
    case "exported": return <li className="eqa-ev eqa-meta">{head("Details exported to CSV")}</li>;
    case "assigned": return <li className="eqa-ev eqa-meta">{head(e.text ? `Assigned to ${e.text}` : "Unassigned")}</li>;
    default: return <li className="eqa-ev eqa-meta">{head(e.kind)}</li>;
  }
}

function CaseBox({ c, n }) {
  const s = c.summary || {};
  if (c.source === "enquiry") {
    return (
      <div className="lda-case">
        <p className="lda-case-h"><b>Enquiry {s.enquiry_ref}</b> · {s.topic}
          <span className="muted small"> · Credit Health · {when(c.created)}</span>{n > 1 && <span className="muted small"> · case {n}</span>}</p>
        {s.company && <p className="small muted">Business: {s.company}</p>}
        <blockquote className="eqa-msg">{s.message}</blockquote>
        <p className="small">Its replies and private link stay in <a href="#/admin/enquiries">Admin › Enquiries</a> (search {s.enquiry_ref}).</p>
      </div>
    );
  }
  return (
    <div className="lda-case">
      <p className="lda-case-h"><b>{c.loan_type || "Loan"}</b>{c.city ? ` · ${c.city}` : ""}
        <span className="muted small"> · {c.source === "find_banks" ? "Find suitable banks" : "New Chat"} · {when(c.updated)}</span>
        {n > 1 && <span className="muted small"> · case {n}</span>}</p>
      <dl className="ba-dl lda-dl">
        {c.amount_asked && <div><dt>Amount asked</dt><dd>{c.amount_asked}</dd></div>}
        {s.eligible && <div><dt>Eligible (app)</dt><dd>about {s.eligible}{s.income_unverified && <span className="tag warn lda-tag">income not verified</span>}</dd></div>}
        {c.monthly_income && <div><dt>Monthly income</dt><dd>{c.monthly_income}</dd></div>}
        {c.employment && <div><dt>Employment</dt><dd>{c.employment}</dd></div>}
        {s.lenders?.length > 0 && <div><dt>Lenders suggested</dt><dd>{s.lenders.join(", ")}</dd></div>}
      </dl>
      {s.amount_text && <p className="small muted">{s.amount_text}</p>}
      {s.clear_first && <p className="small lda-clear"><b>Clear first:</b> {s.clear_first}</p>}
      {s.missing?.length > 0 && <p className="small"><b>Still missing:</b> {s.missing.join("; ")}</p>}
    </div>
  );
}

const LENDER_STATUS = { pending: "Pending", query: "Query raised", sanctioned: "Sanctioned", rejected: "Rejected",
  disbursed: "Disbursed", withdrawn: "Withdrawn" };
const rupees = (n) => (n ? `₹${Number(n).toLocaleString("en-IN")}` : "");

function LenderRow({ x, busy, onSave, onRemove }) {
  const [status, setStatus] = useState(x.status);
  const [amount, setAmount] = useState(x.amount_sanctioned ? String(x.amount_sanctioned) : "");
  useEffect(() => { setStatus(x.status); setAmount(x.amount_sanctioned ? String(x.amount_sanctioned) : ""); }, [x]);
  const needsAmount = status === "sanctioned" || status === "disbursed";
  const changed = status !== x.status || (needsAmount && amount !== String(x.amount_sanctioned || ""));
  const digits = amount.replace(/[^0-9]/g, "");
  return (
    <tr>
      <td data-label="Lender"><b>{x.lender}</b>{x.note && <div className="small muted">{x.note}</div>}</td>
      <td className="small nowrap" data-label="Logged in">{day(x.login_date) || "—"}</td>
      <td data-label="Status">
        <select className={`lda-st-${status}`} value={status} disabled={busy} onChange={(e) => setStatus(e.target.value)} aria-label={`${x.lender} status`}>
          {Object.entries(LENDER_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </td>
      <td data-label="Amount">
        {needsAmount
          ? <input className="lda-amount" inputMode="numeric" value={amount} placeholder="Amount in ₹" aria-label={`${x.lender} amount`}
                   onChange={(e) => setAmount(e.target.value)} disabled={busy} />
          : <span className="small muted">{rupees(x.amount_sanctioned) || "—"}</span>}
        {needsAmount && digits && <div className="small muted">{rupees(digits)}</div>}
      </td>
      <td className="nowrap" data-label="">
        {changed && <button className="btn btn-primary btn-sm" disabled={busy || (needsAmount && !digits)}
                            onClick={() => onSave(x.id, { status, ...(needsAmount ? { amount: Number(digits) } : {}) })}>Save</button>}
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => onRemove(x)} aria-label={`Remove ${x.lender}`}>Remove</button>
      </td>
    </tr>
  );
}

function LenderLog({ d, busy, run }) {
  const [name, setName] = useState("");
  const [when_, setWhen] = useState(today());
  const added = new Set((d.lenders || []).map((x) => x.lender.toLowerCase()));
  const suggested = [...new Set((d.cases || []).flatMap((c) => c.summary?.lenders || []))].filter((l) => !added.has(l.toLowerCase()));
  const add = (lender) => run(() => api.adminLeadAddLender(d.id, { lender, login_date: when_ }), () => { setName(""); return `${lender} added.`; });
  return (
    <div className="lda-block">
      <h3 className="eqa-h3">Lenders logged in {d.lenders?.length > 0 && <span className="muted small">({d.lenders.length})</span>}</h3>
      {d.lenders?.length > 0 ? (
        <div className="table-wrap">
          <table className="table lda-lenders">
            <thead><tr><th>Lender</th><th>Logged in</th><th>Status</th><th>Amount</th><th></th></tr></thead>
            <tbody>{d.lenders.map((x) => (
              <LenderRow key={x.id} x={x} busy={busy}
                         onSave={(row, body) => run(() => api.adminLeadUpdateLender(d.id, row, body), () => "Lender updated.")}
                         onRemove={(row) => { if (window.confirm(`Remove ${row.lender} from this lead's lender log?`)) run(() => api.adminLeadRemoveLender(d.id, row.id), () => "Removed."); }} />
            ))}</tbody>
          </table>
        </div>
      ) : <p className="small muted">Not logged in with any lender yet.</p>}
      <div className="lda-add">
        {suggested.length > 0 && <span className="small muted">Suggested:</span>}
        {suggested.map((l) => <button key={l} className="btn btn-ghost btn-sm" disabled={busy} onClick={() => add(l)}>+ {l}</button>)}
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Another lender" maxLength={80} aria-label="Lender name" />
        <input type="date" value={when_} onChange={(e) => setWhen(e.target.value)} aria-label="Login date" />
        <button className="btn btn-primary btn-sm" disabled={busy || name.trim().length < 2} onClick={() => add(name.trim())}>Add lender</button>
      </div>
    </div>
  );
}

function Documents({ d, busy, run }) {
  const docs = d.documents || { groups: [], received: 0, total: 0 };
  if (!docs.total) return null;
  return (
    <details className="lda-block lda-docs" open={docs.received < docs.total}>
      <summary><h3 className="eqa-h3">Documents <span className="muted small">{docs.received} of {docs.total} received</span></h3></summary>
      <p className="hint">The standard checklist for this loan type (Admin's document checklist). Confirm each lender's own list.</p>
      {docs.groups.map((g) => (
        <div key={g.group} className="lda-docgroup">
          <p className="lda-grp">{g.group}</p>
          {g.items.map((it) => (
            <label key={it.item} className="lda-doc">
              <input type="checkbox" checked={it.received} disabled={busy}
                     onChange={(e) => run(() => api.adminLeadDocument(d.id, it.item, e.target.checked), () => "Saved.")} />
              <span>{it.item}{it.received && it.by_name && <span className="muted small"> · {it.by_name}</span>}</span>
            </label>
          ))}
        </div>
      ))}
    </details>
  );
}

// Who works the lead: an admin picks anyone on the team; a Support Manager takes an unassigned lead or hands theirs back.
function Owner({ d, meta, busy, run }) {
  const me = meta?.me || {};
  const assign = (owner) => run(() => api.adminLeadAssign(d.id, owner), () => (owner ? "Assigned." : "Unassigned."));
  if (me.admin) {
    return (
      <p className="lda-owner">
        <label>Owner{" "}
          <select value={d.owner_id || ""} disabled={busy} onChange={(e) => assign(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Unassigned</option>
            {(meta?.staff || []).map((s) => <option key={s.id} value={s.id}>{s.name}{s.role === "support_manager" ? " (Support)" : ""}{s.id === me.id ? " (you)" : ""}</option>)}
          </select>
        </label>
        {d.owner_id !== me.id && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => assign(me.id)}>Assign to me</button>}
      </p>
    );
  }
  return (
    <p className="lda-owner">
      {d.owner_id === me.id ? <>Yours. <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => assign(null)}>Hand back</button></>
        : <>Unassigned. <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => assign(me.id)}>Take this lead</button></>}
    </p>
  );
}

function Detail({ id, meta, onChanged, onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [mode, setMode] = useState("message");        // message | call | note
  const [text, setText] = useState("");
  const [outcome, setOutcome] = useState("answered");
  const [email, setEmail] = useState(true);
  const [whatsapp, setWhatsapp] = useState(true);
  const [manualWa, setManualWa] = useState("");
  const [lostReason, setLostReason] = useState("");
  const [askLost, setAskLost] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const load = useCallback(() => api.adminLead(id).then((x) => { setD(x); setErr(""); }).catch((e) => setErr(e.message)), [id]);
  useEffect(() => { setD(null); setDone(""); setText(""); setManualWa(""); setAskLost(false); load(); }, [load]);

  async function run(fn, message) {
    setBusy(true); setErr(""); setDone("");
    try {
      const r = await fn();
      setD(r);
      setDone(message(r));
      onChanged();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  const update = (body, msg = "Saved.") => run(() => api.adminLeadUpdate(id, body), () => msg);
  const send = () => {
    const sent = text;
    if (mode === "note") return run(() => api.adminLeadNote(id, text), () => { setText(""); return "Note saved."; });
    if (mode === "call") return run(() => api.adminLeadCall(id, outcome, text), () => { setText(""); return "Call logged."; });
    return run(() => api.adminLeadReply(id, text, email, whatsapp), (r) => {
      setText("");
      const dl = r.delivery || {};
      setManualWa(dl.whatsapp === "manual" ? `Hello ${r.name}, the 9paisa team about your loan request ${r.ref}:\n\n${sent}` : "");
      const said = { sent: "sent", off: "not sent", manual: "send it from your own WhatsApp with the button below" };
      const part = (label, v) => `${label}: ${said[v] || `not sent (${String(v).replace(/^failed: /, "")})`}`;
      return `Message saved. ${part("Email", dl.email)}. ${part("WhatsApp", dl.whatsapp)}.`;
    });
  };

  if (err && !d) return <section className="panel"><p className="err" role="alert">{err}</p></section>;
  if (!d) return <section className="panel"><p className="muted">Loading…</p></section>;
  const ok = d.consented;
  const latest = d.cases?.[d.cases.length - 1];
  const hello = `Hello ${d.name || ""}, this is the 9paisa team about your ${latest?.loan_type || "loan"} request ${d.ref}.`;
  const wa = waLink(d.mobile, hello + (mode === "message" && text ? `\n\n${text}` : ""));
  const lost = meta?.lost_reasons || {};
  const changeStage = (s) => {
    if (s === "lost") { setAskLost(true); return; }
    setAskLost(false);
    update({ stage: s });
  };
  return (
    <section className="panel ba-detail eqa-detail" aria-labelledby="lda-h">
      <div className="panel-head">
        <h2 id="lda-h">{d.ref} · {d.name || d.email}
          <span className={`tag ${TONE[d.stage] || ""}`}>{STAGE[d.stage]}</span>
          {d.hot && <span className="tag lda-hot">Hot</span>}</h2>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      <Owner d={d} meta={meta} busy={busy} run={run} />

      {ok ? (
        <div className="eqa-contact">
          {d.mobile && <a className="btn btn-primary btn-sm" href={`tel:+91${d.mobile}`}>Call +91 {d.mobile}</a>}
          {d.mobile && <a className="btn btn-ghost btn-sm" href={wa} target="_blank" rel="noreferrer">WhatsApp</a>}
          {d.email && <a className="btn btn-ghost btn-sm" href={`mailto:${d.email}?subject=${encodeURIComponent(`Your 9paisa loan request ${d.ref}`)}`}>Email</a>}
        </div>
      ) : (
        <p className="lda-noconsent" role="note">Has not asked to be contacted yet. Call, WhatsApp and messages open once they tap
          "Yes, contact me" on their answer. You can still keep notes and set the stage.</p>
      )}

      <dl className="ba-dl">
        <div><dt>Created</dt><dd>{when(d.created)} · {d.source_label}</dd></div>
        <div><dt>Email</dt><dd>{d.email || "—"}</dd></div>
        <div><dt>Mobile</dt><dd>{d.mobile ? `+91 ${d.mobile}` : "—"}</dd></div>
        <div><dt>Consent</dt><dd className="small">{ok ? `Given ${when(d.consent_at)} ${d.consent_source === "enquiry" ? "on the enquiry form" : "with \"Yes, contact me\""} (version ${d.consent_version})` : "Not asked yet"}</dd></div>
      </dl>

      <h3 className="eqa-h3">{d.cases.length > 1 ? `Cases (${d.cases.length}, newest first)` : "Case"}</h3>
      {[...d.cases].reverse().map((c, i) => <CaseBox key={c.id} c={c} n={d.cases.length > 1 ? d.cases.length - i : 0} />)}

      <LenderLog d={d} busy={busy} run={run} />
      <Documents d={d} busy={busy} run={run} />

      {d.suggested_stage && (
        <p className="lda-suggest" role="status">The lender log and documents point to <b>{STAGE[d.suggested_stage]}</b>.
          <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => update({ stage: d.suggested_stage }, `Moved to ${STAGE[d.suggested_stage]}.`)}>
            Move to {STAGE[d.suggested_stage]}</button></p>
      )}
      <div className="eqa-controls">
        <label>Stage
          <select value={askLost ? "lost" : d.stage} disabled={busy} onChange={(e) => changeStage(e.target.value)}>
            {Object.entries(STAGE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        {askLost && (
          <>
            <label>Why lost
              <select value={lostReason} onChange={(e) => setLostReason(e.target.value)}>
                <option value="">Choose…</option>
                {Object.entries(lost).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <button className="btn btn-primary btn-sm" disabled={busy || !lostReason}
                    onClick={() => { update({ stage: "lost", lost_reason: lostReason }, "Marked Lost."); setAskLost(false); }}>Mark lost</button>
            <button className="btn btn-ghost btn-sm" onClick={() => setAskLost(false)}>Cancel</button>
          </>
        )}
        <label>Follow up on
          <input type="date" value={d.follow_up || ""} min={today()} disabled={busy} onChange={(e) => update({ follow_up: e.target.value })} />
        </label>
        {d.follow_up && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => update({ follow_up: "" })}>Clear date</button>}
        <label className="lda-hot-toggle"><input type="checkbox" checked={!!d.hot} disabled={busy} onChange={(e) => update({ hot: e.target.checked })} /> Hot</label>
      </div>
      {d.stage === "lost" && d.lost_reason && <p className="small muted">Lost: {lost[d.lost_reason] || d.lost_reason}</p>}

      <div className="eqa-write">
        <div className="eqa-tabs" role="tablist">
          <button role="tab" aria-selected={mode === "message"} className={mode === "message" ? "on" : ""} disabled={!ok} onClick={() => setMode("message")}>Message customer</button>
          <button role="tab" aria-selected={mode === "call"} className={mode === "call" ? "on" : ""} disabled={!ok} onClick={() => setMode("call")}>Log a call</button>
          <button role="tab" aria-selected={mode === "note"} className={mode === "note" ? "on" : ""} onClick={() => setMode("note")}>Internal note</button>
        </div>
        {(mode === "note" || ok) && <>
          {mode === "call" && (
            <label className="lda-outcome">How did it go
              <select value={outcome} onChange={(e) => setOutcome(e.target.value)}>
                {Object.entries(meta?.call_outcomes || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
          )}
          <textarea rows={4} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)}
            placeholder={mode === "message" ? "What the customer should know or do next. They get this by email and WhatsApp."
              : mode === "call" ? "What was agreed (optional): documents to send, a time to call back…"
              : "Only admins see notes."} />
          <div className="row-gap">
            {mode === "message" && <>
              <label className="small"><input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} /> Email</label>
              <label className="small"><input type="checkbox" checked={whatsapp} onChange={(e) => setWhatsapp(e.target.checked)} /> WhatsApp</label>
            </>}
            <button className="btn btn-primary btn-sm" disabled={busy || (mode !== "call" && !text.trim())} onClick={send}>
              {mode === "message" ? "Send message" : mode === "call" ? "Log call" : "Save note"}</button>
          </div>
          {mode === "message" && <p className="hint">Never ask for OTPs, passwords or fees.</p>}
        </>}
        {mode !== "note" && !ok && <p className="hint">Opens once the customer asks to be contacted.</p>}
      </div>
      {done && <p className="ok-msg" role="status">{done}</p>}
      {manualWa && <p className="eqa-wa"><a className="btn btn-primary btn-sm" href={waLink(d.mobile, manualWa)} target="_blank" rel="noreferrer"
        onClick={() => setManualWa("")}>Send this message on WhatsApp</a> <span className="small muted">Opens your WhatsApp with the message typed in.</span></p>}
      {err && <p className="err" role="alert">{err}</p>}

      <h3 className="eqa-h3">History</h3>
      {d.events.length ? <ol className="eqa-timeline">{[...d.events].reverse().map((e) => <Event key={e.id} e={e} lost={lost} />)}</ol>
        : <p className="muted small">Nothing yet.</p>}
    </section>
  );
}

// The board: one column per stage; drag a card to another column (or pick the stage on the card, on a phone).
// Lost needs a reason, so dropping on Lost opens the lead.
function Board({ leads, openId, onOpen, onMove }) {
  const [over, setOver] = useState("");
  const drop = (e, s) => {
    e.preventDefault(); setOver("");
    const id = Number(e.dataTransfer.getData("text/plain"));
    const lead = leads.find((x) => x.id === id);
    if (lead && lead.stage !== s) onMove(id, s);
  };
  return (
    <div className="lda-board" aria-label="Leads by stage">
      {Object.entries(STAGE).map(([s, label]) => {
        const col = leads.filter((x) => x.stage === s);
        return (
          <section key={s} className={`lda-col ${over === s ? "over" : ""}`} aria-label={label}
                   onDragOver={(e) => { e.preventDefault(); setOver(s); }} onDragLeave={() => setOver("")} onDrop={(e) => drop(e, s)}>
            <p className="lda-col-h"><span className={`tag ${TONE[s] || ""}`}>{label}</span> <b>{col.length}</b></p>
            {col.map((x) => (
              <article key={x.id} className={`lda-card ${openId === x.id ? "on" : ""}`} draggable
                       onDragStart={(e) => e.dataTransfer.setData("text/plain", String(x.id))}>
                <button className="link lda-card-name" onClick={() => onOpen(x.id)}>{x.name || x.email}</button>
                {x.hot && <span className="tag lda-hot">Hot</span>}
                <p className="small">{CASE_LABEL(x.case)}{x.case?.city ? ` · ${x.case.city}` : ""}
                  {x.case?.amount_asked && <span className="muted"> · {x.case.amount_asked}</span>}</p>
                <p className="small muted">{x.ref} · {x.owner_name || "Unassigned"}</p>
                {x.follow_up && <p className={`small ${followTone(x.follow_up)}`}>Follow up {day(x.follow_up)}</p>}
                <select className="lda-card-move" value={x.stage} aria-label={`Move ${x.ref}`} onChange={(e) => onMove(x.id, e.target.value)}>
                  {Object.entries(STAGE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </article>
            ))}
          </section>
        );
      })}
    </div>
  );
}

const PERIODS = [["30", "30 days"], ["90", "90 days"], ["365", "1 year"], ["all", "All time"]];

function inr(n) {
  const v = Number(n) || 0;
  if (v >= 1e7) return `₹${(v / 1e7).toFixed(2).replace(/\.?0+$/, "")} crore`;
  if (v >= 1e5) return `₹${(v / 1e5).toFixed(1).replace(/\.0$/, "")} lakh`;
  return `₹${v.toLocaleString("en-IN")}`;
}

function hours(h) {
  if (h == null) return "—";
  if (h < 1) return "Under 1 hour";
  if (h < 48) return `${Math.round(h)} hour${Math.round(h) === 1 ? "" : "s"}`;
  return `${Math.round(h / 24)} days`;
}

// one measure per chart, so one hue; the number is written on every row (the chart is also its own table)
function Bars({ title, rows, total, empty = "None yet.", note }) {
  const max = Math.max(1, ...rows.map((r) => r.n));
  return (
    <div className="lda-rep-card">
      <h3>{title}</h3>
      {rows.length === 0 ? <p className="muted small">{empty}</p> : (
        <ul className="lda-bars">
          {rows.map((r) => {
            const pct = total ? Math.round((100 * r.n) / total) : null;
            return (
              <li key={r.key ?? r.label} title={`${r.label}: ${r.n}${pct != null ? ` (${pct}% of ${total})` : ""}`}>
                <span className="lda-bar-name">{r.label}</span>
                <span className="lda-bar" aria-hidden="true"><span style={{ width: `${(100 * r.n) / max}%` }} /></span>
                <span className="lda-bar-num">{r.n}{pct != null && <small> {pct}%</small>}</span>
              </li>
            );
          })}
        </ul>
      )}
      {note && <p className="muted small lda-rep-note">{note}</p>}
    </div>
  );
}

function Reports() {
  const [period, setPeriod] = useState("90");
  const [r, setR] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    api.adminLeadsReport(period).then((d) => { if (live) { setR(d); setError(""); } })
      .catch((e) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [period]);
  const fc = r?.first_contact || {};
  return (
    <div className="lda-rep">
      <div className="lda-rep-head">
        <div className="lda-seg" role="group" aria-label="Period">
          {PERIODS.map(([k, label]) => (
            <button key={k} aria-pressed={period === k} onClick={() => setPeriod(k)}>{label}</button>
          ))}
        </div>
        <span className="muted small">Leads created in this period{r?.scope === "own" ? ": yours and unassigned ones" : ", whole team"}.</span>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {r && (<>
        <div className="lda-kpis">
          <div className="lda-kpi"><span>Leads</span><b>{r.total}</b></div>
          <div className="lda-kpi"><span>Disbursed</span><b>{r.conversion == null ? "—" : `${r.conversion}%`}</b>
            <small>{r.funnel.at(-1)?.n ?? 0} of {r.total}</small></div>
          <div className="lda-kpi"><span>First contact (median)</span><b>{hours(fc.median_hours)}</b>
            <small>{fc.contacted ? `${fc.within_day} of ${fc.contacted} within a day` : "No calls or messages yet"}</small></div>
          <div className={`lda-kpi ${fc.waiting ? "lda-kpi-warn" : ""}`}><span>Asked, not contacted yet</span><b>{fc.waiting ?? 0}</b>
            <small>Open leads with consent</small></div>
        </div>
        <div className="lda-rep-grid">
          <Bars title="Funnel: leads that reached each stage" total={r.total}
                rows={r.funnel.map((f) => ({ key: f.stage, label: STAGE[f.stage], n: f.n }))}
                note="A lead sanctioned and later lost still counts as sanctioned." />
          <Bars title={`Lost reasons (${r.lost_total})`} rows={r.lost_reasons} total={r.lost_total} empty="No lost leads." />
          <Bars title="By source" rows={r.by_source} total={r.total} />
          <Bars title="By loan type" rows={r.by_loan_type} total={r.total} />
          <Bars title="By city" rows={r.by_city} total={r.total} />
          <div className="lda-rep-card">
            <h3>Follow-ups due today and overdue (open leads)</h3>
            {r.follow_ups.length === 0 ? <p className="muted small">Nothing due.</p> : (
              <table className="lda-rep-table">
                <thead><tr><th>Owner</th><th>Overdue</th><th>Today</th></tr></thead>
                <tbody>{r.follow_ups.map((o) => (
                  <tr key={o.owner_id ?? "none"}><td>{o.label}</td>
                    <td className={o.overdue ? "err" : ""}>{o.overdue}</td><td>{o.due}</td></tr>
                ))}</tbody>
              </table>
            )}
          </div>
        </div>
        <div className="lda-rep-card">
          <h3>Lenders: logins, sanctions and disbursals</h3>
          {r.lenders.length === 0 ? <p className="muted small">No lender logins yet.</p> : (
            <div className="table-wrap">
              <table className="lda-rep-table">
                <thead><tr><th>Lender</th><th>Logins</th><th>Sanctioned</th><th>Amount sanctioned</th><th>Disbursed</th><th>Amount disbursed</th></tr></thead>
                <tbody>{r.lenders.map((x) => (
                  <tr key={x.lender}><td>{x.lender}</td><td>{x.logins}</td><td>{x.sanctioned}</td>
                    <td>{x.sanctioned_amount ? inr(x.sanctioned_amount) : "—"}</td><td>{x.disbursed}</td>
                    <td>{x.disbursed_amount ? inr(x.disbursed_amount) : "—"}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </div>
      </>)}
    </div>
  );
}

export default function LeadsAdmin() {
  const [view, setView] = useState("open");
  const [stage, setStage] = useState("");
  const [source, setSource] = useState("");
  const [loanType, setLoanType] = useState("");
  const [q, setQ] = useState("");
  const [owner, setOwner] = useState("");
  const [layout, setLayout] = useState("list");       // list | board
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);
  const [exporting, setExporting] = useState(false);
  const latest = useRef(0);
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.adminLeads({ view, stage, source, loan_type: loanType, q: q.trim(), owner })
      .then((d) => { if (n === latest.current) { setData(d); setError(""); } })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, [view, stage, source, loanType, q, owner]);
  useEffect(() => { const t = setTimeout(load, q ? 300 : 0); return () => clearTimeout(t); }, [load, q]);
  const c = data?.counts || {};
  const pick = (v) => { setView(v); setOpen(null); };
  const reports = layout === "reports";
  async function exportCsv() {
    setExporting(true);
    try {
      const { blob, name } = await api.adminLeadsCsv({ view, stage, source, loan_type: loanType, q: q.trim(), owner });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setError("");
    } catch (e) {
      setError(e.message);
    } finally {
      setExporting(false);
    }
  }
  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Leads {c.hot > 0 && <span className="count">{c.hot} hot</span>}</h2>
          <div className="eqa-tabs" role="tablist" aria-label="Layout">
            <button role="tab" aria-selected={layout === "list"} className={layout === "list" ? "on" : ""} onClick={() => setLayout("list")}>List</button>
            <button role="tab" aria-selected={layout === "board"} className={layout === "board" ? "on" : ""} onClick={() => setLayout("board")}>Board</button>
            <button role="tab" aria-selected={reports} className={reports ? "on" : ""} onClick={() => { setLayout("reports"); setOpen(null); }}>Reports</button>
          </div>
          {!reports && data?.me?.admin && (
            <button className="btn btn-ghost btn-sm" onClick={exportCsv} disabled={exporting}
                    title="Download the leads in this view, with these filters, as a spreadsheet (CSV). Each lead's history records the export.">
              {exporting ? "Exporting…" : "Export CSV"}</button>
          )}
          {!reports && <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>}
        </div>
        {reports ? <Reports /> : (<>
        <div className="lda-chips" role="tablist" aria-label="Lead views">
          {VIEWS.map(([k, label]) => (
            <button key={k} role="tab" aria-selected={view === k} className={`lda-chip ${view === k ? "on" : ""} ${k === "overdue" && c.overdue ? "lda-chip-warn" : ""}`}
                    onClick={() => pick(k)}>{label} <b>{c[k] ?? 0}</b></button>
          ))}
        </div>
        <div className="lda-filters">
          <select value={stage} onChange={(e) => { setStage(e.target.value); setOpen(null); }} aria-label="Stage">
            <option value="">Every stage</option>
            {Object.entries(STAGE).map(([k, v]) => <option key={k} value={k}>{v} ({c[k] ?? 0})</option>)}
          </select>
          <select value={source} onChange={(e) => { setSource(e.target.value); setOpen(null); }} aria-label="Source">
            <option value="">Every source</option>
            {Object.entries(data?.sources || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <select value={loanType} onChange={(e) => { setLoanType(e.target.value); setOpen(null); }} aria-label="Loan type">
            <option value="">Every loan type</option>
            {(data?.loan_types || []).map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
          <select value={owner} onChange={(e) => { setOwner(e.target.value); setOpen(null); }} aria-label="Owner">
            <option value="">{data?.me?.admin ? "Everyone's leads" : "Mine and unassigned"}</option>
            <option value="me">My leads ({c.mine ?? 0})</option>
            <option value="none">Unassigned ({c.unassigned ?? 0})</option>
            {data?.me?.admin && (data?.staff || []).filter((s) => s.id !== data.me.id).map((s) => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
          </select>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="LD-0001, name, mobile, email, city"
                 aria-label="Search leads" maxLength={80} />
        </div>
        <p className="hint">General Users' loan requests from New Chat and "Find suitable banks". <b>Hot</b> = they tapped
          "Yes, contact me". Call or message only those who asked to be contacted.
          {data?.mode === "admins" && " Only admins see this list (LEADS_CRM=admins)."}</p>
        {error && <p className="err" role="alert">{error}</p>}
        {data && layout === "board" && <Board leads={data.leads} openId={open} onOpen={setOpen}
          onMove={(id, s) => (s === "lost" ? setOpen(id) : api.adminLeadUpdate(id, { stage: s }).then(load).catch((e) => setError(e.message)))} />}
        {data && layout === "list" && (data.leads.length === 0 ? <p className="empty">Nothing here.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Last activity</th><th>Customer</th><th>Loan</th><th>Owner</th><th>Stage</th></tr></thead>
              <tbody>{data.leads.map((x) => (
                <tr key={x.id} className={open === x.id ? "on" : ""}>
                  <td className="small nowrap" data-label="Last activity">{when(x.updated)}<div className="muted">{x.ref}</div></td>
                  <td data-label="Customer"><button className="link" onClick={() => setOpen(x.id)}>{x.name || x.email}</button>
                    {x.hot && <span className="tag lda-hot">Hot</span>}
                    {!x.consented && <span className="tag off lda-tag">Not asked</span>}
                    <div className="small muted">{x.mobile ? `+91 ${x.mobile} · ` : ""}{x.email}</div></td>
                  <td className="small" data-label="Loan">{x.case ? <>
                    <b>{CASE_LABEL(x.case)}</b>{x.case.city ? ` · ${x.case.city}` : ""}
                    <div className="muted">{[x.case.amount_asked && `asked ${x.case.amount_asked}`,
                      x.case.summary?.eligible && `eligible about ${x.case.summary.eligible}`].filter(Boolean).join(" · ")}
                      {x.case.n > 1 ? ` · ${x.case.n} cases` : ""}</div></> : "—"}</td>
                  <td className="small" data-label="Owner">{x.owner_name || <span className="muted">Unassigned</span>}<div className="muted">{x.source_label}</div></td>
                  <td className="small" data-label="Stage"><span className={`tag ${TONE[x.stage] || ""}`}>{STAGE[x.stage]}</span>
                    {x.follow_up && <div className={followTone(x.follow_up)}>Follow up {day(x.follow_up)}</div>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ))}
        </>)}
      </section>
      {open && <Detail id={open} meta={data} onChanged={load} onClose={() => setOpen(null)} />}
    </>
  );
}
