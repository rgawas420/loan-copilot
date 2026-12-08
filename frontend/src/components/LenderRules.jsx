import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

// Admin > Content > Lender rules (LENDER_RULES_PROMPT.md Stage 5, app/api/screening_admin.py). The screening rules
// ("when the case is like this, show these lender lists / open the CIBIL Call module / give this warning") and the
// named lender lists they point to. Every change is a DRAFT; an admin APPROVES it as the key's next version (the one
// before is archived and can be restored). Only active versions screen real cases. "Try a case" runs a made-up case
// against the active rules or the drafts; "Runs" shows recent screenings without any of the case's answers.

const STATUS = { draft: "Draft", active: "Active", archived: "Archived", rejected: "Rejected" };
const VERIFY = { SCREENING_LIST: "Screening list", POLICY_VERIFIED: "Policy verified", NEEDS_CONFIRMATION: "Needs confirmation" };
const CATEGORY = { PRIME: "Prime", STANDARD: "Standard matching", CIBIL_CALL: "CIBIL Call", AFFORDABLE: "Affordable search",
                   SPECIAL: "Special requirement", WARNING: "Warning", PROPERTY: "Property" };
const OUTCOME = { match: ["Matched", "ok"], "needs answers": ["Needs answers", "warn"], no: ["Did not match", ""] };
const CLASS_TONE = { "Screening option": "ok", "Verification required": "info", "Credit deviation confirmation required": "warn" };
const OP_WORD = { "==": "is", "!=": "is not", ">=": "at least", ">": "above", "<=": "at most", "<": "below",
                  between: "between", in: "one of", is_unknown: "is not known", is_known: "is known" };
const OPS_FOR = { number: [">=", ">", "<=", "<", "between", "==", "!=", "is_unknown", "is_known"],
                  bool: ["==", "!=", "is_unknown", "is_known"], text: ["==", "!=", "in", "is_unknown", "is_known"] };
const day = (t) => (t ? t.slice(0, 16).replace("T", " ") : "–");
const clone = (x) => JSON.parse(JSON.stringify(x));
const problemsOf = (e) => e.data?.problems || (e.data?.detail?.problems) || [e.message];

// ------------------------------------------------------------------------------------------------ conditions
function shown(v) {
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (Array.isArray(v)) return v.length === 2 && v.every((x) => typeof x === "number") ? `${v[0]} and ${v[1]}` : v.join(", ");
  return v == null || v === "" ? "?" : String(v);
}
function condWords(c, fields) {
  if (!c || !Object.keys(c).length) return "Always";
  if (c.all || c.any) {
    const parts = (c.all || c.any).map((p) => condWords(p, fields));
    return parts.length === 1 ? parts[0] : `(${parts.join(c.all ? " AND " : " OR ")})`;
  }
  if (c.not) return `NOT ${condWords(c.not, fields)}`;
  const f = fields[c.field];
  const label = f ? f.label : c.field;
  if (c.op === "is_unknown" || c.op === "is_known") return `${label} ${OP_WORD[c.op]}`;
  if (f?.kind === "bool" && c.op === "==") return `${label}: ${shown(c.value)}`;
  return `${label} ${OP_WORD[c.op] || c.op} ${shown(c.value)}`;
}

