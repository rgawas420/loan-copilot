import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";

// Admin > Loan management > Customer input templates (CUSTOMER_TEMPLATES_PROMPT.md, 9PAISA.pdf).
// Templates: the list, and an editor that works on a draft (sections, items, order, required, conditions) and
// publishes it after the server's checks pass. Question library: wording, options, validation, translations.
// The engine minimum, the worked-out values and the loan type are code: shown read-only.

const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
const OPS = [["eq", "is"], ["ne", "is not"], ["in", "is one of"], ["gt", ">"], ["gte", "≥"], ["lt", "<"], ["lte", "≤"],
             ["answered", "is answered"], ["not_answered", "is not answered"], ["has", "includes"]];
const NO_VALUE = new Set(["answered", "not_answered"]);
const clone = (x) => JSON.parse(JSON.stringify(x));

// ------------------------------------------------------------------ condition editor
// AND / OR groups with one level of nesting on screen; anything else (not, named functions, deeper) is edited as JSON.
function asGroup(cond) {
  if (!cond) return { op: "all", rows: [] };
  if (cond.all || cond.any) {
    const op = cond.all ? "all" : "any";
    const rows = cond[op];
    const simple = (r) => r.key && !r.all && !r.any && !r.not && !r.fn;
    const ok = rows.every((r) => simple(r) || ((r.all || r.any) && (r.all || r.any).every(simple)));
    return ok ? { op, rows } : null;
  }
  if (cond.key) return { op: "all", rows: [cond] };
  return null;
}
function fromGroup(g) {
  const rows = g.rows.filter(Boolean);
  if (!rows.length) return null;
  if (rows.length === 1 && rows[0].key) return rows[0];
  return { [g.op]: rows };
}
const opOf = (r) => OPS.find(([o]) => o in r)?.[0] || "eq";

