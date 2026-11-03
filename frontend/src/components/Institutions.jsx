import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

// The financial institution registry (Admin > Institutions): the lenders whose official information the copilot
// uses, their official domains (the app's one list of official sites) and the pages to monitor. Phase 1: the
// registry; Phase 2 fetches the pages (Scan now, Find pages, versions); Phase 3 reads policy values from them;
// Phase 5 adds a version an admin has read to the knowledge base (Versions > Add to knowledge base).

const KIND = { website: "Website", product_page: "Product page", rates_page: "Rates page", policy_pdf: "Policy PDF",
               documents_page: "Documents page", sitemap: "Sitemap", other: "Other" };
const CLASS = { official_website: "Official website", official_pdf: "Official PDF", official_document: "Official document",
                regulator: "Regulator", authorized_feed: "Authorized feed", third_party: "Third-party (reference only)" };
const FREQ = { daily: "Daily", weekly: "Weekly", monthly: "Monthly", manual: "Manual only" };
const day = (t) => (t ? t.slice(0, 10) : "–");

function Kpi({ label, value, sub, icon }) {
  return (
    <div className="kpi">
      <div className="kpi-top"><span className="kpi-icon"><Icon name={icon} size={15} /></span><span className="kpi-label">{label}</span></div>
      <div className="kpi-value">{value}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  );
}

function AddInstitution({ options, onAdded }) {
  const [f, setF] = useState({ name: "", type: "NBFC", aliases: "", frequency: "weekly" });
  const [error, setError] = useState("");
  async function submit(e) {
    e.preventDefault();
    setError("");
    try { const r = await api.institutionAdd(f); setF({ name: "", type: "NBFC", aliases: "", frequency: "weekly" }); onAdded(r.id); }
    catch (x) { setError(x.message); }
  }
  return (
    <form className="inline-form" onSubmit={submit}>
      <div className="form-grid">
        <label>Name<input type="text" required maxLength={80} value={f.name} placeholder="Example Finance Ltd"
                          onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label>Type<select value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>
          {options.types.map((t) => <option key={t}>{t}</option>)}</select></label>
        <label>Other spellings<input type="text" maxLength={300} value={f.aliases} placeholder="EFL, Example Fin"
                                     onChange={(e) => setF({ ...f, aliases: e.target.value })} /></label>
        <label>Scan frequency<select value={f.frequency} onChange={(e) => setF({ ...f, frequency: e.target.value })}>
          {options.frequencies.map((x) => <option key={x} value={x}>{FREQ[x]}</option>)}</select></label>
      </div>
      <button className="btn btn-primary btn-sm"><Icon name="plus" size={14} />Add institution</button>
      {error && <p className="err" role="alert">{error}</p>}
    </form>
  );
}

const SCAN = { new: "First read", changed: "Changed", unchanged: "Unchanged", sitemap: "Sitemap read",
               robots_disallowed: "Not allowed by robots.txt", robots_unreadable: "robots.txt unreadable",
               unsafe_url: "Unsafe address", offsite_redirect: "Redirected off the site", http_error: "Refused",
               server_error: "Site error", rate_limited: "Site asked to slow down", unsupported_type: "Unsupported file",
               too_large: "Too large", network_error: "Network error", unreadable: "No readable text" };
const scanText = (s) => SCAN[s] || s || "Not yet";
const when = (t) => (t ? t.slice(0, 16).replace("T", " ") : "–");
const READ = { done: "", read_before: "Read before", reference_only: "Not read: a third-party reference",
               no_product: "Not read: set the page's loan product", no_policy_text: "No lending criteria on the page",
               over_budget: "Waiting: this month's budget is used up", provider_failure: "Waiting: the AI provider failed",
               no_model: "Waiting: no AI provider configured" };
// What was read from a stored version into pending policy facts (Phase 3)
const readText = (e) => (!e ? "–" : e.status === "done"
  ? `${e.facts_added} pending fact${e.facts_added === 1 ? "" : "s"} (product: ${e.product})` : READ[e.status] || e.status);

// A page's versions: every scan, and the text of a stored version (page text is untrusted: shown as plain text).
const OFFICIAL = ["official_website", "official_pdf", "official_document", "regulator"];   // can go into the knowledge base

