import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

// Admin > Content > Lender lists (PARTNER_TOOLS_PROMPT.md Stage 3, app/api/lender_lists.py). A lender's company list
// comes in from an upload or a knowledge-base file tagged "Company list": the admin checks the header row and columns
// the app guessed, names the lender, the kind of list and its date, and imports it as a DRAFT. The draft's counts,
// categories and minimum salaries are checked, then it is APPROVED as the lender's active version (the one before is
// archived and can be restored). Only active versions are read by Tools > Company Category Check and New Chat.

const KIND = { category: "Category list", approved: "Approved-company list" };
const KIND_HELP = {
  category: "A company not on it is shown as \"Not in the lender's list\" (no fail): the lender may still place it.",
  approved: "The lender lends only to companies on it: in New Chat a company not on it fails checkpoint 20.",
};
const STATUS = { draft: "Draft", active: "Active", archived: "Archived", rejected: "Rejected" };
const FIELDS = [["name", "Company name", true], ["category", "Category", false], ["cin", "CIN", false], ["city", "City", false]];
const day = (t) => (t ? t.slice(0, 16).replace("T", " ") : "–");
const colName = (i) => String.fromCharCode(65 + (i % 26)).repeat(Math.floor(i / 26) + 1);

function Importer({ kbFiles, onDone, onCancel }) {
  const [src, setSrc] = useState("upload");
  const [kbPath, setKbPath] = useState("");
  const [pv, setPv] = useState(null);                 // the preview from the server
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState([]);

  const fail = (e) => setProblems(e.data?.problems || [e.message]);
  const take = (p) => {
    setPv(p);
    setForm({ sheet: p.sheet, header_row: p.header_row, mapping: p.mapping, lender: p.lender || "", product: p.product,
              kind: p.mapping.category != null ? "category" : "approved", list_date: p.list_date || "", note: "" });
  };
  async function upload(file) {
    if (!file) return;
    setBusy(true); setProblems([]);
    try { take(await api.adminListUpload(file)); } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function fromKb() {
    setBusy(true); setProblems([]);
    try { take(await api.adminListPreview({ kb_path: kbPath })); } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function repreview(change) {                  // another sheet or header row: the columns are read again
    setBusy(true); setProblems([]);
    try {
      const p = await api.adminListPreview({ token: pv.token, kb_path: pv.kb_path, sheet: change.sheet ?? form.sheet,
                                             header_row: change.header_row ?? null });
      setPv(p);
      setForm((f) => ({ ...f, sheet: p.sheet, header_row: p.header_row, mapping: p.mapping,
                        kind: p.mapping.category != null ? f.kind : "approved" }));
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function submit(e) {
    e.preventDefault();
    setBusy(true); setProblems([]);
    try {
      const lst = await api.adminListImport({ token: pv.token, kb_path: pv.kb_path, ...form, list_date: form.list_date || null });
      onDone(lst);
    } catch (x) { fail(x); } finally { setBusy(false); }
  }
  const setMap = (f, v) => setForm({ ...form, mapping: { ...form.mapping, [f]: v === "" ? null : Number(v) } });
  const mappedCols = form ? new Set(Object.values(form.mapping).filter((v) => v != null)) : new Set();

  return (
    <section className="ai-side ll-import">
      <h3>Import a company list</h3>
      {!pv && (
        <>
          <div className="panel-tabs" role="tablist" aria-label="Source">
            <button type="button" role="tab" aria-selected={src === "upload"} className={src === "upload" ? "on" : ""} onClick={() => setSrc("upload")}>Upload a file</button>
            <button type="button" role="tab" aria-selected={src === "kb"} className={src === "kb" ? "on" : ""} onClick={() => setSrc("kb")}>From the knowledge base</button>
          </div>
          {src === "upload" ? (
            <label className="ai-wide">Spreadsheet (.xlsx, .xls, .xlsb or .csv)
              <input type="file" accept=".xlsx,.xlsm,.xls,.xlsb,.csv,.tsv,.txt" disabled={busy}
                     onChange={(e) => upload(e.target.files?.[0])} /></label>
          ) : (
            <div className="row-gap">
              <select aria-label="Knowledge base file" value={kbPath} onChange={(e) => setKbPath(e.target.value)} className="ll-kb">
                <option value="">Choose a file tagged "Company list"…</option>
                {kbFiles.map((f) => <option key={f.path} value={f.path} disabled={!f.on_server}>
                  {f.path}{f.bank ? ` (${f.bank})` : ""}{f.on_server ? "" : " (not on this server)"}</option>)}
              </select>
              <button type="button" className="btn btn-primary btn-sm" disabled={busy || !kbPath} onClick={fromKb}>Read it</button>
            </div>
          )}
          {busy && <p className="hint">Reading the file…</p>}
        </>
      )}
      {pv && form && (
        <form className="ai-editor" onSubmit={submit}>
          <p className="hint">File: <b>{pv.source}</b>. Check the header row and the columns the app picked.</p>
          <div className="form-grid">
            {pv.sheets.length > 1 && (
              <label>Sheet<select value={form.sheet} onChange={(e) => repreview({ sheet: e.target.value })}>
                {pv.sheets.map((s) => <option key={s}>{s}</option>)}</select></label>)}
            <label>Header row<select value={form.header_row} onChange={(e) => repreview({ header_row: Number(e.target.value) })}>
              {Array.from({ length: 30 }, (_, i) => <option key={i} value={i}>Row {i + 1}</option>)}</select></label>
            {FIELDS.map(([f, label, req]) => (
              <label key={f}>{label}{req ? "" : " (optional)"}
                <select value={form.mapping[f] ?? ""} onChange={(e) => setMap(f, e.target.value)}>
                  <option value="">{req ? "Choose a column" : "Not in this list"}</option>
                  {pv.header.map((h, i) => <option key={i} value={i}>{colName(i)}: {h || "(no heading)"}</option>)}
                </select></label>))}
          </div>
          <div className="table-wrap ll-peek">
            <table className="table">
              <thead><tr>{pv.header.map((h, i) => <th key={i} className={mappedCols.has(i) ? "ll-on" : ""}>{colName(i)} {h}</th>)}</tr></thead>
              <tbody>{pv.rows.map((r, j) => <tr key={j}>{pv.header.map((_, i) => <td key={i} className={mappedCols.has(i) ? "ll-on" : ""}>{r[i] || ""}</td>)}</tr>)}</tbody>
            </table>
          </div>
          <div className="form-grid">
            <label>Lender<input type="text" maxLength={120} value={form.lender} placeholder="e.g. Utkarsh Small Finance Bank"
                                onChange={(e) => setForm({ ...form, lender: e.target.value })} /></label>
            <label>Loan type<input type="text" maxLength={80} value={form.product} onChange={(e) => setForm({ ...form, product: e.target.value })} /></label>
            <label>List date<input type="date" value={form.list_date} onChange={(e) => setForm({ ...form, list_date: e.target.value })} /></label>
            <label>Kind of list<select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              <option value="category" disabled={form.mapping.category == null}>{KIND.category}</option>
              <option value="approved">{KIND.approved}</option></select></label>
          </div>
          <p className="hint">{KIND_HELP[form.kind]} Minimum salaries per category are set on the draft, after the import.</p>
          {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{p}</p>)}</div>}
          <div className="row-gap">
            <button className="btn btn-primary btn-sm" disabled={busy}>{busy ? "Importing…" : "Import as draft"}</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
          </div>
        </form>
      )}
      {!pv && problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{p}</p>)}</div>}
      {!pv && <div className="row-gap"><button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button></div>}
    </section>
  );
}

