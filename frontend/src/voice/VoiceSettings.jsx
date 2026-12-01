// Voice settings (VOICE_V2 stage 2), opened from the voice screen. Every change applies to this conversation at once
// and is saved: the account's settings on the server (they follow the partner to another device), this device's
// microphone / speaker / device voice in this browser. Only choices that work here are shown: the paid voices the
// server offers (else this device's own voices), a speaker choice only where the browser supports one, a language
// choice only when the account has languages.
import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { t as tr } from "../i18n.js";
import { canChooseSpeaker, deviceVoices, listDevices } from "./devices.js";

const IDLE = [[0, "Never"], [30, "After 30 seconds"], [60, "After 1 minute"], [120, "After 2 minutes"],
              [300, "After 5 minutes"], [600, "After 10 minutes"], [900, "After 15 minutes"]];
const SWITCHES = [
  ["autoplay", "Say answers aloud", "Off: answers are shown and kept in the transcript only."],
  ["transcript", "Show the transcript", ""],
  ["hands_free", "Hands-free", "Off: hold the button to talk (for noisy rooms)."],
  ["interrupt", "Let me interrupt 9paisa", "Talking over an answer stops it."],
  ["auto_listen", "Listen again after each answer", "Off: voice pauses after each answer until you tap Resume."],
];

export default function VoiceSettings({ voice, onClose }) {
  const { prefs, config } = voice;
  const [msg, setMsg] = useState("");
  const [devices, setDevices] = useState({ mics: [], speakers: [] });
  const [voices, setVoices] = useState(() => deviceVoices(voice.lang));
  const [lang, setLang] = useState(null);             // /api/language: {available, preference, options}
  const [draft, setDraft] = useState({ rate: prefs?.rate ?? 1, volume: prefs?.volume ?? 1 });
  const timer = useRef(0);
  const close = useRef(null);

  useEffect(() => { close.current?.focus(); }, []);
  useEffect(() => { listDevices().then(setDevices); }, []);
  useEffect(() => {
    const synth = window.speechSynthesis;
    const update = () => setVoices(deviceVoices(voice.lang));
    synth?.addEventListener?.("voiceschanged", update);
    return () => synth?.removeEventListener?.("voiceschanged", update);
  }, [voice.lang]);
  useEffect(() => { api.language().then((r) => setLang(r?.available ? r : null)).catch(() => setLang(null)); }, []);
  useEffect(() => () => clearTimeout(timer.current), []);

  if (!prefs) return null;
  const save = async (values) => { setMsg(""); const err = await voice.savePrefs(values); if (err) setMsg(err); };
  const slide = (k) => (e) => {                        // sliders: shown at once, saved when they stop moving
    const v = Number(e.target.value);
    setDraft((d) => ({ ...d, [k]: v }));
    clearTimeout(timer.current);
    timer.current = setTimeout(() => save({ [k]: v }), 350);
  };
  const premium = !!config?.premium_voice && (config?.speakers || []).length > 0;
  const chooseLang = async (e) => {
    const v = e.target.value;
    setMsg("");
    try { const r = await api.setLanguage(v); setLang((l) => ({ ...l, preference: r.preference })); }
    catch (err) { setMsg(err.message); }
  };

  return (
    <div className="voice-settings" role="dialog" aria-modal="true" aria-label={tr("Voice settings")}
         onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } }}>
      <div className="vs-head">
        <h2>{tr("Voice settings")}</h2>
        <button ref={close} type="button" className="voice-link" onClick={onClose}>{tr("Done")}</button>
      </div>

      <section>
        <h3>{tr("Voice")}</h3>
        <div className="vs-row">
          {premium ? (
            <label>{tr("Voice")}
              <select value={prefs.speaker || config.default_speaker || ""} onChange={(e) => save({ speaker: e.target.value })}>
                {config.speakers.map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}
              </select>
            </label>
          ) : (
            <label>{tr("This device's voice")}
              <select value={voice.device.deviceVoice || ""} onChange={(e) => voice.chooseDevice({ deviceVoice: e.target.value || null })}>
                <option value="">{tr("Automatic")}</option>
                {voices.map((v) => <option key={v.name} value={v.name}>{v.name} ({v.lang})</option>)}
              </select>
            </label>
          )}
          <button type="button" className="voice-ctl" onClick={voice.preview} disabled={voice.state === "paused"}>{tr("Preview")}</button>
        </div>
        <label>{tr("Speed")} <output>{draft.rate.toFixed(2)}×</output>
          <input type="range" min={0.7} max={1.5} step={0.05} value={draft.rate} onChange={slide("rate")} aria-label={tr("Speed")} />
        </label>
        <label>{tr("Volume")} <output>{Math.round(draft.volume * 100)}%</output>
          <input type="range" min={0} max={1} step={0.05} value={draft.volume} onChange={slide("volume")} aria-label={tr("Volume")} />
        </label>
        {lang && (
          <label>{tr("Language")}
            <select value={lang.preference || "auto"} onChange={chooseLang}>
              {lang.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            <small className="muted">{tr("Automatic follows the language you speak or type.")}</small>
          </label>
        )}
      </section>

      <section>
        <h3>{tr("Conversation")}</h3>
        {SWITCHES.filter(([k]) => k !== "hands_free" || voice.handsFreeAllowed !== false).map(([k, label, hint]) => (
          <label key={k} className="vs-check">
            <input type="checkbox" checked={!!prefs[k]} onChange={(e) => save({ [k]: e.target.checked })} />
            <span>{tr(label)}{hint && <small className="muted">{tr(hint)}</small>}</span>
          </label>
        ))}
        <label>{tr("End voice when nothing is said")}
          <select value={prefs.idle_stop_s} onChange={(e) => save({ idle_stop_s: Number(e.target.value) })}>
            {IDLE.map(([s, l]) => <option key={s} value={s}>{tr(l)}</option>)}
          </select>
        </label>
      </section>

      <section>
        <h3>{tr("This device")}</h3>
        <label>{tr("Microphone")}
          <select value={voice.device.mic || ""} onChange={(e) => voice.chooseDevice({ mic: e.target.value || null })}>
            <option value="">{tr("Default")}</option>
            {devices.mics.filter((d) => d.id && d.id !== "default").map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
          </select>
        </label>
        {canChooseSpeaker() && devices.speakers.length > 0 && (
          <label>{tr("Speaker")}
            <select value={voice.device.sink || ""} onChange={(e) => voice.chooseDevice({ sink: e.target.value || null })}>
              <option value="">{tr("Default")}</option>
              {devices.speakers.filter((d) => d.id && d.id !== "default").map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
            </select>
          </label>
        )}
      </section>
      <p className="hint" role="status">{msg}</p>
    </div>
  );
}
