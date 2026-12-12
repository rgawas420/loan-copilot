import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

// Admin console: New Chat settings (over the .env defaults) and New Chat's token, cost and quality metrics.
// Backend: app/api/chat_admin.py, app/services/chat_settings.py.

const GROUPS = [
  {
    title: "Output (answer length)",
    note: "Shared with Document Chat answers. A plan's own output cap still applies to partners on that plan.",
    fields: [
      ["rag_max_tokens", "Answer output tokens (Groq / other providers)"],
      ["openai_max_output_tokens", "OpenAI output tokens (answer + hidden reasoning; every OpenAI call)"],
      ["rag_temperature", "Temperature (0 = same answer every time)"],
      ["rag_reasoning_effort", "Answer reasoning effort"],
      ["openai_reasoning_effort", "OpenAI reasoning effort (when the above is model default)"],
    ],
  },
  {
    title: "Input (what is sent with each question)",
    note: "More passages, history or attachment text means more input tokens per question.",
    fields: [
      ["rag_top_k", "Knowledge-base passages sent"],
      ["rag_candidates", "Candidates reranked before choosing them"],
      ["rag_min_relevance", "Lowest relevance a passage needs (0–1)"],
      ["chat_history_turns", "Earlier messages sent (0 = none)"],
      ["chat_history_chars", "Characters kept of each earlier message"],
      ["chat_attachment_chars", "Characters of one attached file sent"],
    ],
  },
];

const SWITCHES = [
  ["live_check", "Check each answer's claims against the sources (an extra AI call)"],
  ["rag_query_rewrite", "Rewrite follow-up questions before searching (an extra AI call)"],
  ["chat_followup_router", "Decide whether a message is a follow-up (an extra AI call)"],
];

const RANGES = [[24, "24 hours"], [24 * 7, "7 days"], [24 * 30, "30 days"]];
const n = (x) => (x == null ? "–" : Number(x).toLocaleString());
const sec = (s) => (s == null ? "–" : `${s} s`);
const usd = (x, d = 2) => (x == null ? "–" : `$${Number(x).toFixed(d)}`);
const show = (k, v) => (k === "rag_reasoning_effort" && !v ? "model default" : String(v));

function Stat({ label, value, hint }) {
  return <div className="stat" title={hint}><span>{label}</span><b>{value ?? "–"}</b></div>;
}

function Field({ k, label, value, data, onChange }) {
  const lim = data.limits[k] || {};
  return (
    <label>{label}
      {lim.choices ? (
        <select value={value ?? ""} onChange={onChange}>
          {lim.choices.map((c) => <option key={c} value={c}>{c || "Model default"}</option>)}
        </select>
      ) : (
        <input type="number" required min={lim.min} max={lim.max} step={lim.step} value={value} onChange={onChange} />
      )}
      <small className="muted">Default {show(k, data.defaults[k])}{lim.min != null ? ` · ${lim.min}–${lim.max}` : ""}</small>
    </label>
  );
}