function RuleRow({ rule, keys, library, onChange, onRemove }) {
  const op = opOf(rule);
  const q = library[rule.key];
  const val = rule[op];
  const setOp = (o) => onChange({ key: rule.key, [o]: NO_VALUE.has(o) ? true : o === "in" ? [] : "" });
  const setVal = (v) => onChange({ key: rule.key, [op]: v });
  return (
    <div className="qt-rule">
      <select value={rule.key} onChange={(e) => onChange({ key: e.target.value, [op]: NO_VALUE.has(op) ? true : "" })}
              aria-label="Answer">
        {keys.map((k) => <option key={k} value={k}>{library[k]?.label || k} ({k})</option>)}
      </select>
      <select value={op} onChange={(e) => setOp(e.target.value)} aria-label="Operator">
        {OPS.map(([o, l]) => <option key={o} value={o}>{l}</option>)}
      </select>
      {!NO_VALUE.has(op) && (op === "in" ? (
        <input type="text" value={(val || []).join(", ")} placeholder="value, value"
               onChange={(e) => setVal(e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} />
      ) : q?.options ? (
        <select value={val ?? ""} onChange={(e) => setVal(e.target.value)} aria-label="Value">
          <option value="">Choose…</option>
          {[...new Map(q.options.map((o) => [o.value, o])).values()].map((o) => <option key={o.value} value={o.value}>{o.label}{o.label !== o.value ? ` → ${o.value}` : ""}</option>)}
        </select>
      ) : (
        <input type="text" value={val ?? ""} onChange={(e) => setVal(e.target.value)} aria-label="Value" />
      ))}
      <button type="button" className="link small" onClick={onRemove}>Remove</button>
    </div>
  );
}

function ConditionEditor({ value, onChange, keys, library }) {
  const group = asGroup(value);
  const [json, setJson] = useState(!group);
  const [text, setText] = useState(JSON.stringify(value || null, null, 1));
  const [err, setErr] = useState("");
  useEffect(() => { setText(JSON.stringify(value || null, null, 1)); }, [value]);
  if (json || !group) {
    return (
      <div className="qt-cond">
        <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} aria-label="Condition (JSON)" />
        <div className="row-gap">
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => {
            try { const v = JSON.parse(text || "null"); onChange(v); setErr(""); if (asGroup(v)) setJson(false); }
            catch { setErr("Not valid JSON."); }
          }}>Apply</button>
          {group && <button type="button" className="link small" onClick={() => setJson(false)}>Use the builder</button>}
          {err && <span className="err small">{err}</span>}
        </div>
      </div>
    );
  }
  const set = (g) => onChange(fromGroup(g));
  const first = keys[0];
  return (
    <div className="qt-cond">
      {group.rows.length === 0 && <span className="small muted">Always shown</span>}
      {group.rows.length > 1 && (
        <select value={group.op} onChange={(e) => set({ ...group, op: e.target.value })} aria-label="Match">
          <option value="all">All of these (AND)</option><option value="any">Any of these (OR)</option>
        </select>
      )}
      {group.rows.map((r, i) => (r.all || r.any) ? (
        <div key={i} className="qt-subgroup">
          <select value={r.all ? "all" : "any"} aria-label="Inner match" onChange={(e) => {
            const inner = r.all || r.any; const rows = [...group.rows]; rows[i] = { [e.target.value]: inner }; set({ ...group, rows });
          }}><option value="all">All (AND)</option><option value="any">Any (OR)</option></select>
          {(r.all || r.any).map((x, j) => (
            <RuleRow key={j} rule={x} keys={keys} library={library}
              onChange={(nx) => { const op = r.all ? "all" : "any"; const inner = [...r[op]]; inner[j] = nx; const rows = [...group.rows]; rows[i] = { [op]: inner }; set({ ...group, rows }); }}
              onRemove={() => { const op = r.all ? "all" : "any"; const inner = r[op].filter((_, k) => k !== j); const rows = [...group.rows]; rows[i] = inner.length ? { [op]: inner } : null; set({ ...group, rows: rows.filter(Boolean) }); }} />
          ))}
          <button type="button" className="link small" onClick={() => {
            const op = r.all ? "all" : "any"; const rows = [...group.rows]; rows[i] = { [op]: [...r[op], { key: first, eq: "" }] }; set({ ...group, rows });
          }}>+ rule</button>
        </div>
      ) : (
        <RuleRow key={i} rule={r} keys={keys} library={library}
          onChange={(nr) => { const rows = [...group.rows]; rows[i] = nr; set({ ...group, rows }); }}
          onRemove={() => set({ ...group, rows: group.rows.filter((_, k) => k !== i) })} />
      ))}
      <div className="row-gap">
        <button type="button" className="link small" onClick={() => set({ ...group, rows: [...group.rows, { key: first, eq: "" }] })}>+ rule</button>
        <button type="button" className="link small" onClick={() => set({ ...group, rows: [...group.rows, { any: [{ key: first, eq: "" }] }] })}>+ group</button>
        <button type="button" className="link small" onClick={() => setJson(true)}>JSON</button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ template editor
function ItemRow({ it, library, keys, onChange, onMove, onRemove, first, last }) {
  const q = library[it.key] || {};
  const [open, setOpen] = useState(false);
  return (
    <li className={`qt-item${q.active === false ? " off" : ""}`}>
      <div className="qt-item-head">
        <span className="qt-item-label">{it.label || q.label || it.key}</span>
        <code className="small muted">{it.key}</code>
        {q.used_in_calculations ? <span className="tag ok" title="The engine reads it">calculations</span>
                                 : <span className="tag" title="Stored and shown; no lender check reads it">info only</span>}
        {q.personal && <span className="tag warn">personal</span>}
        {it.when && <span className="tag info" title={JSON.stringify(it.when)}>conditional</span>}
        <label className="check small"><input type="checkbox" checked={!!it.required}
          onChange={(e) => onChange({ ...it, required: e.target.checked })} /> Required</label>
        <span className="qt-tools">
          <button type="button" className="icon-btn" aria-label="Move up" disabled={first} onClick={() => onMove(-1)}>↑</button>
          <button type="button" className="icon-btn" aria-label="Move down" disabled={last} onClick={() => onMove(1)}>↓</button>
          <button type="button" className="link small" onClick={() => setOpen(!open)}>{open ? "Close" : "Edit"}</button>
          <button type="button" className="link small" onClick={onRemove}>Remove</button>
        </span>
      </div>
      {open && (
        <div className="qt-item-body">
          <label className="fb-label">Label in this template (empty: the library's "{q.label}")
            <input type="text" value={it.label || ""} onChange={(e) => onChange({ ...it, label: e.target.value || undefined })} /></label>
          <div className="fb-label">Show only when
            <ConditionEditor value={it.when} keys={keys} library={library} onChange={(w) => onChange({ ...it, when: w })} /></div>
        </div>
      )}
    </li>
  );
}

function TemplateEditor({ category, library, onBack }) {
  const [t, setT] = useState(null);
  const [sections, setSections] = useState(null);
  const [dirty, setDirty] = useState(false);
  const [note, setNote] = useState("");
  const [check, setCheck] = useState(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(null);       // section index we add a question to
  const [find, setFind] = useState("");
  const [mode, setMode] = useState("edit");         // edit | preview | versions
  const load = useCallback(() => api.qtGet(category).then((d) => {
    setT(d); setSections(clone((d.draft || d.current).sections)); setDirty(false); setCheck(null);
  }).catch((e) => setErr(e.message)), [category]);
  useEffect(() => { load(); }, [load]);
  const keys = useMemo(() => [...Object.keys(library), ...(t?.read_only?.derived_keys || []), "profile"].filter((k, i, a) => a.indexOf(k) === i).sort(), [library, t]);
  const edit = (fn) => { setSections((s) => { const n = clone(s); fn(n); return n; }); setDirty(true); setMsg(""); };
  const move = (arr, i, d) => { const j = i + d; if (j < 0 || j >= arr.length) return; [arr[i], arr[j]] = [arr[j], arr[i]]; };

  async function run(label, fn) {
    setErr(""); setMsg(""); setBusy(true);
    try { await fn(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  const saveDraft = () => run("save", async () => { await api.qtSaveDraft(category, sections, note); await load(); setMsg("Draft saved."); setCheck(await api.qtCheck(category)); });
  const runCheck = () => run("check", async () => { if (dirty) await api.qtSaveDraft(category, sections, note); setCheck(await api.qtCheck(category)); setDirty(false); });
  const publish = () => run("publish", async () => {
    if (dirty) await api.qtSaveDraft(category, sections, note);
    const r = await api.qtPublish(category, note); setNote(""); await load(); setMsg(`Version ${r.version} is live in New Chat.`);
  });
  const discard = () => run("discard", async () => { await api.qtDiscardDraft(category); await load(); setMsg("Draft discarded."); });

  if (!t || !sections) return err ? <p className="err">{err}</p> : <p className="empty">Loading…</p>;
  const ro = t.read_only;
  const libList = Object.values(library).filter((q) => !find || q.key.includes(find.toLowerCase()) || q.label.toLowerCase().includes(find.toLowerCase()));
  return (
    <section className="panel">
      <div className="panel-head">
        <button className="link small" onClick={onBack}>← Templates</button>
        <h2>{t.title} <span className="small muted">· {t.loan_type}</span></h2>
        <span className="tag">{t.draft_version ? `Draft v${t.draft_version}` : `Live v${t.current_version}`}</span>
      </div>
      <p className="hint">Edits go to a draft. Partners keep seeing version {t.current_version || "–"} until you publish, and a case in
        progress always keeps the version it started on.</p>
      <div className="fb-views" role="tablist">
        {[["edit", "Edit"], ["preview", "Preview & scenarios"], ["versions", "Versions"]].map(([m, l]) => (
          <button key={m} role="tab" aria-selected={mode === m} className={mode === m ? "on" : ""} onClick={async () => {
            if (m !== "edit" && dirty) { try { await api.qtSaveDraft(category, sections, note); await load(); } catch (e) { setErr(e.message); return; } }
            setMode(m);
          }}>{l}</button>))}
      </div>
      {mode === "preview" && <TemplatePreview category={category} library={library} />}
      {mode === "versions" && <TemplateVersions category={category} t={t} library={library} onChanged={load} />}
      {mode === "edit" && <>
      <details className="qt-ro"><summary className="small">Set in code (read-only)</summary>
        <p className="small"><b>Needed to match lenders:</b> {(ro.min_keys || []).map((m) => m.key + (m.when ? "*" : "")).join(", ")} <span className="muted">(* only on some paths)</span></p>
        <p className="small"><b>Worked out from the answers:</b> {(ro.derived_keys || []).join(", ")}</p>
        {ro.profile && <p className="small"><b>Profile:</b> {ro.profile}</p>}
      </details>
      {sections.map((s, si) => (
        <div key={si} className="qt-section">
          <div className="qt-section-head">
            <input className="qt-title" type="text" value={s.title} aria-label="Section title" onChange={(e) => edit((n) => { n[si].title = e.target.value; })} />
            <code className="small muted">{s.key}</code>
            <span className="qt-tools">
              <button type="button" className="icon-btn" aria-label="Move section up" disabled={si === 0} onClick={() => edit((n) => move(n, si, -1))}>↑</button>
              <button type="button" className="icon-btn" aria-label="Move section down" disabled={si === sections.length - 1} onClick={() => edit((n) => move(n, si, 1))}>↓</button>
              <button type="button" className="link small" onClick={() => edit((n) => { n.splice(si, 1); })}>Remove section</button>
            </span>
          </div>
          <div className="fb-label small">Section shown when
            <ConditionEditor value={s.when} keys={keys} library={library} onChange={(w) => edit((n) => { n[si].when = w; })} /></div>
          <ol className="qt-items">
            {s.items.map((it, ii) => (
              <ItemRow key={it.key + ii} it={it} library={library} keys={keys} first={ii === 0} last={ii === s.items.length - 1}
                onChange={(ni) => edit((n) => { n[si].items[ii] = ni; })}
                onMove={(d) => edit((n) => move(n[si].items, ii, d))}
                onRemove={() => edit((n) => { n[si].items.splice(ii, 1); })} />
            ))}
          </ol>
          {adding === si ? (
            <div className="qt-add">
              <input type="search" placeholder="Find a question in the library" value={find} onChange={(e) => setFind(e.target.value)} autoFocus />
              <ul className="qt-pick">
                {libList.slice(0, 30).map((q) => (
                  <li key={q.key}><button type="button" className="link" onClick={() => { edit((n) => { n[si].items.push({ key: q.key, when: null, required: false }); }); setAdding(null); setFind(""); }}>
                    {q.label} <code className="small muted">{q.key}</code></button></li>
                ))}
              </ul>
              <button type="button" className="link small" onClick={() => setAdding(null)}>Cancel</button>
            </div>
          ) : <button type="button" className="link small" onClick={() => setAdding(si)}>+ Add question</button>}
        </div>
      ))}
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => edit((n) => { n.splice(n.length - 1, 0, { key: `s${n.length + 1}`, title: "New section", when: null, items: [] }); })}>+ Add section</button>
      <div className="qt-bar">
        <input type="text" placeholder="What changed (saved with the version)" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Change note" />
        <button className="btn btn-ghost btn-sm" disabled={busy || !dirty} onClick={saveDraft}>Save draft</button>
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={runCheck}>Check</button>
        <button className="btn btn-primary btn-sm" disabled={busy || (!dirty && !t.draft_version)} onClick={publish}>Publish</button>
        {t.draft_version && <button className="link small" disabled={busy} onClick={discard}>Discard draft</button>}
      </div>
      {msg && <p className="small ok-text">{msg}</p>}
      {err && <p className="err" role="alert">{err}</p>}
      {check && (
        <div className="qt-check">
          <p className="small"><b>{check.paths}</b> paths walked · {check.lengths[0]}–{check.lengths[1]} questions per path · {check.required[0]}–{check.required[1]} required</p>
          {check.problems.length ? <ul className="err small">{check.problems.map((p) => <li key={p}>{p}</li>)}</ul>
                                 : <p className="small ok-text">No problems: every path reaches what lenders need.</p>}
          {(check.scenarios || []).length > 0 && <p className="small">Saved scenarios: {check.scenarios.filter((s) => s.ok).length} of {check.scenarios.length} pass
            {check.scenarios.some((s) => !s.ok) && <> · failing: {check.scenarios.filter((s) => !s.ok).map((s) => s.name).join(", ")}</>}</p>}
        </div>
      )}
      </>}
    </section>
  );
}

// ------------------------------------------------------------------ preview and saved scenarios
function TemplatePreview({ category, library }) {
  const [choices, setChoices] = useState(null);
  const [answers, setAnswers] = useState({});
  const [res, setRes] = useState(null);
  const [narrow, setNarrow] = useState(false);
  const [saved, setSaved] = useState([]);
  const [check, setCheck] = useState(null);
  const [name, setName] = useState("");
  const [mustAsk, setMustAsk] = useState([]);
  const [mustHide, setMustHide] = useState([]);
  const [err, setErr] = useState("");
  const loadSaved = useCallback(() => Promise.all([api.qtScenarios(category), api.qtCheck(category)])
    .then(([s, c]) => { setSaved(s.scenarios); setCheck(c); }).catch((e) => setErr(e.message)), [category]);
  useEffect(() => { api.qtChoices(category).then((r) => setChoices(r.choices)).catch((e) => setErr(e.message)); loadSaved(); }, [category, loadSaved]);
  const show = (a = answers) => api.qtPreview(category, a).then((r) => { setRes(r); setErr(""); }).catch((e) => setErr(e.message));
  const toggle = (list, set, k) => set(list.includes(k) ? list.filter((x) => x !== k) : [...list, k]);
  const results = Object.fromEntries((check?.scenarios || []).map((s) => [s.id, s]));
  if (!choices) return err ? <p className="err">{err}</p> : <p className="empty">Loading…</p>;
  return (
    <div>
      <p className="hint">Pick a case. The preview shows the draft (or the live version) exactly as a partner meets it: required questions,
        the optional ones folded under "More details", and every hidden question with the reason.</p>
      <div className="form-grid">
        {choices.map((c) => (
          <label key={c.key}>{c.label}
            <select value={answers[c.key] ?? ""} onChange={(e) => {
              const a = { ...answers }; if (e.target.value) a[c.key] = e.target.value; else delete a[c.key]; setAnswers(a); show(a);
            }}>
              <option value="">Not answered</option>
              {[...new Map(c.options.map((o) => [o.value, o])).values()].map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select></label>
        ))}
      </div>
      <div className="row-gap">
        <button className="btn btn-ghost btn-sm" onClick={() => show()}>Show</button>
        <label className="check small"><input type="checkbox" checked={narrow} onChange={(e) => setNarrow(e.target.checked)} /> Phone width (390 px)</label>
      </div>
      {err && <p className="err" role="alert">{err}</p>}
      {res && (
        <div className="qt-preview-wrap">
          <p className="small"><b>{res.asked}</b> questions, <b>{res.required}</b> required · {res.lenders_can_be_matched
            ? <span className="ok-text">lenders can be matched once the required ones are answered</span>
            : <span className="err">lenders cannot be matched: {res.missing_for_lenders.join(", ")}</span>}</p>
          <div className={`qt-phone${narrow ? " narrow" : ""}`}>
            {res.sections.map((s) => {
              const req = s.questions.filter((q) => q.required), opt = s.questions.filter((q) => !q.required);
              const row = (q) => (
                <li key={q.key}><label className="check small" title="Must be asked in this case (checked before every publish)">
                  <input type="checkbox" checked={mustAsk.includes(q.key)} onChange={() => toggle(mustAsk, setMustAsk, q.key)} /></label>
                  <span>{q.label}{q.required && <span className="req-dot" aria-label="required">*</span>}</span>
                  {q.options.length > 0 && <span className="small muted"> · {q.options.slice(0, 4).join(" / ")}{q.options.length > 4 ? " …" : ""}</span>}
                </li>);
              return (
                <div key={s.title} className="qt-psec">
                  <h4>{s.title}</h4>
                  <ul>{req.map(row)}</ul>
                  {opt.length > 0 && <details><summary className="small">More details ({opt.length})</summary><ul>{opt.map(row)}</ul></details>}
                </div>
              );
            })}
          </div>
          <details className="qt-hidden"><summary className="small">Hidden for this case ({res.hidden.length})</summary>
            <ul>{res.hidden.map((h) => (
              <li key={h.key + h.section} className="small">
                <label className="check" title="Must stay hidden in this case"><input type="checkbox" checked={mustHide.includes(h.key)}
                  onChange={() => toggle(mustHide, setMustHide, h.key)} /></label>
                {h.label} <span className="muted">({h.section}) – {h.why}</span></li>))}</ul>
          </details>
          <div className="row-gap qt-save">
            <input type="text" placeholder="Save as scenario (e.g. Salaried · BT + top-up)" value={name} onChange={(e) => setName(e.target.value)} />
            <button className="btn btn-ghost btn-sm" disabled={!name.trim()} onClick={async () => {
              try { await api.qtSaveScenario(category, { name, answers, must_ask: mustAsk, must_hide: mustHide }); setName(""); setMustAsk([]); setMustHide([]); loadSaved(); }
              catch (e) { setErr(e.message); }
            }}>Save scenario</button>
            <span className="small muted">Ticked questions are checked before every publish.</span>
          </div>
        </div>
      )}
      <h3>Saved scenarios</h3>
      {saved.length === 0 ? <p className="empty">None yet. Saved scenarios are re-run on every draft before it can be published.</p> : (
        <ul className="qt-scen">
          {saved.map((s) => {
            const r = results[s.id];
            return (
              <li key={s.id}>
                <span className={`tag ${r ? (r.ok ? "ok" : "off") : ""}`}>{r ? (r.ok ? "passes" : "fails") : "–"}</span>
                <button className="link" onClick={() => { setAnswers(s.answers); show(s.answers); setMustAsk(s.must_ask); setMustHide(s.must_hide); }}>{s.name}</button>
                <span className="small muted"> {Object.entries(s.answers).map(([k, v]) => `${k}=${v}`).join(", ")}</span>
                {r && !r.ok && <ul className="err small">{r.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
                <button className="link small" onClick={async () => { await api.qtDeleteScenario(category, s.id); loadSaved(); }}>Delete</button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ versions, compare, roll back
const CHANGE_LABEL = { added: "Added", removed: "Removed", renamed: "Renamed", condition: "Condition changed",
                       reordered: "Moved within its section", moved: "Moved to another section", required: "Now required",
                       optional: "Now optional", label: "Label changed", options: "Options changed" };

function TemplateVersions({ category, t, library, onChanged }) {
  const [a, setA] = useState(null);
  const [b, setB] = useState("");
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const name = (k) => library[k]?.label || k;
  async function compare(from, to) {
    setErr(""); setA(from);
    try { setD(await api.qtDiff(category, from, to || null)); } catch (e) { setErr(e.message); }
  }
  return (
    <div>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Version</th><th>Status</th><th>Note</th><th>By</th><th>When</th><th /></tr></thead>
          <tbody>{t.versions.map((v) => (
            <tr key={v.version} className={v.version === t.current_version ? "selected" : ""}>
              <td>v{v.version}{v.version === t.current_version && <span className="tag ok">live</span>}</td>
              <td className="small">{v.status}</td><td className="small">{v.change_note}</td>
              <td className="small">{v.published_by || v.created_by}</td><td className="small nowrap">{when(v.published || v.created)}</td>
              <td className="nowrap small">
                <button className="link small" onClick={() => compare(v.version, b)}>Compare with {b ? `v${b}` : t.draft_version ? "draft" : "live"}</button>
                {v.status === "published" && v.version !== t.current_version && <> <button className="link small" onClick={async () => {
                  setErr(""); setMsg("");
                  try { const r = await api.qtRollback(category, v.version); setMsg(`Version ${v.version} is live again, as version ${r.version}.`); onChanged(); }
                  catch (e) { setErr(e.message); }
                }}>Roll back to this</button></>}
              </td>
            </tr>))}</tbody>
        </table>
      </div>
      <label className="small">Compare against <select value={b} onChange={(e) => setB(e.target.value)}>
        <option value="">{t.draft_version ? "the draft" : "the live version"}</option>
        {t.versions.map((v) => <option key={v.version} value={v.version}>v{v.version}</option>)}
      </select></label>
      {msg && <p className="small ok-text">{msg}</p>}
      {err && <p className="err" role="alert">{err}</p>}
      {d && (
        <div className="qt-check">
          <p className="small"><b>v{a} → v{d.to}</b>{d.title && <> · title "{d.title.from}" → "{d.title.to}"</>}</p>
          {d.sections.length + d.items.length === 0 ? <p className="small">No differences.</p> : (
            <ul className="small qt-diff">
              {d.sections.map((x, i) => <li key={`s${i}`}><b>{CHANGE_LABEL[x.change] || x.change}</b> section {x.section}{x.from && typeof x.from === "string" ? ` (was "${x.from}")` : ""}</li>)}
              {d.items.map((x, i) => <li key={`i${i}`}><b>{CHANGE_LABEL[x.change] || x.change}</b>: {name(x.key)} <code className="muted">{x.key}</code>
                {x.section ? ` · ${x.section}` : ""}{x.change === "moved" ? ` · ${x.from} → ${x.to}` : ""}
                {x.change === "label" ? ` · "${x.from || "library label"}" → "${x.to || "library label"}"` : ""}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ question library
const EMPTY_Q = { key: "", type: "text", label: "", help: "", placeholder: "", options: [], validation: null, personal: false, active: true };
const optText = (opts) => (opts || []).map((o) => (o.label === o.value ? o.label : `${o.label} = ${o.value}`)).join("\n");
const parseOpts = (t) => t.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
  const [label, value] = l.split("=").map((s) => s.trim()); return { label, value: value || label };
});

function QuestionForm({ q, types, create, onSaved, onCancel }) {
  const [f, setF] = useState({ ...EMPTY_Q, ...q });
  const [opts, setOpts] = useState(optText(q?.options));
  const [tr, setTr] = useState({ hi: q?.translations?.hi || {}, mr: q?.translations?.mr || {} });
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const choice = ["single", "multi"].includes(f.type);
  async function save(e) {
    e.preventDefault(); setErr("");
    try {
      await api.qtSaveQuestion({ ...f, options: choice ? parseOpts(opts) : null }, create);
      for (const lang of ["hi", "mr"]) {
        const t = tr[lang];
        if (t.label || t.help || t.option_labels?.length)
          await api.qtTranslate(f.key, { lang, label: t.label || "", help: t.help || "", option_labels: t.option_labels?.length ? t.option_labels : null });
      }
      onSaved();
    } catch (x) { setErr(x.message); }
  }
  const nOpts = choice ? parseOpts(opts).length : (q?.options || []).length;
  return (
    <form className="panel inline-form" onSubmit={save}>
      <h3>{create ? "New question" : `Edit: ${q.label}`}</h3>
      {!create && (q.used_in?.length > 0) && <p className="hint">Used in {q.used_in.join(", ")}. A change shows in those templates
        after you publish them; answers already given are not changed.</p>}
      <div className="form-grid">
        <label>Key (never changes)<input type="text" required value={f.key} disabled={!create} onChange={set("key")} placeholder="monthly_rent_income" /></label>
        <label>Type<select value={f.type} onChange={set("type")}>{types.map((t) => <option key={t}>{t}</option>)}</select></label>
        <label className="span-2">Label<input type="text" required value={f.label} onChange={set("label")} /></label>
        <label className="span-2">Help text<input type="text" value={f.help || ""} onChange={set("help")} /></label>
        <label>Placeholder<input type="text" value={f.placeholder || ""} onChange={set("placeholder")} /></label>
        <label>Minimum<input type="number" value={f.validation?.min ?? ""} onChange={(e) => setF((x) => ({ ...x, validation: { ...(x.validation || {}), min: e.target.value === "" ? undefined : Number(e.target.value) } }))} /></label>
        <label>Maximum<input type="number" value={f.validation?.max ?? ""} onChange={(e) => setF((x) => ({ ...x, validation: { ...(x.validation || {}), max: e.target.value === "" ? undefined : Number(e.target.value) } }))} /></label>
        <label>Validation message<input type="text" value={f.validation?.message || ""} onChange={(e) => setF((x) => ({ ...x, validation: { ...(x.validation || {}), message: e.target.value } }))} /></label>
        {choice && <label className="span-2">Options, one per line ("Label = stored value" when they differ)
          <textarea rows={4} value={opts} onChange={(e) => setOpts(e.target.value)} /></label>}
      </div>
      <div className="row-gap">
        <label className="check"><input type="checkbox" checked={!!f.personal} onChange={set("personal")} /> Personal (never sent to the AI)</label>
        <label className="check"><input type="checkbox" checked={f.active !== false} onChange={set("active")} /> Active</label>
      </div>
      {["hi", "mr"].map((lang) => (
        <details key={lang} className="qt-tr"><summary className="small">{lang === "hi" ? "Hindi" : "Marathi"} wording</summary>
          <div className="form-grid">
            <label className="span-2">Label<input type="text" value={tr[lang].label || ""} onChange={(e) => setTr((t) => ({ ...t, [lang]: { ...t[lang], label: e.target.value } }))} /></label>
            <label className="span-2">Help<input type="text" value={tr[lang].help || ""} onChange={(e) => setTr((t) => ({ ...t, [lang]: { ...t[lang], help: e.target.value } }))} /></label>
            {nOpts > 0 && <label className="span-2">Option labels, one per line ({nOpts}, same order)
              <textarea rows={3} value={(tr[lang].option_labels || []).join("\n")} onChange={(e) => setTr((t) => ({ ...t, [lang]: { ...t[lang], option_labels: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) } }))} /></label>}
          </div>
        </details>
      ))}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm">Save</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
      {err && <p className="err" role="alert">{err}</p>}
    </form>
  );
}

function Library({ data, reload }) {
  const [q, setQ] = useState("");
  const [only, setOnly] = useState("");
  const [edit, setEdit] = useState(null);          // a question, or "new"
  const [err, setErr] = useState("");
  const rows = data.questions.filter((x) => (!q || x.key.includes(q.toLowerCase()) || x.label.toLowerCase().includes(q.toLowerCase()))
    && (!only || (only === "calc" ? x.used_in_calculations : only === "info" ? !x.used_in_calculations : only === "off" ? x.active === false : !x.used_in.length)));
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Question library <span className="count">{data.questions.length}</span></h2>
        <button className="btn btn-primary btn-sm" onClick={() => setEdit("new")}>New question</button>
      </div>
      <p className="hint">Each question exists once and is reused by every template that lists it. "Calculations": the engine reads the
        answer (lender checks, FOIR, LTV, Bank Fit Score). "Info only": stored and shown to the AI as context, but no lender check
        reads it until code does.</p>
      {edit && <QuestionForm q={edit === "new" ? null : edit} types={data.types} create={edit === "new"}
        onSaved={() => { setEdit(null); reload(); }} onCancel={() => setEdit(null)} />}
      <div className="fb-filters">
        <input type="search" placeholder="Search key or label" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
        <select value={only} onChange={(e) => setOnly(e.target.value)} aria-label="Filter">
          <option value="">All</option><option value="calc">Used in calculations</option><option value="info">Information only</option>
          <option value="off">Inactive</option><option value="unused">Not in any template</option>
        </select>
      </div>
      {err && <p className="err">{err}</p>}
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Question</th><th>Type</th><th>Used in</th><th>Languages</th><th /></tr></thead>
          <tbody>
            {rows.slice(0, 300).map((x) => (
              <tr key={x.key} className={x.active === false ? "muted" : ""}>
                <td><b>{x.label}</b> <code className="small muted">{x.key}</code>
                  <div>{x.used_in_calculations ? <span className="tag ok">calculations{x.feeds?.length ? ` → ${x.feeds.join(", ")}` : ""}</span> : <span className="tag">info only</span>}
                    {x.personal && <span className="tag warn">personal</span>}{x.active === false && <span className="tag off">inactive</span>}</div></td>
                <td className="small">{x.type}</td>
                <td className="small">{x.used_in.length ? x.used_in.join(", ") : <span className="muted">–</span>}</td>
                <td className="small">EN{x.translations?.hi ? " · HI" : ""}{x.translations?.mr ? " · MR" : ""}</td>
                <td className="nowrap"><button className="link small" onClick={() => setEdit(x)}>Edit</button>
                  {!x.used_in.length && <button className="link small" onClick={async () => {
                    try { await api.qtDeleteQuestion(x.key); reload(); } catch (e) { setErr(e.message); }
                  }}>Delete</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ the list
function TemplateList({ data, onEdit, reload }) {
  const [dup, setDup] = useState(null);
  const [err, setErr] = useState("");
  async function act(fn) { setErr(""); try { await fn(); reload(); } catch (e) { setErr(e.message); } }
  return (
    <section className="panel">
      <div className="panel-head"><h2>Loan templates <span className="count">{data.templates.length}</span></h2></div>
      <p className="hint">{data.switch ? "QUESTION_TEMPLATES is on: New Chat asks these templates." :
        "QUESTION_TEMPLATES is off: New Chat still asks the old questions. Edit and check templates here; they reach partners when the switch is turned on."}</p>
      {err && <p className="err" role="alert">{err}</p>}
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Template</th><th className="num">Questions</th><th className="num">Calculations / info</th><th className="num">Conditions</th>
            <th>Status</th><th>Version</th><th>Updated</th><th /></tr></thead>
          <tbody>
            {data.templates.map((t) => (
              <tr key={t.category}>
                <td><button className="link doc-link" onClick={() => onEdit(t.category)}>{t.title}</button><div className="small muted">{t.loan_type}</div></td>
                <td className="num">{t.questions ?? "–"}</td>
                <td className="num small">{t.used_in_calculations ?? "–"} / {t.information_only ?? "–"}</td>
                <td className="num">{t.conditions ?? "–"}</td>
                <td><span className={`tag ${t.status === "published" ? "ok" : ""}`}>{t.status === "published" ? "active" : t.status}</span></td>
                <td className="small">v{t.current_version ?? "–"}{t.draft_version && <span className="tag warn">draft v{t.draft_version}</span>}</td>
                <td className="small">{when(t.updated)}<div className="muted">{t.updated_by}</div></td>
                <td className="nowrap small">
                  <button className="link small" onClick={() => onEdit(t.category)}>Edit</button>{" "}
                  <button className="link small" onClick={() => setDup(t)}>Duplicate</button>{" "}
                  {t.status === "published"
                    ? <button className="link small" onClick={() => act(() => api.qtStatus(t.category, "inactive"))}>Deactivate</button>
                    : <button className="link small" onClick={() => act(() => api.qtStatus(t.category, "published"))}>Activate</button>}
                  {!t.current_version && <> <button className="link small" onClick={() => act(() => api.qtDelete(t.category))}>Delete</button></>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {dup && <DuplicateForm t={dup} onDone={() => { setDup(null); reload(); }} onCancel={() => setDup(null)} />}
    </section>
  );
}

function DuplicateForm({ t, onDone, onCancel }) {
  const [f, setF] = useState({ category: `${t.category}_copy`, title: `${t.title} (copy)`, loan_type: "" });
  const [err, setErr] = useState("");
  return (
    <form className="panel inline-form" onSubmit={async (e) => { e.preventDefault(); try { await api.qtDuplicate(t.category, f); onDone(); } catch (x) { setErr(x.message); } }}>
      <h3>Duplicate {t.title}</h3>
      <p className="hint">The copy starts inactive, as a draft, for a new loan type. Its answers are information only until the
        engine has rules for that loan type.</p>
      <div className="form-grid">
        <label>Id<input type="text" required value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} /></label>
        <label>Title<input type="text" required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
        <label>Loan type (new)<input type="text" required value={f.loan_type} onChange={(e) => setF({ ...f, loan_type: e.target.value })} /></label>
      </div>
      <div className="row-gap"><button className="btn btn-primary btn-sm">Duplicate</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button></div>
      {err && <p className="err">{err}</p>}
    </form>
  );
}

export default function CustomerTemplates() {
  const [view, setView] = useState("templates");
  const [editing, setEditing] = useState(null);
  const [list, setList] = useState(null);
  const [lib, setLib] = useState(null);
  const [err, setErr] = useState("");
  const loadList = useCallback(() => api.qtList().then(setList).catch((e) => setErr(e.message)), []);
  const loadLib = useCallback(() => api.qtLibrary().then(setLib).catch((e) => setErr(e.message)), []);
  useEffect(() => { loadList(); loadLib(); }, [loadList, loadLib]);
  const libMap = useMemo(() => Object.fromEntries((lib?.questions || []).map((q) => [q.key, q])), [lib]);
  if (err) return <p className="err" role="alert">{err}</p>;
  if (!list || !lib) return <p className="empty">Loading…</p>;
  return (
    <>
      <div className="fb-views" role="tablist">
        <button role="tab" aria-selected={view === "templates"} className={view === "templates" ? "on" : ""} onClick={() => { setView("templates"); setEditing(null); }}>Templates</button>
        <button role="tab" aria-selected={view === "library"} className={view === "library" ? "on" : ""} onClick={() => setView("library")}>Question library</button>
      </div>
      {view === "library" ? <Library data={lib} reload={loadLib} />
        : editing ? <TemplateEditor category={editing} library={libMap} onBack={() => { setEditing(null); loadList(); }} />
        : <TemplateList data={list} onEdit={setEditing} reload={loadList} />}
    </>
  );
}