function ValueInput({ cond, kind, onChange, disabled }) {
  const v = cond.value;
  if (cond.op === "is_unknown" || cond.op === "is_known") return <span className="hint">no value</span>;
  if (kind === "bool")
    return (
      <select aria-label="Value" disabled={disabled} value={v === true ? "true" : v === false ? "false" : ""}
              onChange={(e) => onChange(e.target.value === "" ? null : e.target.value === "true")}>
        <option value="">Choose</option><option value="true">Yes</option><option value="false">No</option>
      </select>);
  const num = (s) => (s === "" ? null : Number(s));
  if (cond.op === "between") {
    const [lo, hi] = Array.isArray(v) ? v : [null, null];
    return (
      <span className="lr-between">
        <input aria-label="From" type="number" disabled={disabled} value={lo ?? ""} onChange={(e) => onChange([num(e.target.value), hi])} />
        <span>and</span>
        <input aria-label="To" type="number" disabled={disabled} value={hi ?? ""} onChange={(e) => onChange([lo, num(e.target.value)])} />
      </span>);
  }
  if (cond.op === "in")
    return <input aria-label="Values, comma separated" type="text" disabled={disabled} placeholder="Value, value…"
                  defaultValue={Array.isArray(v) ? v.join(", ") : ""}
                  onBlur={(e) => onChange(e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} />;
  if (kind === "number")
    return <input aria-label="Value" type="number" disabled={disabled} value={v ?? ""} onChange={(e) => onChange(num(e.target.value))} />;
  return <input aria-label="Value" type="text" disabled={disabled} value={v ?? ""} onChange={(e) => onChange(e.target.value)} />;
}

function freshValue(kind, op) {
  if (op === "between") return [null, null];
  if (op === "in") return [];
  if (op === "is_unknown" || op === "is_known") return null;
  return kind === "bool" ? true : null;
}

// One node of a condition tree: a group (all / any, with its parts), a NOT, or one field / operator / value line.
function CondNode({ node, fields, onChange, onRemove, disabled, depth = 0 }) {
  if (node.not)
    return (
      <div className="lr-group">
        <div className="lr-group-h"><b>NOT</b>
          {onRemove && !disabled && <button type="button" className="btn btn-ghost btn-sm" onClick={onRemove}>Remove</button>}</div>
        <CondNode node={node.not} fields={fields} disabled={disabled} depth={depth + 1} onChange={(n) => onChange({ not: n })} />
      </div>);
  if (node.all || node.any) {
    const mode = node.all ? "all" : "any";
    const parts = node[mode];
    const set = (i, n) => onChange({ [mode]: parts.map((p, j) => (j === i ? n : p)) });
    const first = Object.keys(fields)[0];
    return (
      <div className={`lr-group${depth ? " nested" : ""}`}>
        <div className="lr-group-h">
          <select aria-label="Group" disabled={disabled} value={mode} onChange={(e) => onChange({ [e.target.value]: parts })}>
            <option value="all">ALL of these</option><option value="any">ANY of these</option>
          </select>
          {onRemove && !disabled && <button type="button" className="btn btn-ghost btn-sm" onClick={onRemove}>Remove group</button>}
        </div>
        {parts.map((p, i) => (
          <CondNode key={i} node={p} fields={fields} disabled={disabled} depth={depth + 1} onChange={(n) => set(i, n)}
                    onRemove={parts.length > 1 ? () => onChange({ [mode]: parts.filter((_, j) => j !== i) }) : null} />))}
        {!disabled && (
          <div className="row-gap">
            <button type="button" className="btn btn-ghost btn-sm"
                    onClick={() => onChange({ [mode]: [...parts, { field: first, op: OPS_FOR[fields[first].kind][0], value: freshValue(fields[first].kind, OPS_FOR[fields[first].kind][0]) }] })}>
              <Icon name="plus" size={14} /> Condition</button>
            {depth < 3 && <button type="button" className="btn btn-ghost btn-sm"
                    onClick={() => onChange({ [mode]: [...parts, { [mode === "all" ? "any" : "all"]: [{ field: first, op: OPS_FOR[fields[first].kind][0], value: freshValue(fields[first].kind, OPS_FOR[fields[first].kind][0]) }] }] })}>
              <Icon name="plus" size={14} /> Group</button>}
          </div>)}
      </div>);
  }
  const f = fields[node.field] || { kind: "text", label: node.field };
  const ops = OPS_FOR[f.kind] || OPS_FOR.text;
  return (
    <div className="lr-cond">
      <select aria-label="Field" disabled={disabled} value={node.field} onChange={(e) => {
        const k = fields[e.target.value].kind;
        const op = OPS_FOR[k].includes(node.op) ? node.op : OPS_FOR[k][0];
        onChange({ field: e.target.value, op, value: freshValue(k, op) });
      }}>
        {Object.entries(fields).map(([k, x]) => <option key={k} value={k}>{x.label}</option>)}
        {!fields[node.field] && <option value={node.field}>{node.field} (unknown)</option>}
      </select>
      <select aria-label="Operator" disabled={disabled} value={node.op}
              onChange={(e) => onChange({ ...node, op: e.target.value, value: freshValue(f.kind, e.target.value) })}>
        {ops.map((o) => <option key={o} value={o}>{OP_WORD[o]}</option>)}
      </select>
      <ValueInput key={`${node.field}${node.op}`} cond={node} kind={f.kind} disabled={disabled} onChange={(v) => onChange({ ...node, value: v })} />
      {onRemove && !disabled && <button type="button" className="btn btn-ghost btn-sm" aria-label="Remove condition" onClick={onRemove}>✕</button>}
    </div>);
}

function LoanTypes({ all, value, onChange, disabled }) {
  return (
    <fieldset className="lr-checks" disabled={disabled}>
      <legend>Loan types <span className="hint">(none ticked = every loan type)</span></legend>
      {all.map((lt) => (
        <label key={lt}><input type="checkbox" checked={value.includes(lt)}
          onChange={(e) => onChange(e.target.checked ? [...value, lt] : value.filter((x) => x !== lt))} /> {lt}</label>))}
    </fieldset>);
}

// ------------------------------------------------------------------------------------------------ editors
function RuleBody({ body, setBody, meta, disabled }) {
  const acts = body.actions || {};
  const setActs = (a) => setBody({ ...body, actions: { ...acts, ...a } });
  const kept = [acts.bands && `score bands (${acts.bands.length})`, acts.ntc_action && "the NTC line",
                acts.property_filter && "the property filter"].filter(Boolean);
  const cond = body.conditions && Object.keys(body.conditions).length ? body.conditions : { all: [] };
  return (
    <>
      <div className="form-grid">
        <label>Name<input type="text" maxLength={160} disabled={disabled} value={body.name || ""} onChange={(e) => setBody({ ...body, name: e.target.value })} /></label>
        <label>Priority (higher runs first)<input type="number" disabled={disabled} value={body.priority ?? 0}
          onChange={(e) => setBody({ ...body, priority: e.target.value === "" ? 0 : Math.trunc(Number(e.target.value)) })} /></label>
      </div>
      <LoanTypes all={meta.loan_types} value={body.loan_types || []} disabled={disabled} onChange={(v) => setBody({ ...body, loan_types: v })} />
      <h4 className="lr-h">When</h4>
      <p className="hint">An answer the case does not have is unknown: a rule never matches on an unknown, it shows "needs answers".</p>
      {cond.all && cond.all.length === 0 && !disabled && <p className="hint">No conditions yet: add one below.</p>}
      <CondNode node={cond} fields={meta.fieldMap} disabled={disabled} onChange={(n) => setBody({ ...body, conditions: n })} />
      <h4 className="lr-h">Then</h4>
      <div className="form-grid">
        <label>Category<select disabled={disabled} value={acts.category || ""} onChange={(e) => setActs({ category: e.target.value })}>
          <option value="">None</option>
          {meta.categories.map((c) => <option key={c} value={c}>{CATEGORY[c] || c}</option>)}</select></label>
        <label className="lr-inline"><input type="checkbox" disabled={disabled} checked={!!acts.cibil_call}
          onChange={(e) => setActs({ cibil_call: e.target.checked })} /> Open the CIBIL Call module</label>
        <label className="lr-inline"><input type="checkbox" disabled={disabled} checked={!!acts.standard_matching}
          onChange={(e) => setActs({ standard_matching: e.target.checked })} /> Standard matching (no exclusive list)</label>
      </div>
      <fieldset className="lr-checks lr-sets" disabled={disabled}>
        <legend>Lender lists to show</legend>
        {meta.setKeys.map(([k, name]) => (
          <label key={k}><input type="checkbox" checked={(acts.sets || []).includes(k)}
            onChange={(e) => setActs({ sets: e.target.checked ? [...(acts.sets || []), k] : (acts.sets || []).filter((x) => x !== k) })} />
            {" "}{name} <span className="hint">({k})</span></label>))}
        {(acts.sets || []).filter((k) => !meta.setKeys.some(([x]) => x === k)).map((k) => (
          <p key={k} className="err">Names the list {k}, which does not exist: it cannot be approved.</p>))}
      </fieldset>
      <label className="ai-wide">Warning shown to partners (optional)
        <textarea rows={2} maxLength={500} disabled={disabled} value={acts.warning || ""}
                  onChange={(e) => setActs({ warning: e.target.value || undefined })} /></label>
      <label className="ai-wide">Note (optional)
        <input type="text" maxLength={300} disabled={disabled} value={acts.note || ""} onChange={(e) => setActs({ note: e.target.value || undefined })} /></label>
      {kept.length > 0 && <p className="hint">This rule also keeps {kept.join(", ")} as loaded; they are not edited here.</p>}
    </>);
}

const LENDER_COLS = [["lender", "Lender"], ["program", "Product / program"], ["min_cibil", "CIBIL floor"], ["products", "Loan types"],
                     ["profiles", "Profiles"], ["deviation", "Deviation"], ["condition", "Condition"], ["note", "Note"], ["confirm", "Confirm"]];
const PROPERTY_COLS = [["lender", "Lender"], ["product", "Loan type"], ["types", "Property types (comma separated)"], ["condition", "Condition"]];

function RowCell({ col, row, set, meta, disabled }) {
  const v = row[col];
  if (col === "confirm")
    return <input type="checkbox" aria-label="Availability needs confirmation" disabled={disabled} checked={!!v} onChange={(e) => set({ confirm: e.target.checked || undefined })} />;
  if (col === "min_cibil")
    return <input type="number" aria-label="CIBIL floor" min={300} max={900} disabled={disabled} value={v ?? ""} placeholder="None"
                  onChange={(e) => set({ min_cibil: e.target.value === "" ? undefined : Math.trunc(Number(e.target.value)) })} />;
  if (col === "deviation")
    return (
      <select aria-label="Deviation" disabled={disabled} value={v || ""} onChange={(e) => set({ deviation: e.target.value || undefined })}>
        <option value="">No</option><option value="always">Always</option><option value="if_adverse">If adverse history</option>
      </select>);
  if (col === "products")
    return (
      <select aria-label="Loan types" multiple disabled={disabled} value={v || []} size={2} className="lr-multi"
              onChange={(e) => set({ products: [...e.target.selectedOptions].map((o) => o.value) })}>
        {meta.loan_types.map((lt) => <option key={lt}>{lt}</option>)}
      </select>);
  if (col === "profiles")
    return (
      <select aria-label="Profiles" multiple disabled={disabled} value={v || []} size={2} className="lr-multi"
              onChange={(e) => set({ profiles: [...e.target.selectedOptions].map((o) => o.value) })}>
        {meta.profiles.map((p) => <option key={p}>{p}</option>)}
      </select>);
  if (col === "product")
    return (
      <select aria-label="Loan type" disabled={disabled} value={v || ""} onChange={(e) => set({ product: e.target.value || undefined })}>
        <option value="">Any</option>{meta.loan_types.map((lt) => <option key={lt}>{lt}</option>)}
      </select>);
  if (col === "types")
    return <input type="text" aria-label="Property types" disabled={disabled} defaultValue={(v || []).join(", ")}
                  onBlur={(e) => set({ types: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />;
  return <input type="text" aria-label={col} disabled={disabled} value={v || ""} onChange={(e) => set({ [col]: e.target.value || undefined })} />;
}

function SetBody({ body, setBody, meta, names, disabled }) {
  const cols = body.type === "property" ? PROPERTY_COLS : LENDER_COLS;
  const rows = body.rows || [];
  const setRow = (i, patch) => setBody({ ...body, rows: rows.map((r, j) => {
    if (j !== i) return r;
    const n = { ...r, ...patch };
    Object.keys(n).forEach((k) => n[k] === undefined && delete n[k]);
    return n;
  }) });
  const unknown = (names || []).filter((n) => !n.known);
  const repeats = (names || []).filter((n) => n.repeat_of);
  return (
    <>
      <div className="form-grid">
        <label>Name<input type="text" maxLength={160} disabled={disabled} value={body.name || ""} onChange={(e) => setBody({ ...body, name: e.target.value })} /></label>
        <label>Kind<input type="text" disabled value={body.type === "property" ? "Property types per lender" : "Lender list"} /></label>
      </div>
      <LoanTypes all={meta.loan_types} value={body.loan_types || []} disabled={disabled} onChange={(v) => setBody({ ...body, loan_types: v })} />
      {body.when && Object.keys(body.when).length > 0 ? (
        <>
          <h4 className="lr-h">Only when</h4>
          <CondNode node={body.when.all || body.when.any || body.when.not ? body.when : { all: [body.when] }} fields={meta.fieldMap}
                    disabled={disabled} onChange={(n) => setBody({ ...body, when: n })} />
          {!disabled && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setBody({ ...body, when: null })}>Remove the condition</button>}
        </>
      ) : !disabled && body.type !== "property" && (
        <button type="button" className="btn btn-ghost btn-sm lr-start" onClick={() => setBody({ ...body, when: { all: [{ field: "hl_purpose", op: "==", value: "" }] } })}>
          <Icon name="plus" size={14} /> Use this list only when…</button>)}
      <label className="ai-wide">Note shown with the list<input type="text" maxLength={500} disabled={disabled} value={body.note || ""}
        onChange={(e) => setBody({ ...body, note: e.target.value })} /></label>
      {unknown.length > 0 && (
        <p className="tool-warn" role="note"><Icon name="alert" size={16} />
          <span>The app does not know {unknown.length === 1 ? "this name" : "these names"}: {unknown.map((n) => `"${n.written}" (row ${n.row})`).join(", ")}.
            {" "}It still screens under the name as written, but never meets that lender's loaded policy or bankers. Fix the spelling, or confirm it is a lender the app does not have yet.</span></p>)}
      {repeats.length > 0 && (
        <p className="tool-warn" role="note"><Icon name="alert" size={16} />
          <span>Same lender twice: {repeats.map((n) => `row ${n.row} "${n.written}" is row ${n.repeat_of} (${n.read_as})`).join("; ")}.</span></p>)}
      {names && !disabled && <p className="hint">Names are checked when the draft is saved.</p>}
      <div className="table-wrap lr-rows">
        <table className="table">
          <thead><tr><th>#</th>{cols.map(([k, l]) => <th key={k}>{l}</th>)}<th>Read as</th>{!disabled && <th />}</tr></thead>
          <tbody>
            {rows.map((r, i) => {
              const n = (names || []).find((x) => x.row === i + 1);
              return (
                <tr key={i} className={n && !n.known ? "lr-unknown" : ""}>
                  <td>{i + 1}</td>
                  {cols.map(([k]) => <td key={k}><RowCell col={k} row={r} meta={meta} disabled={disabled} set={(p) => setRow(i, p)} /></td>)}
                  <td>{n ? (n.known ? n.read_as : "Not known") : "–"}</td>
                  {!disabled && <td><button type="button" className="btn btn-ghost btn-sm" aria-label={`Remove row ${i + 1}`}
                    onClick={() => setBody({ ...body, rows: rows.filter((_, j) => j !== i) })}>✕</button></td>}
                </tr>);
            })}
          </tbody>
        </table>
      </div>
      {!disabled && <button type="button" className="btn btn-ghost btn-sm lr-start" onClick={() => setBody({ ...body, rows: [...rows, { lender: "" }] })}>
        <Icon name="plus" size={14} /> Add a lender</button>}
    </>);
}

// ------------------------------------------------------------------------------------------------ one key
function Detail({ id, items, meta, onChanged, onOpen, onClose }) {
  const [item, setItem] = useState(null);
  const [body, setBody] = useState(null);
  const [info, setInfo] = useState({});
  const [problems, setProblems] = useState([]);
  const [confirm, setConfirm] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.adminRule(id).then((it) => {
    setItem(it); setBody(clone(it.body));
    setInfo({ source: it.source, verification: it.verification, verified_on: it.verified_on || "", note: it.note });
  }).catch((e) => setProblems([e.message])), [id]);
  useEffect(() => { load(); }, [load]);
  if (!item || !body) return <section className="ai-side"><p className="hint">{problems[0] || "Loading…"}</p></section>;
  const draft = item.status === "draft";
  const isRule = item.item_type === "rule";
  const versions = items.filter((i) => i.item_type === item.item_type && i.key === item.key);

  async function go(fn, after) {
    setBusy(true); setProblems([]);
    try { const r = await fn(); await onChanged(); if (after) after(r); else await load(); }
    catch (e) { setProblems(problemsOf(e)); } finally { setBusy(false); }
  }
  const saveDraft = () => api.adminRuleSave(id, { body, ...info, verified_on: info.verified_on || null });
  const act = (action, what, after) => setConfirm({ what, fn: () => go(async () => {
    if (action === "approve") await saveDraft();            // what is on screen is what gets approved
    return api.adminRuleAct(id, action);
  }, after) });
  const what = isRule ? "rule" : "list";

  return (
    <section className="ai-side ll-detail lr-detail" aria-label={isRule ? "Rule" : "Lender list"}>
      <div className="panel-head">
        <h3>{body.name || item.key} {item.version ? `v${item.version}` : ""}
          <span className={`ai-chip${item.status === "active" ? " published" : ""}`}>{STATUS[item.status]}</span></h3>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      <p className="ai-meta">{item.key} · {VERIFY[item.verification] || item.verification}{item.verified_on && ` (checked ${item.verified_on})`}
        {item.source && ` · source: ${item.source}`} · created {day(item.created)} by {item.created_by || "–"}
        {item.decided_by && ` · ${STATUS[item.status].toLowerCase()} ${day(item.decided)} by ${item.decided_by}`}
        {!isRule && item.used_by?.length > 0 && ` · used by ${item.used_by.join(", ")}`}</p>
      {versions.length > 1 && (
        <div className="row-gap lr-versions" aria-label="Versions">
          {versions.map((v) => (
            <button key={v.id} type="button" className={`btn btn-sm ${v.id === id ? "btn-primary" : "btn-ghost"}`} onClick={() => onOpen(v.id)}>
              {v.version ? `v${v.version}` : "Draft"} · {STATUS[v.status]}</button>))}
        </div>)}
      {!draft && <p className="hint">Only a draft can be changed. Copy this version as a new draft to edit it.</p>}
      {isRule
        ? <RuleBody body={body} setBody={setBody} meta={meta} disabled={!draft} />
        : <SetBody body={body} setBody={setBody} meta={meta} names={item.names} disabled={!draft} />}
      {!draft && isRule && <p className="ai-meta"><b>In words:</b> {condWords(body.conditions, meta.fieldMap)}</p>}
      <div className="form-grid">
        <label>Source (file name; admins only)<input type="text" maxLength={300} disabled={!draft} value={info.source || ""} onChange={(e) => setInfo({ ...info, source: e.target.value })} /></label>
        <label>Verification<select disabled={!draft} value={info.verification} onChange={(e) => setInfo({ ...info, verification: e.target.value })}>
          {meta.verifications.map((v) => <option key={v} value={v}>{VERIFY[v] || v}</option>)}</select></label>
        <label>Checked on<input type="date" disabled={!draft} value={info.verified_on} onChange={(e) => setInfo({ ...info, verified_on: e.target.value })} /></label>
        <label>Note<input type="text" maxLength={500} disabled={!draft} value={info.note || ""} onChange={(e) => setInfo({ ...info, note: e.target.value })} /></label>
      </div>
      <details className="lr-json"><summary>As stored (JSON)</summary><pre className="ai-pre">{JSON.stringify(body, null, 2)}</pre></details>
      {confirm && (
        <div className="row-gap" role="alertdialog" aria-label="Confirm">
          <span>{confirm.what}</span>
          <button className="btn btn-primary btn-sm" onClick={() => { const c = confirm; setConfirm(null); c.fn(); }}>Yes</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setConfirm(null)}>Cancel</button>
        </div>)}
      {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{p}</p>)}</div>}
      <div className="row-gap">
        {draft && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => go(saveDraft)}>Save draft</button>}
        {draft && <button className="btn btn-primary btn-sm" disabled={busy}
          onClick={() => act("approve", `Approve this ${what} (as shown) as the active version of ${item.key}? Real cases are screened with it from now on.`)}>Approve</button>}
        {draft && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => act("reject", "Reject this draft?", onClose)}>Reject</button>}
        {item.status === "archived" && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("restore", `Make v${item.version} the active version of ${item.key} again?`)}>Restore</button>}
        {item.status === "active" && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("withdraw", isRule ? `Archive ${item.key}? Cases are no longer screened with this rule.`
                                                 : `Archive ${item.key}? Rules that name it then show nothing from it.`)}>Archive</button>}
        {["active", "archived"].includes(item.status) && <button className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act("copy", "Copy this version as a new draft to change it?", (r) => onOpen(r.id))}>Copy as new draft</button>}
      </div>
    </section>);
}

