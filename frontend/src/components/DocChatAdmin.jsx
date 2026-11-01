import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

// Admin console: Document Chat settings (over the .env defaults), the metrics dashboard and the cleanup log.

const FIELDS = [
  ["retention_hours", "Delete unused chats after (hours)"],
  ["max_file_mb", "Largest file (MB)"],
  ["max_pages", "Most pages per file"],
  ["max_files", "Most files per chat"],
  ["retained_quota_mb", "Saved documents per user (MB)"],
  ["small_chunks", "Keyword search only up to (chunks)"],
  ["context_chars", "Document text sent per question (characters)"],
  ["specific_chars", "Passages for a specific question (characters; widened when not found)"],
];

const KINDS = {
  sweep: "Cleanup pass", cleanup_run: "Cleanup run by an admin", session_expired: "Chat expired",
  session_deleted: "Chat files deleted", session_deleted_by_user: "Chat deleted by its user",
  saved_deleted_by_user: "Saved document deleted by its user", file_deleted: "File deleted",
  file_delete_failed: "File deletion failed (will retry)",
};

const RANGES = [[24, "24 hours"], [24 * 7, "7 days"], [24 * 30, "30 days"]];

const mb = (b) => (b == null ? "–" : b < 1024 * 1024 ? `${Math.round(b / 1024)} KB` : `${(b / 1024 / 1024).toFixed(1)} MB`);
const sec = (s) => (s == null ? "–" : `${s} s`);
const pct = (x) => (x == null ? "–" : `${Math.round(x * 100)}%`);
const when = (t) => new Date(t * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

function Stat({ label, value, hint }) {
  return <div className="stat" title={hint}><span>{label}</span><b>{value ?? "–"}</b></div>;
}

function Settings() {
  const [data, setData] = useState(null);
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => api.docAdminSettings().then((d) => { setData(d); setF(d.settings); }).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!f) return <section className="panel"><h2>Settings</h2>{msg && <p className="err" role="alert">{msg}</p>}</section>;
  const set = (k, bool) => (e) => setF((x) => ({ ...x, [k]: bool ? e.target.checked : e.target.value }));
  async function save(e) {
    e.preventDefault();
    setMsg("");
    try {
      const values = Object.fromEntries(Object.entries(f).map(([k, v]) => [k, typeof v === "boolean" ? v : Number(v)]));
      const r = await api.docAdminSaveSettings(values);
      setF(r.settings); setData((d) => ({ ...d, settings: r.settings }));
      setMsg("Saved. A new retention applies to each chat from its next activity.");
    } catch (err) { setMsg(err.message); }
  }
  return (
    <form className="panel" onSubmit={save}>
      <h2>Settings</h2>
      <p className="hint">Defaults come from the server's .env (DOC_CHAT_*); values saved here replace them. Cleanup runs every {data.sweep_minutes} minutes.</p>
      <div className="row-gap">
        <label className="check"><input type="checkbox" checked={f.enabled} onChange={set("enabled", true)} />Document Chat is on</label>
        <label className="check"><input type="checkbox" checked={f.save_enabled} onChange={set("save_enabled", true)} />Users may save documents for future chats</label>
      </div>
      <div className="form-grid">
        {FIELDS.map(([k, label]) => (
          <label key={k}>{label}
            <input type="number" required min={data.limits[k]?.min} max={data.limits[k]?.max} value={f[k]} onChange={set(k)} />
            <small className="muted">Default {String(data.defaults[k])}</small>
          </label>
        ))}
      </div>
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" type="submit">Save settings</button>
        <button className="btn btn-ghost btn-sm" type="button" onClick={() => { setF(data.settings); setMsg(""); }}>Undo changes</button>
      </div>
      <p className="hint" role="status">{msg}</p>
    </form>
  );
}

