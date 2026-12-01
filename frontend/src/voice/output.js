// What 9paisa says out loud: the paid voice (/api/voice/speak, MP3) when the server offers it, else the device's own
// voice (speechSynthesis: no cost, no voice minutes). Text arrives already made speakable by the server
// (app/rag/speech_text.py); here it is only cut into sentences so the first one starts quickly, the next one is
// fetched while the current one plays, and stop() silences everything at once (interruptions).
import { voiceSpeak } from "../api.js";

const CHUNK = 220;                  // characters per spoken piece (whole sentences)

/** A tenth of a second of silence as a WAV data URL (8 kHz, 8-bit mono), built here so it is always valid. */
const SILENCE = (() => {
  const n = 800, buf = new Uint8Array(44 + n), v = new DataView(buf.buffer);
  const str = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + n, true); str(8, "WAVE"); str(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 8000, true);
  v.setUint32(28, 8000, true); v.setUint16(32, 1, true); v.setUint16(34, 8, true); str(36, "data"); v.setUint32(40, n, true);
  buf.fill(128, 44);
  let bin = "";
  buf.forEach((b) => { bin += String.fromCharCode(b); });
  return `data:audio/wav;base64,${btoa(bin)}`;
})();

function pieces(text) {
  const out = [];
  let cur = "";
  for (const s of text.split(/(?<=[.!?])\s+/)) {
    if (cur && (cur + " " + s).length > CHUNK) { out.push(cur); cur = s; } else cur = cur ? `${cur} ${s}` : s;
  }
  if (cur.trim()) out.push(cur);
  return out;
}

/** The device voice for the language: Hindi text a hi-IN voice, Marathi an mr-IN voice; text in English letters
 *  (English, Hinglish, Marathi-English) an Indian-English voice. null when the device has none: for Marathi then
 *  captions only (MULTILINGUAL_AUDIT.md decision 6), never an English voice reading Devanagari. */
export function deviceVoice(lang = null) {
  const voices = window.speechSynthesis?.getVoices?.() || [];
  const by = (re) => voices.find((v) => re.test(v.lang) && /female|heera|veena|neerja|swara|kalpana|zira|samantha/i.test(v.name))
    || voices.find((v) => re.test(v.lang));
  if (lang === "hi") return by(/^hi[-_]?/i);
  if (lang === "mr") return by(/^mr[-_]?/i);
  return by(/^en[-_]IN/i) || by(/^en[-_]GB/i) || by(/^en/i) || null;
}

export class VoiceOutput {
  /** premium: the server's paid voice is on; speaker: the partner's choice. onSpeaking(bool): for the screen. */
  constructor({ premium = false, speaker = null, onSpeaking, lang = null } = {}) {
    Object.assign(this, { premium, speaker, onSpeaking, lang });
    this.audio = null; this.ctrl = null; this.run = 0; this.unlocked = false;
  }

  /** Browsers (iOS Safari above all) only let a page play sound from an element first played during a tap: called
   *  from the tap that starts voice; that same element then plays every spoken piece. */
  unlock() {
    if (this.unlocked) return;
    this.unlocked = true;
    try {
      this.el = new Audio();
      this.el.src = SILENCE;
      this.el.play().catch(() => {});
    } catch { this.el = null; }
    try { window.speechSynthesis?.speak(new SpeechSynthesisUtterance("")); } catch { /* no device voice */ }
  }

  /** The chat's language changed (MULTILINGUAL): the voice to use from now on. */
  setLang(lang) { this.lang = lang || null; }

  /** Speaker off (VOICE_V2): nothing is played, nothing is fetched; say() and cue() return at once. */
  setMuted(on) { this.muted = !!on; if (on) this.stop(); }

  /** VOICE_V2 settings: rate 0.7-1.5, volume 0-1, the paid voice (speaker), the device voice by name, and the
   *  output device (sinkId; only where the browser supports choosing one). Applied from the next piece said. */
  configure({ rate, volume, speaker, deviceVoiceName, sinkId } = {}) {
    if (rate != null) this.rate = rate;
    if (volume != null) this.volume = volume;
    if (speaker !== undefined && speaker) this.speaker = speaker;
    if (deviceVoiceName !== undefined) this.deviceVoiceName = deviceVoiceName || null;
    if (sinkId !== undefined && this.el?.setSinkId) this.el.setSinkId(sinkId || "").catch(() => {});
  }

  /** The device voice: the one chosen by name when the device still has it, else the language's. */
  pickDeviceVoice() {
    if (this.deviceVoiceName) {
      const v = (window.speechSynthesis?.getVoices?.() || []).find((x) => x.name === this.deviceVoiceName);
      if (v) return v;
    }
    return deviceVoice(this.lang);
  }