function NewItem({ type, meta, onDone, onCancel }) {
  const [key, setKey] = useState("");
  const [body, setBody] = useState(type === "rule"
    ? { name: "", loan_types: [], priority: 50, conditions: { all: [] }, actions: { category: "SPECIAL", sets: [] } }
    : { type: "lenders", name: "", loan_types: [], when: null, rows: [{ lender: "" }], note: "" });
  const [info, setInfo] = useState({ source: "", verification: "SCREENING_LIST", verified_on: "", note: "" });
  const [problems, setProblems] = useState([]);
  const [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    setBusy(true); setProblems([]);
    try {
      onDone(await api.adminRuleCreate({ item_type: type, key, body, ...info, verified_on: info.verified_on || null }));
    } catch (x) { setProblems(problemsOf(x)); } finally { setBusy(false); }
  }
  return (
    <form className="ai-side ll-detail lr-detail" onSubmit={submit}>
      <h3>New {type === "rule" ? "rule" : "lender list"}</h3>
      <div className="form-grid">
        <label>Key (capitals, stays fixed)<input type="text" maxLength={60} required value={key} placeholder={type === "rule" ? "e.g. LAP_OD" : "e.g. LAP_OD_LENDERS"}
          onChange={(e) => setKey(e.target.value.toUpperCase().replace(/[^A-Z0-9_ ]/g, ""))} /></label>
        <label>Source (file name)<input type="text" maxLength={300} value={info.source} onChange={(e) => setInfo({ ...info, source: e.target.value })} /></label>
        <label>Verification<select value={info.verification} onChange={(e) => setInfo({ ...info, verification: e.target.value })}>
          {meta.verifications.map((v) => <option key={v} value={v}>{VERIFY[v] || v}</option>)}</select></label>
        <label>Checked on<input type="date" value={info.verified_on} onChange={(e) => setInfo({ ...info, verified_on: e.target.value })} /></label>
      </div>
      {type === "rule" ? <RuleBody body={body} setBody={setBody} meta={meta} /> : <SetBody body={body} setBody={setBody} meta={meta} />}
      {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{p}</p>)}</div>}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" disabled={busy || !key}>{busy ? "Saving…" : "Save as draft"}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
    </form>);
}

