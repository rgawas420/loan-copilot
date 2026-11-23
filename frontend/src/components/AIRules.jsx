import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

// Admin > AI Intelligence: Response instructions and Lender preferences (app/intelligence/rule_store.py). A rule has one
// draft at a time; a published version is never edited; rollback publishes a copy of an older version.

const WORDS = { new_chat: "New Chat", recommendation_follow_up: "Recommendation follow-up", document_chat: "Document Chat",
                recommendation: "Recommendation" };
const words = (s) => WORDS[s] || s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
const day = (t) => (t ? t.slice(0, 16).replace("T", " ") : "–");
const EMPTY = {
  response: { conditions: { chat_types: [], products: [], intents: [], customer_profiles: [] }, instructions: "", required_sections: [],
              checklist_order: "", checklist_detail: "", priority: 100, effective_from: null, effective_until: null },
  lender: { conditions: { products: [], customer_profiles: [], property_types: [], locations: [], amount_min: null, amount_max: null,
                          credit_score_min: null, credit_score_max: null, income_min: null, income_max: null, tenure_min: null,
                          tenure_max: null },
            lender_types: [], lenders: [], priority: 100, effective_from: null, effective_until: null },
};
const RANGES = [["amount", "Loan amount (₹)"], ["credit_score", "Credit score"], ["income", "Monthly income (₹)"], ["tenure", "Tenure (years)"]];
const list = (text) => text.split(/[,\n]/).map((s) => s.trim()).filter(Boolean);
const number = (v) => (v === "" || v == null ? null : Number(v));

function Kpi({ label, value, icon }) {
  return (
    <div className="kpi"><div className="kpi-top"><span className="kpi-icon"><Icon name={icon} size={15} /></span>
      <span className="kpi-label">{label}</span></div><div className="kpi-value">{value}</div></div>
  );
}

function Stats() {
  const [s, setS] = useState(null);
  useEffect(() => { api.aiRuleStats().then(setS).catch(() => {}); }, []);
  if (!s) return null;
  return (
    <>
      <p className={`ai-engine ${s.engine}`}>
        Engine: <b>{s.engine}</b>. {s.engine === "on" ? "Published rules reach partners' answers."
          : "Published rules do not reach partners until AI_ENGINE is on. Use the Playground to try them."}
      </p>
      {s.turns > 0 && (
        <div className="kpis">
          <Kpi label={`Turns recorded (of latest ${s.of_latest})`} value={s.turns} icon="pulse" />
          <Kpi label="Rules applied" value={s.rules_applied} icon="check" />
          <Kpi label="Rule conflicts resolved" value={s.rule_conflicts} icon="sheet" />
          <Kpi label="Validation failures" value={s.validation_failures} icon="shield" />
          <Kpi label="Not verified" value={s.not_verified} icon="book" />
        </div>
      )}
    </>
  );
}

function Picks({ label, options, value, onChange, show = words }) {
  const toggle = (o) => onChange(value.includes(o) ? value.filter((x) => x !== o) : [...value, o]);
  return (
    <fieldset className="ai-picks"><legend>{label}</legend>
      {options.map((o) => (
        <label key={o}><input type="checkbox" checked={value.includes(o)} onChange={() => toggle(o)} />{show(o)}</label>
      ))}
    </fieldset>
  );
}

