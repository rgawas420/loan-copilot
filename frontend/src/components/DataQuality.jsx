import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";

// Admin: data quality. The banker directory's problems (from the RM lists), the name aliases admins add, and the
// structured policy facts (ROI, payout, fees ...) that answer exact questions once approved.

const SECTIONS = [["bankers", "Banker data"], ["rules", "Lender rules"], ["coverage", "Checklist coverage"],
                  ["aliases", "Name aliases"], ["facts", "Policy facts"], ["checklist", "Document checklist"],
                  ["sites", "Official sites"]];
const AGES = [["", "Any date"], ["90", "Verified over 90 days ago"], ["180", "Over 180 days"], ["365", "Over a year"],
              ["none", "No date"]];
const RULES_TAG = { missing: ["warn", "No rules"], sample: ["warn", "Sample"], stale: ["warn", "Overdue check"], loaded: ["ok", "Loaded"] };
// Per criterion: how far the policy facts give it (app/services/policy_gaps.py)
const CRIT_TAG = { verified: "ok", partial: "info", pending: "warn", expired: "bad", missing: "off", "n/a": "" };
const CRIT_SHORT = { min_cibil: "CIBIL", foir: "FOIR", ltv: "LTV", min_income: "Income", roi: "ROI", max_amount: "Amount",
                     tenure: "Tenure", age: "Age" };
const VERIFY_TAG = { VERIFIED: "ok", PARTIALLY_VERIFIED: "info", EXPIRED: "bad", UNVERIFIED: "warn" };

function downloadCsv(name, header, rows) {
  const cell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const text = [header, ...rows].map((r) => r.map(cell).join(",")).join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["﻿" + text], { type: "text/csv" }));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** Lenders with RMs but no structured eligibility rules: the app cannot say whether they suit a customer, or why not. */