// ------------------------------------------------------------------------------------------------ the lists of keys
function latestByKey(items, type) {
  const out = new Map();
  for (const i of items) {
    if (i.item_type !== type) continue;
    const e = out.get(i.key) || { key: i.key, versions: [] };
    e.versions.push(i);
    out.set(i.key, e);
  }
  for (const e of out.values()) {
    e.active = e.versions.find((v) => v.status === "active");
    e.draft = e.versions.find((v) => v.status === "draft");
    e.show = e.active || e.draft || e.versions[0];
  }
  return [...out.values()].sort((a, b) => type === "rule"
    ? (b.show.body.priority || 0) - (a.show.body.priority || 0) || a.key.localeCompare(b.key)
    : a.key.localeCompare(b.key));
}

function KeyTable({ type, items, open, onOpen }) {
  const rows = latestByKey(items, type);
  if (!rows.length) return <p className="empty">No {type === "rule" ? "rules" : "lender lists"} yet.</p>;
  return (
    <div className="table-wrap">
      <table className="table ll-table lr-table">
        <thead><tr><th>{type === "rule" ? "Rule" : "List"}</th><th>Status</th><th className="lr-wide">Verification</th><th className="lr-wide">Source</th>
          {type === "rule" ? <th>Last matched</th> : <th className="num">Lenders</th>}<th /></tr></thead>
        <tbody>
          {rows.map((r) => {
            const s = r.show;
            return (
              <tr key={r.key} className={r.versions.some((v) => v.id === open) ? "ll-open" : ""}>
                <td><b>{s.body.name || r.key}</b><div className="hint">{r.key}{s.body.loan_types?.length ? ` · ${s.body.loan_types.join(", ")}` : " · every loan type"}</div></td>
                <td><div className="lr-status">
                  {r.active ? <span className="ai-chip published">Active v{r.active.version}</span>
                    : <span className="ai-chip">{s.status === "draft" ? "Draft" : `${STATUS[s.status]}${s.version ? ` v${s.version}` : ""}`}</span>}
                  {r.active && r.draft && <span className="ai-chip shadow">Draft waiting</span>}</div></td>
                <td className="lr-wide">{VERIFY[s.verification] || s.verification}{s.verified_on && <div className="hint">{s.verified_on}</div>}</td>
                <td className="lr-wide lr-src">{s.source || "–"}</td>
                {type === "rule"
                  ? <td>{s.activity ? <>{day(s.activity.last)}<div className="hint">{s.activity.count.toLocaleString("en-IN")} matches</div></> : (r.active?.activity ? day(r.active.activity.last) : "Never")}</td>
                  : <td className="num">{(s.body.rows || []).length}</td>}
                <td><button className="btn btn-ghost btn-sm" onClick={() => onOpen((r.draft || r.active || s).id)}>Open</button></td>
              </tr>);
          })}
        </tbody>
      </table>
    </div>);
}

