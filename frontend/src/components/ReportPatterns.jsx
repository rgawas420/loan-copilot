import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import Markdown from "./Markdown.jsx";

// Admin > AI Intelligence > Report patterns (app/api/report_patterns.py, REPORT_PATTERNS_PROMPT.md Stage 6). The
// blueprints a New Chat customer-case report follows: approve a stored version, deactivate, roll back, history; a
// preview on a made-up case (filled by code, no model, nothing stored); and the assumptions table.

const day = (t) => (t ? t.slice(0, 16).replace("T", " ") : "–");
const STATE = { approved: "In force", draft: "Not approved", "not stored": "Not stored" };
const PREVIEW = [["monthly_income", "Monthly income"], ["loan_amount", "Loan amount"], ["existing_emi", "Existing EMIs"],
                 ["employment", "Employment"], ["cibil", "CIBIL"], ["age", "Age"], ["property_value", "Property value"],
                 ["card_dues", "Card dues"], ["card_limit", "Card limits"], ["existing_outstanding", "Loan to transfer (outstanding)"],
                 ["loan_purpose", "Purpose / course"]];

function Versions({ b, onChange }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  const [events, setEvents] = useState(null);
  const [confirm, setConfirm] = useState(null);          // {what, fn}: asked inline before any change
  const act = (fn, what) => setConfirm({ fn, what });
  async function go() {
    const { fn } = confirm;
    setConfirm(null); setBusy(true); setError("");
    try { await fn(); setEvents(null); onChange(); } catch (x) { setError(x.message); } finally { setBusy(false); }
  }
  async function history() {
    setOpen(!open);
    if (!events) api.reportPattern(b.id).then((d) => setEvents(d.history)).catch((x) => setError(x.message));
  }
  return (
    <article className="ai-rule">
      <h4>{b.title} <span className={`ai-chip ${b.state === "approved" ? "live" : "draft"}`}>{STATE[b.state] || b.state}
        {b.in_force ? ` v${b.in_force}` : ""}</span>{b.unsynced && <span className="ai-chip draft">File v{b.file_version} not stored</span>}</h4>
      <p className="ai-when">
        {b.kind === "product" ? <>Loan types: {b.loan_types.join(", ")}</> : <>Issue module for: {b.applies_to.join(", ")}</>}
        {" · "}{b.source_cases} example cases{" · "}Last used: {day(b.last_used)}
        {b.approved_by && <> · Approved by {b.approved_by} on {day(b.approved_at)}</>}
      </p>
      {error && <p className="err" role="alert">{error}</p>}
      {confirm && (
        <div className="row-gap" role="alertdialog" aria-label="Confirm">
          <span>{confirm.what}</span>
          <button className="btn btn-primary btn-sm" onClick={go}>Yes</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setConfirm(null)}>Cancel</button>
        </div>)}
      <div className="row-gap">
        {b.versions.map((v) => v.state !== "approved" && (
          <button key={v.version} className="btn btn-ghost btn-sm" disabled={busy}
            onClick={() => act(() => (b.in_force && v.version < b.in_force ? api.reportPatternRollback(b.id, v.version)
              : api.reportPatternApprove(b.id, v.version)),
              `${b.in_force && v.version < b.in_force ? "Roll back to" : "Approve"} ${b.title} v${v.version}? Answers use it from the next question.`)}>
            {b.in_force && v.version < b.in_force ? `Roll back to v${v.version}` : `Approve v${v.version}`}
          </button>))}
        {b.in_force && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act(() => api.reportPatternDeactivate(b.id), `Deactivate ${b.title}? Answers go back to today's layout.`)}>Deactivate</button>}
        {b.versions.length > 0 && <button className="btn btn-ghost btn-sm" aria-expanded={open} onClick={history}>History</button>}
      </div>
      {open && (events ? (
        <ul className="ai-history">{events.map((e) => (
          <li key={e.seq}>{day(e.at)}: {e.action}{e.version ? ` v${e.version}` : ""} by {e.by}{e.detail && e.action !== "stored" ? ` (${e.detail})` : ""}</li>))}
        </ul>) : <p className="hint">Loading…</p>)}
    </article>
  );
}

