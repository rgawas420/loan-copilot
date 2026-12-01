import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

// Admin console: AI Intelligence > Voice (VOICE_V2_PLAN.md stage 6). Settings over the .env defaults, the providers
// and their health, usage and cost from the ledger, and the voice audit. Backend: app/api/voice_admin.py,
// app/services/voice_admin.py.

const CHOICES = {
  voice_assistant: [["off", "Off: no microphone anywhere"], ["on", "On"]],
  voice_v2: [["off", "Off: voice as v1"], ["on", "On: voice screen, settings, history"]],
  voice_stt_provider: [["groq", "Groq Whisper"], ["sarvam", "Sarvam"]],
  voice_stt_fallback: [["", "None"], ["groq", "Groq Whisper"], ["sarvam", "Sarvam"]],
  voice_tts_provider: [["sarvam", "Sarvam (paid voice)"], ["browser", "Device voice only (no cost)"]],
};
const LABELS = {
  voice_assistant: "Voice", voice_v2: "Voice v2", voice_assistant_only: "Who gets voice",
  voice_stt_provider: "Speech to text", voice_stt_fallback: "Speech-to-text fallback", voice_tts_provider: "Voice output",
  voice_tts_speakers: "Voices offered (the first is the default)", voice_max_seconds: "Longest utterance (seconds)",
  voice_max_session_min: "Longest session (minutes, 0 = no limit)",
  voice_default_hands_free: "New partners start hands-free (else hold-to-talk)",
  voice_hands_free_allowed: "Allow hands-free (off: hold-to-talk only)",
};
const RANGES = [[24, "24 hours"], [24 * 7, "7 days"], [24 * 30, "30 days"]];
const n = (x) => (x == null ? "–" : Number(x).toLocaleString());
const usd = (x, d = 4) => (x == null ? "–" : `$${Number(x).toFixed(d)}`);
const mins = (s) => (s == null ? "–" : s < 90 ? `${Math.round(s)} s` : `${(s / 60).toFixed(1)} min`);
const ms = (x) => (x == null ? "–" : `${n(x)} ms`);
const when = (iso) => (iso ? new Date(iso).toLocaleString() : "–");
const shown = (k, v) => (typeof v === "boolean" ? (v ? "on" : "off") : v === "" ? (k === "voice_assistant_only" ? "everyone" : "none") : String(v));

function Stat({ label, value, hint }) {
  return <div className="stat" title={hint}><span>{label}</span><b>{value ?? "–"}</b></div>;
}