function LenderRules() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [minRms, setMinRms] = useState(3);
  const [type, setType] = useState("");
  const [onlyGaps, setOnlyGaps] = useState(true);
  const load = useCallback(() => { setError(""); api.policyCoverage(minRms).then(setData).catch((e) => setError(e.message)); }, [minRms]);
  useEffect(load, [load]);
  // Reading lenders' own websites for missing criteria runs on the server; poll while it runs.
  const [job, setJob] = useState(null);
  useEffect(() => {
    let timer;
    const poll = () => api.factsResearchStatus().then((j) => {
      setJob(j);
      if (j.running) timer = setTimeout(poll, 5000); else if (j.finished) load();
    }).catch(() => {});
    poll();
    return () => clearTimeout(timer);
  }, [job?.running, load]);  // eslint-disable-line react-hooks/exhaustive-deps
  const gaps = (r) => (data?.criteria || []).filter((c) => ["missing", "expired"].includes(r.criteria?.[c]));
  async function research(list) {
    setError("");
    try { setJob(await api.factsResearch(list.map((r) => ({ lender: r.lender, loan_type: r.loan_type, criteria: gaps(r) })))); }
    catch (x) { setError(x.message); }
  }
  const types = data ? Object.keys(data.totals) : [];
  const rows = (data?.lenders || []).filter((r) => (!type || r.loan_type === type) && (!onlyGaps || r.rules !== "loaded"));
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Lender eligibility rules</h2>
        <div className="row-gap">
          {data && <button className="btn btn-ghost btn-sm" title="One line per lender and loan type, for the credit team"
            onClick={() => downloadCsv("policy-gaps.csv", ["Loan type", "Lender", "RMs", "Cities", "Rules", ...data.criteria.map((c) => CRIT_SHORT[c] || c)],
              rows.map((r) => [r.loan_type, r.lender, r.rms, r.cities, r.rules, ...data.criteria.map((c) => r.criteria?.[c] || "")]))}>
            Download CSV</button>}
          <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
        </div>
      </div>
      <p className="hint">Lenders with RMs in the RM lists, and whether their structured eligibility rules (minimum CIBIL,
        income, FOIR, LTV, loan amount) are loaded. Without rules the app ranks bankers by RM availability only and
        answers "why not this lender?" with "can't verify". Send this list to the credit team to fill the gaps.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {job?.running && <p className="hint" role="status">Reading official websites ({job.done} of {job.total}): {job.current}.
        Facts found go to Policy facts as pending.</p>}
      {!job?.running && job?.results?.length > 0 && (
        <details className="res-fold">
          <summary>Last official-site research ({job.finished?.slice(0, 16).replace("T", " ")}):{" "}
            {job.results.reduce((n, r) => n + (r.added || 0), 0)} fact(s) added, pending approval in Policy facts</summary>
          <ul className="small">{job.results.map((r, i) => (
            <li key={i}>{r.lender} / {r.loan_type}: {r.status === "done" ? `${r.added} added from ${r.pages.length} page(s)`
              : r.status === "no_official_site" ? "no known official website"
              : r.status === "source_unavailable" ? `site not available (${r.error}); try again later`
              : r.status === "provider_failure" ? `AI provider failed (${r.error}); try again later` : `failed: ${r.error}`}
              {(r.pages || []).map((p) => <div key={p.url} className="muted">{p.added} from <a href={p.url} target="_blank" rel="noopener noreferrer">{p.url}</a></div>)}</li>
          ))}</ul>
        </details>
      )}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          <p><b>{data.programs_loaded}</b> lender programs loaded
            {data.from_facts ? <>, of which <b>{data.from_facts.programs}</b> built from approved policy facts
              ({data.from_facts.lenders} lender(s))</> : null}.</p>
          {data.from_facts?.report?.length > 0 && (
            <details className="res-fold">
              <summary>{data.from_facts.report.length} approved fact note(s): why some facts did not become rules</summary>
              <p className="hint">Facts become rules only when they apply to every customer or to a profile, have one
                value, and give a minimum CIBIL plus two more criteria. Anything else needs a hand-written rule.</p>
              <ul className="small">{data.from_facts.report.map((x, i) => <li key={i}>{x}</li>)}</ul>
            </details>
          )}
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Loan type</th><th>Lenders with RMs</th><th>No rules</th><th>Sample / overdue</th><th>Loaded</th></tr></thead>
              <tbody>{Object.entries(data.totals).map(([t, v]) => (
                <tr key={t}><td>{t}</td><td>{v.lenders}</td><td>{v.missing}</td><td>{v.sample + v.stale}</td><td>{v.loaded}</td></tr>
              ))}</tbody>
            </table>
          </div>
          {data.criteria_totals && (
            <div className="table-wrap">
              <p className="hint">Criteria the policy facts give, over the lenders and loan types listed. Missing values are
                never read as zero or as a rejection: the lender shows as "Unverified" until they are added and approved.</p>
              <table className="table">
                <thead><tr><th>Criterion</th><th>Verified</th><th>Partial</th><th>Pending approval</th><th>Expired</th><th>Missing</th></tr></thead>
                <tbody>{data.criteria.map((c) => { const v = data.criteria_totals[c]; return (
                  <tr key={c}><td>{CRIT_SHORT[c] || c}</td><td>{v.verified}</td><td>{v.partial}</td><td>{v.pending}</td><td>{v.expired}</td><td>{v.missing}</td></tr>
                ); })}</tbody>
              </table>
            </div>
          )}
          <div className="row-gap" style={{ marginTop: 12 }}>
            <label className="small">Loan type{" "}
              <select value={type} onChange={(e) => setType(e.target.value)}>
                <option value="">All</option>{types.map((t) => <option key={t}>{t}</option>)}
              </select></label>
            <label className="small">At least{" "}
              <select value={minRms} onChange={(e) => setMinRms(Number(e.target.value))}>
                {[1, 3, 5, 10].map((n) => <option key={n} value={n}>{n}</option>)}
              </select> RMs</label>
            <label className="small"><input type="checkbox" checked={onlyGaps} onChange={(e) => setOnlyGaps(e.target.checked)} /> Gaps only</label>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Loan type</th><th>Lender</th><th>RMs</th><th>Cities</th><th>Rules</th><th>Criteria in policy facts</th></tr></thead>
              <tbody>{rows.slice(0, 300).map((r) => (
                <tr key={`${r.loan_type}|${r.lender}`}>
                  <td className="small">{r.loan_type}</td><td>{r.lender}</td><td>{r.rms}</td><td>{r.cities}</td>
                  <td><span className={`tag ${RULES_TAG[r.rules][0]}`}>{RULES_TAG[r.rules][1]}</span>
                    {r.program && <span className="small muted"> {r.program}{r.verified ? `, verified ${r.verified}` : ""}</span>}</td>
                  <td className="small">{(data.criteria || []).filter((c) => r.criteria?.[c] && r.criteria[c] !== "n/a").map((c) => (
                    <span key={c} className={`tag ${CRIT_TAG[r.criteria[c]]}`} style={{ marginRight: 4 }}
                          title={`${CRIT_SHORT[c] || c}: ${r.criteria[c]}`}>{CRIT_SHORT[c] || c}</span>))}
                    {r.official_site && gaps(r).length > 0 && (
                      <button className="btn btn-ghost btn-sm" disabled={job?.running}
                              title="Read the lender's own website for the missing criteria (only the lender name, loan type and criterion names are searched)"
                              onClick={() => research([r])}>Research site</button>)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          {rows.length > 300 && <p className="hint">Showing 300 of {rows.length}. Narrow by loan type.</p>}
          {(() => {
            const todo = rows.filter((r) => r.official_site && gaps(r).length > 0).slice(0, 10);
            return todo.length > 0 && (
              <p><button className="btn btn-ghost btn-sm" disabled={job?.running} onClick={() => research(todo)}>
                Research the first {todo.length} shown on their official sites</button>
                <span className="small muted"> Uses AI tokens; facts found wait for approval.</span></p>);
          })()}
        </>
      )}
    </section>
  );
}
/** The 21-point loan checklist against the loaded lender rules: which checkpoints each program covers. A gap shows to
 *  partners as "Lender rule not loaded", never as met or failed. The data team's to-do list. */