function Order({ options, value, onChange }) {
  const move = (i, by) => { const v = [...value]; const [x] = v.splice(i, 1); v.splice(i + by, 0, x); onChange(v); };
  const left = options.filter((o) => !value.includes(o));
  return (
    <div className="ai-order">
      <ol>
        {value.map((o, i) => (
          <li key={o}><span>{o}</span>
            <button type="button" className="btn btn-ghost btn-sm" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move ${o} up`}>Up</button>
            <button type="button" className="btn btn-ghost btn-sm" disabled={i === value.length - 1} onClick={() => move(i, 1)} aria-label={`Move ${o} down`}>Down</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange(value.filter((x) => x !== o))} aria-label={`Remove ${o}`}>Remove</button>
          </li>
        ))}
      </ol>
      {left.length > 0 && (
        <select aria-label="Add a lender type" value="" onChange={(e) => e.target.value && onChange([...value, e.target.value])}>
          <option value="">Add a lender type…</option>
          {left.map((o) => <option key={o}>{o}</option>)}
        </select>
      )}
    </div>
  );
}

function Editor({ kind, cat, rule, onDone, onCancel }) {
  const draft = rule?.versions.find((v) => v.state === "draft");
  const live = rule?.versions.find((v) => v.version === rule.live_version);
  const [name, setName] = useState(rule?.name || "");
  const [spec, setSpec] = useState(structuredClone((draft || live)?.spec || EMPTY[kind]));
  const [note, setNote] = useState(draft?.note || "");
  const [errors, setErrors] = useState([]);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const set = (k, v) => { setSpec((s) => ({ ...s, [k]: v })); setChecked(false); };
  const cond = (k, v) => { setSpec((s) => ({ ...s, conditions: { ...s.conditions, [k]: v } })); setChecked(false); };
  const c = spec.conditions;

  async function check() {
    setBusy(true);
    try { const r = await api.aiRuleCheck({ kind, spec, rule_id: rule?.id }); setErrors(r.errors || []); setChecked(r.ok); }
    catch (x) { setErrors([x.message]); } finally { setBusy(false); }
  }
  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      if (rule) await api.aiRuleSaveDraft(rule.id, { spec, note, name, revision: draft?.revision });
      else await api.aiRuleCreate({ kind, name, spec, note });
      onDone();
    } catch (x) { setErrors(x.data?.errors || [x.message]); } finally { setBusy(false); }
  }

  return (
    <form className="inline-form ai-editor" onSubmit={save}>
      <div className="form-grid">
        <label>Rule name<input type="text" required minLength={3} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label>Priority<input type="number" min={0} max={cat.max_priority} value={spec.priority} onChange={(e) => set("priority", Number(e.target.value))} /></label>
        <label>Effective from<input type="date" value={spec.effective_from || ""} onChange={(e) => set("effective_from", e.target.value || null)} /></label>
        <label>Effective until<input type="date" value={spec.effective_until || ""} onChange={(e) => set("effective_until", e.target.value || null)} /></label>
      </div>
      <h4 className="ai-sub">Applies when</h4>
      <p className="hint">Leave a group empty to match everything. The rule with the most conditions wins, then the higher priority.</p>
      {kind === "response" && <Picks label="Chat type" options={cat.chat_types} value={c.chat_types} onChange={(v) => cond("chat_types", v)} />}
      <Picks label="Loan product" options={cat.products} value={c.products} onChange={(v) => cond("products", v)} show={(x) => x} />
      {kind === "response" && <Picks label="Question type" options={cat.intents} value={c.intents} onChange={(v) => cond("intents", v)} />}
      <Picks label="Customer profile" options={cat.customer_profiles} value={c.customer_profiles} onChange={(v) => cond("customer_profiles", v)} show={(x) => x} />
      {kind === "lender" && (
        <>
          <Picks label="Property type" options={cat.property_types} value={c.property_types} onChange={(v) => cond("property_types", v)} show={(x) => x} />
          <div className="form-grid">
            <label>Locations (comma separated)<input type="text" value={c.locations.join(", ")} onChange={(e) => cond("locations", list(e.target.value))} /></label>
            {RANGES.map(([k, label]) => (
              <div className="ai-range" key={k}><span>{label}</span>
                <input type="number" min={0} aria-label={`${label} minimum`} placeholder="Min" value={c[`${k}_min`] ?? ""} onChange={(e) => cond(`${k}_min`, number(e.target.value))} />
                <input type="number" min={0} aria-label={`${label} maximum`} placeholder="Max" value={c[`${k}_max`] ?? ""} onChange={(e) => cond(`${k}_max`, number(e.target.value))} />
              </div>
            ))}
          </div>
          <h4 className="ai-sub">Preferred order inside each eligibility band</h4>
          <p className="hint">Lender types apply only to lenders whose type is confirmed in Admin &gt; Institutions. Lenders not listed come last in their band.</p>
          <Order options={cat.lender_types} value={spec.lender_types} onChange={(v) => set("lender_types", v)} />
          <label className="ai-wide">Named lenders first, in this order (comma separated)
            <input type="text" value={spec.lenders.join(", ")} onChange={(e) => set("lenders", list(e.target.value))} /></label>
        </>
      )}
      {kind === "response" && (
        <>
          <h4 className="ai-sub">What the answer should do</h4>
          <label className="ai-wide">Instructions (presentation only)
            <textarea rows={5} maxLength={4000} value={spec.instructions} onChange={(e) => set("instructions", e.target.value)} /></label>
          <label className="ai-wide">Required sections, one per line
            <textarea rows={4} value={spec.required_sections.join("\n")} onChange={(e) => set("required_sections", e.target.value.split("\n").map((s) => s.trimStart()).filter(Boolean))} /></label>
          {cat.checklist_orders && (
            // the "what is still pending?" reply (question type: loan checklist); layout only, never the results
            <div className="form-grid">
              <label>Loan checklist: order
                <select value={spec.checklist_order || ""} onChange={(e) => set("checklist_order", e.target.value)}>
                  <option value="">App default (most lenders first)</option>
                  <option value="most_lenders">The detail most lenders need first</option>
                  <option value="checkpoint">By checkpoint number</option>
                </select></label>
              <label>Loan checklist: detail
                <select value={spec.checklist_detail || ""} onChange={(e) => set("checklist_detail", e.target.value)}>
                  <option value="">App default (full)</option>
                  <option value="full">Each item with its checkpoint and lenders</option>
                  <option value="compact">The questions only</option>
                </select></label>
            </div>
          )}
          <p className="hint">Answers the app writes itself are not affected: {cat.fixed_by_app.join(", ")}.</p>
        </>
      )}
      <label className="ai-wide">Note for the history<input type="text" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      {errors.length > 0 && <ul className="err" role="alert">{errors.map((e) => <li key={e}>{e}</li>)}</ul>}
      {checked && !errors.length && <p className="ai-ok" role="status">This rule is valid and conflicts with nothing live.</p>}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" disabled={busy}>Save draft</button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={check}>Check</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function History({ id }) {
  const [events, setEvents] = useState(null);
  useEffect(() => { api.aiRuleHistory(id).then((r) => setEvents(r.events)).catch(() => setEvents([])); }, [id]);
  if (!events) return <p className="hint">Loading…</p>;
  return (
    <ul className="ai-history">
      {events.map((e, i) => (
        <li key={i}><span>{day(e.at)}</span> <b>{words(e.action)}</b> {e.new_version ? `v${e.new_version}` : ""} by {e.by}
          {e.old_version ? ` (was v${e.old_version})` : ""}{e.detail ? `: ${e.detail}` : ""}</li>
      ))}
    </ul>
  );
}

function summary(kind, spec) {
  const c = spec.conditions;
  const when = Object.entries(c).filter(([, v]) => (Array.isArray(v) ? v.length : v != null))
    .map(([k, v]) => `${words(k)}: ${Array.isArray(v) ? v.map(words).join(", ") : v}`);
  const then = kind === "lender" ? [...spec.lenders, ...spec.lender_types].join(" → ") : (spec.instructions || spec.required_sections.join(", "));
  return { when: when.join("; ") || "Everything", then };
}

function Rule({ kind, cat, rule, onChange }) {
  const [editing, setEditing] = useState(false);
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const draft = rule.versions.find((v) => v.state === "draft");
  const live = rule.versions.find((v) => v.version === rule.live_version);
  const older = rule.versions.filter((v) => v.state === "retired");
  const s = summary(kind, (live || draft || rule.versions[0]).spec);

  async function act(fn) {
    setError("");
    setConfirm("");
    try { await fn(); onChange(); } catch (x) { setError(x.data?.errors?.join(" ") || x.message); }
  }
  const sure = (key, label, fn, cls = "btn-ghost") => (confirm === key
    ? <button className={`btn btn-sm ${cls}`} onClick={() => act(fn)}>Yes, {label.toLowerCase()}</button>
    : <button className="btn btn-ghost btn-sm" onClick={() => setConfirm(key)}>{label}</button>);

  if (editing) return <Editor kind={kind} cat={cat} rule={rule} onCancel={() => setEditing(false)} onDone={() => { setEditing(false); onChange(); }} />;
  return (
    <article className="ai-rule">
      <header>
        <h4>{rule.name}</h4>
        <span className={`ai-chip ${rule.status}`}>{words(rule.status)}{rule.live_version ? ` v${rule.live_version}` : ""}</span>
        {draft && rule.status !== "draft" && <span className="ai-chip draft">Draft v{draft.version}</span>}
      </header>
      <p className="ai-when"><b>When:</b> {s.when}</p>
      {s.then && <p className="ai-then"><b>{kind === "lender" ? "Order:" : "Answer:"}</b> {s.then}</p>}
      {error && <p className="err" role="alert">{error}</p>}
      <div className="row-gap">
        <button className="btn btn-ghost btn-sm" onClick={() => setEditing(true)}>{draft ? "Edit draft" : "New draft"}</button>
        {draft && sure("publish", `Publish v${draft.version}`, () => api.aiRulePublish(rule.id, draft.version, draft.revision), "btn-primary")}
        {draft && sure("discard", "Discard draft", () => api.aiRuleDiscardDraft(rule.id))}
        {rule.status === "published" && sure("off", "Deactivate", () => api.aiRuleDeactivate(rule.id))}
        <button className="btn btn-ghost btn-sm" aria-expanded={open} onClick={() => setOpen(!open)}>History</button>
      </div>
      {open && (
        <>
          {older.length > 0 && (
            <div className="row-gap ai-older">
              {older.map((v) => <span key={v.version}>{sure(`back${v.version}`, `Roll back to v${v.version}`, () => api.aiRuleRollback(rule.id, v.version))}</span>)}
            </div>
          )}
          <History key={rule.updated} id={rule.id} />
        </>
      )}
    </article>
  );
}

export default function AIRules({ kind }) {
  const [rules, setRules] = useState(null);
  const [cat, setCat] = useState(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api.aiRules(kind).then((r) => setRules(r.rules)).catch((x) => setError(x.message));
  }, [kind]);
  useEffect(() => { setRules(null); setAdding(false); load(); api.aiRuleCatalogue().then(setCat).catch((x) => setError(x.message)); }, [load]);

  async function seed() {
    try { await api.aiRuleSeed(); load(); } catch (x) { setError(x.message); }
  }
  if (error) return <p className="err" role="alert">{error}</p>;
  if (!rules || !cat) return <div className="skeleton" />;
  return (
    <div className="ai-page">
      <Stats />
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" onClick={() => setAdding(!adding)}><Icon name="plus" size={14} />New rule</button>
        {kind === "response" && <button className="btn btn-ghost btn-sm" onClick={seed}>Add today's layouts as drafts</button>}
      </div>
      {adding && <Editor kind={kind} cat={cat} onCancel={() => setAdding(false)} onDone={() => { setAdding(false); load(); }} />}
      {rules.length === 0 && !adding && <p className="hint">No rules yet. Answers and lender order follow the app's built-in behaviour.</p>}
      {rules.map((r) => <Rule key={r.id} kind={kind} cat={cat} rule={r} onChange={load} />)}
    </div>
  );
}
