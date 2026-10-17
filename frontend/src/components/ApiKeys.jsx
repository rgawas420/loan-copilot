// Settings > AI provider keys: connect your own Groq / OpenAI / Anthropic / Gemini key, so your answers run on
// your provider account instead of your plan's tokens. A key is sent to the server once, when it is added and
// checked; the server never sends it back (only the provider, its last 4 characters, the dates and the status).
import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";
import { dateTime } from "./Usage.jsx";

const STATUS = { ok: "Working", invalid_key: "Key rejected", no_credit: "No credit", model_denied: "Model not allowed",
                 key_unreadable: "Enter again", key_missing: "Not in this session" };
const EMPTY = { provider: "", api_key: "", fast_model: "", answer_model: "", base_url: "", session_only: false };

function ModelSelect({ label, models, value, onChange }) {
  if (!models.length) return <label>{label}<input value={value} onChange={(e) => onChange(e.target.value)} placeholder="model id" /></label>;
  return (
    <label>{label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {models.map((m) => <option key={m} value={m}>{m}</option>)}
      </select>
    </label>
  );
}

function KeyRow({ k, provider, active, ownKeyMode, busy, onRun }) {
  const [fast, setFast] = useState(k.fast_model);
  const [answer, setAnswer] = useState(k.answer_model);
  const [confirm, setConfirm] = useState(false);
  const models = provider?.models || [];
  const changed = fast !== k.fast_model || answer !== k.answer_model;
  return (
    <tr>
      <td><b>{k.label}</b>{active && ownKeyMode && <span className="tag ok">In use</span>}
        <small className="block muted">••••{k.last4}{k.session_only ? " · this session only" : ""}</small></td>
      <td>
        <div className="form-grid">
          <ModelSelect label="Fast model" models={models} value={fast} onChange={setFast} />
          <ModelSelect label="Answer model" models={models} value={answer} onChange={setAnswer} />
        </div>
        {changed && <button className="btn btn-ghost btn-sm" disabled={busy}
                            onClick={() => onRun(() => api.byokModels(k.provider, fast, answer), "Models changed.")}>Save models</button>}
      </td>
      <td><span className={`tag ${k.status === "ok" ? "ok" : "off"}`}>{STATUS[k.status] || k.status}</span>
        {k.status_message && <small className="block muted">{k.status_message}</small>}</td>
      <td className="small nowrap">Added {dateTime(k.created)}<small className="block muted">
        {k.last_used ? `Last used ${dateTime(k.last_used)}` : "Not used yet"}</small></td>
      <td className="actions">
        <button className="link small" disabled={busy} onClick={() => onRun(() => api.byokTest(k.provider), null, true)}>Test</button>
        {!active && provider && <button className="link small" disabled={busy}
          onClick={() => onRun(() => api.byokPrefs({ mode: "user_key", active_provider: k.provider }), `Answers now run on your ${k.label} key.`)}>Use this key</button>}
        {confirm ? (
          <>
            <button className="link small danger-text" disabled={busy} onClick={() => onRun(() => api.byokRemove(k.provider), `${k.label} key removed.`)}>Remove now</button>
            <button className="link small" onClick={() => setConfirm(false)}>Keep</button>
          </>
        ) : <button className="link small" onClick={() => setConfirm(true)}>Remove</button>}
      </td>
    </tr>
  );
}

export default function ApiKeys({ sidebarOpen, onOpenSidebar }) {
  const [data, setData] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState({ text: "", error: false });

  const load = useCallback(async () => {
    try { setData(await api.byok()); } catch (e) { setMsg({ text: e.message, error: true }); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const providers = data?.providers || [];
  const chosen = providers.find((p) => p.name === form.provider) || providers[0];
  useEffect(() => {                             // the provider's default models when it is picked
    if (chosen && form.provider !== chosen.name) {
      setForm((f) => ({ ...f, provider: chosen.name, fast_model: chosen.models.includes(chosen.default_fast) ? chosen.default_fast : chosen.models[0] || "",
                         answer_model: chosen.models.includes(chosen.default_answer) ? chosen.default_answer : chosen.models[0] || "" }));
    }
  }, [chosen, form.provider]);

  async function run(fn, ok, showResult = false) {
    setBusy(true); setMsg({ text: "", error: false });
    try {
      const r = await fn();
      await load();
      if (showResult) setMsg({ text: r.message, error: !r.ok });
      else if (ok) setMsg({ text: ok, error: false });
    } catch (e) { setMsg({ text: e.message, error: true }); }
    finally { setBusy(false); }
  }

  async function add(e) {
    e.preventDefault();
    const body = { ...form, session_only: form.session_only || !data.can_store, base_url: chosen?.needs_base_url ? form.base_url : null };
    await run(async () => {
      const r = await api.byokAdd(body);
      setForm((f) => ({ ...f, api_key: "" }));          // never kept in the page after it is saved
      return r;
    }, `Key checked and saved. Choose "Use my key" below to answer on it.`);
  }

  const prefs = data?.prefs || { mode: "plan" };
  const ownKeyMode = prefs.mode === "user_key";
  const keys = data?.keys || [];
  return (
    <div className="chat-main admin-main">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label="Open sidebar" onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">AI provider keys</h1>
      </header>
      <div className="admin-scroll">
        <div className="admin-wrap">
          {msg.text && <p className={msg.error ? "err" : "ok-note"} role={msg.error ? "alert" : "status"}>{msg.text}</p>}
          {!data ? <p className="empty">Loading…</p> : !data.enabled || !data.plan_allows ? (
            <section className="panel"><p className="empty">{!data.enabled ? "Using your own API key is not available."
              : "Your plan does not include using your own API key."}</p></section>
          ) : (
            <>
              <section className="panel">
                <h2>Who pays for AI answers</h2>
                <nav className="seg small-seg" aria-label="Who pays for AI answers">
                  <button className={ownKeyMode ? "on" : ""} disabled={busy || !keys.length}
                          onClick={() => run(() => api.byokPrefs({ mode: "user_key", active_provider: prefs.active_provider || keys[0]?.provider }),
                            "Answers now run on your own key.")}>Use my key</button>
                  <button className={!ownKeyMode ? "on" : ""} disabled={busy}
                          onClick={() => run(() => api.byokPrefs({ mode: "plan" }), "Answers now use your Urban Money plan.")}>Use Urban Money plan</button>
                </nav>
                <p className="hint">{ownKeyMode
                  ? `Answers run on your ${keys.find((k) => k.provider === prefs.active_provider)?.label || ""} key and are billed by that provider. If it fails, you are asked before anything runs on your plan.`
                  : keys.length ? "Answers use your plan's tokens. Your saved keys are not used." : "Add a key below to answer on your own provider account."}</p>
                {keys.length > 1 && (
                  <label className="check">
                    <input type="checkbox" checked={!!prefs.own_failover} disabled={busy}
                           onChange={(e) => run(() => api.byokPrefs({ mode: prefs.mode, active_provider: prefs.active_provider, own_failover: e.target.checked }),
                             e.target.checked ? "Your other key answers when this one hits a limit or runs out of credit." : "Only the chosen key answers.")} />
                    When my key hits a limit or runs out of credit, use my other key (never the plan)
                  </label>
                )}
                <p className="hint"><Icon name="alert" size={14} /> {data.notice}</p>
              </section>

              {keys.length > 0 && (
                <section className="panel">
                  <h2>Your keys</h2>
                  <div className="table-wrap">
                    <table className="table">
                      <thead><tr><th>Provider</th><th>Models</th><th>Status</th><th>Dates</th><th /></tr></thead>
                      <tbody>{keys.map((k) => (
                        <KeyRow key={`${k.provider}:${k.fast_model}:${k.answer_model}`} k={k} provider={providers.find((p) => p.name === k.provider)}
                                active={prefs.active_provider === k.provider} ownKeyMode={ownKeyMode} busy={busy} onRun={run} />
                      ))}</tbody>
                    </table>
                  </div>
                  <p className="hint">Keys are stored encrypted and never shown again; only the last 4 characters are.</p>
                </section>
              )}

              <section className="panel">
                <h2>Add a key</h2>
                {!providers.length ? <p className="empty">No provider is available right now.</p> : (
                  <form onSubmit={add} autoComplete="off">
                    <div className="form-grid">
                      <label>Provider
                        <select value={form.provider} onChange={(e) => setForm((f) => ({ ...f, provider: e.target.value }))}>
                          {providers.map((p) => <option key={p.name} value={p.name}>{p.label}</option>)}
                        </select></label>
                      <label>API key
                        <input type="password" required minLength={8} value={form.api_key} autoComplete="off" spellCheck={false}
                               onChange={(e) => setForm((f) => ({ ...f, api_key: e.target.value }))} placeholder="Paste your key" /></label>
                      {chosen && <ModelSelect label="Fast model (rewrites, checks)" models={chosen.models} value={form.fast_model}
                                              onChange={(v) => setForm((f) => ({ ...f, fast_model: v }))} />}
                      {chosen && <ModelSelect label="Answer model" models={chosen.models} value={form.answer_model}
                                              onChange={(v) => setForm((f) => ({ ...f, answer_model: v }))} />}
                      {chosen?.needs_base_url && (
                        <label>Base URL (https){chosen.hosts?.length ? ` on ${chosen.hosts.join(", ")}` : ""}
                          <input type="url" required value={form.base_url} placeholder="https://openrouter.ai/api/v1"
                                 onChange={(e) => setForm((f) => ({ ...f, base_url: e.target.value }))} /></label>
                      )}
                    </div>
                    {chosen && !chosen.vision && <p className="hint">{chosen.label} keys do not read images: attached images are
                      read as your admin set up (OCR, or the app's image model).</p>}
                    <label className="check">
                      <input type="checkbox" checked={form.session_only || !data.can_store} disabled={!data.can_store}
                             onChange={(e) => setForm((f) => ({ ...f, session_only: e.target.checked }))} />
                      This session only (kept in the server's memory until you log out; never saved)
                    </label>
                    <div className="row-gap">
                      <button className="btn btn-primary btn-sm" type="submit" disabled={busy || !form.api_key}>
                        {busy ? "Checking the key…" : "Check and save"}</button>
                      <span className="muted small">A minimal request is sent to {chosen?.label} to check the key; it is
                        saved only if that works.</span>
                    </div>
                  </form>
                )}
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