  /** Say the text; resolves when it has been said or stop() was called. */
  async say(text) {
    this.stop();
    const run = ++this.run;
    const parts = pieces((text || "").trim());
    if (!parts.length || this.muted) return;
    this.onSpeaking?.(true);
    try {
      let next = this.premium ? this.fetch(parts[0]) : null;
      for (let i = 0; i < parts.length && run === this.run; i += 1) {
        if (this.premium) {
          let blob = null;
          // "use_browser_voice" or any failure: the device's voice for the rest of the session (a stop is not a failure)
          try { blob = await next; } catch (err) { if (err?.name !== "AbortError") this.premium = false; }
          if (run !== this.run) return;
          next = this.premium && i + 1 < parts.length ? this.fetch(parts[i + 1]) : null;
          if (blob) { await this.play(blob, run); continue; }
        }
        await this.device(parts[i], run);
      }
    } finally {
      if (run === this.run) this.onSpeaking?.(false);
    }
  }

  /** A short phrase said while the partner waits ("One moment."). The paid voice's audio for each phrase is fetched
   *  once a session and replayed. Resolves when said or stopped; the caller keeps its own state. */
  async cue(text) {
    this.stop();
    const run = ++this.run;
    if (this.muted) return;
    this.cues = this.cues || new Map();
    if (this.premium) {
      try {
        if (!this.cues.has(text)) this.cues.set(text, await voiceSpeak(text, this.speaker, undefined, this.lang));
        if (run === this.run) await this.play(this.cues.get(text), run);
        return;
      } catch { /* the device's voice below */ }
    }
    if (run === this.run) await this.device(text, run);
  }

  fetch(text) {
    this.ctrl = this.ctrl && !this.ctrl.signal.aborted ? this.ctrl : new AbortController();
    return voiceSpeak(text, this.speaker, this.ctrl.signal, this.lang);
  }

  play(blob, run) {
    return new Promise((resolve) => {
      if (run !== this.run) { resolve(); return; }
      const url = URL.createObjectURL(blob);
      const a = this.el || new Audio();
      this.audio = a;
      const done = () => {
        a.onended = a.onerror = a.onpause = null;
        URL.revokeObjectURL(url);
        if (this.audio === a) this.audio = null;
        resolve();
      };
      a.onended = done; a.onerror = done; a.onpause = done;
      a.src = url;
      if (this.volume != null) a.volume = this.volume;
      if (this.rate != null) { a.playbackRate = this.rate; a.preservesPitch = true; }
      a.play().catch(done);
    });
  }

  device(text, run) {
    return new Promise((resolve) => {
      const synth = window.speechSynthesis;
      if (!synth || run !== this.run) { resolve(); return; }
      const v = this.pickDeviceVoice();
      if (!v && /[\u0900-\u097F]/.test(text)) {      // Devanagari and no voice for it: the captions carry it
        setTimeout(resolve, 1200 + text.length * 60);
        return;
      }
      const u = new SpeechSynthesisUtterance(text);
      if (v) { u.voice = v; u.lang = v.lang; } else u.lang = this.lang === "hi" ? "hi-IN" : "en-IN";
      u.rate = this.rate ?? 1.0;
      if (this.volume != null) u.volume = this.volume;
      // some browsers never report the end (or a headless one never speaks): resolve after the time it should take
      const safety = setTimeout(() => { done(); }, 2500 + text.length * 90);
      const done = () => { clearTimeout(safety); resolve(); };
      u.onend = done; u.onerror = done;
      this.cancelDevice = done;
      synth.speak(u);
    });
  }

  /** Silence now: the current sound, everything queued, and any audio still being fetched. */
  stop() {
    this.run += 1;
    this.ctrl?.abort(); this.ctrl = null;
    if (this.audio) { const a = this.audio; this.audio = null; a.pause(); }
    try { window.speechSynthesis?.cancel(); } catch { /* none */ }
    this.cancelDevice?.(); this.cancelDevice = null;
    this.onSpeaking?.(false);
  }

  /** End of the session (VOICE_V2 stage 3): silence, and let go of the player and the cached cue audio. Nothing is
   *  said after this: say() and cue() return at once. */
  close() {
    this.stop();
    this.closed = true; this.muted = true;
    if (this.el) { try { this.el.removeAttribute("src"); this.el.load(); } catch { /* already gone */ } this.el = null; }
    this.cues?.clear();
  }
}
