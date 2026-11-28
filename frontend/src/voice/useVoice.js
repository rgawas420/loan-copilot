// The voice loop for a chat (VOICE_ASSISTANT_PROMPT.md 3a-3c): listen -> text -> the chat's own actions -> the
// finished answer -> speech -> listen again. Voice never answers anything itself: what it sends is what typing or a
// tap would send (send, choose, confirm, find), and what it says is the chat's own message, made speakable by the
// server (/api/voice/speech).
//
// When to speak: only when the chat is no longer busy, i.e. after the answer's figure checks have finished and any
// "replace" has landed (VOICE_ASSISTANT_AUDIT.md 2a). Every new assistant message since the last thing said is
// spoken, so an answer to a typed question is spoken too while voice is on: voice and typing share one conversation.
//
// Read-back (decision 6, audit 3a): a spoken number is never stored unheard. An answer to the open question is read
// back ("I heard 25 lakh rupees. Correct?") and sent only after a yes; a message holding a figure (a case
// description, "what if CIBIL is 720") is read back whole first. The questionnaire's own checks run after that, and
// its "please check this answer" can be confirmed by voice too.
//
// Interrupting: when the partner starts talking, the voice stops at once and an answer still being written is
// stopped with the chat's own Stop. What they asked for is held and done as soon as the chat is free again.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { resultSpeechText } from "../components/ResultView.jsx";
import { VoiceInput, voiceSupported } from "./input.js";
import { VoiceOutput } from "./output.js";
import { MORE, NO, STOP, YES, phrase } from "./phrases.js";

let configCache = null;                    // one /api/voice/config per page load (null: not asked yet)

const FIND = /\b(find (suitable )?(banks?|lenders?)|(suitable )?(banks?|lenders?) (dikhao|batao|dhundo)|search (the )?(banks?|lenders?))\b/i;
// While an answer is written and its figures checked (5-11 s measured in stage 4), short spoken cues: at most two.
// Everything voice says itself is in the chat's language (phrases.js; MULTILINGUAL Stage 6).
const CUES = [[2000, "oneMoment"], [10000, "checking"]];
const SILENCE_S = 0.85;                    // input.js SILENCE_MS: the speech ended this long before the recording did
const debug = () => { try { return localStorage.getItem("voiceDebug") === "1"; } catch { return false; } };
const REFUSED = {                           // a refusal ends voice; the partner keeps typing
  voice_not_in_plan: true, voice_minutes_used: true, ai_budget_reached: true, quota_exceeded: true,
  seat_not_covered: true,
};

function optionsText(q, lang) {
  if (!q?.options?.length) return "";
  if (q.kind === "multi") return ` ${phrase("multi", lang)}`;
  if (q.options.length > 6) return ` ${phrase("pickOne", lang)}`;
  const o = q.option_labels?.length === q.options.length ? q.option_labels : q.options;   // the words shown
  const list = o.length > 1 ? `${o.slice(0, -1).join(", ")} ${phrase("or", lang)} ${o.at(-1)}` : o[0];
  return ` ${phrase("options", lang)} ${list}.`;
}

/** What a finished assistant message says, as text for /api/voice/speech (null: nothing to say). question: the
 *  open question now (its options are spoken with it). */
function spokenOf(m, question, lang) {
  if (m.role !== "assistant" || m.streaming) return null;
  if (m.kind === "answer") return m.stopped ? null : m.error || m.text || null;
  if (m.kind === "result") return resultSpeechText(m.result);
  if (m.kind === "question") return m.text ? m.text + (question?.key === m.key ? optionsText(question, lang) : "") : null;
  if (m.kind === "error" && m.confirm) return `${m.text} ${phrase("sayYes", lang)}`;
  if (m.kind === "note" || m.kind === "error") return m.text || null;
  return null;
}

/** The chat's own (useConversation): messages, busy, send(text, mode), stop(), choose(value) for the open question,
 *  confirmAnswer(value) for "please check this answer", find() and canFind for "Find suitable banks". question: the
 *  open question; loanType: the case's; mode: the composer's mode now; modes: those voice may be used in. */
