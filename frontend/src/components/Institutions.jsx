import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

// The financial institution registry (Admin > Institutions): the lenders whose official information the copilot
// uses, their official domains (the app's one list of official sites) and the pages to monitor. Phase 1: the
// registry; scanning comes later and reads it.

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

function Detail({ id, options, onBack, onChanged }) {
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [edit, setEdit] = useState(null);
  const [dom, setDom] = useState({ domain: "", note: "" });
  const [removing, setRemoving] = useState(null);
  const [why, setWhy] = useState("");
  const [src, setSrc] = useState({ url: "", kind: "product_page", source_class: "official_website", product: "", frequency: "" });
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
              <small className="block muted">Scanning starts in the next phase; this sets what it will do.</small></td></tr>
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

      <h3>Pages to monitor ({d.source_list.length})</h3>
      <p className="hint">A page counts as an official source only on the domains above. Anything else can be kept as a
        third-party reference, which never becomes the lender's policy.</p>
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
                <td className="small">{s.last_scanned_at ? `${day(s.last_scanned_at)} · ${s.last_status}` : "Not yet"}</td>
                <td className="nowrap">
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
        <Kpi label="Monitoring on" value={s.monitored} icon="pulse" sub="Scanning starts in the next phase" />
        <Kpi label="Pages registered" value={s.sources} icon="file" sub={`${s.monitored_sources} active`} />
        <Kpi label="Without an official domain" value={s.without_domain} icon="alert" sub="Add one before adding pages" />
      </div>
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