function Detail({ id, onChanged, onClose }) {
  const [lst, setLst] = useState(null);
  const [sal, setSal] = useState({});
  const [meta, setMeta] = useState({});
  const [problems, setProblems] = useState([]);
  const [confirm, setConfirm] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.adminList(id).then((l) => {
    setLst(l);
    setSal(Object.fromEntries(Object.keys(l.categories).map((c) => [c, l.min_salary[c] != null ? String(l.min_salary[c]) : ""])));
    setMeta({ lender: l.lender, product: l.product, kind: l.kind, list_date: l.list_date || "", note: l.note });
  }).catch((e) => setProblems([e.message])), [id]);
  useEffect(() => { load(); }, [load]);
  if (!lst) return <p className="hint">{problems[0] || "Loading…"}</p>;
  const draft = lst.status === "draft";

  async function go(fn, after) {
    setBusy(true); setProblems([]);
    try { const r = await fn(); await onChanged(); if (after) after(r); else await load(); }
    catch (e) { setProblems(e.data?.problems || [e.message]); } finally { setBusy(false); }
  }
  const saveDraft = () => api.adminListSave(id, { ...meta, list_date: meta.list_date || null, min_salary: sal });
  const save = () => go(saveDraft);
  const act = (action, what, after) => setConfirm({ what, fn: () => go(async () => {
    if (action === "approve") await saveDraft();          // what is on screen is what gets approved
    return api.adminListAct(id, action);
  }, after) });

  return (
    <section className="ai-side ll-detail" aria-label="List">
      <div className="panel-head">
        <h3>{lst.lender} · {lst.product} {lst.version ? `v${lst.version}` : ""}
          <span className={`ai-chip${lst.status === "active" ? " published" : ""}`}>{STATUS[lst.status]}</span></h3>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      <p className="ai-meta">{KIND[lst.kind]} · {lst.rows.toLocaleString("en-IN")} companies
        {lst.skipped > 0 && ` (${lst.skipped.toLocaleString("en-IN")} ${lst.skipped === 1 ? "row" : "rows"} skipped: no name or a repeat)`} · from {lst.source}
        {" "}· imported {day(lst.created)} by {lst.created_by}{lst.decided_by && ` · ${STATUS[lst.status].toLowerCase()} ${day(lst.decided)} by ${lst.decided_by}`}</p>
      {draft && (
        <div className="form-grid">
          <label>Lender<input type="text" value={meta.lender} onChange={(e) => setMeta({ ...meta, lender: e.target.value })} /></label>
          <label>Loan type<input type="text" value={meta.product} onChange={(e) => setMeta({ ...meta, product: e.target.value })} /></label>
          <label>List date<input type="date" value={meta.list_date} onChange={(e) => setMeta({ ...meta, list_date: e.target.value })} /></label>
          <label>Kind of list<select value={meta.kind} onChange={(e) => setMeta({ ...meta, kind: e.target.value })}>
            <option value="category" disabled={lst.mapping.category == null}>{KIND.category}</option>
            <option value="approved">{KIND.approved}</option></select></label>
        </div>)}
      {Object.keys(lst.categories).length > 0 && (
        <div className="table-wrap">
          <table className="table ll-cats">
            <thead><tr><th>Category (as the lender names it)</th><th className="num">Companies</th><th className="num">Minimum take-home salary a month</th></tr></thead>
            <tbody>{Object.entries(lst.categories).sort((a, b) => a[0].localeCompare(b[0], "en", { numeric: true })).map(([c, n]) => (
              <tr key={c}><td>{c}</td><td className="num">{n.toLocaleString("en-IN")}</td>
                <td className="num">{draft
                  ? <input aria-label={`Minimum salary for ${c}`} inputMode="decimal" placeholder="Not loaded" value={sal[c] || ""}
                           onChange={(e) => setSal({ ...sal, [c]: e.target.value })} />
                  : lst.min_salary[c] != null ? `₹${Number(lst.min_salary[c]).toLocaleString("en-IN")}` : "Not loaded"}</td></tr>))}
            </tbody>
          </table>
        </div>)}
      {lst.sample && (
        <details>
          <summary>First {lst.sample.length} companies</summary>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Company</th><th>Category</th><th>CIN</th><th>City</th></tr></thead>
            <tbody>{lst.sample.map((r, i) => <tr key={i}><td>{r.name}</td><td>{r.category}</td><td>{r.cin}</td><td>{r.city}</td></tr>)}</tbody>
          </table></div>
        </details>)}
      {confirm && (
        <div className="row-gap" role="alertdialog" aria-label="Confirm">
          <span>{confirm.what}</span>
          <button className="btn btn-primary btn-sm" onClick={() => { const c = confirm; setConfirm(null); c.fn(); }}>Yes</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setConfirm(null)}>Cancel</button>
        </div>)}
      {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{p}</p>)}</div>}
      <div className="row-gap">
        {draft && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={save}>Save draft</button>}
        {draft && <button className="btn btn-primary btn-sm" disabled={busy}
          onClick={() => act("approve", `Approve this list (as shown, with the minimum salaries above) as ${meta.lender}'s active ${meta.product} list? The tool and New Chat use it from now on.`)}>Approve</button>}
        {draft && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("reject", "Reject this draft? Its rows are deleted.", onClose)}>Reject</button>}
        {lst.status === "archived" && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("restore", `Make v${lst.version} ${lst.lender}'s active list again?`)}>Restore</button>}
        {lst.status === "active" && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("withdraw", `Stop using ${lst.lender}'s list? The tool then shows "List not loaded" for this lender.`)}>Withdraw</button>}
        {["active", "archived"].includes(lst.status) && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("copy", "Copy this version as a new draft (to change its minimum salaries, say)?", (r) => onClose(r.id))}>Copy as new draft</button>}
      </div>
    </section>
  );
}

