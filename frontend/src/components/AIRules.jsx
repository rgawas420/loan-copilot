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

function Picks({ label, options, value, onChange, show = words, help }) {
  const toggle = (o) => onChange(value.includes(o) ? value.filter((x) => x !== o) : [...value, o]);
  return (
    <fieldset className={`ai-picks${help ? " detailed" : ""}`}><legend>{label}</legend>
      {options.map((o) => (
        <label key={o}><input type="checkbox" checked={value.includes(o)} onChange={() => toggle(o)} />
          {help ? <span><span className="ai-pick-name">{show(o)}</span><small>{help(o)}</small></span> : show(o)}</label>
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


const LENGTH_WORDS = { short: "Short", normal: "Normal", detailed: "Detailed" };
const NO_BUILDER = { layout: "", sections: [], tone: "", hinglish: false, end_with: "" };

// The layout builder (stage 2): arrange one built-in layout's sections (include or hide, order, length) and choose the
// tone, a Hinglish-friendly style and the ending. The server turns the sections into the required sections.
function LayoutBuilder({ cat, spec, set }) {
  const b = spec.builder || NO_BUILDER;
  const intents = spec.conditions.intents;
  const layout = intents.length === 1 && cat.built_in_layouts?.[intents[0]] ? intents[0] : "";
  const known = layout ? cat.built_in_layouts[layout] : [];
  const keep = cat.protected_sections?.[layout] || [];
  const arranging = b.layout && b.layout === layout;
  const put = (patch) => set("builder", { ...b, ...patch });
  const included = arranging ? b.sections : [];
  const left = known.filter((n) => !included.some((s) => s.name === n));
  const rows = [...included.map((s) => ({ ...s, on: true })), ...left.map((n) => ({ name: n, length: "normal", on: false }))];
  const write = (rs) => put({ layout, sections: rs.filter((r) => r.on).map(({ name, length }) => ({ name, length })) });
  const move = (i, by) => { const rs = [...rows]; const [x] = rs.splice(i, 1); rs.splice(i + by, 0, x); write(rs); };
  const label = (x) => cat.labels?.intents?.[x]?.name || x;
  return (
    <fieldset className="ai-builder"><legend>Layout and tone</legend>
      {!layout && <p className="hint">To arrange sections, tick exactly one question type that has a built-in layout
        ({Object.keys(cat.built_in_layouts || {}).map(label).join(", ")}).</p>}
      {b.sections.length > 0 && !arranging && (
        <p className="ai-warn">The sections were arranged for "{label(b.layout)}", which is no longer the only question
          type ticked. Tick only it again, or <button type="button" className="btn btn-ghost btn-sm"
            onClick={() => put({ layout: "", sections: [] })}>clear the arrangement</button></p>
      )}
      {layout && !arranging && !b.sections.length && (
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => write(known.map((n) => ({ name: n, length: "normal", on: true })))}>
          Arrange the sections of "{label(layout)}"</button>
      )}
      {arranging && (
        <>
          <ol className="ai-sections">
            {rows.map((r, i) => (
              <li key={r.name} className={r.on ? "" : "off"}>
                <label className="ai-section-on"><input type="checkbox" checked={r.on} disabled={keep.includes(r.name)}
                  onChange={() => write(rows.map((x) => (x.name === r.name ? { ...x, on: !x.on } : x)))} />
                  <span>{r.name}{keep.includes(r.name) && <small> (always shown)</small>}</span></label>
                <select aria-label={`Length of ${r.name}`} value={r.length} disabled={!r.on}
                  onChange={(e) => write(rows.map((x) => (x.name === r.name ? { ...x, length: e.target.value } : x)))}>
                  {(cat.lengths || ["short", "normal", "detailed"]).map((l) => <option key={l} value={l}>{LENGTH_WORDS[l] || l}</option>)}
                </select>
                <button type="button" className="btn btn-ghost btn-sm" disabled={i === 0 || !r.on} onClick={() => move(i, -1)} aria-label={`Move ${r.name} up`}>Up</button>
                <button type="button" className="btn btn-ghost btn-sm" disabled={!r.on || !rows[i + 1]?.on} onClick={() => move(i, 1)} aria-label={`Move ${r.name} down`}>Down</button>
              </li>
            ))}
          </ol>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => put({ layout: "", sections: [] })}>Use the built-in order</button>
        </>
      )}
      <div className="form-grid">
        <label>Tone
          <select value={b.tone} onChange={(e) => put({ tone: e.target.value })}>
            <option value="">App default</option><option value="plain">Plain, simple words</option><option value="formal">Formal</option>
          </select></label>
        <label>Answer ends with
          <select value={b.end_with} onChange={(e) => put({ end_with: e.target.value })}>
            <option value="">App default</option><option value="next_step">The partner's next step</option>
            <option value="documents">Documents to collect, as a checklist</option>
          </select></label>
      </div>
      <label className="ai-check"><input type="checkbox" checked={b.hinglish} onChange={(e) => put({ hinglish: e.target.checked })} />
        Friendly for partners who mix Hindi and English (figures, lender names and headings stay as they are)</label>
    </fieldset>
  );
}


// Stage 3: what publishing would do (code only, free) and the layout the rule asks for, beside the form.
function Outcome({ o }) {
  if (!o) return null;
  return (
    <div className="ai-outcome">
      {o.warnings?.length > 0 && <ul className="ai-warn">{o.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      {o.summary?.length > 0 && <ul className="ai-summary">{o.summary.map((w) => <li key={w}>{w}</li>)}</ul>}
    </div>
  );
}

function Preview({ p }) {
  if (!p) return <aside className="ai-preview"><p className="hint">The preview appears as you fill in the rule.</p></aside>;
  return (
    <aside className="ai-preview" aria-label="Preview">
      <h4 className="ai-sub">Preview <small>(free, no AI)</small></h4>
      {p.example && <p className="hint">For a question like: <i>"{p.example}"</i></p>}
      {p.sections.length > 0 ? (
        <ol className="ai-preview-sections">
          {p.sections.map((s) => (
            <li key={s.name}>{s.name}{s.length !== "normal" && <span className={`ai-len ${s.length}`}>{s.length}</span>}</li>
          ))}
        </ol>
      ) : <p className="hint">No section order set: the answer keeps its usual sections.</p>}
      {p.built_in && p.sections.length > 0 && <p className="hint">The usual order for {p.question_type.toLowerCase()} answers.</p>}
      {p.prompt_text
        ? <details><summary>Text added to the AI's instructions</summary><pre className="ai-pre">{p.prompt_text}</pre></details>
        : <p className="hint">Nothing is added to the AI's instructions yet.</p>}
      <p className="hint">To see real answers, save the draft and try it in the <a href="#/admin/ai_playground">Playground</a>.</p>
    </aside>
  );
}

function PublishConfirm({ kind, rule, draft, onCancel, onDone }) {
  const [c, setC] = useState(null);
  const [engine, setEngine] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    api.aiRuleCheck({ kind, spec: draft.spec, rule_id: rule.id, name: rule.name }).then(setC).catch((x) => setError(x.message));
    api.aiRuleStats().then((s) => setEngine(s.engine)).catch(() => {});
  }, [kind, draft, rule]);
  async function go() {
    setBusy(true); setError("");
    try { await api.aiRulePublish(rule.id, draft.version, draft.revision); onDone(); }
    catch (x) { setError(x.data?.errors?.join(" ") || x.message); } finally { setBusy(false); }
  }
  return (
    <div className="ai-confirm" role="dialog" aria-label={`Publish ${rule.name} v${draft.version}`}>
      <h4 className="ai-sub">Publish "{rule.name}" v{draft.version}?</h4>
      {!c && !error && <div className="skeleton" />}
      {c?.applies_to && <p className="ai-applies"><b>{c.applies_to}</b></p>}
      <Outcome o={c?.outcome} />
      {c?.warnings?.length > 0 && <ul className="ai-warn">{c.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      <p className={engine === "on" ? "ai-live" : "hint"}>{engine === "on"
        ? "This goes live for all partners now: the AI engine is on."
        : "The AI engine is not on, so partners will not see it until it is."}</p>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" disabled={busy || !c?.ok} onClick={go}>Publish v{draft.version}</button>
        <button className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}


// Stage 5: how the rule's answers did, against answers to the same kind of question that no rule shaped.
const pct = (x) => (x == null ? "–" : `${Math.round(x * 100)}%`);
function QualityLine({ kind, q }) {
  if (!q) return null;
  const r = q.rule, b = q.baseline, s = q.shadow;
  if (!r.answers && !s.answers) {
    return <p className="hint ai-quality">No answers shaped yet in the last {q.days} days (of {q.of} answers kept).</p>;
  }
  return (
    <div className="ai-quality">
      {r.answers > 0 && (
        <p><b>{r.answers}</b> answers in {q.days} days
          {r.up + r.down > 0 && <> · thumbs up <b>{pct(r.thumbs_up_share)}</b> of {r.up + r.down} rated
            {kind === "response" && b.up + b.down > 0 && <span className="ai-base"> (without a rule {pct(b.thumbs_up_share)})</span>}</>}
          {kind === "response" && r.layout_checked > 0 && <> · followed its sections <b>{pct(r.layout_followed_share)}</b>
            {r.layout_rewrites > 0 && <> ({r.layout_rewrites} rewritten)</>}</>}
          {kind === "response" && r.avg_words && <> · about <b>{r.avg_words}</b> words
            {b.avg_words && <span className="ai-base"> (without {b.avg_words})</span>}</>}
          {r.insufficient_share > 0 && <> · insufficient evidence {pct(r.insufficient_share)}</>}
        </p>
      )}
      {r.often_missing?.length > 0 && <p className="hint">Often left out: {r.often_missing.join(", ")}</p>}
      {s.answers > 0 && <p className="hint">In shadow: would have shaped {s.answers} answers
        {s.layout_checked > 0 && <>; the live answers already followed its sections {pct(s.layout_followed_share)} of the time</>}.</p>}
    </div>
  );
}

function Templates({ onPick, onBlank }) {
  const [list, setList] = useState(null);
  useEffect(() => { api.aiRuleTemplates().then((r) => setList(r.templates)).catch(() => setList([])); }, []);
  if (!list) return <div className="skeleton" />;
  return (
    <section className="ai-templates" aria-label="Start from">
      <h4 className="ai-sub">Start from</h4>
      <div className="ai-template-grid">
        {list.map((t) => (
          <button type="button" key={t.id} className="ai-template" onClick={() => onPick(t)}>
            <b>{t.name}</b><span>{t.does}</span></button>
        ))}
        <button type="button" className="ai-template blank" onClick={onBlank}><b>Blank rule</b><span>Write it yourself.</span></button>
      </div>
    </section>
  );
}

function Editor({ kind, cat, rule, onDone, onCancel, initial }) {
  const draft = rule?.versions.find((v) => v.state === "draft");
  const liveVersion = rule?.versions.find((v) => v.version === rule.live_version);
  const [name, setName] = useState(rule?.name || initial?.name || "");
  const [spec, setSpec] = useState(structuredClone((draft || liveVersion)?.spec || initial?.spec || EMPTY[kind]));
  const [note, setNote] = useState(draft?.note || "");
  const [errors, setErrors] = useState([]);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [live, setLive] = useState(null);           // the free Check, run as the admin types: sentence and warnings
  useEffect(() => {
    const t = setTimeout(() => {
      api.aiRuleCheck({ kind, spec, rule_id: rule?.id, name }).then(setLive).catch(() => setLive(null));
    }, 500);
    return () => clearTimeout(t);
  }, [kind, spec, name, rule?.id]);
  const chatHelp = (x) => cat.labels?.chat_types?.[x]?.help || "";
  const chatName = (x) => cat.labels?.chat_types?.[x]?.name || words(x);
  const intentHelp = (x) => { const e = cat.labels?.intents?.[x]?.example; return e ? `e.g. "${e}"` : ""; };
  const intentName = (x) => cat.labels?.intents?.[x]?.name || words(x);
  const set = (k, v) => { setSpec((s) => ({ ...s, [k]: v })); setChecked(false); };
  const cond = (k, v) => { setSpec((s) => ({ ...s, conditions: { ...s.conditions, [k]: v } })); setChecked(false); };
  const c = spec.conditions;

  async function check() {
    setBusy(true);
    try { const r = await api.aiRuleCheck({ kind, spec, rule_id: rule?.id, name }); setErrors(r.errors || []); setChecked(r.ok); }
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
    <div className={`ai-edit-wrap ${kind}`}>
    <form className="inline-form ai-editor" onSubmit={save}>
      <label className="ai-wide">Rule name<input type="text" required minLength={3} maxLength={120} value={name}
        placeholder={kind === "lender" ? "e.g. Public banks first for salaried Home Loan" : "e.g. Home Loan cases: eligibility first"}
        onChange={(e) => setName(e.target.value)} /></label>
      <h4 className="ai-sub">Applies when</h4>
      <p className="hint">Tick only what the rule is for. A group left empty matches everything. When two rules match, the one with more conditions wins.</p>
      {kind === "response" && <Picks label="Chat type" options={cat.chat_types} value={c.chat_types} onChange={(v) => cond("chat_types", v)} show={chatName} help={chatHelp} />}
      <Picks label="Loan product" options={cat.products} value={c.products} onChange={(v) => cond("products", v)} show={(x) => x} />
      {kind === "response" && <Picks label="Question type" options={cat.intents} value={c.intents} onChange={(v) => cond("intents", v)} show={intentName} help={intentHelp} />}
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
          <LayoutBuilder cat={cat} spec={spec} set={set} />
          {!spec.builder?.sections?.length && (
            <label className="ai-wide">Required sections, one per line (or arrange them above)
              <textarea rows={4} value={spec.required_sections.join("\n")} onChange={(e) => set("required_sections", e.target.value.split("\n").map((s) => s.trimStart()).filter(Boolean))} /></label>
          )}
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
      <details className="ai-advanced">
        <summary>Advanced: priority and dates</summary>
        <div className="form-grid">
          <label>Priority (higher wins a tie)<input type="number" min={0} max={cat.max_priority} value={spec.priority} onChange={(e) => set("priority", Number(e.target.value))} /></label>
          <label>Effective from<input type="date" value={spec.effective_from || ""} onChange={(e) => set("effective_from", e.target.value || null)} /></label>
          <label>Effective until<input type="date" value={spec.effective_until || ""} onChange={(e) => set("effective_until", e.target.value || null)} /></label>
        </div>
      </details>
      <label className="ai-wide">Note for the history<input type="text" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      {live?.applies_to && <p className="ai-applies" role="status"><b>{live.applies_to}</b></p>}
      {live?.warnings?.length > 0 && <ul className="ai-warn">{live.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      <Outcome o={live?.outcome} />
      {errors.length > 0 && <ul className="err" role="alert">{errors.map((e) => <li key={e}>{e}</li>)}</ul>}
      {checked && !errors.length && <p className="ai-ok" role="status">This rule is valid and conflicts with nothing live.</p>}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" disabled={busy}>Save draft</button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={check}>Check</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
    </form>
    {kind === "response" && <Preview p={live?.preview} />}
    </div>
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

function Rule({ kind, cat, rule, onChange, quality }) {
  const [editing, setEditing] = useState(false);
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState("");
  const [publishing, setPublishing] = useState(false);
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
        {rule.shadow_until && <span className="ai-chip shadow">In shadow until {rule.shadow_until}</span>}
      </header>
      <p className="ai-when">{rule.applies_to || <><b>When:</b> {s.when}</>}</p>
      {s.then && <p className="ai-then"><b>{kind === "lender" ? "Order:" : "Answer:"}</b> {s.then}</p>}
      {rule.warnings?.length > 0 && <ul className="ai-warn">{rule.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      <QualityLine kind={kind} q={quality} />
      {error && <p className="err" role="alert">{error}</p>}
      <div className="row-gap">
        <button className="btn btn-ghost btn-sm" onClick={() => setEditing(true)}>{draft ? "Edit draft" : "New draft"}</button>
        {draft && !publishing && <button className="btn btn-primary btn-sm" onClick={() => setPublishing(true)}>Publish v{draft.version}</button>}
        {draft && sure("discard", "Discard draft", () => api.aiRuleDiscardDraft(rule.id))}
        {kind === "response" && draft && rule.shadow_until &&
          <button className="btn btn-ghost btn-sm" onClick={() => act(() => api.aiRuleShadowStop(rule.id))}>Stop shadow</button>}
        {kind === "response" && draft && !rule.shadow_until && cat.response_rules_v2 &&
          <button className="btn btn-ghost btn-sm" title="Records which answers it would have shaped; partners see nothing of it"
            onClick={() => act(() => api.aiRuleShadow(rule.id, 7))}>Run in shadow (7 days)</button>}
        {rule.status === "published" && sure("off", "Deactivate", () => api.aiRuleDeactivate(rule.id))}
        <button className="btn btn-ghost btn-sm" aria-expanded={open} onClick={() => setOpen(!open)}>History</button>
      </div>
      {publishing && draft && <PublishConfirm kind={kind} rule={rule} draft={draft} onCancel={() => setPublishing(false)}
                                              onDone={() => { setPublishing(false); onChange(); }} />}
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
  const [start, setStart] = useState(null);         // the template a new rule starts from (null: choosing)
  const [quality, setQuality] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api.aiRules(kind).then((r) => setRules(r.rules)).catch((x) => setError(x.message));
    api.aiRuleQuality(kind).then(setQuality).catch(() => setQuality(null));   // the panel is a bonus: never blocks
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
      {kind === "lender" && (
        <p className="ai-explain">Lender preferences only change the <b>order</b> of lenders inside each eligibility band
          (Eligible, Conditional, Not verified, Not eligible). They never hide a lender or change who is eligible.
          Lender policy (minimum CIBIL, insurance, LTV …) belongs in <a href="#/admin/data">Data quality › Policy facts</a>.</p>
      )}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" onClick={() => { setAdding(!adding); setStart(null); }}><Icon name="plus" size={14} />New rule</button>
        {kind === "response" && <button className="btn btn-ghost btn-sm" onClick={seed}>Add today's layouts as drafts</button>}
      </div>
      {adding && kind === "response" && !start && (
        <Templates onPick={(t) => setStart({ name: t.name, spec: t.spec })} onBlank={() => setStart({})} />
      )}
      {adding && (kind !== "response" || start) && (
        <Editor key={start?.name || "blank"} kind={kind} cat={cat} initial={start}
          onCancel={() => { setAdding(false); setStart(null); }} onDone={() => { setAdding(false); setStart(null); load(); }} />
      )}
      {rules.length === 0 && !adding && (
        <p className="hint">No rules yet: {kind === "response"
          ? <>answers use the app's built-in layouts. Start with <b>Add today's layouts as drafts</b> and edit one, or
              press <b>New rule</b>. Try a draft in the <a href="#/admin/ai_playground">Playground</a> before you publish it.</>
          : <>lenders keep the app's order inside each band. Press <b>New rule</b> to put some lenders or lender types first.</>}</p>
      )}
      {rules.map((r) => <Rule key={r.id} kind={kind} cat={cat} rule={r} onChange={load}
                              quality={quality?.rules?.[r.id] && { ...quality.rules[r.id], days: quality.days }} />)}
    </div>
  );
}