function ChecklistCoverage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [lender, setLender] = useState("");
  const [type, setType] = useState("");
  const [cp, setCp] = useState("");
  const [age, setAge] = useState("");
  const load = useCallback(() => { setError(""); api.checklistCoverage().then(setData).catch((e) => setError(e.message)); }, []);
  useEffect(load, [load]);
  const types = data ? [...new Set(data.programs.map((p) => p.loan_type))] : [];
  const oldEnough = (p) => !age || (age === "none" ? p.age_days == null : p.age_days != null && p.age_days > Number(age));
  const rows = (data?.programs || []).filter((p) => (!type || p.loan_type === type)
    && (!lender || p.lender.toLowerCase().includes(lender.toLowerCase()))
    && (!cp || p.cells[cp] === "missing") && oldEnough(p));
  const cols = (data?.checkpoints || []).filter((c) => !cp || String(c.id) === cp);
  const mark = (p, id) => (p.cells[id] === "covered" ? "✓" : p.cells[id] === "missing" ? "–" : "");
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Checklist coverage</h2>
        <div className="row-gap">
          {data && <button className="btn btn-ghost btn-sm" title="One line per program, one column per checkpoint"
            onClick={() => downloadCsv("checklist-coverage.csv",
              ["Loan type", "Lender", "Program", "Source", "Last verified", "Covered", "Applicable", ...data.checkpoints.map((c) => `${c.id}. ${c.name}`)],
              rows.map((p) => [p.loan_type, p.lender, p.program, p.source, p.verified, p.covered, p.applicable,
                               ...data.checkpoints.map((c) => p.cells[c.id] || "")]))}>Download CSV</button>}
          <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
        </div>
      </div>
      <p className="hint">For each loaded lender program: which of the 21 checkpoints its rules cover (✓), and which apply to
        the loan type but have no rule (–). Partners see a gap as "Lender rule not loaded", never as met or failed. Fill
        gaps with policy facts (Policy facts &gt; 21-point loan checklist facts) or the program's rules file.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          <div className="row-gap">
            <label className="small">Lender <input type="search" value={lender} onChange={(e) => setLender(e.target.value)} /></label>
            <label className="small">Loan type{" "}
              <select value={type} onChange={(e) => setType(e.target.value)}>
                <option value="">All</option>{types.map((t) => <option key={t}>{t}</option>)}
              </select></label>
            <label className="small">Missing checkpoint{" "}
              <select value={cp} onChange={(e) => setCp(e.target.value)}>
                <option value="">Any</option>
                {data.checkpoints.map((c) => <option key={c.id} value={String(c.id)}>{c.id}. {c.name} ({data.totals[c.id].missing})</option>)}
              </select></label>
            <label className="small">Source{" "}
              <select value={age} onChange={(e) => setAge(e.target.value)}>
                {AGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select></label>
          </div>
          <p className="small muted">{rows.length} of {data.programs.length} programs. ✓ rule loaded · – no rule · blank: does not apply.</p>
          <div className="table-wrap">
            <table className="table cl-coverage">
              <thead><tr><th>Lender / program</th><th>Last verified</th><th>Covered</th>
                {cols.map((c) => <th key={c.id} title={c.name} scope="col">{c.id}</th>)}</tr></thead>
              <tbody>{rows.map((p) => (
                <tr key={p.program_id}>
                  <td><b>{p.lender}</b><br /><span className="small muted">{p.loan_type} · {p.program}</span></td>
                  <td className="small">{p.verified || "–"}{p.age_days != null && <span className="muted"> ({p.age_days} d)</span>}</td>
                  <td>{p.covered}/{p.applicable}</td>
                  {cols.map((c) => (
                    <td key={c.id} className={`cov ${p.cells[c.id] || ""}`}
                        title={`${c.id}. ${c.name}: ${p.cells[c.id] === "covered" ? (p.fields[c.id] || []).join(", ") || "rule loaded"
                                : p.cells[c.id] === "missing" ? "no rule loaded" : "does not apply"}`}>{mark(p, c.id)}</td>
                  ))}
                </tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

const KIND_LABEL = { bank: "Bank / lender", product: "Product", city: "City" };

function BankerData() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => { setError(""); api.bankerQuality(20).then(setData).catch((e) => setError(e.message)); }, []);
  useEffect(load, [load]);
  const built = data?.built;
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Banker directory</h2>
        <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
      </div>
      <p className="hint">The RM lists are read into one de-duplicated directory after every sync. Fix the problems below in
        the source spreadsheets, then sync: the directory is rebuilt automatically.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && !built && <p className="empty">Not built yet. It is built by the next knowledge-base sync.</p>}
      {built && (
        <>
          <p>
            <b>{built.bankers?.toLocaleString()}</b> bankers at <b>{built.lenders}</b> lenders from <b>{built.files}</b> files
            ({built.rows_used?.toLocaleString()} rows used). {data.current
              ? <span className="tag ok">up to date</span>
              : <span className="tag warn">out of date: rebuilding after the next sync</span>}
          </p>
          {Object.entries(data.issues).map(([kind, it]) => (
            <details key={kind} className="trace-sec">
              <summary>
                <span className={`tag ${it.count ? "warn" : "ok"}`}>{it.count.toLocaleString()}</span> {it.label}
              </summary>
              <div className="trace-body">
                {it.examples.length === 0 ? <p className="muted">None.</p> : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead><tr><th>File</th><th>Detail</th></tr></thead>
                      <tbody>{it.examples.map((e, i) => (
                        <tr key={i}><td className="small">{e.source}</td><td className="small">{e.detail}</td></tr>
                      ))}</tbody>
                    </table>
                  </div>
                )}
                {it.count > it.examples.length && <p className="hint">Showing {it.examples.length} of {it.count.toLocaleString()}.</p>}
              </div>
            </details>
          ))}
        </>
      )}
    </section>
  );
}

