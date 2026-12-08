import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

// Admin > Content > Lender lists (PARTNER_TOOLS_PROMPT.md Stages 3 and 4, app/api/lender_lists.py). A lender's company
// list or PIN list comes in from an upload or a knowledge-base file tagged "Company list" / "Pincode list": the admin
// checks the header row and columns the app guessed, names the lender, the kind of list and its date, and imports it
// as a DRAFT. The draft's counts (and, for a company list, its minimum salaries; for a PIN list, how each status value
// was read) are checked, then it is APPROVED as the lender's active version (the one before is archived and can be
// restored). Only active versions are read by the Tools and New Chat.

const TYPES = {
  company: {
    label: "Company lists", one: "company list", rows: "Companies", unit: ["company", "companies"], kbTag: "Company list",
    switch: "TOOL_COMPANY_CATEGORY", tool: "Tools > Company Category Check", chat: "New Chat's checkpoint 20",
    fields: [["name", "Company name", true], ["category", "Category", false], ["cin", "CIN", false], ["city", "City", false]],
    kinds: { category: "Category list", approved: "Approved-company list" },
    help: {
      category: "A company not on it is shown as \"Not in the lender's list\" (no fail): the lender may still place it.",
      approved: "The lender lends only to companies on it: in New Chat a company not on it fails checkpoint 20.",
    },
    skipped: "no name or a repeat",
  },
  pin: {
    label: "PIN lists", one: "PIN list", rows: "PIN codes", unit: ["PIN code", "PIN codes"], kbTag: "Pincode list",
    switch: "TOOL_PINCODE", tool: "Tools > Bank-wise PIN Code List", chat: "New Chat's PIN code check",
    fields: [["pin", "PIN code", true], ["status", "Status (serviceable / negative / OGL)", false], ["city", "City / area", false],
             ["district", "District", false], ["state", "State", false], ["branch", "Branch", false], ["note", "Note", false]],
    kinds: { serviceable: "Serviceable PIN codes", negative: "Negative-area PIN codes", mixed: "Mixed (status column)" },
    help: {
      serviceable: "Every PIN in it is serviceable. A PIN not in it is shown as \"Not in the lender's PIN list\" (no fail).",
      negative: "Every PIN in it is a negative area: in New Chat a case there fails this lender. It is kept apart from the serviceable list.",
      mixed: "The status column says which PIN is serviceable, negative or OGL. Check how each value was read on the draft.",
    },
    skipped: "no 6-digit PIN or a repeat",
  },
};
const READ_AS = { serviceable: "Serviceable", negative: "Negative area", ogl: "OGL", unread: "Not read (not used)" };
const STATUS = { draft: "Draft", active: "Active", archived: "Archived", rejected: "Rejected" };
const day = (t) => (t ? t.slice(0, 16).replace("T", " ") : "–");
const colName = (i) => String.fromCharCode(65 + (i % 26)).repeat(Math.floor(i / 26) + 1);
const count = (n, [one, many]) => `${n.toLocaleString("en-IN")} ${n === 1 ? one : many}`;

// The kinds a list can have, given whether a column says each row's status / category.
function kindsFor(type, mapping) {
  if (type === "pin") return mapping.status != null ? ["mixed"] : ["serviceable", "negative"];
  return mapping.category != null ? ["category", "approved"] : ["approved"];
}
const firstKind = (type, mapping, kind) => (kindsFor(type, mapping).includes(kind) ? kind : kindsFor(type, mapping)[0]);

