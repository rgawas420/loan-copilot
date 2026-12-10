import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";

// Admin > Quality > Knowledge gaps (KNOWLEDGE_GAPS_PROMPT.md phases 6-7), also on the Support desk for Support
// Managers. Stage 5: lender policy verification requests. Staff create a request (lender, loan type, the policy
// fields missing), assign an owner and the RM asked, record the RM's reply and add evidence, then send it for admin
// verification. Only admins verify, publish (through approved policy facts or an approved Knowledge Base upload: an
// RM's reply is never policy by itself), reject or expire. The server decides who may do what (moves).

const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
const kb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((n || 0) / 1024))} KB`);
const TONE = { PENDING: "warn", UNDER_REVIEW: "warn", EVIDENCE_RECEIVED: "warn", ADMIN_VERIFICATION: "warn",
               NEEDS_MORE_INFORMATION: "warn", VERIFIED: "ok", PUBLISHED: "ok", REJECTED: "off", EXPIRED: "off" };
const MOVE_LABEL = { UNDER_REVIEW: "Start review", EVIDENCE_RECEIVED: "Mark evidence received",
                     ADMIN_VERIFICATION: "Send for admin verification", NEEDS_MORE_INFORMATION: "Ask for more information",
                     VERIFIED: "Verify", PUBLISHED: "Publish", REJECTED: "Reject", EXPIRED: "Expire" };
const NEEDS_NOTE = ["REJECTED", "NEEDS_MORE_INFORMATION"];

function NewRequest({ meta, onMade, onCancel }) {
  const [f, setF] = useState({ lender: "", loan_type: "", fields: "", context: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  async function save() {
    setBusy(true); setErr("");
    try {
      const r = await api.kgRequestCreate({ lender: f.lender.trim(), loan_type: f.loan_type,
        fields: f.fields.split(",").map((x) => x.trim()).filter(Boolean), context: f.context });
      onMade(r.id);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  return (
    <section className="panel" aria-labelledby="kg-new-h">
      <div className="panel-head"><h2 id="kg-new-h">New verification request</h2>
        <button className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button></div>
      <div className="kg-form">
        <label><span>Lender</span><input value={f.lender} onChange={set("lender")} maxLength={120} autoFocus /></label>
        <label><span>Loan type</span>
          <select value={f.loan_type} onChange={set("loan_type")}>
            <option value="">Any</option>{(meta?.loan_types || []).map((t) => <option key={t}>{t}</option>)}
          </select></label>
        <label><span>Policy fields missing (comma separated)</span>
          <input value={f.fields} onChange={set("fields")} placeholder="ltv, foir, min_cibil" /></label>
        <label><span>Case context</span>
          <textarea rows={3} value={f.context} onChange={set("context")} maxLength={4000}
                    placeholder="Loan type, city, profile. Never a customer's name, number or figures." /></label>
      </div>
      {err && <p className="err" role="alert">{err}</p>}
      <button className="btn btn-primary btn-sm" disabled={busy || !f.lender.trim()} onClick={save}>
        {busy ? "Saving…" : "Create request"}</button>
    </section>
  );
}

function Detail({ id, meta, onChanged, onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [act, setAct] = useState(null);                 // the status move being written
  const [note, setNote] = useState("");
  const [via, setVia] = useState("policy_facts");
  const [ref, setRef] = useState("");
  const [reply, setReply] = useState("");
  const [who, setWho] = useState({ owner_id: "", rm_name: "", rm_contact: "" });
  const file = useRef(null);
  const load = useCallback(() => api.kgRequest(id).then((x) => {
    setD(x); setErr("");
    setWho({ owner_id: x.owner_id || "", rm_name: x.rm_name || "", rm_contact: x.rm_contact || "" });
  }).catch((e) => setErr(e.message)), [id]);
  useEffect(() => { setD(null); setAct(null); setDone(""); load(); }, [load]);

  async function run(fn, msg) {
    setBusy(true); setErr(""); setDone("");
    try { const r = await fn(); setD(r); setDone(msg); onChanged(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  const move = () => run(() => api.kgRequestStatus(id, { status: act, note, via, ref }), `${MOVE_LABEL[act]}: done.`)
    .then(() => { setAct(null); setNote(""); setRef(""); });

  if (err && !d) return <section className="panel"><p className="err" role="alert">{err}</p></section>;
  if (!d) return <section className="panel"><p className="muted">Loading…</p></section>;
  const closed = ["PUBLISHED", "REJECTED", "EXPIRED", "VERIFIED"].includes(d.status);
  const owner = (meta?.staff || []).find((s) => s.id === d.owner_id);
  return (
    <section className="panel kg-detail" aria-labelledby="kg-detail-h">
      <div className="panel-head">
        <h2 id="kg-detail-h">{d.number} · {d.lender}{d.loan_type ? ` · ${d.loan_type}` : ""}{" "}
          <span className={`tag ${TONE[d.status] || ""}`}>{d.status_label}</span></h2>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      <dl className="ba-dl">
        <div><dt>Policy fields missing</dt><dd>{d.fields.join(", ") || "—"}</dd></div>
        <div><dt>Case context</dt><dd>{d.context || "—"}</dd></div>
        <div><dt>Opened</dt><dd>{when(d.created)}{d.origin === "conflict" ? " (by the app: two approved values disagree)" : ""}</dd></div>
        <div><dt>Owner</dt><dd>{owner ? owner.name : "—"}</dd></div>
        <div><dt>RM asked</dt><dd>{[d.rm_name, d.rm_contact].filter(Boolean).join(" · ") || "—"}</dd></div>
        <div><dt>Gaps it answers</dt><dd>{d.gaps.length ? d.gaps.map((g) => `#${g.id} ${g.gap_type.toLowerCase().replace(/_/g, " ")} (${g.hits} times, ${g.status})`).join("; ") : "—"}</dd></div>
        {d.reason && <div><dt>Reason</dt><dd>{d.reason}</dd></div>}
        {d.published_at && <div><dt>Published</dt><dd>{when(d.published_at)} through {d.published_via_label}: {d.published_ref}</dd></div>}
      </dl>

      {!closed && d.moves.length > 0 && (
        <div className="kg-work">
          <h3>Owner and RM</h3>
          <div className="row-gap">
            <select value={who.owner_id} onChange={(e) => setWho({ ...who, owner_id: e.target.value })} aria-label="Owner">
              <option value="">No owner</option>
              {(meta?.staff || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            <input value={who.rm_name} onChange={(e) => setWho({ ...who, rm_name: e.target.value })} placeholder="RM name" maxLength={120} aria-label="RM name" />
            <input value={who.rm_contact} onChange={(e) => setWho({ ...who, rm_contact: e.target.value })} placeholder="RM phone or email" maxLength={120} aria-label="RM contact" />
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => run(() => api.kgRequestAssign(id, {
              owner_id: who.owner_id ? Number(who.owner_id) : null, rm_name: who.rm_name, rm_contact: who.rm_contact }), "Saved.")}>Save</button>
          </div>
          <h3>RM's reply</h3>
          <p className="small muted">Recorded as evidence for an admin. It never becomes policy by itself.</p>
          {d.response && <blockquote className="kg-reply">{d.response}<span className="small muted"> · {when(d.response_at)}</span></blockquote>}
          <textarea rows={3} maxLength={4000} value={reply} onChange={(e) => setReply(e.target.value)} aria-label="RM's reply" />
          <div className="row-gap">
            <button className="btn btn-ghost btn-sm" disabled={busy || !reply.trim()}
                    onClick={() => run(() => api.kgRequestResponse(id, reply), "Reply recorded.").then(() => setReply(""))}>Record the reply</button>
            <input ref={file} type="file" accept=".pdf,.xlsx,.xls,.docx,.doc" hidden
                   onChange={(e) => { const f = e.target.files[0]; e.target.value = ""; if (f) run(() => api.kgRequestFile(id, f), `${f.name} added.`); }} />
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => file.current?.click()}>Add evidence</button>
          </div>
        </div>
      )}
      {d.files.length > 0 && (
        <p className="small">Evidence: {d.files.map((f, i) => (
          <span key={f.id}>{i > 0 && " · "}<a href={api.kgRequestFileUrl(id, f.id)} target="_blank" rel="noopener noreferrer">{f.file_name}</a>
            <span className="muted"> ({kb(f.file_size)})</span></span>))}</p>
      )}

      {d.moves.length > 0 && !act && (
        <div className="row-gap kg-moves">
          {d.moves.map((m) => (
            <button key={m} className={`btn btn-sm ${["VERIFIED", "PUBLISHED", "ADMIN_VERIFICATION"].includes(m) ? "btn-primary" : "btn-ghost"}`}
                    onClick={() => { setAct(m); setNote(""); setDone(""); }}>{MOVE_LABEL[m] || m}</button>
          ))}
        </div>
      )}
      {act && (
        <div className="ba-decide">
          {act === "PUBLISHED" && (
            <>
              <p className="small">Publishing records the approval that put this policy in the app. Approve the facts in Knowledge base &gt;
                Policy facts (or the upload in Knowledge base &gt; Pending) first, then name it here.</p>
              <div className="row-gap">
                <select value={via} onChange={(e) => setVia(e.target.value)} aria-label="Published through">
                  {Object.entries(meta?.publish_via || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <input value={ref} onChange={(e) => setRef(e.target.value)} maxLength={200} aria-label="Reference"
                       placeholder={via === "policy_facts" ? "Fact numbers, e.g. 412, 413" : "Upload id"} />
              </div>
            </>
          )}
          <label className="ba-note-field">
            <span>{NEEDS_NOTE.includes(act) ? "What is wrong or still needed (required)" : "Note (optional)"}</span>
            <textarea rows={2} maxLength={4000} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="row-gap">
            <button className="btn btn-primary btn-sm" disabled={busy || (NEEDS_NOTE.includes(act) && !note.trim()) || (act === "PUBLISHED" && !ref.trim())}
                    onClick={move}>{busy ? "Saving…" : `Confirm: ${(MOVE_LABEL[act] || act).toLowerCase()}`}</button>
            <button className="link small" onClick={() => setAct(null)}>Cancel</button>
          </div>
        </div>
      )}
      {done && <p className="ok-msg" role="status">{done}</p>}
      {err && <p className="err" role="alert">{err}</p>}
      <details className="ba-history">
        <summary>History ({d.events.length})</summary>
        <ol>{d.events.map((h, i) => (
          <li key={i}>{when(h.ts)}: {h.action.replace(/_/g, " ")}{h.to_status ? ` → ${meta?.statuses?.[h.to_status] || h.to_status}` : ""}{h.note ? `: ${h.note}` : ""}</li>
        ))}</ol>
      </details>
    </section>
  );
}

