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
import { canGo } from "./states.js";
import { micHelp, micPermission, readDevice, saveDevice as storeDevice } from "./devices.js";
import { Ids, RETRY_MS, ackKey, networkFailed } from "./session.js";
// VOICE_V2 stage 3 (VOICE_V2_PLAN.md): response ids (session.js) drop whatever comes back for a turn that was talked
// over or ended; this guard applies with VOICE_V2 off too, since without it a question transcribed after End was sent
// on the next start. With VOICE_V2 on: an acknowledgement the moment a question goes to the answer engine; the
// network dropping ("reconnecting": the lost recording is sent again once back); a hidden tab pauses and its return
// resumes; an unplugged microphone falls back to the default one; a sign-in that ran out ends voice; End lets go of
// the microphone, the player and every listener.
// VOICE_V2 (VOICE_V2_PLAN.md stage 1): the full voice screen opens on start; the moves between states are checked
// against states.js (a move it does not allow is refused); pause / resume, microphone and speaker mute, replay of the
// last answer, a transcript of the session, an "interrupted" state when the partner talks over an answer, and an
// "error" state with Retry. With VOICE_V2 off, all of this is inert and voice behaves exactly as v1.
const TRANSCRIPT_KEEP = 60;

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
                           loanType, mode, modes, waiting, onHistory }) {
  // onHistory(conversationId, voice) (New Chat only; VOICE_V2 stage 5): a voice session in this chat ended and was
  // recorded; voice = the chat's voice summary for the history list
  // langKey: the chat as /api/language knows it (New Chat: its id; Document Chat: "doc:<session id>")
  // waiting: why the chat cannot take a question yet (Document Chat: "still reading your document"); said once while
  // what the partner asked is held, and the question goes as soon as it can
  const [config, setConfig] = useState(configCache);
  const [on, setOn] = useState(false);
  const [state, setRawState] = useState("off");
  const v2Ref = useRef(false);
  const v2 = !!config?.v2;
  v2Ref.current = v2;
  /** Every state change goes through here: checked against states.js (refused with VOICE_V2 on, logged with it off). */
  const setState = useCallback((next) => setRawState((prev) => {
    const to = typeof next === "function" ? next(prev) : next;
    if (to === prev || canGo(prev, to)) return to;
    if (debug()) console.warn("[voice] move not allowed:", prev, "->", to);
    return v2Ref.current ? prev : to;
  }), []);
  const [micOff, setMicOff] = useState(false);         // v2: the partner muted the microphone
  const micOffRef = useRef(false);
  const [speakerOff, setSpeakerOff] = useState(false); // v2: nothing is played; answers are on screen and in the transcript
  const pausedRef = useRef(false);
  const [transcript, setTranscript] = useState([]);    // v2: this session's turns, { who: "you" | "9paisa", text }
  const lastSaid = useRef("");                         // the last answer said, for Replay
  const [canReplay, setCanReplay] = useState(false);
  const [langCode, setLangCode] = useState(null);      // the chat's language now (null: English)
  const [ended, setEnded] = useState(null);            // v2: { turns, seconds } of the session just ended
  const startedAt = useRef(0);
  // stage 2: the account's settings (null with VOICE_V2 off: v1 as before) and this device's choices
  const [prefs, setPrefs] = useState(configCache?.prefs || null);
  const prefsRef = useRef(prefs);
  prefsRef.current = prefs;
  const [device, setDevice] = useState(readDevice);
  const deviceRef = useRef(device);
  deviceRef.current = device;
  const note = useCallback((who, text) => {
    if (text) setTranscript((t) => [...t, { who, text, at: Date.now() }].slice(-TRANSCRIPT_KEEP));
  }, []);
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
  useEffect(() => {                                    // the account's settings arrive with the config (VOICE_V2)
    if (!config?.prefs) return;
    setPrefs((p) => p || config.prefs);
    // stage 6: an admin can allow hold-to-talk only
    setHandsFree(config.prefs.hands_free !== false && config.hands_free_allowed !== false);
  }, [config]);
  const handsFreeAllowed = config?.hands_free_allowed !== false;
  const level = useRef(0);

  const input = useRef(null), output = useRef(null);
  // pending: an action for when the chat is free; awaiting: a read-back waiting for yes / no
  const pending = useRef(null), awaiting = useRef(null), spokenUpTo = useRef(0), more = useRef(null), turn = useRef(0);
  const live = useRef({});
  live.current = { messages, busy, send, stop, choose, confirmAnswer, find, canFind, question, loanType, mode, on, state,
                   waiting, handsFree };
  const waitSaid = useRef(false);
  useEffect(() => { if (!waiting) waitSaid.current = false; }, [waiting]);
  const timing = useRef(null);                         // this turn: end of speech, text, sent (performance.now())
  const pauseRef = useRef(null), finishRef = useRef(null);   // for callbacks defined before them
  // stage 3
  const ids = useRef(null);
  if (!ids.current) ids.current = new Ids();
  const starting = useRef(false);                      // start() is opening the microphone (a second tap waits)
  const ackAt = useRef(0);                             // when the last acknowledgement was said (no "One moment" after it)
  const offline = useRef(false);                       // reconnecting: nothing heard or said until the network is back
  const lost = useRef(null);                           // { blob, seconds, tries }: a recording the network lost
  const retryTimer = useRef(0);
  const hiddenPaused = useRef(false);                  // paused because the tab was hidden (resumed on return)
  const [notice, setNotice] = useState("");            // a passing note (the microphone changed)
  useEffect(() => {
    if (!notice) return undefined;
    const t = setTimeout(() => setNotice(""), 8000);
    return () => clearTimeout(t);
  }, [notice]);
  const reconnectRef = useRef(null), utterRef = useRef(null), micLostRef = useRef(null), resumeRef = useRef(null);
  // stage 5: the chat this session is in (its saved id once a new chat gets one) and the questions spoken in it
  const sessionConv = useRef(null), spoken = useRef(0);
  const sessionLive = useRef(false);                   // a session is open (its end is audited once)
  const where = useRef(onHistory ? "chat" : "doc");    // stage 6 audit: New Chat or Document Chat
  where.current = onHistory ? "chat" : "doc";
  const onHistoryRef = useRef(onHistory);
  onHistoryRef.current = onHistory;
  // the chat's language (MULTILINGUAL): asked again after each answer, since a message can change it
  const lang = useRef(null);
  useEffect(() => {
    if (!on || busy || !langKey || String(langKey).startsWith("draft:")) return;
    api.language(langKey).then((r) => {
      const conv = r?.available ? r.conversation?.language : null;
      const pref = r?.available && ["hi", "mr"].includes(r.preference) ? r.preference : null;
      lang.current = conv && conv !== "en" ? conv : (conv === "en" ? null : pref);
      setLangCode(lang.current);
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
    // stage 5: a session in which something was said is kept in the chat's voice history (once: cleared here)
    const cid = sessionConv.current, turns = spoken.current;
    if (v2Ref.current && sessionLive.current) {        // stage 6 audit: the session's length (no words)
      api.voiceEvent("session_end", Math.round((Date.now() - startedAt.current) / 100) / 10, where.current).catch(() => {});
    }
    sessionLive.current = false;
    sessionConv.current = null; spoken.current = 0;
    if (v2Ref.current && onHistoryRef.current && cid && !String(cid).startsWith("draft:") && turns > 0) {
      api.voiceRecordSession({ conversation_id: cid, seconds: Math.round((Date.now() - startedAt.current) / 100) / 10,
                               turns, language: lang.current || null, loan_type: live.current.loanType || null })
        .then((r) => onHistoryRef.current?.(cid, r.voice)).catch(() => {});
    }
    ids.current.newSession();                          // whatever is still on its way back is dropped
    input.current?.stop(); input.current = null;
    output.current?.close(); output.current = null;
    pending.current = null; awaiting.current = null; more.current = null; turn.current += 1;
    pausedRef.current = false; micOffRef.current = false;
    clearTimeout(retryTimer.current); offline.current = false; lost.current = null; hiddenPaused.current = false;
    setOn(false); setState("off"); setSaying(""); setMicOff(false); setSpeakerOff(false); setNotice("");
  }, [setState]);

  /** Say it; then listen (or wait for a yes / no when then === "confirming"). record: an answer (kept in the
   *  transcript and for Replay), not a replay of one. */
  const sayText = useCallback(async (text, then = "listening", record = true) => {
    const out = output.current;
    if (!out || !text || pausedRef.current || offline.current) return;
    const t = ++turn.current;
    if (record) { note("9paisa", text); lastSaid.current = text; setCanReplay(true); }
    input.current?.setStrict(true);                    // leftover echo of our own voice is not an interruption
    setState("speaking"); setSaying(text);
    const tm = timing.current;
    if (tm?.sent && debug()) {                         // what the partner waited, step by step (no words logged)
      const now = performance.now();
      console.info("[voice] turn ms", { listen: Math.round(tm.text - tm.end), answer: Math.round(now - tm.sent),
                                         first_word_after_speech: Math.round(now - tm.end) });
    }
    timing.current = null;
    const noBargeIn = prefsRef.current?.interrupt === false;   // stage 2: "talking over an answer" switched off
    if (noBargeIn) input.current?.pause();
    await out.say(text);
    if (noBargeIn && !micOffRef.current && !pausedRef.current) input.current?.resume();
    if (t !== turn.current) return;                    // interrupted, or a newer turn took over
    input.current?.setStrict(false);
    setSaying("");
    // stage 2: "listen again after an answer" switched off: pause until the partner taps Resume
    if (record && then === "listening" && live.current.on && prefsRef.current?.auto_listen === false) {
      pauseRef.current?.();
      return;
    }
    setState(!live.current.on ? "off" : then);
  }, []);

  const speakFrom = useCallback(async (md, start, summarise = false) => {
    const t = turn.current;
    const id = ids.current.now();
    let part = null;
    for (let tries = 0; !part && tries < 2; tries += 1) {
      try { part = await api.voiceSpeech(md, start, 20, lang.current, summarise); } catch (err) {
        if (err.status !== 429 || tries) break;        // too many requests a minute: once more after a pause
        await new Promise((r) => { setTimeout(r, 2000); });
      }
    }
    // the partner started talking meanwhile, or voice ended (and maybe started again): this answer is not said
    if (t !== turn.current || !ids.current.sameSession(id)) return;
    if (!part) { await sayText(phrase("onScreen", lang.current)); return; }   // never silent: the answer itself is on screen
    // v2 stage 4: after a spoken summary, "yes" or "more" says the whole answer from its start
    more.current = part.more ? { md, next: part.next, summary: !!part.summary } : null;
    await sayText(part.text);
  }, [sayText]);

  /** v2: say what is being done while the checked answer is prepared (a cue: not in the transcript, not replayed). */
  const acknowledge = useCallback(async (key) => {
    const out = output.current;
    const text = key && phrase(key, lang.current);
    if (!out || !text || pausedRef.current || offline.current) return;
    ackAt.current = performance.now();
    const t = turn.current;                            // the answer (a newer turn) stops it and keeps its own caption
    input.current?.setStrict(true);
    setSaying(text);
    await out.cue(text);
    if (t === turn.current) { input.current?.setStrict(false); setSaying(""); }
  }, []);

  /** The chat is free: do what the partner asked for, or speak what the chat has added since the last time. */
  const settle = useCallback(() => {
    const { messages: msgs, busy: b, on: isOn, question: q } = live.current;
    if (!isOn || b || pausedRef.current || offline.current) return;   // paused / offline: said on return
    if (pending.current) {
      const act = pending.current;
      pending.current = null;
      spokenUpTo.current = msgs.length;
      more.current = null;
      if (timing.current) timing.current.sent = performance.now();
      setState("thinking");
      act(live.current);
      if (v2Ref.current && act.ack) acknowledge(act.ack);
      return;
    }
    if (msgs.length <= spokenUpTo.current) return;
    const fresh = msgs.slice(spokenUpTo.current);
    spokenUpTo.current = msgs.length;
    const md = fresh.map((m) => spokenOf(m, q, lang.current)).filter(Boolean).join("\n\n");
    if (md) speakFrom(md, 0, v2Ref.current);
    else setState((st) => (st === "thinking" ? "listening" : st));   // e.g. a stopped answer while the partner talks
  }, [speakFrom, acknowledge]);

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
      if (live.current.state !== "thinking" || !output.current || live.current.waiting || offline.current) return;
      if (key === "oneMoment" && performance.now() - ackAt.current < 6000) return;   // v2: the acknowledgement said it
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
    else if (prev !== convKey && sessionConv.current) sessionConv.current = convKey;   // the new chat got its id
  }, [convKey, end]);
  useEffect(() => end, [end]);                         // leaving the chat screen
  useEffect(() => { if (on && !allowed) end(); }, [on, allowed, end]);

  const onSpeechStart = useCallback(() => {
    const was = live.current.state;
    output.current?.stop();                            // the partner talks: silence at once
    turn.current += 1;
    ids.current.newTurn();                             // what is still coming back for the last turn is stale
    input.current?.setStrict(false);
    setSaying("");
    if (live.current.busy) live.current.stop?.();      // an answer still being written is stopped
    // v2: talking over an answer (being said or still being written) shows as an interruption
    setState(v2Ref.current && (was === "speaking" || was === "thinking") ? "interrupted" : "hearing");
  }, [setState]);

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
  const handle = useCallback(async (text, id) => {
    const L = live.current;
    const q = L.mode === "answer" ? L.question : null;
    if (q) {
      if (q.kind === "multi") { await sayText(phrase("multi", lang.current)); return; }
      const r = await api.voiceReadback(text, q, L.loanType, lang.current);
      if (!ids.current.fresh(id)) return;              // talked over or ended meanwhile: not used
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
    if (!ids.current.fresh(id)) return;
    const act = ({ send: s }) => s(r.value, m, [], { via: "voice" });
    act.ack = ackKey({ mode: m, text: r.value });        // v2: said as soon as it is sent
    if (!r.confirm) { queue(act); return; }
    awaiting.current = { act };
    await sayText(r.say, "confirming");
  }, [queue, sayText]);

  const onUtterance = useCallback(async (blob, seconds, tries = 0) => {
    const inp = input.current;
    const id = ids.current.now();                      // this turn's ids: a result for an older one is dropped
    inp?.pause();
    setState("transcribing");
    if (!tries) timing.current = { end: performance.now() - SILENCE_S * 1000 };
    try {
      const r = await api.voiceTranscribe(blob, seconds, lang.current);
      if (!ids.current.fresh(id)) return;              // talked over, ended or started again meanwhile
      if (timing.current) timing.current.text = performance.now();
      setLeft((l) => (l == null ? l : Math.max(0, l - (r.seconds || 0))));
      let text = (r.text || "").trim();
      if (r.warning === "script") {
        setCaption("");
        await sayText(phrase("script", lang.current), awaiting.current ? "confirming" : "listening");
        return;
      }
      if (!text) { setState(awaiting.current ? "confirming" : "listening"); return; }
      setCaption(text);
      note("you", text);
      spoken.current += 1;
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
        if (more.current?.summary) {                   // "Shall I go through it?" - yes
          const m = more.current; more.current = null; await speakFrom(m.md, m.next); return;
        }
      }
      if (FIND.test(text) && live.current.canFind) {
        const act = ({ find: f }) => f();
        act.ack = "ackBanks";
        queue(act);
        return;
      }
      await handle(text, id);
    } catch (err) {
      if (!ids.current.sameSession(id)) return;        // voice ended meanwhile: nothing to report
      if (REFUSED[err.code] || err.status === 404) { setError(err.message); end(); return; }
      if (v2Ref.current && err.status === 401) {       // the sign-in ran out: nothing more can be sent
        setError("Your sign-in has ended. Sign in again to keep talking."); end(); return;
      }
      if (v2Ref.current && networkFailed(err) && ids.current.fresh(id)) {
        lost.current = { blob, seconds, tries: tries + 1 };   // sent again once the network is back
        reconnectRef.current?.();
        return;
      }
      setError(err.message || "Voice is not available right now. Type your message instead.");
      setState(v2Ref.current ? "error" : "listening");  // v2: shown with Retry; the microphone keeps listening
    } finally {
      if (input.current === inp && !micOffRef.current && !pausedRef.current && !offline.current) inp?.resume();
    }
  }, [end, sayText, speakFrom, accept, queue, handle, note, setState]);
  utterRef.current = onUtterance;

  /** A microphone for this session (deviceId: this device's choice; null: the default one). */
  const makeInput = useCallback((deviceId) => new VoiceInput({
    onSpeechStart, onUtterance: (b, s) => utterRef.current?.(b, s), maxSeconds: config?.max_seconds || 60,
    auto: live.current.handsFree, deviceId: deviceId || null,
    onLevel: (l) => { level.current = l; },
    onError: () => {
      if (v2Ref.current) { micLostRef.current?.(); return; }   // v2: try the default microphone first
      setError("The microphone stopped."); end();
    },
  }), [config, onSpeechStart, end]);

  const start = async () => {
    if (!allowed || on || starting.current) return;    // a second tap while the microphone opens does nothing
    starting.current = true;
    try { await openSession(); } finally { starting.current = false; }
  };

  async function openSession() {
    const sid = ids.current.newSession();
    const stale = () => ids.current.session !== sid;   // End (or leaving the chat) while the microphone opened
    setError("");
    if (config && config.in_plan === false) { setError("Voice is not included in your plan."); return; }
    const out = new VoiceOutput({ premium: !!config?.premium_voice, speaker: config?.default_speaker, lang: lang.current });
    out.unlock();                                      // inside the tap: sound may play later
    output.current = out;
    const p = v2Ref.current ? prefsRef.current : null;  // stage 2 settings (v1: none)
    const dev = v2Ref.current ? deviceRef.current : {};
    if (p) {
      out.configure({ rate: p.rate, volume: p.volume, deviceVoiceName: dev.deviceVoice, sinkId: dev.sink,
                      speaker: p.speaker && (config?.speakers || []).includes(p.speaker) ? p.speaker : undefined });
      if (p.autoplay === false) { out.setMuted(true); setSpeakerOff(true); }
    }
    const inp = makeInput(dev.mic);
    setState("starting");
    // v2: a microphone the browser already blocks is not asked for again (that only fails); say how to allow it
    if (v2Ref.current && await micPermission() === "denied") {
      if (output.current === out) output.current = null;
      setState("off");
      setError(micHelp());
      api.voiceEvent("permission_denied", null, "blocked").catch(() => {});
      return;
    }
    if (stale()) { out.close(); return; }
    try {
      await inp.start();
    } catch (err) {
      inp.stop();                                      // whatever part of it did open
      if (stale()) return;
      output.current = null;
      setState("off");
      if (v2Ref.current && err?.name === "NotAllowedError") api.voiceEvent("permission_denied", null, "refused").catch(() => {});
      setError(err?.name === "NotAllowedError" ? (v2Ref.current ? micHelp() : "Allow the microphone to talk to 9paisa.") :
               "No microphone was found. You can keep typing.");
      return;
    }
    if (stale()) { inp.stop(); out.close(); return; }  // never a microphone left open after End
    input.current = inp;
    setOn(true);
    sessionConv.current = convKey; spoken.current = 0; startedAt.current = Date.now();
    if (v2Ref.current) { sessionLive.current = true; api.voiceEvent("session_start", null, where.current).catch(() => {}); }
    if (v2Ref.current) {                               // v2: the voice screen, a fresh transcript
      setFull(true); setTranscript([]); setEnded(null); setCanReplay(false); lastSaid.current = "";
      startedAt.current = Date.now();
    }
    const L = live.current;                            // an open question is read out first
    const last = L.messages.at(-1);
    if (L.mode === "answer" && L.question && last?.kind === "question") {
      spokenUpTo.current = L.messages.length - 1;
      setState("thinking");
    } else {
      spokenUpTo.current = L.messages.length;          // only what comes next is spoken
      setState("listening");
    }
  }

  /** Stop speaking now (the Stop button, or a tap while it talks); voice keeps listening. */
  const silence = useCallback(() => {
    output.current?.stop(); turn.current += 1; input.current?.setStrict(false); setSaying("");
    setState(!live.current.on ? "off" : awaiting.current ? "confirming" : "listening");
  }, []);

  const hold = useCallback((down) => {
    if (!input.current || pausedRef.current || micOffRef.current || offline.current) return;
    if (down) input.current.begin(); else input.current.end();      // begin() reports the start (interrupts)
  }, []);

  const setMode = useCallback((free) => {
    if (free && configCache?.hands_free_allowed === false) return;   // stage 6: hold-to-talk only
    setHandsFree(free); input.current?.setAuto(free);
  }, []);

  // ---------------------------------------------------------------- v2 controls (each does exactly what it says)
  /** Pause: stop talking, stop listening; an answer still being written finishes and is said on Resume. */
  const pause = useCallback(() => {
    if (!live.current.on || pausedRef.current) return;
    output.current?.stop(); turn.current += 1;
    input.current?.pause();
    pausedRef.current = true;
    setSaying("");
    setState("paused");
  }, [setState]);

  const resume = useCallback(() => {
    if (!pausedRef.current) return;
    pausedRef.current = false;
    hiddenPaused.current = false;
    if (offline.current) { setState("reconnecting"); return; }      // still offline: wait for the network
    if (lost.current) { const l = lost.current; lost.current = null; utterRef.current?.(l.blob, l.seconds, l.tries); return; }
    if (!micOffRef.current) input.current?.resume();
    setState(live.current.busy ? "thinking" : awaiting.current ? "confirming" : "listening");
    settle();
  }, [setState, settle]);
  resumeRef.current = resume;

  /** Microphone off: nothing is heard (answers are still said); on again: listening as before. */
  const toggleMic = useCallback(() => {
    const off = !micOffRef.current;
    micOffRef.current = off;
    setMicOff(off);
    if (off) input.current?.pause(); else if (!pausedRef.current && !offline.current) input.current?.resume();
  }, []);

  /** Speaker off: answers are not played (they are on screen and in the transcript); on again: played as before. */
  const toggleSpeaker = useCallback(() => {
    setSpeakerOff((was) => {
      output.current?.setMuted(!was);
      return !was;
    });
  }, []);

  /** Say the last answer again. */
  const replay = useCallback(() => {
    if (!lastSaid.current || pausedRef.current || !live.current.on) return;
    output.current?.stop();
    sayText(lastSaid.current, awaiting.current ? "confirming" : "listening", false);
  }, [sayText]);

  /** After an error: clear it and listen again. */
  const retry = useCallback(() => {
    setError("");
    setState(awaiting.current ? "confirming" : "listening");
  }, [setState]);

  /** End, pressed by the partner: v2 keeps a short summary of the session for the screen. */
  const finish = useCallback(() => {
    if (v2Ref.current && live.current.on) {
      setEnded({ turns: transcriptTurns.current, seconds: Math.round((Date.now() - startedAt.current) / 1000) });
    }
    end();
  }, [end]);
  const transcriptTurns = useRef(0);
  transcriptTurns.current = transcript.filter((x) => x.who === "you").length;
  pauseRef.current = pause;
  finishRef.current = finish;

  // ---------------------------------------------------------------- stage 2: settings, applied at once
  /** Save account settings (all or nothing on the server); applied to this conversation straight away. Resolves
   *  with an error message, or "" when saved. */
  const savePrefs = useCallback(async (values) => {
    const before = prefsRef.current;
    if (before) setPrefs({ ...before, ...values });    // shown at once; put back if the server refuses
    try {
      const r = await api.voiceSaveSettings(values);
      const p = r.settings;
      setPrefs(p);
      if (configCache) configCache = { ...configCache, prefs: p };
      const out = output.current;
      if (out) {
        out.configure({ rate: p.rate, volume: p.volume,
                        speaker: p.speaker && (r.speakers || []).includes(p.speaker) ? p.speaker : r.default_speaker || undefined });
      }
      if ("hands_free" in values) setMode(p.hands_free);
      if ("autoplay" in values && out) { out.setMuted(!p.autoplay); setSpeakerOff(!p.autoplay); }
      return "";
    } catch (err) {
      if (before) setPrefs(before);
      return err.message || "Could not save.";
    }
  }, [setMode]);

  /** Choose this device's microphone, speaker or device voice. A new microphone is opened at once. */
  const chooseDevice = useCallback(async (change) => {
    const d = { ...deviceRef.current, ...change };
    setDevice(d); deviceRef.current = d; storeDevice(d);
    output.current?.configure({ deviceVoiceName: d.deviceVoice, sinkId: d.sink });
    if ("mic" in change && input.current) {
      const sid = ids.current.session;
      const old = input.current;
      const inp = makeInput(d.mic);
      old.stop();
      try {
        await inp.start();
        if (ids.current.session !== sid) { inp.stop(); return; }    // ended meanwhile: never left open
        input.current = inp;
        if (micOffRef.current || pausedRef.current || offline.current) inp.pause();
      } catch {
        inp.stop();
        if (ids.current.session !== sid) return;
        setError("That microphone could not be opened.");
        end();
      }
    }
  }, [makeInput, end]);

  // ---------------------------------------------------------------- stage 3: reliability (VOICE_V2 only)
  /** The microphone stopped (unplugged, or taken by another app): the default one instead; none: voice ends. */
  const micLost = useCallback(async () => {
    const sid = ids.current.session;
    const old = input.current;
    if (!old || !live.current.on) return;
    old.stop();
    const inp = makeInput(null);
    try {
      await inp.start();
      if (ids.current.session !== sid) { inp.stop(); return; }
      input.current = inp;
      if (micOffRef.current || pausedRef.current || offline.current) inp.pause();
      setNotice("The microphone changed. Now using the default microphone.");
      setState(awaiting.current ? "confirming" : live.current.busy ? "thinking" : "listening");
    } catch {
      inp.stop();
      if (ids.current.session !== sid) return;
      setError("The microphone stopped and no other one was found. You can keep typing.");
      end();
    }
  }, [makeInput, end, setState]);
  micLostRef.current = micLost;

  /** The network is back: send the lost recording again, or carry on where voice was. */
  const backOnline = useCallback(() => {
    clearTimeout(retryTimer.current);
    if (!offline.current) return;
    offline.current = false;
    if (pausedRef.current) return;                     // Resume sends it
    const l = lost.current;
    lost.current = null;
    if (l) { utterRef.current?.(l.blob, l.seconds, l.tries); return; }
    if (!micOffRef.current) input.current?.resume();
    setState(live.current.busy ? "thinking" : awaiting.current ? "confirming" : "listening");
    settle();
  }, [setState, settle]);

  /** The network dropped (the browser says so, or a recording could not be sent): stop talking and listening, and
   *  try again when it is back. While the browser says it is online, a lost recording is tried a few more times. */
  const reconnect = useCallback(() => {
    if (!live.current.on) return;
    const tries = lost.current?.tries || 0;
    if (tries > RETRY_MS.length) {                     // given up: the turn is lost, voice goes on
      lost.current = null; offline.current = false;
      setError("Could not reach 9paisa. Check your connection, then say it again.");
      if (!micOffRef.current && !pausedRef.current) input.current?.resume();
      setState("error");
      return;
    }
    offline.current = true;
    output.current?.stop(); turn.current += 1; setSaying("");
    input.current?.pause();
    if (!pausedRef.current) setState("reconnecting");
    clearTimeout(retryTimer.current);
    if (lost.current && navigator.onLine !== false) {
      retryTimer.current = setTimeout(backOnline, RETRY_MS[Math.max(0, tries - 1)]);
    }
  }, [backOnline, setState]);
  reconnectRef.current = reconnect;

  useEffect(() => {
    if (!on || !v2) return undefined;
    const goneOff = () => reconnectRef.current?.();
    const cameBack = () => backOnline();
    // a hidden tab: pause (mobile browsers take the microphone away anyway); back: resume, with a working microphone
    const seen = () => {
      if (document.visibilityState === "hidden") {
        if (!pausedRef.current) { pauseRef.current?.(); hiddenPaused.current = true; }
      } else if (hiddenPaused.current) {
        hiddenPaused.current = false;
        if (input.current && !input.current.live) micLostRef.current?.();
        resumeRef.current?.();
      }
    };
    window.addEventListener("offline", goneOff);
    window.addEventListener("online", cameBack);
    document.addEventListener("visibilitychange", seen);
    return () => {
      window.removeEventListener("offline", goneOff);
      window.removeEventListener("online", cameBack);
      document.removeEventListener("visibilitychange", seen);
      clearTimeout(retryTimer.current);
    };
  }, [on, v2, backOnline]);

  /** Say a sample in the chosen voice, speed and volume (not added to the transcript). */
  const preview = useCallback(() => {
    if (!output.current || pausedRef.current) return;
    output.current.setMuted(false); setSpeakerOff(false);
    sayText(phrase("preview", lang.current) || "Hello, this is how 9paisa will sound.",
            awaiting.current ? "confirming" : "listening", false);
  }, [sayText]);

  // stage 6: the longest session an admin allows; then voice ends and says why
  useEffect(() => {
    const secs = config?.max_session_s || 0;
    if (!on || !v2 || !secs) return undefined;
    const t = setTimeout(() => {
      finishRef.current?.();
      setError(`Voice ends after ${Math.round(secs / 60)} minutes. Tap the microphone to talk again.`);
    }, Math.max(0, secs * 1000 - (Date.now() - startedAt.current)));
    return () => clearTimeout(t);
  }, [on, v2, config?.max_session_s]);

  // stage 2: end voice after the chosen time with nothing said (the microphone is not left open)
  useEffect(() => {
    const secs = prefs?.idle_stop_s || 0;
    if (!on || !secs || state !== "listening" || micOff) return undefined;
    const t = setTimeout(() => finishRef.current?.(), secs * 1000);
    return () => clearTimeout(t);
  }, [on, state, micOff, prefs?.idle_stop_s]);

  return { available: allowed, config, on, state, caption, saying, error, level, handsFree, left, full, setFull,
           v2, micOff, speakerOff, transcript, canReplay, lang: langCode, ended, clearEnded: () => setEnded(null),
           pause, resume, toggleMic, toggleSpeaker, replay, retry, finish,
           prefs, savePrefs, device, chooseDevice, preview, notice, handsFreeAllowed,
           start, end, silence, hold, setHandsFree: setMode, clearError: () => setError(""),
           yes: () => { output.current?.stop(); turn.current += 1; accept(); },
           no: () => { output.current?.stop(); turn.current += 1; reject(); } };
}