function Importer({ type, kbFiles, onDone, onCancel }) {
  const T = TYPES[type];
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
              kind: firstKind(type, p.mapping, ""), list_date: p.list_date || "", note: "" });
  };
  async function upload(file) {
    if (!file) return;
    setBusy(true); setProblems([]);
    try { take(await api.adminListUpload(file, type)); } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function fromKb() {
    setBusy(true); setProblems([]);
    try { take(await api.adminListPreview({ list_type: type, kb_path: kbPath })); } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function repreview(change) {                  // another sheet or header row: the columns are read again
    setBusy(true); setProblems([]);
    try {
      const p = await api.adminListPreview({ list_type: type, token: pv.token, kb_path: pv.kb_path,
                                             sheet: change.sheet ?? form.sheet, header_row: change.header_row ?? null });
      setPv(p);
      setForm((f) => ({ ...f, sheet: p.sheet, header_row: p.header_row, mapping: p.mapping,
                        kind: firstKind(type, p.mapping, f.kind) }));
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function submit(e) {
    e.preventDefault();
    setBusy(true); setProblems([]);
    try {
      const lst = await api.adminListImport({ list_type: type, token: pv.token, kb_path: pv.kb_path, ...form,
                                              list_date: form.list_date || null });
      onDone(lst);
    } catch (x) { fail(x); } finally { setBusy(false); }
  }
  const setMap = (f, v) => {
    const mapping = { ...form.mapping, [f]: v === "" ? null : Number(v) };
    setForm({ ...form, mapping, kind: firstKind(type, mapping, form.kind) });
  };
  const mappedCols = form ? new Set(Object.values(form.mapping).filter((v) => v != null)) : new Set();
  const allowed = form ? kindsFor(type, form.mapping) : [];

  return (
    <section className="ai-side ll-import">
      <h3>Import a {T.one}</h3>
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
                <option value="">Choose a file tagged "{T.kbTag}"…</option>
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
              {type === "pin" && <option value={-1}>No header row (the first row is a PIN)</option>}
              {Array.from({ length: 30 }, (_, i) => <option key={i} value={i}>Row {i + 1}</option>)}</select></label>
            {T.fields.map(([f, label, req]) => (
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
              {Object.entries(T.kinds).map(([k, label]) => <option key={k} value={k} disabled={!allowed.includes(k)}>{label}</option>)}
            </select></label>
          </div>
          <p className="hint">{T.help[form.kind]}{type === "company" && " Minimum salaries per category are set on the draft, after the import."}</p>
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

// How each status value written in a PIN file was read: the admin checks this before approving.
function PinValues({ lst }) {
  const entries = Object.entries(lst.categories).sort((a, b) => b[1].rows - a[1].rows);
  const unread = entries.filter(([, v]) => v.status === "unread");
  return (
    <>
      <p className="ai-meta">{Object.entries(lst.summary || {}).map(([s, n]) => `${READ_AS[s] || s}: ${n.toLocaleString("en-IN")}`).join(" · ")}</p>
      {unread.length > 0 && (
        <p className="tool-warn" role="note"><Icon name="alert" size={16} />
          <span>{count(unread.reduce((n, [, v]) => n + v.rows, 0), ["row has", "rows have"])} a status the app cannot read
            ({unread.map(([k]) => `"${k}"`).join(", ")}). Those PIN codes are never used; fix the file and import it again if they matter.</span></p>)}
      {lst.kind === "mixed" && (
        <div className="table-wrap">
          <table className="table ll-cats">
            <thead><tr><th>Status as written in the file</th><th>Read as</th><th className="num">Rows</th></tr></thead>
            <tbody>{entries.map(([k, v]) => (
              <tr key={k} className={v.status === "unread" ? "ll-unread" : ""}><td>{k || "(blank)"}</td><td>{READ_AS[v.status]}</td>
                <td className="num">{v.rows.toLocaleString("en-IN")}</td></tr>))}
            </tbody>
          </table>
        </div>)}
    </>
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
    if (l.list_type !== "pin")
      setSal(Object.fromEntries(Object.keys(l.categories).map((c) => [c, l.min_salary[c] != null ? String(l.min_salary[c]) : ""])));
    setMeta({ lender: l.lender, product: l.product, kind: l.kind, list_date: l.list_date || "", note: l.note });
  }).catch((e) => setProblems([e.message])), [id]);
  useEffect(() => { load(); }, [load]);
  if (!lst) return <p className="hint">{problems[0] || "Loading…"}</p>;
  const type = lst.list_type === "pin" ? "pin" : "company";
  const T = TYPES[type];
  const draft = lst.status === "draft";
  const allowed = kindsFor(type, lst.mapping);

  async function go(fn, after) {
    setBusy(true); setProblems([]);
    try { const r = await fn(); await onChanged(); if (after) after(r); else await load(); }
    catch (e) { setProblems(e.data?.problems || [e.message]); } finally { setBusy(false); }
  }
  const saveDraft = () => api.adminListSave(id, { ...meta, list_date: meta.list_date || null,
                                                  ...(type === "company" ? { min_salary: sal } : {}) });
  const save = () => go(saveDraft);
  const act = (action, what, after) => setConfirm({ what, fn: () => go(async () => {
    if (action === "approve") await saveDraft();          // what is on screen is what gets approved
    return api.adminListAct(id, action);
  }, after) });
  const slot = type === "pin" ? (lst.kind === "negative" ? " negative-area" : " PIN") : "";

  return (
    <section className="ai-side ll-detail" aria-label="List">
      <div className="panel-head">
        <h3>{lst.lender} · {lst.product} {lst.version ? `v${lst.version}` : ""}
          <span className={`ai-chip${lst.status === "active" ? " published" : ""}`}>{STATUS[lst.status]}</span></h3>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      <p className="ai-meta">{T.kinds[lst.kind]} · {count(lst.rows, T.unit)}
        {lst.skipped > 0 && ` (${count(lst.skipped, ["row", "rows"])} skipped: ${T.skipped})`} · from {lst.source}
        {" "}· imported {day(lst.created)} by {lst.created_by}{lst.decided_by && ` · ${STATUS[lst.status].toLowerCase()} ${day(lst.decided)} by ${lst.decided_by}`}</p>
      {draft && (
        <div className="form-grid">
          <label>Lender<input type="text" value={meta.lender} onChange={(e) => setMeta({ ...meta, lender: e.target.value })} /></label>
          <label>Loan type<input type="text" value={meta.product} onChange={(e) => setMeta({ ...meta, product: e.target.value })} /></label>
          <label>List date<input type="date" value={meta.list_date} onChange={(e) => setMeta({ ...meta, list_date: e.target.value })} /></label>
          <label>Kind of list<select value={meta.kind} onChange={(e) => setMeta({ ...meta, kind: e.target.value })}>
            {Object.entries(T.kinds).map(([k, label]) => <option key={k} value={k} disabled={!allowed.includes(k)}>{label}</option>)}
          </select></label>
        </div>)}
      {type === "pin" && <PinValues lst={lst} />}
      {type === "company" && Object.keys(lst.categories).length > 0 && (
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
          <summary>First {count(lst.sample.length, T.unit)}</summary>
          <div className="table-wrap"><table className="table">
            {type === "pin" ? (
              <>
                <thead><tr><th>PIN</th><th>Read as</th><th>Status in file</th><th>City</th><th>District</th><th>State</th><th>Branch</th></tr></thead>
                <tbody>{lst.sample.map((r, i) => <tr key={i}><td>{r.pin}</td><td>{READ_AS[r.status]}</td><td>{r.raw_status}</td><td>{r.city}</td>
                  <td>{r.district}</td><td>{r.state}</td><td>{r.branch}</td></tr>)}</tbody>
              </>
            ) : (
              <>
                <thead><tr><th>Company</th><th>Category</th><th>CIN</th><th>City</th></tr></thead>
                <tbody>{lst.sample.map((r, i) => <tr key={i}><td>{r.name}</td><td>{r.category}</td><td>{r.cin}</td><td>{r.city}</td></tr>)}</tbody>
              </>
            )}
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
          onClick={() => act("approve", type === "company"
            ? `Approve this list (as shown, with the minimum salaries above) as ${meta.lender}'s active ${meta.product} list? The tool and New Chat use it from now on.`
            : `Approve this list (as shown, read as above) as ${meta.lender}'s active ${meta.product}${meta.kind === "negative" ? " negative-area" : " PIN"} list? The tool and New Chat use it from now on.`)}>Approve</button>}
        {draft && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("reject", "Reject this draft? Its rows are deleted.", onClose)}>Reject</button>}
        {lst.status === "archived" && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("restore", `Make v${lst.version} ${lst.lender}'s active${slot} list again?`)}>Restore</button>}
        {lst.status === "active" && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("withdraw", `Stop using ${lst.lender}'s${slot} list? The tool then shows "List not loaded" for this lender if it has no other list.`)}>Withdraw</button>}
        {["active", "archived"].includes(lst.status) && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("copy", type === "company" ? "Copy this version as a new draft (to change its minimum salaries, say)?"
                                                         : "Copy this version as a new draft (to change its date or kind, say)?", (r) => onClose(r.id))}>Copy as new draft</button>}
      </div>
    </section>
  );
}

export default function LenderLists() {
  const [status, setStatus] = useState(null);         // each type's switch
  const [type, setType] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);
  const [open, setOpen] = useState(null);
  useEffect(() => {
    api.adminListsStatus().then((s) => { setStatus(s); setType(s.company !== "off" ? "company" : s.pin !== "off" ? "pin" : null); })
      .catch((e) => setError(e.message));
  }, []);
  const load = useCallback(() => (type ? api.adminLists(type).then(setData).catch((e) => setError(e.message)) : Promise.resolve()), [type]);
  useEffect(() => { setData(null); setError(""); load(); }, [load]);

  if (status && !type) return <p className="err" role="alert">Lender lists are switched off (TOOL_COMPANY_CATEGORY=off and TOOL_PINCODE=off). Set either to admin to import and check lists.</p>;
  if (error && !data) return <p className="err" role="alert">{error}</p>;
  if (!data || !type) return <p className="hint">Loading…</p>;
  const T = TYPES[type];
  const both = status.company !== "off" && status.pin !== "off";
  const pick = (t) => { setImporting(false); setOpen(null); setType(t); };
  return (
    <div className="kn-admin">
      {both && (
        <div className="panel-tabs" role="tablist" aria-label="Kind of list">
          {["company", "pin"].map((t) => (
            <button key={t} type="button" role="tab" aria-selected={type === t} className={type === t ? "on" : ""} onClick={() => pick(t)}>
              {TYPES[t].label}</button>))}
        </div>)}
      <p className="hint">
        {data.mode === "admin" ? `Mode: admin preview. Only admins see ${T.tool}; New Chat does not read the lists yet.`
          : `Mode: on. Partners use ${T.tool}, and ${T.chat} reads the active lists.`}
        {" "}Only an approved (active) version is used. Every result names the list's date.
        {type === "pin" && " A lender can have one active PIN list and one active negative-area list per loan type."}
      </p>
      {importing ? (
        <Importer key={type} type={type} kbFiles={data.kb_files} onCancel={() => setImporting(false)}
                  onDone={(lst) => { setImporting(false); load(); setOpen(lst.id); }} />
      ) : (
        <div className="row-gap kn-bar">
          <button className="btn btn-primary btn-sm" onClick={() => { setOpen(null); setImporting(true); }}>
            <Icon name="plus" size={16} /> Import a {T.one}</button>
        </div>
      )}
      {open && <Detail key={open} id={open} onChanged={load} onClose={(next) => setOpen(typeof next === "number" ? next : null)} />}
      {!data.lists.length ? <p className="empty">No {T.label.toLowerCase()} imported yet.</p> : (
        <div className="table-wrap">
          <table className="table ll-table">
            <thead><tr><th>Lender</th><th>Loan type</th><th>Kind</th><th>Status</th><th>List date</th><th className="num">{T.rows}</th><th /></tr></thead>
            <tbody>
              {data.lists.map((l) => (
                <tr key={l.id} className={open === l.id ? "ll-open" : ""}>
                  <td><b>{l.lender}</b></td><td>{l.product}</td><td>{T.kinds[l.kind]}</td>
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