function Preview({ products }) {
  const [bid, setBid] = useState(products[0]?.id || "");
  const b = products.find((p) => p.id === bid);
  const [version, setVersion] = useState("");
  const [loanType, setLoanType] = useState(b?.loan_types[0] || "");
  const [fields, setFields] = useState({});
  const [notes, setNotes] = useState("");
  const [out, setOut] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { setLoanType(b?.loan_types[0] || ""); setVersion(""); setOut(null); }, [bid]);  // eslint-disable-line react-hooks/exhaustive-deps

  async function run(e) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      setOut(await api.reportPatternPreview({ blueprint: bid, version: version ? Number(version) : null, loan_type: loanType, fields, notes }));
    } catch (x) { setError(x.message); setOut(null); } finally { setBusy(false); }
  }
  if (!b) return null;
  return (
    <form className="inline-form ai-editor" onSubmit={run}>
      <h3>Preview on a made-up case</h3>
      <p className="hint">Filled by code with the formula library. No AI call, nothing is stored. Use made-up figures only.</p>
      <div className="form-grid">
        <label>Blueprint<select value={bid} onChange={(e) => setBid(e.target.value)}>
          {products.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}</select></label>
        <label>Version<select value={version} onChange={(e) => setVersion(e.target.value)}>
          <option value="">In force{b.in_force ? ` (v${b.in_force})` : " (none)"}</option>
          {b.versions.map((v) => <option key={v.version} value={v.version}>v{v.version} ({STATE[v.state] || v.state})</option>)}</select></label>
        <label>Loan type<select value={loanType} onChange={(e) => setLoanType(e.target.value)}>
          {b.loan_types.map((t) => <option key={t}>{t}</option>)}</select></label>
        {PREVIEW.map(([k, label]) => (
          <label key={k}>{label}<input type="text" maxLength={120} value={fields[k] || ""}
            onChange={(e) => setFields({ ...fields, [k]: e.target.value })} /></label>))}
        <label className="ai-wide">What the partner wrote (for issue modules: BT, DPD, co-applicant…)
          <textarea rows={2} maxLength={1500} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="row-gap"><button className="btn btn-primary btn-sm" disabled={busy || !loanType}>Preview</button></div>
      {out && (
        <section className="ai-side">
          <p className="ai-meta"><b>{out.blueprint} v{out.version}</b> · about {out.tokens} of {out.budget_tokens} tokens
            {out.dropped.length > 0 && <> · left out for the budget: {out.dropped.join(", ")}</>}</p>
          <p className="ai-meta"><b>Issue modules:</b> {out.modules.map((m) => `${m.title} v${m.version}`).join(", ") || "none"}</p>
          {out.eligibility_table ? <details><summary>The app's eligibility table (already in every answer)</summary>
            <Markdown text={out.eligibility_table} /></details>
            : <p className="hint">Eligibility not calculated: {out.eligibility_reason}</p>}
          <details open><summary>{out.figures_title}</summary><Markdown text={out.figures || "_No figure for this case._"} /></details>
          <details><summary>Guidance added to the prompt</summary><pre className="ai-pre">{out.guidance}</pre></details>
        </section>
      )}
    </form>
  );
}