// ------------------------------------------------------------------------------------------------ try a case
function TryCase({ meta }) {
  const [answers, setAnswers] = useState({ loan_type: meta.loan_types[0] });
  const [drafts, setDrafts] = useState(true);
  const [res, setRes] = useState(null);
  const [problems, setProblems] = useState([]);
  const [busy, setBusy] = useState(false);
  async function run(e) {
    e.preventDefault();
    setBusy(true); setProblems([]);
    try { setRes(await api.adminRulesTry(answers, drafts)); } catch (x) { setProblems(problemsOf(x)); } finally { setBusy(false); }
  }
  const set = (k, v) => setAnswers((a) => ({ ...a, [k]: v }));
  return (
    <div className="kn-admin">
      <form className="ai-side" onSubmit={run}>
        <p className="hint">A made-up case: no names, PAN or mobile. A blank answer means "not asked", which the rules read as unknown.
          Lenders' own checks see only these answers, so most come out "Verification required". Nothing here is saved or logged.</p>
        <div className="form-grid lr-try">
          {meta.try_fields.map((f) => (
            <label key={f.key}>{f.label}
              {f.kind === "number" ? <input type="number" aria-label={f.label} value={answers[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value === "" ? null : Number(e.target.value))} />
                : f.kind === "yn" ? (
                  <select aria-label={f.label} value={answers[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value || null)}>
                    <option value="">Not asked</option><option>Yes</option><option>No</option><option>Do Not Know</option></select>)
                : (
                  <select aria-label={f.label} value={answers[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value || null)}>
                    {f.key !== "loan_type" && <option value="">Not asked</option>}
                    {f.choices.map((c) => <option key={c}>{c}</option>)}</select>)}
            </label>))}
        </div>
        <label className="lr-inline"><input type="checkbox" checked={drafts} onChange={(e) => setDrafts(e.target.checked)} />
          {" "}Use the drafts (each key's newest draft, else its active version) to check them before approving</label>
        {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{p}</p>)}</div>}
        <div className="row-gap">
          <button className="btn btn-primary btn-sm" disabled={busy}>{busy ? "Screening…" : "Screen this case"}</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setAnswers({ loan_type: answers.loan_type }); setRes(null); }}>Clear</button>
        </div>
      </form>
      {res && <TryResult res={res} />}
    </div>);
}