function Versions({ source, onClose, onKb }) {
  const [rows, setRows] = useState(null);
  const [kb, setKb] = useState(null);
  const [text, setText] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const load = useCallback(() => api.institutionVersions(source.id).then((r) => { setRows(r.versions); setKb(r.kb); })
    .catch((e) => setError(e.message)), [source.id]);
  useEffect(() => { load(); }, [load]);
  const addToKb = (snapId) => { setError(""); setNote("");
    api.institutionAddToKb(source.id, snapId).then((r) => { setNote(`Added to the knowledge base as ${r.kb_path}; it is being indexed.`); load(); onKb?.(); })
      .catch((e) => setError(e.message)); };
  const official = OFFICIAL.includes(source.source_class);
  return (
    <div className="sub-panel">
      <div className="panel-head"><h3>Versions of {source.url}</h3>
        <button className="btn btn-ghost btn-sm" onClick={onClose}><Icon name="x" size={14} />Close</button></div>
      {kb && <p className="hint">In the knowledge base as <b>{kb.kb_path}</b> (version added {when(kb.added_at)} by {kb.added_by}).
        {kb.outdated && <> A newer version has been read since: <button className="btn btn-ghost btn-sm"
          onClick={() => addToKb(kb.latest_snapshot_id)}>Update the knowledge-base copy</button></>}</p>}
      {official && !kb && <p className="hint">Not in the knowledge base. Read a version, then add it: chat will then find the
        page's text with its address and date. Nothing is added automatically.</p>}
      {note && <p className="hint" role="status">{note}</p>}
      {error && <p className="err">{error}</p>}
      {rows && !rows.length && <p className="muted">Not scanned yet.</p>}
      {rows && rows.length > 0 && (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Scanned</th><th>Result</th><th>Title</th><th>Characters</th><th>Values read</th><th /></tr></thead>
          <tbody>{rows.map((v) => (
            <tr key={v.id}><td className="small nowrap">{when(v.fetched_at)}</td>
              <td className="small">{scanText(v.status)}{v.error && <small className="block muted">{v.error}</small>}</td>
              <td className="small">{v.title || "–"}</td><td className="small">{v.chars || "–"}</td>
              <td className="small">{readText(v.extraction)}</td>
              <td className="nowrap">{v.content_hash && v.status !== "sitemap" && (<>
                <button className="btn btn-ghost btn-sm" onClick={() => api.institutionVersionText(v.id).then(setText)
                  .catch((e) => setError(e.message))}>Read</button>
                {official && v.text_file && (kb?.snapshot_id === v.id ? <span className="tag ok">In knowledge base</span>
                  : <button className="btn btn-ghost btn-sm" title="Add this version's text (or its PDF) to the knowledge base"
                            onClick={() => addToKb(v.id)}>Add to knowledge base</button>)}</>)}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      {text && (
        <>
          <p className="small muted">Text as read on {when(text.fetched_at)}{text.truncated ? " (first 50,000 characters)" : ""}.
            It is the page's own content: check it against the live page before relying on it.</p>
          <pre className="page-text">{text.text}</pre>
        </>
      )}
    </div>
  );
}

// Loan pages found on the institution's sitemaps and pages: nothing is monitored until an admin adds it.
function Candidates({ id, onAdded }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api.institutionCandidates(id).then((r) => setRows(r.candidates)).catch((e) => setError(e.message)), [id]);
  useEffect(() => { load(); }, [load]);
  const act = async (fn) => { setError(""); try { await fn(); load(); onAdded(); } catch (x) { setError(x.message); } };
  if (!rows?.length) return error ? <p className="err">{error}</p> : null;
  return (
    <>
      <h3>Pages found ({rows.length})</h3>
      <p className="hint">From the institution's sitemaps and the links on its pages, on its official domains. Add the
        ones to monitor; each is checked again when added.</p>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Page</th><th>Kind</th><th>Product</th><th>Found</th><th /></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.id}>
            <td className="small"><a href={r.url} target="_blank" rel="noopener noreferrer">{r.url}</a></td>
            <td className="small">{KIND[r.kind] || r.kind}</td><td className="small">{r.product || "–"}</td>
            <td className="small">{r.found_via}</td>
            <td className="nowrap">
              <button className="btn btn-sm" onClick={() => act(() => api.institutionCandidateAdd(r.id))}>Add</button>
              <button className="btn btn-ghost btn-sm" onClick={() => act(() => api.institutionCandidateIgnore(r.id))}>Ignore</button>
            </td>
          </tr>
        ))}</tbody>
      </table></div>
    </>
  );
}

function Jobs({ id }) {
  const [rows, setRows] = useState(null);
  useEffect(() => { api.institutionJobs(id).then((r) => setRows(r.jobs)).catch(() => setRows([])); }, [id]);
  if (!rows?.length) return null;
  return (
    <>
      <h3>Recent scans</h3>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Queued</th><th>Job</th><th>Status</th><th>Tries</th><th>Detail</th></tr></thead>
        <tbody>{rows.slice(0, 30).map((j) => (
          <tr key={j.id}><td className="small nowrap">{when(j.created)}</td>
            <td className="small">{j.kind === "scan" ? (j.url || "a page") : "Find pages"}</td>
            <td className="small">{j.status}</td><td className="small">{j.attempts}</td>
            <td className="small">{j.error || (j.result ? (() => { try { const r = JSON.parse(j.result);
              return r.status ? scanText(r.status) : r.new != null ? `${r.new} new page(s) found` : ""; } catch { return ""; } })() : "")}</td></tr>
        ))}</tbody>
      </table></div>
    </>
  );
}

function Detail({ id, options, onBack, onChanged }) {
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [edit, setEdit] = useState(null);
  const [dom, setDom] = useState({ domain: "", note: "" });
  const [removing, setRemoving] = useState(null);
  const [why, setWhy] = useState("");
  const [src, setSrc] = useState({ url: "", kind: "product_page", source_class: "official_website", product: "", frequency: "" });
  const [versionsOf, setVersionsOf] = useState(null);
  const [note, setNote] = useState("");
  const [bump, setBump] = useState(0);                   // reloads the found pages and recent scans
  const queue = async (fn, what) => {
    setError(""); setNote("");
    try { const r = await fn(); setNote(r.queued ? `${what} queued (${r.queued}). Pages are fetched one at a time, a few
      seconds apart per site; refresh in a minute.` : `${what}: already queued.`); setBump((n) => n + 1); }
    catch (x) { setError(x.message); }
  };
  const load = useCallback(() => api.institution(id).then((r) => { setD(r); setEdit(null); }).catch((e) => setError(e.message)), [id]);
  useEffect(() => { load(); }, [load]);
  const run = async (fn, after) => {
    setError("");
    try { const r = await fn(); if (r?.id) setD(r); after?.(); onChanged(); return true; } catch (x) { setError(x.message); return false; }
  };
  if (!d) return <section className="panel">{error ? <p className="err">{error}</p> : <p className="muted">Loading…</p>}</section>;
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>{d.name}</h2>
        <button className="btn btn-ghost btn-sm" onClick={onBack}><Icon name="back" size={14} />All institutions</button>
      </div>
      {error && <p className="err" role="alert">{error}</p>}

      {edit ? (
        <form className="inline-form" onSubmit={(e) => { e.preventDefault(); run(() => api.institutionUpdate(id, edit)); }}>
          <div className="form-grid">
            <label>Type<select value={edit.type} onChange={(e) => setEdit({ ...edit, type: e.target.value })}>
              {options.types.map((t) => <option key={t}>{t}</option>)}</select></label>
            <label>Regulatory category<input type="text" maxLength={60} value={edit.regulatory_category}
                                             onChange={(e) => setEdit({ ...edit, regulatory_category: e.target.value })} /></label>
            <label>Other spellings<input type="text" maxLength={300} value={edit.aliases}
                                         onChange={(e) => setEdit({ ...edit, aliases: e.target.value })} /></label>
            <label>Monitoring<select value={edit.monitoring} onChange={(e) => setEdit({ ...edit, monitoring: e.target.value })}>
              <option value="active">Active</option><option value="paused">Paused</option></select></label>
            <label>Scan frequency<select value={edit.frequency} onChange={(e) => setEdit({ ...edit, frequency: e.target.value })}>
              {options.frequencies.map((x) => <option key={x} value={x}>{FREQ[x]}</option>)}</select></label>
            <label>Notes<input type="text" maxLength={500} value={edit.notes} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></label>
          </div>
          <div className="row-gap">
            <button className="btn btn-primary btn-sm">Save</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEdit(null)}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="table-wrap">
          <table className="table"><tbody>
            <tr><th>Type</th><td>{d.type}{!d.type_checked && <span className="tag off">Inferred: check</span>}</td></tr>
            <tr><th>Regulatory category</th><td>{d.regulatory_category || "–"}</td></tr>
            <tr><th>Other spellings</th><td>{d.aliases.join(", ") || "–"}</td></tr>
            <tr><th>Monitoring</th><td>{d.monitoring === "active" ? "Active" : "Paused"} · {FREQ[d.frequency]}
              <small className="block muted">Active: its pages are scanned on schedule when scheduled scans are switched on; Scan now always works.</small></td></tr>
            <tr><th>Notes</th><td>{d.notes || "–"}</td></tr>
            <tr><th>Last changed</th><td className="small">{day(d.updated)} by {d.updated_by}</td></tr>
          </tbody></table>
          <button className="btn btn-ghost btn-sm" onClick={() => setEdit({ type: d.type, regulatory_category: d.regulatory_category,
            aliases: d.aliases.join(", "), monitoring: d.monitoring, frequency: d.frequency, notes: d.notes })}>
            <Icon name="edit" size={14} />Edit details</button>
        </div>
      )}

      <h3>Official domains</h3>
      <p className="hint">The app's one list of official sites: web answers label these Official and policy research reads
        only these. Add a domain only after checking it on the institution's own published material, and say how.</p>
      <ul className="plain-list">
        {d.domains.map((x) => (
          <li key={x} className="row-gap"><code>{x}</code>
            {removing === x ? (
              <form className="row-gap" onSubmit={(e) => { e.preventDefault();
                run(() => api.institutionRemoveDomain(id, x, why), () => { setRemoving(null); setWhy(""); }); }}>
                <input type="text" required minLength={5} maxLength={300} placeholder="Why it is wrong" value={why}
                       aria-label={`Why ${x} is wrong`} onChange={(e) => setWhy(e.target.value)} />
                <button className="btn btn-danger btn-sm">Remove</button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setRemoving(null)}>Cancel</button>
              </form>
            ) : <button className="btn btn-ghost btn-sm" onClick={() => { setRemoving(x); setWhy(""); }}>Remove</button>}
          </li>
        ))}
        {!d.domains.length && <li className="muted">No official domain yet: pages can only be added as references.</li>}
      </ul>
      <form className="inline-form" onSubmit={(e) => { e.preventDefault();
        run(() => api.institutionAddDomain(id, dom.domain, dom.note), () => setDom({ domain: "", note: "" })); }}>
        <div className="form-grid">
          <label>Domain<input type="text" required maxLength={253} value={dom.domain} placeholder="examplefinance.in"
                              onChange={(e) => setDom({ ...dom, domain: e.target.value })} /></label>
          <label>How it was verified<input type="text" required minLength={5} maxLength={300} value={dom.note}
                                           placeholder="From the RBI list of registered NBFCs"
                                           onChange={(e) => setDom({ ...dom, note: e.target.value })} /></label>
        </div>
        <button className="btn btn-sm">Add domain</button>
      </form>

      <div className="row-gap">
        <button className="btn btn-sm" disabled={!d.source_list.length} onClick={() => queue(() => api.institutionScan(id), "Scan")}>
          <Icon name="refresh" size={14} />Scan now</button>
        <button className="btn btn-ghost btn-sm" disabled={!d.domains.length}
                onClick={() => queue(() => api.institutionDiscover(id), "Finding pages")}><Icon name="search" size={14} />Find pages</button>
        <button className="btn btn-ghost btn-sm" onClick={() => { load(); setBump((n) => n + 1); }}>Refresh</button>
      </div>
      {note && <p className="hint" role="status">{note}</p>}
      <h3>Pages to monitor ({d.source_list.length})</h3>
      <p className="hint">A page counts as an official source only on the domains above. Anything else can be kept as a
        third-party reference, which never becomes the lender's policy. A new or changed version of an official page is read
        into <b>pending</b> policy facts (rates, fees, LTV, CIBIL, tenure ...); approve them in Data quality → Policy facts.
        Set a page's loan product so it can be read.</p>
      {d.source_list.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Page</th><th>Kind</th><th>Class</th><th>Product</th><th>Frequency</th><th>Last scan</th><th /></tr></thead>
            <tbody>{d.source_list.map((s) => (
              <tr key={s.id} className={s.status === "paused" ? "inactive" : ""}>
                <td className="small"><a href={s.url} target="_blank" rel="noopener noreferrer">{s.url}</a></td>
                <td className="small">{KIND[s.kind] || s.kind}</td>
                <td className="small">{CLASS[s.source_class] || s.source_class}</td>
                <td className="small">{s.product || "All"}</td>
                <td className="small">{s.frequency ? FREQ[s.frequency] : `${FREQ[d.frequency]} (institution)`}</td>
                <td className="small">{s.last_scanned_at ? `${day(s.last_scanned_at)} · ${scanText(s.last_status)}` : "Not yet"}
                  {s.kb && <span className={`tag ${s.kb.outdated ? "warn" : "ok"} block`} title={s.kb.kb_path}>
                    {s.kb.outdated ? "Knowledge-base copy out of date" : "In knowledge base"}</span>}</td>
                <td className="nowrap">
                  <button className="btn btn-ghost btn-sm" onClick={() => setVersionsOf(s)}>Versions</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => queue(() => api.institutionSourceScan(s.id), "Scan")}>Scan</button>
                  <button className="btn btn-ghost btn-sm" title="Read the latest version into pending policy facts (uses the monitoring budget)"
                          onClick={() => queue(() => api.institutionExtract(s.id), "Reading values")}>Read values</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => run(() => api.institutionSourceUpdate(s.id,
                    { status: s.status === "active" ? "paused" : "active" }))}>{s.status === "active" ? "Pause" : "Resume"}</button>
                  <button className="btn btn-ghost btn-sm" aria-label={`Remove ${s.url}`}
                          onClick={() => run(() => api.institutionSourceDelete(s.id))}><Icon name="trash" size={14} /></button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <form className="inline-form" onSubmit={(e) => { e.preventDefault();
        run(() => api.institutionSourceAdd(id, src), () => setSrc({ ...src, url: "", product: "" })); }}>
        <div className="form-grid">
          <label>Page address<input type="url" required maxLength={1000} value={src.url} placeholder="https://…"
                                    onChange={(e) => setSrc({ ...src, url: e.target.value })} /></label>
          <label>Kind<select value={src.kind} onChange={(e) => setSrc({ ...src, kind: e.target.value })}>
            {options.source_kinds.map((k) => <option key={k} value={k}>{KIND[k]}</option>)}</select></label>
          <label>Class<select value={src.source_class} onChange={(e) => setSrc({ ...src, source_class: e.target.value })}>
            {options.source_classes.map((k) => <option key={k} value={k}>{CLASS[k]}</option>)}</select></label>
          <label>Loan product<input type="text" maxLength={60} value={src.product} placeholder="LAP (empty: all)"
                                    onChange={(e) => setSrc({ ...src, product: e.target.value })} /></label>
          <label>Frequency<select value={src.frequency} onChange={(e) => setSrc({ ...src, frequency: e.target.value })}>
            <option value="">As the institution</option>
            {options.frequencies.map((x) => <option key={x} value={x}>{FREQ[x]}</option>)}</select></label>
        </div>
        <button className="btn btn-sm">Add page</button>
      </form>
      {versionsOf && <Versions source={versionsOf} onClose={() => setVersionsOf(null)} onKb={load} />}
      <Candidates key={`c${bump}`} id={id} onAdded={() => { load(); onChanged(); }} />
      <Jobs key={`j${bump}`} id={id} />

      <h3>History</h3>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>When</th><th>Change</th><th>By</th><th>Detail</th></tr></thead>
          <tbody>{d.events.map((e, i) => (
            <tr key={i}><td className="small nowrap">{e.at.slice(0, 16).replace("T", " ")}</td><td className="small">{e.action.replace(/_/g, " ")}</td>
              <td className="small">{e.by}</td><td className="small">{e.detail}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="row-gap">
        <button className="btn btn-danger btn-sm" onClick={async () => {
          if (await run(() => api.institutionDelete(id))) onBack(); }}>Delete institution</button>
        <small className="muted">Its official domains stay official; remove them first if they are wrong.</small>
      </p>
    </section>
  );
}

export default function Institutions() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [open, setOpen] = useState(null);
  const load = useCallback(() => api.institutions().then(setData).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const shown = useMemo(() => (data?.institutions || []).filter((i) => (!type || i.type === type) &&
    `${i.name} ${i.aliases.join(" ")} ${i.domains.join(" ")}`.toLowerCase().includes(q.trim().toLowerCase())), [data, q, type]);
  if (error) return <p className="err" role="alert">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  if (open) return <Detail id={open} options={data.options} onBack={() => { setOpen(null); load(); }} onChanged={load} />;
  const s = data.stats;
  return (
    <>
      <div className="kpis">
        <Kpi label="Institutions" value={s.institutions} icon="book" sub={`${s.unchecked_types} with an inferred type to check`} />
        <Kpi label="Monitoring on" value={s.monitored} icon="pulse"
             sub={data.monitor.scheduled ? "Scheduled scans on" : "Scheduled scans off (INSTITUTION_MONITOR); Scan now works"} />
        <Kpi label="Pages registered" value={s.sources} icon="file" sub={`${s.monitored_sources} active`} />
        <Kpi label="Pages changed (7 days)" value={data.monitor.changed_7d} icon="refresh"
             sub={`Last good scan: ${when(data.monitor.last_success)}`} />
        <Kpi label="Failed scans (7 days)" value={data.monitor.failed_7d} icon="alert" sub={`${data.monitor.queued} queued`} />
        <Kpi label="Pages found to review" value={data.monitor.candidates} icon="search" sub="Open an institution to add them" />
        <Kpi label="Monitoring spend this month" value={`₹${data.monitor.budget.spent_inr.toFixed(0)}`} icon="card"
             sub={`of ₹${data.monitor.budget.budget_inr.toFixed(0)}` + (data.monitor.waiting ? ` · ${data.monitor.waiting} page(s) waiting` : "")} />
        <Kpi label="Without an official domain" value={s.without_domain} icon="alert" sub="Add one before adding pages" />
        <Kpi label="Pages failing now" value={data.monitor.failing_pages} icon="alert"
             sub={`Stored versions: ${data.monitor.storage_mb} MB`} />
      </div>
      {data.monitor.failing.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>Pages failing now ({data.monitor.failing_pages})</h2></div>
          <p className="hint">Active pages whose latest scan failed, longest failing first. A page that keeps failing needs
            you: open its institution to give a new address (Find pages), pause it, or upload the document to the knowledge
            base instead. A site that refuses the monitor or loads its content with JavaScript will not start working by
            itself.</p>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Institution</th><th>Page</th><th>Latest scan</th><th>Last read well</th><th /></tr></thead>
            <tbody>{data.monitor.failing.map((f) => (
              <tr key={f.id}><td>{f.institution}</td>
                <td className="small"><a href={f.url} target="_blank" rel="noopener noreferrer">{f.url}</a></td>
                <td className="small">{scanText(f.last_status)} · {when(f.last_scanned_at)}
                  {f.error && <small className="block muted">{f.error}</small>}</td>
                <td className="small">{f.last_ok ? when(f.last_ok) : "Never"}</td>
                <td><button className="btn btn-ghost btn-sm" onClick={() => setOpen(f.institution_id)}>Open</button></td></tr>
            ))}</tbody>
          </table></div>
        </section>
      )}
      <section className="panel">
        <div className="panel-head">
          <h2>Institutions</h2>
          <div className="row-gap">
            <select value={type} aria-label="Filter by type" onChange={(e) => setType(e.target.value)}>
              <option value="">All types</option>{data.options.types.map((t) => <option key={t}>{t}</option>)}</select>
            <input type="search" className="search" placeholder="Search institutions" aria-label="Search institutions"
                   value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        <AddInstitution options={data.options} onAdded={(id) => { load(); setOpen(id); }} />
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Institution</th><th>Type</th><th>Official domains</th><th>Pages</th><th>Monitoring</th><th /></tr></thead>
            <tbody>{shown.map((i) => (
              <tr key={i.id}>
                <td>{i.name}</td>
                <td className="small">{i.type}{!i.type_checked && <span className="tag off">Check</span>}</td>
                <td className="small">{i.domains.map((x) => <code key={x} className="block">{x}</code>)}{!i.domains.length && <span className="muted">None</span>}</td>
                <td className="small">{i.sources}</td>
                <td className="small">{i.monitoring === "active" ? `Active · ${FREQ[i.frequency]}` : "Paused"}</td>
                <td><button className="btn btn-ghost btn-sm" onClick={() => setOpen(i.id)}>Open</button></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </section>
    </>
  );
}