function Aliases() {
  const [rows, setRows] = useState(null);
  const [f, setF] = useState({ kind: "bank", alias: "", canonical: "" });
  const [error, setError] = useState("");
  const load = useCallback(() => api.aliases().then((r) => setRows(r.aliases)).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  async function add(e) {
    e.preventDefault(); setError("");
    try { await api.aliasAdd(f.kind, f.alias, f.canonical); setF({ ...f, alias: "", canonical: "" }); load(); }
    catch (x) { setError(x.message); }
  }
  async function remove(r) {
    setError("");
    try { await api.aliasRemove(r.kind, r.alias); load(); } catch (x) { setError(x.message); }
  }
  return (
    <section className="panel">
      <h2>Name aliases</h2>
      <p className="hint">Other spellings of a bank, product or city, e.g. "BHFL" → Bajaj Finserv, "HLUC" → Home Loan,
        "Pimpri" → Pune. Used in questions, document tags and the banker directory (rebuilt in the background).</p>
      <form className="inline-form" onSubmit={add}>
        <div className="form-grid">
          <label>Type<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            {Object.entries(KIND_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <label>Alias<input type="text" required minLength={2} maxLength={80} value={f.alias}
                             onChange={(e) => setF({ ...f, alias: e.target.value })} placeholder="BHFL" /></label>
          <label>Stands for<input type="text" required maxLength={80} value={f.canonical}
                                  onChange={(e) => setF({ ...f, canonical: e.target.value })} placeholder="Bajaj Finserv" /></label>
        </div>
        <button className="btn btn-primary btn-sm">Add alias</button>
      </form>
      {error && <p className="err" role="alert">{error}</p>}
      {rows && (rows.length === 0 ? <p className="empty">No aliases added yet (the built-in names still apply).</p> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Type</th><th>Alias</th><th>Stands for</th><th>Added by</th><th /></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={`${r.kind}:${r.alias}`}>
                <td className="small">{KIND_LABEL[r.kind]}</td><td>{r.alias}</td><td>{r.canonical}</td>
                <td className="small">{r.by}</td>
                <td><button className="btn btn-ghost btn-sm" onClick={() => remove(r)}>Remove</button></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

// A stored UTC timestamp as the admin's own date (YYYY-MM-DD): just after midnight in India the UTC date is yesterday.
const localDay = (ts) => new Date(ts).toLocaleDateString("en-CA");

function Facts() {
  const [status, setStatus] = useState("pending");
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const fileRef = useRef(null);
  const load = useCallback(() => {
    setPicked(new Set());
    api.facts(status).then(setData).catch((e) => setError(e.message));
  }, [status]);
  useEffect(() => { load(); }, [load]);
  // Reading the rate sheets / eligibility notes into pending facts runs on the server; poll while it runs.
  const [job, setJob] = useState(null);
  useEffect(() => {
    let timer;
    const poll = () => api.factsExtractStatus().then((j) => {
      setJob(j);
      if (j.running) timer = setTimeout(poll, 5000); else if (j.finished) load();
    }).catch(() => {});
    poll();
    return () => clearTimeout(timer);
  }, [job?.running, load]);  // eslint-disable-line react-hooks/exhaustive-deps
  async function extract() {
    setError(""); setMsg("");
    try { setJob(await api.factsExtract()); setStatus("pending"); } catch (x) { setError(x.message); }
  }
  const toggle = (id) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  async function upload(file) {
    if (!file) return;
    setError(""); setMsg("");
    try { const r = await api.factsImport(file); setMsg(`${r.added} added, ${r.skipped} already there. Review and approve them below.`); setStatus("pending"); load(); }
    catch (x) { setError(x.message); }
    if (fileRef.current) fileRef.current.value = "";
  }
  async function act(fn, label) {
    setError(""); setMsg("");
    try {
      const r = await fn([...picked]);
      const rules = r.rules ? ` Lender rules built from approved facts: ${r.rules.programs} program(s) for ${r.rules.lenders} lender(s)`
        + (r.rules.report.length ? ` (${r.rules.report.length} note(s): see Lender rules).` : ".") : "";
      setMsg(`${Object.values(r)[0]} ${label}.${rules}`); load();
    } catch (x) { setError(x.message); }
  }
  const rows = data?.facts || [];
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Policy facts</h2>
        <select value={status} aria-label="Status" onChange={(e) => setStatus(e.target.value)}>
          <option value="pending">Waiting for approval</option><option value="changes">Changes (old → new)</option>
          <option value="approved">Approved</option><option value="missing">No longer on their page</option>
          <option value="">All</option>
        </select>
        <button className="btn btn-ghost btn-sm" onClick={extract} disabled={job?.running}
          title="Read the rate sheets, eligibility notes and policies into facts waiting for approval">
          {job?.running ? "Reading sheets…" : "Read from sheets"}</button>
        <button className="btn btn-ghost btn-sm" onClick={() => fileRef.current?.click()}>Import CSV</button>
        <input ref={fileRef} type="file" accept=".csv,text/csv" hidden onChange={(e) => upload(e.target.files[0])} />
      </div>
      <p className="hint">Exact values per lender and product, with the document and dates they come from. Approved values in
        force today answer questions like "HDFC home loan ROI" before any document text. CSV columns: lender, product, fact,
        value, unit, customer_category, effective_from, effective_until, source, page; optional source_url, source_type
        (internal, regulator, lender_official, public), published_on, amount_min, amount_max. A regulator's ceiling, a
        public-only value and a value for one amount slab are shown in answers but never become lender rules.
        Facts: {data ? Object.keys(data.kinds).join(", ") : "…"}.</p>
      <p className="hint">Values read from official pages are compared with the approved ones. The same value only updates
        "last seen on the page". A different value is a change: approving it ends the old value yesterday (kept as
        history) and the new one applies from today. An approved value its page no longer states is flagged for you to
        check; it stays in use until you change or delete it.</p>
      {data?.formats && (
        <details className="res-fold">
          <summary>21-point loan checklist facts: how to write each value</summary>
          <p className="hint">These fill the checkpoints shown as "rule not loaded" in the Checklist coverage section.
            Start from the <a href="/api/admin/kb/facts/template" download>CSV template</a> (one example row per kind for
            a made-up lender); imported rows wait for approval like any other.</p>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Fact</th><th>Meaning</th><th>Value</th></tr></thead>
              <tbody>{Object.entries(data.formats).map(([k, f]) => (
                <tr key={k}><td><code>{k}</code></td><td>{data.kinds[k]}</td><td className="small">{f}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </details>
      )}
      {job?.running && <p className="hint" role="status">Reading document {job.done}: {job.current}. Facts appear below
        as they are found; this page refreshes when it finishes.</p>}
      {!job?.running && job?.report && <p className="hint" role="status">Last read ({job.finished?.slice(0, 16).replace("T", " ")}):
        {" "}{job.report.added} fact(s) added from {job.report.documents} document(s), {job.report.rejected} proposal(s)
        rejected because their value was not in the document, {job.report.skipped} already read
        {job.report.errors ? `, ${job.report.errors} failed (try again later)` : ""}. Check each value against its quote
        and the source before approving: most sheets are photos read by OCR.</p>}
      {!job?.running && job?.error && <p className="err" role="alert">Reading the sheets failed: {job.error}</p>}
      {msg && <p className="hint">{msg}</p>}
      {error && <p className="err" role="alert">{error}</p>}
      {picked.size > 0 && (
        <div className="confirm-bar">
          <span>{picked.size} selected</span>
          {status !== "approved" && status !== "missing" && <button className="btn btn-primary btn-sm" onClick={() => act(api.factsApprove, "approved")}>Approve</button>}
          <button className="btn btn-danger btn-sm" onClick={() => act(api.factsDelete, "deleted")}>Delete</button>
        </div>
      )}
      {data && (rows.length === 0 ? <p className="empty">No facts here.</p> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th><input type="checkbox" aria-label="Select all" checked={picked.size === rows.length}
                                  onChange={(e) => setPicked(e.target.checked ? new Set(rows.map((r) => r.fact_id)) : new Set())} /></th>
              <th>Lender</th><th>Product</th><th>Fact</th><th>Value</th><th>Effective</th><th>Source</th><th>Status</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.fact_id}>
                <td><input type="checkbox" aria-label="Select" checked={picked.has(r.fact_id)} onChange={() => toggle(r.fact_id)} /></td>
                <td>{r.lender}</td><td className="small">{r.product || "All"}{r.customer_category ? ` · ${r.customer_category}` : ""}</td>
                <td className="small">{data.kinds[r.fact] || r.fact}</td><td>
                  {r.was_value != null && <div className="small"><span className="tag warn">Change</span>{" "}
                    <s title={`Approved ${r.was_verified?.slice(0, 10) || ""}, from ${r.was_source || "?"}`}>
                      {r.was_value}{r.was_unit ? ` ${r.was_unit}` : ""}</s> →</div>}
                  <b>{r.value}</b>{r.unit ? ` ${r.unit}` : ""}
                  {r.evidence && r.evidence !== r.value && <div className="small muted" title="Text the value was read from">“{r.evidence}”</div>}</td>
                <td className="small nowrap">{r.effective_from || "…"} → {r.effective_until || "now"}</td>
                <td className="small">{r.source}{r.page ? `, ${/^\d+$/.test(r.page) ? "p. " : ""}${r.page}` : ""}
                  {r.source_url && <div><a href={r.source_url} target="_blank" rel="noopener noreferrer">{r.source_url}</a></div>}
                  {r.source_type && <div className="muted">{data.source_types?.[r.source_type] || r.source_type}
                    {r.published_on ? `, published ${r.published_on}` : ""}</div>}</td>
                <td><span className={`tag ${VERIFY_TAG[r.verification] || (r.status === "approved" ? "ok" : "warn")}`}
                          title={r.verified_at ? `Approved ${r.verified_at.slice(0, 10)}${r.approved_by ? ` by ${r.approved_by}` : ""}` : r.status}>
                  {(r.verification || r.status).replace("_", " ").toLowerCase()}</span>
                  {r.missing_since && <div><span className="tag warn" title="Its page's latest reading did not state this value: check the page">
                    not on page since {localDay(r.missing_since)}</span></div>}
                  {r.last_seen && !r.missing_since && <div className="small muted">seen on page {localDay(r.last_seen)}</div>}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

const FILTER_COLS = [["loan_types", "Loan types"], ["profiles", "Profiles"], ["purposes", "Purposes"],
                     ["constitutions", "Constitutions"]];
const EMPTY_LINE = { grp: "", item: "", loan_types: "", profiles: "", purposes: "", constitutions: "", sort: 0, active: true };
const csv = (v) => (Array.isArray(v) ? v.join(", ") : v || "");
const list = (v) => String(v || "").split(",").map((x) => x.trim()).filter(Boolean);

function Checklist() {
  const [data, setData] = useState(null);
  const [edit, setEdit] = useState(null);           // the line being edited (id undefined for a new one)
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const load = () => api.checklist().then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  const set = (k) => (e) => setEdit((x) => ({ ...x, [k]: k === "active" ? e.target.checked : e.target.value }));
  async function save(e) {
    e.preventDefault(); setError(""); setMsg("");
    const body = { grp: edit.grp, item: edit.item, sort: Number(edit.sort) || 0, active: edit.active,
                   ...Object.fromEntries(FILTER_COLS.map(([k]) => [k, list(edit[k])])) };
    try { await api.checklistSave(body, edit.id); setEdit(null); setMsg("Saved."); load(); }
    catch (x) { setError(x.message); }
  }
  async function remove(line) {
    setError(""); setMsg("");
    try { await api.checklistRemove(line.id); setMsg(`Removed: ${line.item}`); load(); }
    catch (x) { setError(x.message); }
  }
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Document checklist</h2>
        <button className="btn btn-primary btn-sm" onClick={() => setEdit({ ...EMPTY_LINE })}>Add document</button>
      </div>
      <p className="hint">The documents shown with each recommendation, as a standard checklist to confirm with the lender.
        A line applies when every filter it sets matches the case; leave a filter empty for "any". Use the
        questionnaire's exact values (e.g. loan types: {data ? data.loan_types.join(", ") : "…"}). A lender's own list
        comes from approved "documents" policy facts.</p>
      {msg && <p className="hint" role="status">{msg}</p>}
      {error && <p className="err" role="alert">{error}</p>}
      {edit && (
        <form onSubmit={save} className="panel">
          <h3>{edit.id ? "Edit document" : "New document"}</h3>
          <div className="form-grid">
            <label>Group<input value={edit.grp} onChange={set("grp")} placeholder="KYC, Income, Property…" required /></label>
            <label>Document<input value={edit.item} onChange={set("item")} required /></label>
            {FILTER_COLS.map(([k, label]) => (
              <label key={k}>{label} (comma separated)<input value={csv(edit[k])} onChange={set(k)} placeholder="Any" /></label>))}
            <label>Order<input type="number" value={edit.sort} onChange={set("sort")} /></label>
            <label className="check"><input type="checkbox" checked={edit.active} onChange={set("active")} /> Active</label>
          </div>
          <div className="row-gap">
            <button className="btn btn-primary btn-sm" type="submit">Save</button>
            <button className="btn btn-ghost btn-sm" type="button" onClick={() => setEdit(null)}>Cancel</button>
          </div>
        </form>
      )}
      {data && (data.lines.length === 0 ? <p className="empty">No checklist lines.</p> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Group</th><th>Document</th><th>Applies to</th><th>Status</th><th></th></tr></thead>
            <tbody>{data.lines.map((l) => (
              <tr key={l.id}>
                <td className="small">{l.grp}</td><td>{l.item}</td>
                <td className="small">{FILTER_COLS.filter(([k]) => l[k].length).map(([k, label]) => `${label}: ${l[k].join(", ")}`).join(" · ") || "All cases"}</td>
                <td><span className={`tag ${l.active ? "ok" : "warn"}`}>{l.active ? "active" : "off"}</span></td>
                <td className="nowrap">
                  <button className="btn btn-ghost btn-sm" onClick={() => setEdit({ ...l })}>Edit</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => remove(l)}>Remove</button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

const ORIGIN = { "built-in": "Built in", environment: "Server setting", admin: "Added by admin" };

function OfficialSites() {
  const [rows, setRows] = useState(null);
  const [f, setF] = useState({ institution: "", domain: "", note: "" });
  const [blocking, setBlocking] = useState(null);       // the row whose "Block" note is being typed
  const [why, setWhy] = useState("");
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => api.officialSites().then((r) => setRows(r.sites)).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const run = async (fn) => { setError(""); try { await fn(); load(); return true; } catch (x) { setError(x.message); return false; } };
  async function add(e) {
    e.preventDefault();
    if (await run(() => api.officialSiteAdd(f.institution, f.domain, f.note))) setF({ institution: "", domain: "", note: "" });
  }
  const shown = (rows || []).filter((r) => `${r.institution} ${r.domain}`.toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Official sites</h2>
        <input type="search" className="search" placeholder="Search sites" aria-label="Search official sites"
               value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <p className="hint">Web answers prefer these sites, search them first and label them Official. A site that
        imitates one (one letter off, the name with a hyphen or digits) is dropped from results. Add a domain only after
        checking it on the institution's own published material, and say how.</p>
      <form className="inline-form" onSubmit={add}>
        <div className="form-grid">
          <label>Institution<input type="text" required maxLength={80} value={f.institution} placeholder="Shriram Finance"
                                   onChange={(e) => setF({ ...f, institution: e.target.value })} /></label>
          <label>Domain<input type="text" required maxLength={253} value={f.domain} placeholder="shriramfinance.in"
                              onChange={(e) => setF({ ...f, domain: e.target.value })} /></label>
          <label>How it was verified<input type="text" required minLength={5} maxLength={300} value={f.note}
                                           placeholder="From the company's annual report 2025-26"
                                           onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
        </div>
        <button className="btn btn-primary btn-sm">Add official site</button>
      </form>
      {error && <p className="err" role="alert">{error}</p>}
      {rows && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Institution</th><th>Domain</th><th>Source</th><th>Verified</th><th /></tr></thead>
            <tbody>{shown.map((r) => (
              <tr key={`${r.origin}:${r.institution}:${r.domain}`} className={r.blocked ? "inactive" : ""}>
                <td>{r.institution}</td>
                <td><code>{r.domain}</code>{r.blocked && <span className="tag off">Blocked</span>}</td>
                <td className="small">{ORIGIN[r.origin] || r.origin}</td>
                <td className="small">{r.verified_by ? <>{r.note}<small className="block muted">{r.verified_by} · {r.verified_on?.slice(0, 10)}</small></> : <span className="muted">–</span>}</td>
                <td className="nowrap">
                  {r.blocked
                    ? <button className="btn btn-ghost btn-sm" onClick={() => run(() => api.officialSiteUnblock(r.domain))}>Unblock</button>
                    : blocking === r.domain
                      ? <form className="row-gap" onSubmit={async (e) => { e.preventDefault();
                          if (await run(() => api.officialSiteBlock(r.domain, why))) { setBlocking(null); setWhy(""); } }}>
                          <input type="text" required minLength={5} maxLength={300} placeholder="Why it is wrong" value={why}
                                 aria-label={`Why ${r.domain} is wrong`} onChange={(e) => setWhy(e.target.value)} />
                          <button className="btn btn-danger btn-sm">{r.origin === "admin" ? "Remove" : "Block"}</button>
                          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setBlocking(null)}>Cancel</button>
                        </form>
                      : <button className="btn btn-ghost btn-sm" onClick={() => { setBlocking(r.domain); setWhy(""); }}>
                          {r.origin === "admin" ? "Remove" : "Block"}</button>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default function DataQuality() {
  const [section, setSection] = useState("bankers");
  return (
    <>
      <nav className="seg" aria-label="Data quality sections">
        {SECTIONS.map(([id, label]) => (
          <button key={id} className={section === id ? "on" : ""} onClick={() => setSection(id)}>{label}</button>
        ))}
      </nav>
      {section === "bankers" && <BankerData />}
      {section === "rules" && <LenderRules />}
      {section === "coverage" && <ChecklistCoverage />}
      {section === "aliases" && <Aliases />}
      {section === "facts" && <Facts />}
      {section === "checklist" && <Checklist />}
      {section === "sites" && <OfficialSites />}
    </>
  );
}