function RegressionRuns() {
  const [runs, setRuns] = useState(null);
  useEffect(() => { api.kgRegression().then((r) => setRuns(r.runs)).catch(() => setRuns(null)); }, []);
  if (!runs?.length) return null;
  const r = runs[0];
  return (
    <p className={`hint kg-regression ${r.status === "failed" ? "warn" : ""}`}>
      Rules golden suite after the last policy change ({r.trigger}): <b>{r.status}</b>
      {r.passed != null && ` (${r.passed} passed${r.failed ? `, ${r.failed} failed` : ""})`} · {when(r.finished || r.started)}
      {r.status === "failed" && r.summary && <pre className="small">{r.summary}</pre>}
    </p>
  );
}

export function VerificationRequests() {
  const [status, setStatus] = useState("open");
  const [mine, setMine] = useState(false);
  const [data, setData] = useState(null);
  const [meta, setMeta] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);
  const [adding, setAdding] = useState(false);
  const latest = useRef(0);
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.kgRequests({ status, mine }).then((d) => { if (n === latest.current) { setData(d); setError(""); } })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, [status, mine]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { api.kgRequestsMeta().then(setMeta).catch(() => {}); }, []);
  const c = data?.counts || {};
  const waiting = c.ADMIN_VERIFICATION || 0;
  return (
    <>
      {data?.can_decide && <RegressionRuns />}
      {adding && <NewRequest meta={meta} onCancel={() => setAdding(false)} onMade={(id) => { setAdding(false); setOpen(id); load(); }} />}
      {open && <Detail id={open} meta={meta} onChanged={load} onClose={() => setOpen(null)} />}
      <section className="panel" aria-labelledby="kg-req-h">
        <div className="panel-head">
          <h2 id="kg-req-h">Verification requests {waiting > 0 && <span className="count">{waiting} waiting for an admin</span>}</h2>
          <div className="row-gap">
            <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Request status">
              <option value="open">Open</option>
              {Object.entries(meta?.statuses || {}).map(([k, v]) => <option key={k} value={k}>{v} ({c[k] ?? 0})</option>)}
              <option value="">All</option>
            </select>
            <label className="small"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Mine</label>
            <button className="btn btn-primary btn-sm" onClick={() => { setAdding(true); setOpen(null); }}>New request</button>
          </div>
        </div>
        <p className="hint">Ask a lender's RM for the policy the app is missing. A reply is evidence for an admin; it reaches answers only
          through approved policy facts or an approved Knowledge Base upload.</p>
        {error && <p className="err" role="alert">{error}</p>}
        {data && (data.requests.length === 0 ? <p className="empty">Nothing here.</p> : (
          <div className="md-table"><table>
            <thead><tr><th>Request</th><th>Lender</th><th>Loan type</th><th>Fields</th><th>Status</th><th>Updated</th></tr></thead>
            <tbody>{data.requests.map((r) => (
              <tr key={r.id} className={open === r.id ? "on" : ""}>
                <td><button className="linkish" onClick={() => { setOpen(r.id); setAdding(false); }}>{r.number}</button>
                  {r.origin === "conflict" && <span className="small muted"> (conflict)</span>}</td>
                <td>{r.lender}</td><td>{r.loan_type || "—"}</td><td>{r.fields.join(", ") || "—"}</td>
                <td><span className={`tag ${TONE[r.status] || ""}`}>{r.status_label}</span></td><td>{when(r.updated)}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ))}
      </section>
    </>
  );
}

export default function KnowledgeGaps() {
  return <VerificationRequests />;
}