function TryResult({ res }) {
  const byClass = {};
  for (const l of res.lenders) (byClass[l.class] = byClass[l.class] || []).push(l);
  return (
    <section className="ai-side lr-result" aria-label="Screening result">
      <h3>Result ({res.used === "drafts" ? "drafts" : "active rules"})</h3>
      <p className="ai-meta">{res.loan_type || "No loan type"}{res.band && ` · CIBIL band ${res.band.label}: ${res.band.action}`}
        {res.cibil_call && " · CIBIL Call module opens"}{res.standard_matching && " · standard matching"}</p>
      {res.warnings?.map((w) => <p key={w} className="tool-warn" role="note"><Icon name="alert" size={16} /><span>{w}</span></p>)}
      <h4 className="lr-h">Every rule</h4>
      <div className="table-wrap">
        <table className="table lr-rules-out">
          <thead><tr><th>Rule</th><th>Result</th><th>Met</th><th>Unknown / would decide it</th></tr></thead>
          <tbody>{res.rules.map((r) => (
            <tr key={r.key}><td>{r.name}<div className="hint">{r.key}</div></td>
              <td><span className={`scr-badge ${OUTCOME[r.outcome]?.[1] || ""}`}>{OUTCOME[r.outcome]?.[0] || r.outcome}</span></td>
              <td>{r.met.length ? <ul>{r.met.map((m) => <li key={m}>{m}</li>)}</ul> : "–"}</td>
              <td>{[...r.unknown, ...r.missing.map((m) => `Ask: ${m}`)].length
                ? <ul>{[...r.unknown, ...r.missing.map((m) => `Ask: ${m}`)].map((m) => <li key={m}>{m}</li>)}</ul> : "–"}</td></tr>))}
          </tbody>
        </table>
      </div>
      {!res.rules.length && <p className="empty">No rule applies: nothing is active for this loan type (tick "Use the drafts" to try the drafts).</p>}
      <h4 className="lr-h">Lenders ({res.lenders.length})</h4>
      {Object.keys(CLASS_TONE).filter((c) => byClass[c]).map((c) => (
        <div key={c} className="scr-group">
          <p className="scr-group-h"><span className={`scr-badge ${CLASS_TONE[c]}`}>{c}</span> {byClass[c].length}</p>
          {byClass[c].map((l) => (
            <details key={l.lender} className="scr-lender">
              <summary>{l.lender}{l.programs.length > 0 && <span className="hint"> · {l.programs.join(", ")}</span>}</summary>
              <div className="scr-why">
                {l.why.map((w) => (
                  <div key={w.rule}><p className="scr-h">{w.rule}</p>
                    <ul>{w.met.map((m) => <li key={m}>{m}</li>)}{w.unknown.map((m) => <li key={m}>Not known: {m}</li>)}</ul></div>))}
                {l.to_verify.length > 0 && <><p className="scr-h">Still to verify</p><ul>{l.to_verify.map((v) => <li key={v}>{v}</li>)}</ul></>}
                {l.notes.length > 0 && <><p className="scr-h">Notes</p><ul>{l.notes.map((v) => <li key={v}>{v}</li>)}</ul></>}
                <p className="hint">Lists: {l.lists.join(", ")}</p>
              </div>
            </details>))}
        </div>))}
      {res.not_shown?.length > 0 && (
        <>
          <h4 className="lr-h">Not shown ({res.not_shown.length}, admins only)</h4>
          <ul className="lr-notshown">{res.not_shown.map((n) => <li key={n.lender}><b>{n.lender}</b>: {n.reasons.join("; ")}</li>)}</ul>
        </>)}
      <p className="hint">{res.disclaimer}</p>
    </section>);
}