function Assumptions() {
  const [d, setD] = useState(null);
  const [fam, setFam] = useState("default");
  const [edit, setEdit] = useState({});
  const [error, setError] = useState("");
  const load = useCallback(() => api.reportAssumptions().then(setD).catch((x) => setError(x.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!d) return error ? <p className="err">{error}</p> : null;
  const shown = (k, v) => (d.keys[k].kind === "list" ? v.map((x) => `${Math.round(x * 1000) / 10}%`).join(", ")
    : k === "dscr_floor" ? Number(v).toFixed(2) : k === "rate_pct" ? `${v}%` : `${v} years`);
  async function save(k) {
    setError("");
    const raw = edit[k];
    const value = d.keys[k].kind === "list" ? raw.split(",").map((s) => Number(s.replace("%", "").trim()) / 100) : Number(raw);
    try { await api.reportAssumptionSave(fam, k, value); setEdit({ ...edit, [k]: undefined }); load(); } catch (x) { setError(x.message); }
  }
  async function reset(k) {
    setError("");
    try { await api.reportAssumptionReset(fam, k); load(); } catch (x) { setError(x.message); }
  }
  return (
    <section className="inline-form">
      <h3>Assumptions</h3>
      <p className="hint">Used only when neither the customer nor the app's eligibility table gives the value; every answer labels
        them as assumptions. They never decide eligibility.</p>
      <label>Loan family<select value={fam} onChange={(e) => { setFam(e.target.value); setEdit({}); }}>
        {Object.keys(d.families).map((f) => <option key={f}>{f}</option>)}</select></label>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Assumption</th><th>Value</th><th>From</th><th /></tr></thead>
        <tbody>{Object.entries(d.families[fam]).map(([k, v]) => (
          <tr key={k}>
            <td>{d.keys[k].label}</td>
            <td>{edit[k] !== undefined
              ? <input type="text" aria-label={d.keys[k].label} value={edit[k]} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })}
                  placeholder={d.keys[k].kind === "list" ? "e.g. 50, 60, 70" : ""} />
              : shown(k, v.value)}</td>
            <td>{v.source}{v.family !== fam ? ` (${v.family} row)` : ""}{v.by ? `, ${v.by} ${day(v.at)}` : ""}</td>
            <td className="row-gap">{edit[k] !== undefined
              ? <><button className="btn btn-primary btn-sm" onClick={() => save(k)}>Save</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => setEdit({ ...edit, [k]: undefined })}>Cancel</button></>
              : <><button className="btn btn-ghost btn-sm" onClick={() => setEdit({ ...edit, [k]: d.keys[k].kind === "list"
                    ? v.value.map((x) => Math.round(x * 1000) / 10).join(", ") : String(v.value) })}>Edit</button>
                  {v.source.includes("admin") && v.family === fam && <button className="btn btn-ghost btn-sm" onClick={() => reset(k)}>Reset</button>}</>}
            </td>
          </tr>))}</tbody>
      </table></div>
    </section>
  );
}

export default function ReportPatterns() {
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const load = useCallback(() => api.reportPatterns().then(setD).catch((x) => setError(x.message)), []);
  useEffect(() => { load(); }, [load]);
  async function sync() {
    setError(""); setNote("");
    try { const r = await api.reportPatternSync(); setNote(r.added.length ? `Stored as drafts: ${r.added.map((a) => `${a.id} v${a.version}`).join(", ")}` : "Nothing new to store."); load(); }
    catch (x) { setError(x.message); }
  }
  if (error && !d) return <p className="err" role="alert">{error}</p>;
  if (!d) return <div className="skeleton" />;
  const products = d.blueprints.filter((b) => b.kind === "product");
  const modules = d.blueprints.filter((b) => b.kind === "module");
  return (
    <div className="ai-page">
      <p className={`ai-engine ${d.mode}`}>
        REPORT_PATTERNS: <b>{d.mode}</b>. {d.mode === "on" ? "Approved blueprints shape partners' customer-case answers."
          : d.mode === "shadow" ? "Blueprints are built and logged (sizes only); partners' answers are unchanged."
          : "Partners' answers are unchanged. Approve and preview here; a deployment setting turns them on."}
        {d.mode === "on" && d.only && <> Only for: <b>{d.only === "admins" ? "admin accounts" : d.only}</b>; everyone else gets today's answer.</>}
        {" "}Budget {d.budget_tokens} tokens a report.
      </p>
      {d.file_error && <p className="err" role="alert">A blueprint file does not validate: {d.file_error}</p>}
      <div className="row-gap"><button className="btn btn-ghost btn-sm" onClick={sync}>Store new file versions</button></div>
      {note && <p className="hint" role="status">{note}</p>}
      {error && <p className="err" role="alert">{error}</p>}
      <h3>Product blueprints</h3>
      {products.map((b) => <Versions key={b.id} b={b} onChange={load} />)}
      <h3>Issue modules</h3>
      {modules.map((b) => <Versions key={b.id} b={b} onChange={load} />)}
      {d.shadow.length > 0 && (
        <details><summary>Latest shadow builds ({d.shadow.length})</summary>
          <ul className="ai-history">{d.shadow.map((s, i) => <li key={i}>{s.blueprint} v{s.version}: {s.tokens} tokens
            {s.modules.length ? `, modules ${s.modules.map((m) => m.id).join(", ")}` : ""}{s.dropped.length ? `, left out ${s.dropped.join(", ")}` : ""}</li>)}</ul>
        </details>)}
      <Preview products={products} />
      <Assumptions />
    </div>
  );
}