export function useVoice({ convKey, langKey, messages, busy, send, stop, choose, confirmAnswer, find, canFind, question,
                           loanType, mode, modes, waiting }) {
  // langKey: the chat as /api/language knows it (New Chat: its id; Document Chat: "doc:<session id>")
  // waiting: why the chat cannot take a question yet (Document Chat: "still reading your document"); said once while
  // what the partner asked is held, and the question goes as soon as it can
  const [config, setConfig] = useState(configCache);
  const [on, setOn] = useState(false);
  const [state, setState] = useState("off");
  const [caption, setCaption] = useState("");          // what the partner said last
  const [saying, setSaying] = useState("");            // what is being said now (captions)
  const [error, setError] = useState("");
  const [handsFree, setHandsFree] = useState(true);
  const [left, setLeft] = useState(null);              // voice seconds left this period (null: no limit / unknown)
  // the full voice view: kept here, not in the bar, because the bar moves (an empty chat's centred composer goes
  // to the bottom on the first message) and would forget it
  const [full, setFull] = useState(false);
  useEffect(() => { if (!on) setFull(false); }, [on]);
  useEffect(() => { if (config?.left_seconds != null) setLeft(config.left_seconds); }, [config]);
  const level = useRef(0);

  const input = useRef(null), output = useRef(null);
  // pending: an action for when the chat is free; awaiting: a read-back waiting for yes / no
  const pending = useRef(null), awaiting = useRef(null), spokenUpTo = useRef(0), more = useRef(null), turn = useRef(0);
  const live = useRef({});
  live.current = { messages, busy, send, stop, choose, confirmAnswer, find, canFind, question, loanType, mode, on, state,
                   waiting };
  const waitSaid = useRef(false);
  useEffect(() => { if (!waiting) waitSaid.current = false; }, [waiting]);
  const timing = useRef(null);                         // this turn: end of speech, text, sent (performance.now())
  // the chat's language (MULTILINGUAL): asked again after each answer, since a message can change it
  const lang = useRef(null);
  useEffect(() => {
    if (!on || busy || !langKey || String(langKey).startsWith("draft:")) return;
    api.language(langKey).then((r) => {
      const conv = r?.available ? r.conversation?.language : null;
      const pref = r?.available && ["hi", "mr"].includes(r.preference) ? r.preference : null;
      lang.current = conv && conv !== "en" ? conv : (conv === "en" ? null : pref);
      output.current?.setLang(lang.current);
    }).catch(() => {});
  }, [on, busy, langKey, messages.length]);

  useEffect(() => {
    if (configCache !== null) return;
    if (!voiceSupported()) { configCache = { enabled: false }; setConfig(configCache); return; }
    api.voiceConfig().then((c) => { configCache = c; setConfig(c); })
      .catch(() => { configCache = { enabled: false }; setConfig(configCache); });
  }, []);

  const allowed = !!config?.enabled && (modes || []).includes(mode);

  const end = useCallback(() => {
    input.current?.stop(); input.current = null;
    output.current?.stop(); output.current = null;
    pending.current = null; awaiting.current = null; more.current = null; turn.current += 1;
    setOn(false); setState("off"); setSaying("");
  }, []);

  /** Say it; then listen (or wait for a yes / no when then === "confirming"). */
  const sayText = useCallback(async (text, then = "listening") => {
    const out = output.current;
    if (!out || !text) return;
    const t = ++turn.current;
    input.current?.setStrict(true);                    // leftover echo of our own voice is not an interruption
    setState("speaking"); setSaying(text);
    const tm = timing.current;
    if (tm?.sent && debug()) {                         // what the partner waited, step by step (no words logged)
      const now = performance.now();
      console.info("[voice] turn ms", { listen: Math.round(tm.text - tm.end), answer: Math.round(now - tm.sent),
                                         first_word_after_speech: Math.round(now - tm.end) });
    }
    timing.current = null;
    await out.say(text);
    if (t !== turn.current) return;                    // interrupted, or a newer turn took over
    input.current?.setStrict(false);
    setSaying("");
    setState(!live.current.on ? "off" : then);
  }, []);

  const speakFrom = useCallback(async (md, start) => {
    const t = turn.current;
    let part = null;
    for (let tries = 0; !part && tries < 2; tries += 1) {
      try { part = await api.voiceSpeech(md, start, 20, lang.current); } catch (err) {
        if (err.status !== 429 || tries) break;        // too many requests a minute: once more after a pause
        await new Promise((r) => { setTimeout(r, 2000); });
      }
    }
    if (t !== turn.current) return;                    // the partner started talking meanwhile
    if (!part) { await sayText(phrase("onScreen", lang.current)); return; }   // never silent: the answer itself is on screen
    more.current = part.more ? { md, next: part.next } : null;
    await sayText(part.text);
  }, [sayText]);

  /** The chat is free: do what the partner asked for, or speak what the chat has added since the last time. */
  const settle = useCallback(() => {
    const { messages: msgs, busy: b, on: isOn, question: q } = live.current;
    if (!isOn || b) return;
    if (pending.current) {
      const act = pending.current;
      pending.current = null;
      spokenUpTo.current = msgs.length;
      more.current = null;
      if (timing.current) timing.current.sent = performance.now();
      setState("thinking");
      act(live.current);
      return;
    }
    if (msgs.length <= spokenUpTo.current) return;
    const fresh = msgs.slice(spokenUpTo.current);
    spokenUpTo.current = msgs.length;
    const md = fresh.map((m) => spokenOf(m, q, lang.current)).filter(Boolean).join("\n\n");
    if (md) speakFrom(md, 0);
    else setState((st) => (st === "thinking" ? "listening" : st));   // e.g. a stopped answer while the partner talks
  }, [speakFrom]);

  /** Do it when the chat is free (now, or once a stopped answer has closed). */
  const queue = useCallback((act) => {
    pending.current = act;
    setState("thinking");
    const { busy: b, waiting: w } = live.current;
    if (b && w && !waitSaid.current) {                 // e.g. the document is still being read: say so, once
      waitSaid.current = true;
      sayText(w, "thinking");
    }
    settle();
  }, [settle, sayText]);

  useEffect(() => { if (on && !busy) settle(); }, [on, busy, messages, settle]);
  useEffect(() => { if (on && busy && state === "listening") setState("thinking"); }, [on, busy, state]);
  // Waiting for an answer: short cues, so silence is not mistaken for a dead line. The answer stops a cue (say()).
  useEffect(() => {
    if (!on || state !== "thinking") return undefined;
    const timers = CUES.map(([ms, key]) => setTimeout(async () => {
      if (live.current.state !== "thinking" || !output.current || live.current.waiting) return;
      const text = phrase(key, lang.current);
      const t = turn.current;                          // anything said after this (the answer) is a newer turn
      input.current?.setStrict(true);
      setSaying(text);                                 // captions show the cue too
      await output.current.cue(text);
      if (t === turn.current) { input.current?.setStrict(false); setSaying(""); }   // never undo the answer's caption
    }, ms));
    return () => timers.forEach(clearTimeout);
  }, [on, state]);
  // Another chat: voice ends. A new chat getting its saved id on its first message (New Chat: "draft:..." -> id;
  // Document Chat: none -> id) is the same chat.
  const lastKey = useRef(convKey);
  useEffect(() => {
    const prev = lastKey.current;
    lastKey.current = convKey;
    const unsaved = !prev || String(prev).startsWith("draft:");
    if (prev !== convKey && !(unsaved && convKey && !String(convKey).startsWith("draft:"))) end();
  }, [convKey, end]);
  useEffect(() => end, [end]);                         // leaving the chat screen
  useEffect(() => { if (on && !allowed) end(); }, [on, allowed, end]);

  const onSpeechStart = useCallback(() => {
    output.current?.stop();                            // the partner talks: silence at once
    turn.current += 1;
    input.current?.setStrict(false);
    setSaying("");
    if (live.current.busy) live.current.stop?.();      // an answer still being written is stopped
    setState("hearing");
  }, []);

  /** Yes to a read-back: do it. */
  const accept = useCallback(() => {
    const a = awaiting.current;
    awaiting.current = null;
    if (a) queue(a.act);
  }, [queue]);

  /** No to a read-back: ask again. */
  const reject = useCallback(async () => {
    awaiting.current = null;
    await sayText(phrase("again", lang.current));
  }, [sayText]);

  /** What the partner said, after the commands: read back what needs it, then act. */
  const handle = useCallback(async (text) => {
    const L = live.current;
    const q = L.mode === "answer" ? L.question : null;
    if (q) {
      if (q.kind === "multi") { await sayText(phrase("multi", lang.current)); return; }
      const r = await api.voiceReadback(text, q, L.loanType, lang.current);
      if (r.problem || r.value == null) { await sayText(r.say || phrase("script", lang.current)); return; }
      const act = ({ choose: ch }) => ch(r.value);     // the same as typing it or tapping its chip
      if (!r.confirm) { queue(act); return; }
      awaiting.current = { act };
      setCaption(r.value);
      await sayText(r.say, "confirming");
      return;
    }
    const m = L.mode;
    const r = await api.voiceReadback(text, { kind: "sentence" }, null, lang.current);
    const act = ({ send: s }) => s(r.value, m, [], { via: "voice" });
    if (!r.confirm) { queue(act); return; }
    awaiting.current = { act };
    await sayText(r.say, "confirming");
  }, [queue, sayText]);

  const onUtterance = useCallback(async (blob, seconds) => {
    const inp = input.current;
    inp?.pause();
    setState("transcribing");
    timing.current = { end: performance.now() - SILENCE_S * 1000 };
    try {
      const r = await api.voiceTranscribe(blob, seconds, lang.current);
      timing.current.text = performance.now();
      setLeft((l) => (l == null ? l : Math.max(0, l - (r.seconds || 0))));
      let text = (r.text || "").trim();
      if (r.warning === "script") {
        setCaption("");
        await sayText(phrase("script", lang.current), awaiting.current ? "confirming" : "listening");
        return;
      }
      if (!text) { setState(awaiting.current ? "confirming" : "listening"); return; }
      setCaption(text);
      if (STOP.test(text)) { output.current?.stop(); setState(awaiting.current ? "confirming" : "listening"); return; }
      if (MORE.test(text) && more.current) { const m = more.current; more.current = null; await speakFrom(m.md, m.next); return; }
      if (awaiting.current) {                          // the answer to "Correct?"
        if (YES.test(text)) { accept(); return; }
        const no = text.match(NO);
        awaiting.current = null;
        if (no) {
          text = text.slice(no[0].length).trim();      // "no, 45 lakh": the correction itself
          if (!text) { await sayText(phrase("again", lang.current)); return; }
        }
      } else if (YES.test(text)) {                     // "yes" to the questionnaire's "please check this answer"
        const last = live.current.messages.at(-1);
        if (last?.kind === "error" && last.confirm && live.current.question?.key === last.confirm.key) {
          const v = last.confirm.value;
          queue(({ confirmAnswer: c }) => c(v));
          return;
        }
      }
      if (FIND.test(text) && live.current.canFind) { queue(({ find: f }) => f()); return; }
      await handle(text);
    } catch (err) {
      if (REFUSED[err.code] || err.status === 404) { setError(err.message); end(); return; }
      setError(err.message || "Voice is not available right now. Type your message instead.");
      setState("listening");
    } finally {
      if (input.current === inp) inp?.resume();
    }
  }, [end, sayText, speakFrom, accept, queue, handle]);

  const start = useCallback(async () => {
    if (!allowed || on) return;
    setError("");
    if (config && config.in_plan === false) { setError("Voice is not included in your plan."); return; }
    const out = new VoiceOutput({ premium: !!config?.premium_voice, speaker: config?.default_speaker, lang: lang.current });
    out.unlock();                                      // inside the tap: sound may play later
    output.current = out;
    const inp = new VoiceInput({ onSpeechStart, onUtterance, maxSeconds: config?.max_seconds || 60, auto: handsFree,
                                 onLevel: (l) => { level.current = l; },
                                 onError: () => { setError("The microphone stopped."); end(); } });
    setState("starting");
    try {
      await inp.start();
    } catch (err) {
      output.current = null;
      setState("off");
      setError(err?.name === "NotAllowedError" ? "Allow the microphone to talk to 9paisa." :
               "No microphone was found. You can keep typing.");
      return;
    }
    input.current = inp;
    setOn(true);
    const L = live.current;                            // an open question is read out first
    const last = L.messages.at(-1);
    if (L.mode === "answer" && L.question && last?.kind === "question") {
      spokenUpTo.current = L.messages.length - 1;
      setState("thinking");
    } else {
      spokenUpTo.current = L.messages.length;          // only what comes next is spoken
      setState("listening");
    }
  }, [allowed, on, config, handsFree, onSpeechStart, onUtterance, end]);

  /** Stop speaking now (the Stop button, or a tap while it talks); voice keeps listening. */
  const silence = useCallback(() => {
    output.current?.stop(); turn.current += 1; input.current?.setStrict(false); setSaying("");
    setState(!live.current.on ? "off" : awaiting.current ? "confirming" : "listening");
  }, []);

  const hold = useCallback((down) => {
    if (!input.current) return;
    if (down) input.current.begin(); else input.current.end();      // begin() reports the start (interrupts)
  }, []);

  const setMode = useCallback((free) => { setHandsFree(free); input.current?.setAuto(free); }, []);

  return { available: allowed, config, on, state, caption, saying, error, level, handsFree, left, full, setFull,
           start, end, silence, hold, setHandsFree: setMode, clearError: () => setError(""),
           yes: () => { output.current?.stop(); turn.current += 1; accept(); },
           no: () => { output.current?.stop(); turn.current += 1; reject(); } };
}