// ------------------------------------------------------------------------------------------------ runs
function Runs() {
  const [runs, setRuns] = useState(null);
  const [names, setNames] = useState({});
  const [more, setMore] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback((offset) => api.adminRulesRuns(offset).then((d) => {
    setNames(d.rule_names);
    setRuns((r) => (offset ? [...(r || []), ...d.runs] : d.runs));
    setMore(d.runs.length === 50);
  }).catch((e) => setError(e.message)), []);
  useEffect(() => { load(0); }, [load]);
  if (error) return <p className="err" role="alert">{error}</p>;
  if (!runs) return <p className="hint">Loading…</p>;
  if (!runs.length) return <p className="empty">No screenings yet. Runs are kept once LENDER_RULES is shadow, admin or on and a New Chat recommendation finishes.</p>;
  return (
    <div className="kn-admin">
      <p className="hint">Which rules fired and why each lender was shown or not. A run keeps rule keys, lender names, classes and the names of failed checks: never the case's answers.</p>
      <div className="table-wrap">
        <table className="table lr-runs">
          <thead><tr><th>When</th><th>Mode</th><th>Loan type</th><th>Rules matched</th><th className="num">Lenders</th></tr></thead>
          <tbody>{runs.map((r) => {
            const classes = Object.entries(r.details.classes || {});
            const hidden = Object.entries(r.details.not_shown || {});
            const counts = classes.reduce((a, [, c]) => ({ ...a, [c]: (a[c] || 0) + 1 }), {});
            return (
              <tr key={r.id}><td>{day(r.created)}</td><td>{r.mode}</td><td>{r.loan_type || "–"}</td>
                <td>{r.matched.length ? r.matched.map((k) => names[k] || k).join("; ") : "None"}
                  {(classes.length > 0 || hidden.length > 0) && (
                    <details><summary className="hint">{Object.entries(counts).map(([c, n]) => `${c}: ${n}`).join(" · ") || "Lenders"}{hidden.length ? ` · not shown: ${hidden.length}` : ""}</summary>
                      <ul>{classes.map(([l, c]) => <li key={l}>{l}: {c}</li>)}
                        {hidden.map(([l, checks]) => <li key={`x${l}`}>{l}: not shown{checks.length ? ` (failed ${checks.join(", ")})` : " (list floor or profile)"}</li>)}</ul>
                    </details>)}</td>
                <td className="num">{r.lenders}</td></tr>);
          })}</tbody>
        </table>
      </div>
      {more && <button type="button" className="btn btn-ghost btn-sm lr-start" onClick={() => load(runs.length)}>Show older runs</button>}
    </div>);
}