function Settings() {
  const [data, setData] = useState(null);
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => api.chatAdminSettings().then((d) => { setData(d); setF(d.settings); }).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!f) return <section className="panel"><h2>Settings</h2>{msg && <p className="err" role="alert">{msg}</p>}</section>;
  const set = (k, bool) => (e) => setF((x) => ({ ...x, [k]: bool ? e.target.checked : e.target.value }));
  const changed = Object.keys(f).filter((k) => String(f[k]) !== String(data.settings[k]));
  async function save(e) {
    e.preventDefault();
    setMsg("");
    try {
      const values = Object.fromEntries(changed.map((k) => {
        const v = f[k], lim = data.limits[k] || {};
        return [k, typeof v === "boolean" || lim.choices ? v : Number(v)];
      }));
      const r = await api.chatAdminSaveSettings(values);
      setData(r); setF(r.settings);
      setMsg("Saved. New questions use these within a few seconds.");
    } catch (err) { setMsg(err.message); }
  }
  async function reset() {
    if (!window.confirm("Forget every value saved here and use the server's .env defaults again?")) return;
    setMsg("");
    try { const r = await api.chatAdminResetSettings(); setData(r); setF(r.settings); setMsg("Back to the .env defaults."); }
    catch (err) { setMsg(err.message); }
  }
  return (
    <form className="panel" onSubmit={save}>
      <h2>Settings</h2>
      <p className="hint">Defaults come from the server's .env (RAG_*, OPENAI_MAX_OUTPUT_TOKENS, CHAT_*); values saved here replace them for every server process within 5 seconds.</p>
      {GROUPS.map((g) => (
        <div key={g.title}>
          <h3>{g.title}</h3>
          <p className="hint">{g.note}</p>
          <div className="form-grid">
            {g.fields.map(([k, label]) => <Field key={k} k={k} label={label} value={f[k]} data={data} onChange={set(k)} />)}
          </div>
        </div>
      ))}
      <h3>Extra AI calls</h3>
      <div className="row-gap" style={{ flexWrap: "wrap" }}>
        {SWITCHES.map(([k, label]) => (
          <label key={k} className="check"><input type="checkbox" checked={!!f[k]} onChange={set(k, true)} />{label}</label>
        ))}
      </div>
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" type="submit" disabled={!changed.length}>Save settings</button>
        <button className="btn btn-ghost btn-sm" type="button" disabled={!changed.length} onClick={() => { setF(data.settings); setMsg(""); }}>Undo changes</button>
        <button className="btn btn-ghost btn-sm" type="button" onClick={reset}>Reset to defaults</button>
      </div>
      <p className="hint" role="status">{msg}</p>
    </form>
  );
}