function Settings({ onSaved }) {
  const [data, setData] = useState(null);
  const [f, setF] = useState(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => api.voiceAdminSettings().then((d) => { setData(d); setF(d.settings); })
    .catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!f) return <section className="panel"><h2>General</h2>{msg && <p className="err" role="alert">{msg}</p>}</section>;
  const set = (k, bool) => (e) => setF((x) => ({ ...x, [k]: bool ? e.target.checked : e.target.value }));
  const changed = Object.keys(f).filter((k) => String(f[k]) !== String(data.settings[k]));
  const done = (r, text) => { setData(r); setF(r.settings); setMsg(text); onSaved?.(); };
  async function save(e) {
    e.preventDefault();
    setMsg("");
    try {
      const values = Object.fromEntries(changed.map((k) => [k, data.limits[k]?.min != null ? Number(f[k]) : f[k]]));
      done(await api.voiceAdminSaveSettings(values), "Saved. Voice uses these within a few seconds.");
    } catch (err) { setMsg(err.message); }
  }
  async function reset() {
    if (!window.confirm("Forget every voice value saved here and use the server's .env defaults again?")) return;
    try { done(await api.voiceAdminResetSettings(), "Back to the .env defaults."); } catch (err) { setMsg(err.message); }
  }
  const select = (k) => (
    <label key={k}>{LABELS[k]}
      <select value={f[k]} onChange={set(k)}>{CHOICES[k].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
      <small className="muted">Default {shown(k, data.defaults[k])}</small>
    </label>
  );
  const number = (k) => (
    <label key={k}>{LABELS[k]}
      <input type="number" required min={data.limits[k].min} max={data.limits[k].max} value={f[k]} onChange={set(k)} />
      <small className="muted">Default {data.defaults[k]} · {data.limits[k].min}–{data.limits[k].max}</small>
    </label>
  );
  const text = (k, placeholder) => (
    <label key={k}>{LABELS[k]}
      <input type="text" value={f[k]} placeholder={placeholder} onChange={set(k)} />
      <small className="muted">Default {shown(k, data.defaults[k])}</small>
    </label>
  );
  return (
    <form className="panel" onSubmit={save} aria-label="Voice settings">
      <h2>General</h2>
      <p className="hint">Defaults come from the server's .env (VOICE_*); values saved here replace them for every server process within 5 seconds. Every change is in the audit below.</p>
      {data.warnings.length > 0 && (
        <ul className="err" role="alert">{data.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
      )}
      <h3>Switches and rollout</h3>
      <div className="form-grid">
        {select("voice_assistant")}
        {select("voice_v2")}
        {text("voice_assistant_only", "empty = everyone; admins; or emails, comma-separated")}
      </div>
      <h3>Providers</h3>
      <div className="form-grid">
        {select("voice_stt_provider")}
        {select("voice_stt_fallback")}
        {select("voice_tts_provider")}
        {text("voice_tts_speakers", "priya,rahul")}
      </div>
      <h3>Sessions</h3>
      <div className="form-grid">
        {number("voice_max_seconds")}
        {number("voice_max_session_min")}
      </div>
      <div className="row-gap" style={{ flexWrap: "wrap" }}>
        {["voice_default_hands_free", "voice_hands_free_allowed"].map((k) => (
          <label key={k} className="check"><input type="checkbox" checked={!!f[k]} onChange={set(k, true)} />{LABELS[k]}</label>
        ))}
      </div>
      <p className="hint">The language follows each chat (and the partner's language setting); plan minutes are set per plan in Billing.</p>
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" type="submit" disabled={!changed.length}>Save settings</button>
        <button className="btn btn-ghost btn-sm" type="button" disabled={!changed.length} onClick={() => { setF(data.settings); setMsg(""); }}>Undo changes</button>
        <button className="btn btn-ghost btn-sm" type="button" onClick={reset}>Reset to defaults</button>
      </div>
      <p className="hint" role="status">{msg}</p>
    </form>
  );
}

function Providers({ hours, tick }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.voiceAdminProviders(hours).then((r) => setRows(r.providers)).catch((e) => setError(e.message)); }, [hours, tick]);
  return (
    <section className="panel" aria-label="Voice providers">
      <h2>Providers</h2>
      {error && <p className="err" role="alert">{error}</p>}
      {rows && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Provider</th><th>Used for</th><th>Key</th><th>Languages</th><th className="num">Calls</th>
              <th className="num">Errors</th><th className="num">Latency (median / 95%)</th><th>Last error</th></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.provider}>
                  <td><b>{p.name}</b><br /><small className="muted">{p.does}{p.model ? ` · ${p.model}` : ""}</small></td>
                  <td>{p.role}</td>
                  <td>{p.key ? "Set" : <span className="err">Not set</span>}</td>
                  <td>{p.languages.join(", ")}</td>
                  <td className="num">{n(p.health.calls)}</td>
                  <td className="num">{n(p.health.errors)}</td>
                  <td className="num">{ms(p.health.latency_p50_ms)} / {ms(p.health.latency_p95_ms)}</td>
                  <td>{p.health.last_error ? `${when(p.health.last_error.ts)}: ${p.health.last_error.detail}` : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Usage({ hours, tick }) {
  const [u, setU] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { setError(""); api.voiceAdminUsage(hours).then(setU).catch((e) => setError(e.message)); }, [hours, tick]);
  const s = u?.sessions;
  return (
    <section className="panel" aria-label="Voice usage">
      <h2>Usage</h2>
      {error && <p className="err" role="alert">{error}</p>}
      {u && (
        <>
          <div className="stats">
            <Stat label="Sessions (started / ended)" value={`${n(s.started)} / ${n(s.ended)}`} hint="From the voice audit (v2)" />
            <Stat label="Active users" value={n(u.active_users)} />
            <Stat label="Average / longest session" value={`${mins(s.average_seconds)} / ${mins(s.longest_seconds)}`} />
            <Stat label="Speech heard" value={mins(u.input_seconds)} hint="Audio sent to speech to text (ledger)" />
            <Stat label="Paid voice spoken" value={`${mins(u.output_seconds)} (${n(u.output_chars)} chars)`} hint="Device voice is free and not counted" />
            <Stat label="Calls (heard / spoken)" value={`${n(u.calls.speech_to_text)} / ${n(u.calls.text_to_speech)}`} />
            <Stat label="Provider error rate" value={u.error_rate == null ? "–" : `${(u.error_rate * 100).toFixed(1)}%`} />
            <Stat label="Refused (limits / microphone)" value={`${n(u.refusals.limits)} / ${n(u.refusals.permission)}`} />
            <Stat label="Cost (configured prices)" value={usd(u.cost_usd)} hint="Ledger rows at VOICE_* prices" />
          </div>
          {u.providers.length > 0 && (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Provider</th><th>Model</th><th className="num">Calls</th><th className="num">Units</th><th className="num">Cost</th></tr></thead>
                <tbody>
                  {u.providers.map((p) => (
                    <tr key={`${p.provider}/${p.model}/${p.unit}`}><td>{p.provider}</td><td>{p.model}</td><td className="num">{n(p.calls)}</td>
                      <td className="num">{n(p.units)} {p.unit === "audio_s" ? "s audio" : p.unit}</td><td className="num">{usd(p.cost_usd)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <h3>Voice minutes by plan</h3>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Plan</th><th className="num">Voice minutes a seat</th><th>Status</th></tr></thead>
              <tbody>
                {u.plans.map((p) => (
                  <tr key={p.name}><td>{p.name}</td><td className="num">{p.voice_minutes ? n(p.voice_minutes) : "No voice"}</td>
                    <td>{p.active ? "Active" : "Inactive"}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="hint">Change a plan's minutes in Billing &amp; usage.</p>
        </>
      )}
    </section>
  );
}

function Audit({ tick }) {
  const [kind, setKind] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.voiceAdminAudit(kind).then(setData).catch((e) => setError(e.message)); }, [kind, tick]);
  return (
    <section className="panel" aria-label="Voice audit">
      <div className="panel-head">
        <h2>Audit</h2>
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Event">
          <option value="">All events</option>
          {data && Object.entries(data.kinds).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </div>
      <p className="hint">No audio, no words: who, when, what kind, how long. Kept 90 days.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {data && (data.events.length ? (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>When</th><th>Event</th><th>Who</th><th>Provider</th><th className="num">Time</th><th>Detail</th></tr></thead>
            <tbody>
              {data.events.map((e) => (
                <tr key={e.id}><td>{when(e.ts)}</td><td>{e.label}</td>
                  <td>{e.user_name ? <>{e.user_name}<br /><small className="muted">{e.user_email}</small></> : "–"}</td>
                  <td>{e.provider || "–"}</td>
                  <td className="num">{e.seconds != null ? mins(e.seconds) : ms(e.ms)}</td><td>{e.detail || "–"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="hint">Nothing recorded yet.</p>)}
    </section>
  );
}

export default function VoiceAdmin() {
  const [hours, setHours] = useState(24);
  const [tick, setTick] = useState(0);
  const again = () => setTick((t) => t + 1);
  return (
    <>
      <Settings onSaved={again} />
      <div className="row-gap" style={{ margin: "4px 0 12px" }}>
        <select value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="Period">
          {RANGES.map(([h, l]) => <option key={h} value={h}>Last {l}</option>)}
        </select>
        <button className="btn btn-ghost btn-sm" onClick={again}>Refresh</button>
      </div>
      <Providers hours={hours} tick={tick} />
      <Usage hours={hours} tick={tick} />
      <Audit tick={tick} />
    </>
  );
}