// ------------------------------------------------------------------------------------------------ the tab
const MODE_TEXT = {
  shadow: "Mode: shadow. Cases are screened and logged (see Runs); nobody sees the result.",
  admin: "Mode: admin. Only admins see screening on New Chat results.",
  on: "Mode: on. Partners see screening on New Chat results (without the lenders not shown).",
};

export default function LenderRules() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [view, setView] = useState("rule");
  const [open, setOpen] = useState(null);
  const [creating, setCreating] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const load = useCallback(() => api.adminRules().then(setData).catch((e) => setError(e.data?.detail || e.message)), []);
  useEffect(() => { load(); }, [load]);
  const meta = useMemo(() => {
    if (!data) return null;
    const profiles = data.try_fields.find((f) => f.key === "profile")?.choices || [];
    const sets = latestByKey(data.items, "set").map((s) => [s.key, s.show.body.name || s.key]);
    return { ...data, fieldMap: Object.fromEntries(data.fields.map((f) => [f.key, f])), setKeys: sets, profiles };
  }, [data]);

  if (error && !data) return <p className="err" role="alert">{error}</p>;
  if (!data) return <p className="hint">Loading…</p>;
  const pick = (v) => { setView(v); setOpen(null); setCreating(false); };
  async function seed() {
    setSeeding(true);
    try { await api.adminRulesSeed(); await load(); } catch (e) { setError(e.message); } finally { setSeeding(false); }
  }
  const drafts = data.items.filter((i) => i.status === "draft").length;
  return (
    <div className="kn-admin lr-admin">
      <p className="hint">{MODE_TEXT[data.mode]} Screening is never an approval: every result ends with "Indicative only. The lender makes the final decision."
        {" "}Only approved (active) versions screen real cases.</p>
      {data.seed_missing > 0 && (
        <div className="ai-side lr-seed">
          <p className="ai-meta">{data.seed_missing} rules and lender lists from the 9paisa documents are not loaded yet.
            They come in as drafts; approve each one after checking it.</p>
          <div className="row-gap"><button className="btn btn-primary btn-sm" disabled={seeding} onClick={seed}>{seeding ? "Adding…" : "Add them as drafts"}</button></div>
        </div>)}
      {drafts > 0 && <p className="hint">{drafts} draft{drafts === 1 ? "" : "s"} waiting for approval. Approve the lender lists before the rules that name them.</p>}
      <div className="panel-tabs" role="tablist" aria-label="Lender rules">
        {[["rule", "Rules"], ["set", "Lender lists"], ["try", "Try a case"], ["runs", "Runs"]].map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={view === k} className={view === k ? "on" : ""} onClick={() => pick(k)}>{l}</button>))}
      </div>
      {view === "try" && <TryCase meta={meta} />}
      {view === "runs" && <Runs />}
      {(view === "rule" || view === "set") && (
        <>
          {creating ? (
            <NewItem key={view} type={view} meta={meta} onCancel={() => setCreating(false)}
                     onDone={(it) => { setCreating(false); load(); setOpen(it.id); }} />
          ) : (
            <div className="row-gap kn-bar">
              <button className="btn btn-primary btn-sm" onClick={() => { setOpen(null); setCreating(true); }}>
                <Icon name="plus" size={16} /> New {view === "rule" ? "rule" : "lender list"}</button>
            </div>)}
          {open && <Detail key={open} id={open} items={data.items} meta={meta} onChanged={load} onOpen={setOpen} onClose={() => setOpen(null)} />}
          <KeyTable type={view} items={data.items} open={open} onOpen={(id) => { setCreating(false); setOpen(id); }} />
        </>)}
    </div>);
}