function Metrics() {
  const [hours, setHours] = useState(24);
  const [m, setM] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => { setError(""); api.chatAdminMetrics(hours).then(setM).catch((e) => setError(e.message)); }, [hours]);
  useEffect(() => { load(); }, [load]);
  const r = m?.requests, t = m?.tokens, b = m?.input_breakdown, q = m?.quality;
  const inTotal = b ? Object.values(b).reduce((a, x) => a + (x || 0), 0) : 0;
  const share = (x) => (inTotal ? `${n(x)} (${Math.round((x / inTotal) * 100)}%)` : n(x));
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Metrics</h2>
        <select value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="Period">
          {RANGES.map(([h, l]) => <option key={h} value={h}>Last {l}</option>)}
        </select>
        <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {m && (
        <>
          <h3>Requests</h3>
          <div className="stats">
            <Stat label="Questions / lender matches" value={`${n(r.questions)} / ${n(r.lender_matches)}`} />
            <Stat label="Completed / failed" value={`${n(r.completed)} / ${n(r.failed)}`} />
            <Stat label="Stopped / refused" value={`${n(r.stopped)} / ${n(r.refused)}`} hint="Refused: over the plan's allowance or the spend cap" />
            <Stat label="Answered with own keys" value={n(r.own_key)} />
          </div>
          <h3>Tokens</h3>
          <div className="stats">
            <Stat label="Input tokens" value={n(t.input)} />
            <Stat label="Output tokens" value={n(t.output)} />
            <Stat label="Input per request (avg / 95%)" value={`${n(t.input_per_request)} / ${n(t.input_p95)}`} />
            <Stat label="Output per request (avg / 95%)" value={`${n(t.output_per_request)} / ${n(t.output_p95)}`} />
            <Stat label="Largest answer (in / out)" value={`${n(t.largest_answer_input)} / ${n(t.largest_answer_output)}`} hint="One answer-writing call" />
            <Stat label="AI calls per request" value={t.calls_per_request ?? "–"} />
            <Stat label="Cost per request (est.)" value={usd(t.cost_per_request, 4)} />
            <Stat label="Total cost (est.)" value={usd(t.cost)} />
          </div>
          <h3>Where the input tokens go</h3>
          <div className="stats">
            <Stat label="Instructions (system)" value={share(b.system)} />
            <Stat label="Knowledge-base passages" value={share(b.context)} />
            <Stat label="Conversation history" value={share(b.history)} />
            <Stat label="Question" value={share(b.question)} />
            <Stat label="Other (case, files…)" value={share(b.other)} />
          </div>
          <h3>Answer quality</h3>
          {q && q.logged ? (
            <div className="stats">
              <Stat label="Answers recorded" value={n(q.logged)} />
              <Stat label="Not found / flagged" value={`${n(q.not_found)} / ${n(q.flagged)}`} />
              <Stat label="Errors" value={n(q.errors)} />
              <Stat label="Rated 👍 / 👎" value={`${n(q.rated_up)} / ${n(q.rated_down)}`} />
              <Stat label="Regenerated or edited" value={n(q.regenerated)} />
              <Stat label="Answer time (median / 95%)" value={`${sec(q.seconds_p50)} / ${sec(q.seconds_p95)}`} />
            </div>
          ) : <p className="hint">From Answer quality monitoring; nothing recorded in this period.</p>}
          {m.purposes.length > 0 && (
            <>
              <h3>By step</h3>
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Step</th><th className="num">Calls</th><th className="num">Input</th><th className="num">Output</th></tr></thead>
                  <tbody>
                    {m.purposes.map((p) => (
                      <tr key={p.purpose}><td>{p.label}</td><td className="num">{n(p.calls)}</td><td className="num">{n(p.input)}</td><td className="num">{n(p.output)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          {m.models.length > 0 && (
            <>
              <h3>By model</h3>
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Provider</th><th>Model</th><th className="num">Calls</th><th className="num">Input</th><th className="num">Output</th><th className="num">Cost</th></tr></thead>
                  <tbody>
                    {m.models.map((x) => (
                      <tr key={`${x.provider}/${x.model}`}><td>{x.provider}</td><td>{x.model}</td><td className="num">{n(x.calls)}</td>
                        <td className="num">{n(x.input)}</td><td className="num">{n(x.output)}</td><td className="num">{usd(x.cost, 4)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}

function CustomerContacts() {
  const [settings, setSettings] = useState(null);
  const [draft, setDraft] = useState({});
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    api.customerContactSettings().then((result) => {
      if (current) setSettings(result);
    }).catch((err) => { if (current) setError(err.message); });
    return () => { current = false; };
  }, []);

  const changes = Object.fromEntries(Object.entries(draft).filter(([key, phone]) =>
    phone !== (settings?.numbers[key] || "")));
  async function save(event) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setMessage("");
    try {
      setSettings(await api.saveCustomerContactSettings(changes));
      setDraft({});
      setMessage("Contact numbers saved.");
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  const phoneField = (key, label) => (
    <label key={key}>{label}
      <input type="tel" autoComplete="off" maxLength={30} value={draft[key] ?? settings.numbers[key] ?? ""}
             onChange={(event) => {
               const value = event.target.value;
               setDraft((previous) => ({ ...previous, [key]: value }));
               setMessage("");
             }} />
    </label>
  );
  return (
    <section className="panel customer-contacts" aria-labelledby="customer-contacts-title">
      <h2 id="customer-contacts-title">General User contact numbers</h2>
      <p className="hint">Use numbers approved for sharing with General Users. Clear a field to hide its number.</p>
      {!settings && !error && <p className="hint" role="status">Loading contact numbers…</p>}
      {settings && (
        <form onSubmit={save}>
          <fieldset disabled={saving}>
            <div className="form-grid customer-contacts-care">
              {phoneField("customer_care", "Customer care number")}
            </div>
            <details className="customer-contacts-partners">
              <summary>
                <span>9paisa partner numbers by loan type</span>
                <Icon name="chevron" size={18} />
              </summary>
              <div className="form-grid customer-contact-fields">
                {settings.products.map((product) => phoneField(product, product))}
              </div>
            </details>
            <div className="customer-contacts-actions">
              <button className="btn btn-primary" type="submit" disabled={!Object.keys(changes).length}>
                {saving ? "Saving…" : "Save contact numbers"}
              </button>
              {message && <p className="hint" role="status">{message}</p>}
              {error && <p className="err" role="alert">{error}</p>}
            </div>
          </fieldset>
        </form>
      )}
      {!settings && error && <p className="err" role="alert">{error}</p>}
    </section>
  );
}

export default function NewChatAdmin() {
  return (<><CustomerContacts /><Settings /><Metrics /></>);
}