export default function LenderLists() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);
  const [open, setOpen] = useState(null);
  const load = useCallback(() => api.adminLists().then(setData).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  if (error && !data) return <p className="err" role="alert">{error === "Lender lists are not switched on."
    ? "Lender lists are switched off (TOOL_COMPANY_CATEGORY=off). Set it to admin to import and check lists." : error}</p>;
  if (!data) return <p className="hint">Loading…</p>;
  return (
    <div className="kn-admin">
      <p className="hint">
        {data.mode === "admin" ? "Mode: admin preview. Only admins see Tools > Company Category Check; New Chat does not read the lists yet."
          : "Mode: on. Partners use Tools > Company Category Check, and New Chat's checkpoint 20 reads the active lists."}
        {" "}Only an approved (active) version is used. Every result names the list's date.
      </p>
      {importing ? (
        <Importer kbFiles={data.kb_files} onCancel={() => setImporting(false)}
                  onDone={(lst) => { setImporting(false); load(); setOpen(lst.id); }} />
      ) : (
        <div className="row-gap kn-bar">
          <button className="btn btn-primary btn-sm" onClick={() => { setOpen(null); setImporting(true); }}>
            <Icon name="plus" size={16} /> Import a company list</button>
        </div>
      )}
      {open && <Detail key={open} id={open} onChanged={load} onClose={(next) => setOpen(typeof next === "number" ? next : null)} />}
      {!data.lists.length ? <p className="empty">No lists imported yet.</p> : (
        <div className="table-wrap">
          <table className="table ll-table">
            <thead><tr><th>Lender</th><th>Loan type</th><th>Kind</th><th>Status</th><th>List date</th><th className="num">Companies</th><th /></tr></thead>
            <tbody>
              {data.lists.map((l) => (
                <tr key={l.id} className={open === l.id ? "ll-open" : ""}>
                  <td><b>{l.lender}</b></td><td>{l.product}</td><td>{KIND[l.kind]}</td>
                  <td><span className={`ai-chip${l.status === "active" ? " published" : ""}`}>{STATUS[l.status]}{l.version ? ` v${l.version}` : ""}</span></td>
                  <td>{l.list_date || "–"}</td><td className="num">{l.rows.toLocaleString("en-IN")}</td>
                  <td><button className="btn btn-ghost btn-sm" onClick={() => { setImporting(false); setOpen(l.id); }}>Open</button></td>
                </tr>))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
