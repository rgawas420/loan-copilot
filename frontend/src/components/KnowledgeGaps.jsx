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
        <div><dt>Gaps it answers</dt><dd>{d.gaps.length ? d.gaps.map((g) => `#${g.id} ${g.gap_type.toLowerCase().replace(/_/g, " ")} (${g.hits} ${g.hits === 1 ? "time" : "times"}, ${g.status})`).join("; ") : "—"}</dd></div>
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

export function VerificationRequests({ initial = null }) {
  const [status, setStatus] = useState("open");
  const [mine, setMine] = useState(false);
  const [data, setData] = useState(null);
  const [meta, setMeta] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(initial);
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

// ------------------------------------------------------------------ Stage 6: the dashboard and the gaps (admins)
const GAP_TONE = { open: "warn", in_progress: "warn", resolved: "ok", dismissed: "off" };
// app/services/kg_diagnosis.py RESULTS: why a lender's policy is missing
const DIAG = { missing: "Genuinely missing", ingestion: "Ingestion problem", retrieval: "Retrieval problem",
               outdated: "Outdated", covered: "Covered now", not_applicable: "Not a knowledge-base gap" };
const DIAG_TONE = { missing: "warn", ingestion: "warn", retrieval: "warn", outdated: "warn", covered: "ok", not_applicable: "off" };
const STEP_MARK = { ok: "✓", problem: "✗", unknown: "?" };

function Diagnosis({ d }) {
  if (!d) return null;
  return (
    <div className="kg-diagnosis">
      <p><b>Why it is missing:</b> <span className={`tag ${DIAG_TONE[d.result] || ""}`}>{d.label}</span>
        <span className="small muted"> · {when(d.diagnosed_at)}</span></p>
      <ul>{d.steps.map((s, i) => (
        <li key={i} className={`kg-step ${s.status}`}><span aria-label={s.status}>{STEP_MARK[s.status]}</span> <b>{s.step}</b>: {s.detail}</li>
      ))}</ul>
      <p className="small"><b>Next:</b> {d.next}</p>
    </div>
  );
}
const fmtN = (n) => (n == null ? "–" : Number(n).toLocaleString("en-IN"));

function Filters({ f, setF, types, statuses }) {
  const [draft, setDraft] = useState(f);
  const set = (k) => (e) => setDraft({ ...draft, [k]: e.target.value });
  const apply = (e) => { e.preventDefault(); setF(draft); };
  return (
    <form className="kg-filters" onSubmit={apply} aria-label="Filters">
      <input value={draft.lender} onChange={set("lender")} placeholder="Lender" aria-label="Lender" maxLength={120} />
      <input value={draft.loan_type} onChange={set("loan_type")} placeholder="Loan type" aria-label="Loan type" maxLength={60} />
      <input value={draft.location} onChange={set("location")} placeholder="City or district" aria-label="Location" maxLength={80} />
      <select value={draft.gap_type} onChange={set("gap_type")} aria-label="Gap type">
        <option value="">Every gap type</option>{Object.entries(types || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <select value={draft.status} onChange={set("status")} aria-label="Gap status">
        <option value="">Not dismissed</option>{Object.entries(statuses || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <button className="btn btn-ghost btn-sm" type="submit">Apply</button>
    </form>
  );
}

function Tile({ label, value, sub }) {
  return (
    <div className="kpi">
      <div className="kpi-top"><span className="kpi-label">{label}</span></div>
      <b className="kpi-value">{fmtN(value)}</b>
      {sub && <span className="kpi-sub">{sub}</span>}
    </div>
  );
}

function Dashboard({ f, onLender }) {
  const [s, setS] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { setS(null); api.kgSummary(f).then(setS).catch((e) => setErr(e.message)); }, [f]);
  if (err) return <p className="err" role="alert">{err}</p>;
  if (!s) return <p className="muted">Loading…</p>;
  const g = s.gaps, r = s.requests;
  return (
    <>
      <div className="kpis">
        <Tile label="Knowledge gaps" value={g.total} sub={`${fmtN(g.open)} open`} />
        <Tile label="Verification requested" value={g.in_progress} sub={`${fmtN(r.pending)} requests pending`} />
        <Tile label="Under review" value={r.under_review} sub={`${fmtN(r.waiting_for_admin)} waiting for an admin`} />
        <Tile label="Resolved" value={g.resolved} sub={`${fmtN(r.published)} requests published`} />
        <Tile label="Retrieval failures" value={s.retrieval_failures} sub="Policy could not be read" />
        <Tile label="Outdated policies" value={s.outdated} sub="Not verified recently" />
        <Tile label="Conflicting facts" value={s.conflicts} sub="Approved values disagree" />
      </div>
      {Object.keys(s.diagnosed || {}).length > 0 && (
        <p className="hint">Open gaps checked for why they are missing: {Object.entries(s.diagnosed)
          .map(([k, n]) => `${DIAG[k] || k} ${fmtN(n)}`).join(" · ")}.</p>
      )}
      <section className="panel">
        <div className="panel-head"><h2>Most-met missing lender policies</h2></div>
        {s.top_missing.length === 0 ? <p className="empty">None open.</p> : (
          <div className="md-table"><table>
            <thead><tr><th>Lender</th><th>Loan type</th><th>Times met</th><th>Status</th><th>Last met</th></tr></thead>
            <tbody>{s.top_missing.map((x) => (
              <tr key={x.id}><td><button className="linkish" onClick={() => onLender(x.lender)}>{x.lender}</button></td>
                <td>{x.loan_type || "—"}</td><td>{fmtN(x.hits)}</td><td>{x.status === "in_progress" ? "Verification requested" : "Open"}</td>
                <td>{when(x.last_seen)}</td></tr>))}</tbody>
          </table></div>
        )}
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Loan types with the least coverage</h2></div>
        <p className="hint">Lenders the app could not conclude on for each loan type (no policy, outdated, conflicting or unreadable).</p>
        {s.loan_types.length === 0 ? <p className="empty">None open.</p> : (
          <div className="md-table"><table>
            <thead><tr><th>Loan type</th><th>Lenders without a usable policy</th><th>Times met</th></tr></thead>
            <tbody>{s.loan_types.map((x) => <tr key={x.loan_type}><td>{x.loan_type}</td><td>{fmtN(x.lenders)}</td><td>{fmtN(x.hits)}</td></tr>)}</tbody>
          </table></div>
        )}
      </section>
    </>
  );
}

function GapDetail({ id, conversions, onChanged, onClose, onRequest }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const load = useCallback(() => api.kgGap(id).then(setD).catch((e) => setErr(e.message)), [id]);
  useEffect(() => { setD(null); setDone(""); load(); }, [load]);
  function download(text, name, type) {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const a = document.createElement("a");
    a.href = url; a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function convert(kind) {
    setBusy(true); setErr(""); setDone("");
    try {
      const r = await api.kgGapConvert(id, kind);
      if (r.text) download(r.text, r.filename, kind === "facts_csv" ? "text/csv" : "text/yaml");
      setDone(`${r.label}: ${r.ref}.`);
      await load();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  async function diagnose() {
    setBusy(true); setErr(""); setDone("");
    try { const r = await api.kgGapDiagnose(id); setD({ ...d, diagnosis: r, diagnosis_result: r.result }); onChanged(); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  async function status(to) {
    setBusy(true); setErr(""); setDone("");
    try { setD(await api.kgGapStatus(id, to, note)); setNote(""); onChanged(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  async function request() {
    setBusy(true); setErr("");
    try {
      const r = await api.kgRequestCreate({ lender: d.lender, loan_type: d.loan_type, fields: d.policy_fields, gap_ids: [d.id] });
      onRequest(r.id);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  if (err && !d) return <section className="panel"><p className="err" role="alert">{err}</p></section>;
  if (!d) return <section className="panel"><p className="muted">Loading…</p></section>;
  return (
    <section className="panel kg-detail" aria-labelledby="kg-gap-h">
      <div className="panel-head">
        <h2 id="kg-gap-h">Gap #{d.id} · {d.lender || "Knowledge base"}{d.loan_type ? ` · ${d.loan_type}` : ""}{" "}
          <span className={`tag ${GAP_TONE[d.status] || ""}`}>{d.status_label}</span></h2>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      <dl className="ba-dl">
        <div><dt>Type</dt><dd>{d.type_label}</dd></div>
        <div><dt>Policy fields</dt><dd>{d.policy_fields.join(", ") || "—"}</dd></div>
        <div><dt>Why</dt><dd>{d.reason || "—"}</dd></div>
        <div><dt>Met</dt><dd>{fmtN(d.hits)} {d.hits === 1 ? "time" : "times"}, {when(d.first_seen)} to {when(d.last_seen)}</dd></div>
        {d.resolution_note && <div><dt>Resolution</dt><dd>{d.resolution_note}</dd></div>}
      </dl>
      {d.hits_recent.length > 0 && (
        <details className="ba-history">
          <summary>Where it was met ({d.hits_recent.length} recent)</summary>
          <ol>{d.hits_recent.map((h) => (
            <li key={h.id}>{when(h.ts)} · {h.source}{h.location ? ` · ${h.location}` : ""}
              {h.customer_fields.length > 0 && ` · details still needed: ${h.customer_fields.join(", ")}`}
              {h.sources.length > 0 && ` · read: ${h.sources.join("; ")}`}</li>))}</ol>
        </details>
      )}
      <Diagnosis d={d.diagnosis} />
      <div className="row-gap">
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={diagnose}>
          {busy ? "Checking…" : d.diagnosis ? "Check again" : "Why is it missing?"}</button>
        <span className="small muted">Checks the rules, the documents, their tags, versions and indexing, then runs the search (no AI call).</span>
      </div>
      <h3>Turn into</h3>
      <div className="row-gap kg-convert">
        {Object.entries(conversions || {}).map(([k, v]) => (
          <button key={k} className="btn btn-ghost btn-sm" disabled={busy} onClick={() => convert(k)}>{v}</button>))}
        {d.lender && !d.request_id && d.status !== "dismissed" && (
          <button className="btn btn-primary btn-sm" disabled={busy} onClick={request}>Ask the lender's RM</button>)}
      </div>
      {d.conversions.length > 0 && (
        <p className="small muted">Done: {d.conversions.map((c) => `${c.label} (${c.ref}, ${when(c.ts)})`).join("; ")}</p>)}
      <div className="row-gap kg-gap-status">
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (needed to dismiss)" aria-label="Note" maxLength={300} />
        {d.status !== "resolved" && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => status("resolved")}>Mark resolved</button>}
        {d.status !== "dismissed" && <button className="btn btn-ghost btn-sm" disabled={busy || !note.trim()} onClick={() => status("dismissed")}>Dismiss</button>}
        {["resolved", "dismissed"].includes(d.status) && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => status("open")}>Reopen</button>}
      </div>
      {done && <p className="ok-msg" role="status">{done}</p>}
      {err && <p className="err" role="alert">{err}</p>}
    </section>
  );
}

function GapList({ f, onRequest }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(null);
  const load = useCallback(() => api.kgGaps(f).then((d) => { setData(d); setErr(""); }).catch((e) => setErr(e.message)), [f]);
  useEffect(() => { load(); }, [load]);
  return (
    <>
      {open && <GapDetail id={open} conversions={data?.conversions} onChanged={load} onClose={() => setOpen(null)} onRequest={onRequest} />}
      <section className="panel">
        <div className="panel-head"><h2>Gaps {data && <span className="count">{data.gaps.length}</span>}</h2></div>
        {err && <p className="err" role="alert">{err}</p>}
        {data && (data.gaps.length === 0 ? <p className="empty">No gaps match.</p> : (
          <div className="md-table"><table>
            <thead><tr><th>#</th><th>Lender</th><th>Loan type</th><th>Type</th><th>Fields</th><th>Met</th><th>Where</th><th>Why</th><th>Status</th></tr></thead>
            <tbody>{data.gaps.map((g) => (
              <tr key={g.id} className={open === g.id ? "on" : ""}>
                <td><button className="linkish" onClick={() => setOpen(g.id)}>{g.id}</button></td>
                <td>{g.lender || "—"}</td><td>{g.loan_type || "—"}</td><td>{g.type_label}</td>
                <td>{g.policy_fields.join(", ") || "—"}</td><td>{fmtN(g.hits)}</td><td>{g.locations.join(", ") || "—"}</td>
                <td>{g.diagnosis_result ? DIAG[g.diagnosis_result] || g.diagnosis_result : <span className="muted">Not checked</span>}</td>
                <td><span className={`tag ${GAP_TONE[g.status] || ""}`}>{g.status_label}</span></td>
              </tr>))}</tbody>
          </table></div>
        ))}
      </section>
    </>
  );
}

const EMPTY = { lender: "", loan_type: "", location: "", gap_type: "", status: "" };
// app/services/knowledge_gaps.py TYPE_LABELS and STATUSES
const GAP_TYPES = { CUSTOMER_DATA_MISSING: "Customer detail missing", LENDER_POLICY_MISSING: "Lender policy missing",
                    RETRIEVAL_FAILURE: "Could not be read", POLICY_OUTDATED: "Policy outdated",
                    POLICY_CONFLICT: "Policy conflict", SOURCE_VERIFICATION_REQUIRED: "Source verification required" };
const GAP_STATUSES = { open: "Open", in_progress: "Verification requested", resolved: "Resolved", dismissed: "Dismissed" };

export default function KnowledgeGaps() {
  const [view, setView] = useState("dashboard");
  const [f, setF] = useState(EMPTY);
  const [fkey, setFkey] = useState(0);                   // remounts the filter form when a lender link sets it
  const [made, setMade] = useState(null);                // a request just made from a gap: opened on its tab
  const tab = (id, label) => (
    <button role="tab" aria-selected={view === id} className={view === id ? "on" : ""} onClick={() => setView(id)}>{label}</button>);
  return (
    <div className="kg-page">
      <div className="fb-views" role="tablist">
        {tab("dashboard", "Dashboard")}{tab("gaps", "Gaps")}{tab("requests", "Verification requests")}
      </div>
      {view !== "requests" && <Filters key={fkey} f={f} setF={setF} types={GAP_TYPES} statuses={GAP_STATUSES} />}
      {view === "dashboard" && <Dashboard f={f} onLender={(l) => { setF({ ...EMPTY, lender: l }); setFkey((n) => n + 1); setView("gaps"); }} />}
      {view === "gaps" && <GapList f={f} onRequest={(id) => { setMade(id); setView("requests"); }} />}
      {view === "requests" && <VerificationRequests initial={made} />}
    </div>
  );
}