function Metrics() {
  const [hours, setHours] = useState(24);
  const [m, setM] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => { setError(""); api.docAdminMetrics(hours).then(setM).catch((e) => setError(e.message)); }, [hours]);
  useEffect(() => { load(); }, [load]);
  const st = m?.storage, p = m?.processing, a = m?.answers, u = m?.usage, cl = m?.cleanup;
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Metrics</h2>
        <select value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="Period">
          {RANGES.map(([h, l]) => <option key={h} value={h}>Last {l}</option>)}
        </select>
        <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {m && (
        <>
          <h3>Now</h3>
          <div className="stats">
            <Stat label="Active chats" value={st.active_sessions} />
            <Stat label="Temporary files" value={`${st.temporary_files} · ${mb(st.disk_bytes.tmp)} on disk`} />
            <Stat label="Saved files" value={`${st.retained_files} · ${mb(st.disk_bytes.retained)} on disk`} />
          </div>
          <h3>Uploads and reading</h3>
          <div className="stats">
            <Stat label="Chats started" value={m.sessions.created} />
            <Stat label="Files uploaded" value={`${m.uploads.files} · ${mb(m.uploads.bytes)}`} />
            <Stat label="Reused / saved" value={`${m.uploads.reused} / ${m.uploads.saved}`} />
            <Stat label="Read / failed" value={`${p.ready} / ${p.failed}`} />
            <Stat label="Reading time (median / 95%)" value={`${sec(p.seconds_p50)} / ${sec(p.seconds_p95)}`} />
            <Stat label="OCR pages" value={p.ocr_pages} />
            <Stat label="With embeddings" value={p.embedded} hint="Documents above the keyword-only cut-off" />
            <Stat label="Index size" value={mb(p.index_bytes)} />
            <Stat label="Peak memory while reading" value={p.rss_peak_mb == null ? "–" : `${p.rss_peak_mb} MB`}
                  hint="Whole server process (psutil)" />
            <Stat label="CPU per file (median)" value={sec(p.cpu_s_p50)} hint="Whole server process: an upper bound when busy" />
          </div>
          <h3>Answers</h3>
          <div className="stats">
            <Stat label="Answered / reused" value={`${a.answered} / ${a.cached}`} />
            <Stat label="Reuse rate" value={pct(a.cache_hit_rate)} />
            <Stat label="Not found in documents" value={a.not_found} />
            <Stat label="Unsupported figures" value={a.with_unsupported_figures} />
            <Stat label="Rated 👍 / 👎" value={`${a.rated_up ?? 0} / ${a.rated_down ?? 0}`} hint="Each answer's latest rating by its user" />
            <Stat label="Regenerated or edited" value={a.regenerated ?? 0} />
            <Stat label="Answer time (median / 95%)" value={`${sec(a.seconds_p50)} / ${sec(a.seconds_p95)}`} />
            <Stat label="First words (median)" value={sec(a.first_token_s_p50)} />
            <Stat label="Search time (median / 95%)" value={`${sec(a.search_s_p50)} / ${sec(a.search_s_p95)}`} />
            <Stat label="Tokens per answer" value={u?.tokens_per_answer?.toLocaleString()} />
            <Stat label="Cost per answer (est.)" value={u?.cost_per_answer == null ? "–" : `$${u.cost_per_answer.toFixed(4)}`} />
            <Stat label="Total tokens / cost" value={u ? `${u.total_tokens.toLocaleString()} / $${u.cost.toFixed(2)}` : "–"} />
            <Stat label="Answered with own keys" value={u?.own_key_requests} />
          </div>
          <h3>Cleanup</h3>
          <div className="stats">
            <Stat label="Chats expired / deleted" value={`${m.sessions.expired} / ${m.sessions.deleted_by_user}`} />
            <Stat label="Files deleted" value={`${cl.files_deleted} · ${mb(cl.bytes_freed)}`} />
            <Stat label="Deletion failures" value={cl.failures} />
          </div>
        </>
      )}
    </section>
  );
}

function CleanupLog() {
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => api.docAdminCleanupLog().then((r) => setRows(r.events)).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  async function run() {
    setBusy(true); setMsg("");
    try {
      const r = await api.docAdminCleanup();
      setMsg(`Done: ${r.sessions_expired} chats expired, ${r.files_deleted} files deleted (${mb(r.bytes)}), `
             + `${r.orphans} leftover folders removed, ${r.delete_failures} failures.`);
      load();
    } catch (e) { setMsg(e.message); } finally { setBusy(false); }
  }
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Cleanup log</h2>
        <button className="btn btn-primary btn-sm" onClick={run} disabled={busy}>{busy ? "Cleaning up…" : "Run cleanup now"}</button>
        <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
      </div>
      <p className="hint">Only expired or deleted chats and removed files are deleted; saved documents and the knowledge base are never touched. The log holds ids and sizes, never file names.</p>
      <p className="hint" role="status">{msg}</p>
      {rows && !rows.length && <p className="empty">Nothing deleted yet.</p>}
      {rows?.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Time</th><th>Event</th><th>User</th><th>Chat / file</th><th className="num">Size</th></tr></thead>
            <tbody>
              {rows.map((e) => (
                <tr key={e.id} className={e.ok ? "" : "inactive"}>
                  <td className="nowrap">{when(e.at)}</td>
                  <td>{KINDS[e.kind] || e.kind}{!e.ok && <span className="tag off">failed</span>}</td>
                  <td>{e.owner ? `#${e.owner}` : "–"}</td>
                  <td className="muted"><code>{(e.file_id || e.session_id || "").slice(0, 8) || "–"}</code></td>
                  <td className="num">{e.bytes ? mb(e.bytes) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const STATUS_TAG = { verified: "on", failing: "off" };

// The formula library (app/rag/formulas.py): a formula is Verified only after an admin approves its exact version,
// having checked its source, method and hand-worked test cases. Lender-configurable formulas name their method.
function Formulas() {
  const [rows, setRows] = useState(null);
  const [open, setOpen] = useState(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => api.docAdminFormulas().then((d) => setRows(d.formulas)).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  async function approve(f) {
    const note = window.prompt(`Approve ${f.name} (version ${f.version})? You confirm its source, method and test cases. Note (optional):`, "");
    if (note === null) return;
    setMsg("");
    try { await api.docAdminApproveFormula(f.id, f.version, note); load(); } catch (e) { setMsg(e.message); }
  }
  async function revoke(f) {
    if (!window.confirm(`Withdraw the approval of ${f.name}? Its results are labelled unverified again.`)) return;
    try { await api.docAdminRevokeFormula(f.id); load(); } catch (e) { setMsg(e.message); }
  }
  return (
    <section className="panel">
      <div className="panel-head"><h2>Formulas</h2></div>
      <p className="hint">Document Chat computes with these formulas only. Approving one confirms its source, method and test
        cases for that version; it never confirms a lender's own policy. Every answer shows the formula's status.</p>
      {msg && <p className="err" role="alert">{msg}</p>}
      {rows && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Formula</th><th>Method</th><th>Source</th><th>Status</th><th /></tr></thead>
            <tbody>
              {rows.map((f) => (
                <tr key={f.id}>
                  <td><b>{f.name}</b><br /><code className="muted">{f.id} v{f.version}</code></td>
                  <td>
                    <span>{f.expression}</span>
                    <button className="btn btn-ghost btn-sm" onClick={() => setOpen(open === f.id ? null : f.id)}>
                      {open === f.id ? "Hide tests" : `${f.cases.length} test case${f.cases.length === 1 ? "" : "s"}`}</button>
                    {open === f.id && (
                      <ul className="hint">
                        <li>Method: {f.method}</li>
                        {f.assumptions.map((a) => <li key={a}>Assumption: {a}</li>)}
                        {f.limitations.map((a) => <li key={a}>Limitation: {a}</li>)}
                        {f.cases.map((c, i) => <li key={i}>Test: {c.note} → expected {c.expected}</li>)}
                        {f.failures.map((x) => <li key={x} className="err">Failing: {x}</li>)}
                      </ul>
                    )}
                  </td>
                  <td className="muted">{f.source}</td>
                  <td>
                    <span className={`tag ${STATUS_TAG[f.status] || ""}`}>{f.status_label}</span>
                    {f.approval && <small className="muted"><br />by {f.approval.approved_by}, {when(f.approval.approved_at)}</small>}
                  </td>
                  <td className="nowrap">
                    {f.status === "verified"
                      ? <button className="btn btn-ghost btn-sm" onClick={() => revoke(f)}>Withdraw</button>
                      : f.status !== "failing" && <button className="btn btn-ghost btn-sm" onClick={() => approve(f)}>Approve</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const LP_TAG = { VERIFIED: "on", ILLUSTRATIVE: "off" };
const LP_LABEL = { VERIFIED: "Verified", PENDING: "Pending verification", ILLUSTRATIVE: "Illustrative only" };
const BLANK_SET = { id: "", lender: "", product: "hl", segment: "", collateral: "", params: "{}", source: "", notes: "", effective: "" };

function paramText(p) {
  return Object.entries(p || {}).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ") || "no numbers";
}

// Lender parameter sets (app/rag/lender_params.py): the FOIR, LTV, caps … Document Chat uses for a named lender.
// Seeded from the formula masters as pending evidence; an answer calls a number the lender's policy only once an
// admin approves the exact version here. An edit is a new version and must be approved again.
function LenderParams() {
  const [data, setData] = useState(null);
  const [form, setForm] = useState(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => api.docAdminLenderParams().then(setData).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  async function approve(s) {
    if (!window.confirm(`Approve ${s.lender} (${s.product}, version ${s.version}) as the lender's current policy? Check the source first: ${s.source}`)) return;
    setMsg("");
    try { await api.docAdminApproveLenderParams(s.id, s.version); load(); } catch (e) { setMsg(e.message); }
  }
  async function revoke(s) {
    if (!window.confirm(`Withdraw the approval of ${s.lender} (${s.product})? Answers call it evidence again.`)) return;
    try { await api.docAdminRevokeLenderParams(s.id, s.version); load(); } catch (e) { setMsg(e.message); }
  }
  async function save(e) {
    e.preventDefault();
    setMsg("");
    let params;
    try { params = JSON.parse(form.params || "{}"); } catch { setMsg("Parameters must be JSON, e.g. {\"foir\": 0.6, \"ltv\": 0.8}"); return; }
    const { id, params: _p, ...rest } = form;
    try { await api.docAdminSaveLenderParams(id.trim(), { ...rest, params }); setForm(null); load(); } catch (err) { setMsg(err.message); }
  }
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Lender parameters</h2>
        <button className="btn btn-ghost btn-sm" onClick={() => setForm(form ? null : BLANK_SET)}>{form ? "Cancel" : "Add a set"}</button>
      </div>
      <p className="hint">The lender numbers Document Chat uses for eligibility. Pending sets are lender evidence (flyers,
        product pages); answers say so. A set becomes the lender's policy only when you approve its exact version.
        Illustrative examples are never any lender's rule.</p>
      {msg && <p className="err" role="alert">{msg}</p>}
      {form && data && (
        <form className="stack" onSubmit={save}>
          <label>Id <input value={form.id} onChange={set("id")} placeholder="hl.mybank.salaried" required /></label>
          <label>Lender <input value={form.lender} onChange={set("lender")} required /></label>
          <label>Product
            <select value={form.product} onChange={set("product")}>
              {Object.entries(data.products).map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </select>
          </label>
          <label>Segment <input value={form.segment} onChange={set("segment")} placeholder="salaried, BT, GST program" /></label>
          <label>Parameters (JSON) <textarea rows={3} value={form.params} onChange={set("params")} /></label>
          <small className="muted">Keys: {Object.keys(data.keys).join(", ")}, ltv_bands, ltv_by_property. Shares as 0.8 for 80%.</small>
          <label>Source <input value={form.source} onChange={set("source")} placeholder="circular / sanction terms, page, date" required /></label>
          <label>Notes <input value={form.notes} onChange={set("notes")} /></label>
          <label>Effective date <input value={form.effective} onChange={set("effective")} placeholder="2026-11-01" /></label>
          <button className="btn" type="submit">Save (pending approval)</button>
        </form>
      )}
      {data && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Lender</th><th>Numbers</th><th>Source</th><th>Status</th><th /></tr></thead>
            <tbody>
              {data.sets.map((s) => (
                <tr key={s.id}>
                  <td><b>{s.lender}</b><br /><span className="muted">{data.products[s.product] || s.product}{s.segment ? ` · ${s.segment}` : ""}</span>
                    <br /><code className="muted">{s.id} v{s.version}</code></td>
                  <td>{paramText(s.params)}{s.notes && <><br /><small className="muted">{s.notes}</small></>}</td>
                  <td className="muted">{s.source}</td>
                  <td>
                    <span className={`tag ${LP_TAG[s.status] || ""}`}>{LP_LABEL[s.status] || s.status}</span>
                    {s.approved_by && <small className="muted"><br />by {s.approved_by}, {when(s.approved_at)}</small>}
                  </td>
                  <td className="nowrap">
                    <button className="btn btn-ghost btn-sm" onClick={() => setForm({ ...s, params: JSON.stringify(s.params) })}>Edit</button>
                    {s.status === "VERIFIED"
                      ? <button className="btn btn-ghost btn-sm" onClick={() => revoke(s)}>Withdraw</button>
                      : s.status === "PENDING" && <button className="btn btn-ghost btn-sm" onClick={() => approve(s)}>Approve</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default function DocChatAdmin() {
  return (<><Settings /><Metrics /><Formulas /><LenderParams /><CleanupLog /></>);
}
