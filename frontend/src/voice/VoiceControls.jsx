// The microphone button (in the composer, also Ctrl+Shift+Space) and the voice bar above the composer while voice is
// on: what is happening now, the partner's last words and what is being said (captions), a level meter, the minutes
// left when few remain, and Stop / Yes / Say it again / hold-to-talk / Full screen / End. The full view shows the
// same over the chat with a large orb and large captions.
import { useEffect, useRef, useState } from "react";
import "./voice.css";
import { historyText, label } from "./states.js";
import VoiceSettings from "./VoiceSettings.jsx";

import { t as tr } from "../i18n.js";
const STATUS = {
  starting: "Starting the microphone…", listening: "Listening", hearing: "Listening…", transcribing: "Got it…",
  thinking: "Thinking…", speaking: "Speaking", confirming: "Is that correct? Say yes or no", off: "",
};

function MicIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
    </svg>
  );
}

const SHORTCUT = "Ctrl+Shift+Space";

/** The composer's microphone: starts voice (or ends it when on). Hidden when voice is not available here.
 *  Ctrl+Shift+Space (Cmd on a Mac) does the same from anywhere on the page. */
export function MicButton({ voice, disabled }) {
  const live = useRef(voice);
  live.current = voice;
  useEffect(() => {
    const onKey = (e) => {
      const v = live.current;
      if (!v?.available || !(e.ctrlKey || e.metaKey) || !e.shiftKey || e.code !== "Space") return;
      e.preventDefault();
      if (v.on) (v.finish || v.end)(); else if (!disabled) v.start();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [disabled]);
  if (!voice?.available) return null;
  return (
    <button type="button" className={`mic-btn${voice.on ? " on" : ""}`} disabled={disabled && !voice.on}
            aria-label={voice.on ? "End voice" : "Talk to 9paisa"} aria-keyshortcuts="Control+Shift+Space"
            title={`${voice.on ? "End voice" : "Talk (voice)"} · ${SHORTCUT}`}
            aria-pressed={voice.on} onClick={() => (voice.on ? (voice.finish || voice.end)() : voice.start())}>
      <MicIcon />
    </button>
  );
}

function Meter({ level, active }) {
  const ref = useRef(null);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      if (ref.current) ref.current.style.setProperty("--lvl", active ? String(Math.min(1, level.current * 1.6)) : "0");
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [level, active]);
  return <span className="voice-meter" ref={ref} aria-hidden="true"><i /><i /><i /><i /><i /></span>;
}

/** The big circle of the full voice view: it swells with the partner's voice and pulses while 9paisa thinks or talks. */
function Orb({ level, state }) {
  const ref = useRef(null);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      if (ref.current) ref.current.style.setProperty("--lvl", String(Math.min(1, level.current * 1.6)));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [level]);
  return <div className={`voice-orb state-${state}`} ref={ref} aria-hidden="true" />;
}

/** The voice buttons, in the bar and in the full view. */
function Controls({ voice, full, onFull }) {
  const { state } = voice;
  return (
    <>
      {state === "speaking" && (
        <button type="button" className="voice-chip" onClick={voice.silence}>{tr("Stop speaking")}</button>
      )}
      {state === "paused" && <button type="button" className="voice-chip yes" onClick={voice.resume}>{tr("Resume")}</button>}
      {state === "error" && <button type="button" className="voice-chip" onClick={voice.retry}>{tr("Retry")}</button>}
      {state === "confirming" && (
        <>
          <button type="button" className="voice-chip yes" onClick={voice.yes}>{tr("Yes, correct")}</button>
          <button type="button" className="voice-chip" onClick={voice.no}>{tr("Say it again")}</button>
        </>
      )}
      {voice.handsFree ? (
        <button type="button" className="voice-link" onClick={() => voice.setHandsFree(false)}
                title={tr("For noisy rooms: talk only while holding the button")}>{tr("Hold to talk")}</button>
      ) : (
        <>
          <button type="button" className="voice-chip hold" aria-label={tr("Hold to talk")}
                  onPointerDown={(e) => { e.preventDefault(); voice.hold(true); }}
                  onPointerUp={() => voice.hold(false)} onPointerLeave={(e) => { if (e.buttons) voice.hold(false); }}
                  onKeyDown={(e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) voice.hold(true); }}
                  onKeyUp={(e) => { if (e.key === " " || e.key === "Enter") voice.hold(false); }}>
            <MicIcon size={15} /> Hold to talk
          </button>
          {voice.handsFreeAllowed !== false && (
            <button type="button" className="voice-link" onClick={() => voice.setHandsFree(true)}>{tr("Hands-free")}</button>
          )}
        </>
      )}
      <button type="button" className="voice-link" onClick={onFull}>{full ? "Keyboard" : "Full screen"}</button>
      <button type="button" className="voice-link" onClick={voice.finish || voice.end}>{tr("End voice")}</button>
    </>
  );
}

function Captions({ voice, big }) {
  return (
    <>
      {(voice.saying || voice.caption) && (
        <p className={`voice-caption${big ? " big" : ""}`}>
          {voice.saying ? <><b>9paisa:</b> {voice.saying}</> : <><b>{tr("You:")}</b> {voice.caption}</>}
        </p>
      )}
      {voice.error && <p className="voice-caption error">{voice.error}</p>}
      {voice.notice && <p className="voice-caption voice-notice">{tr(voice.notice)}</p>}
    </>
  );
}

// ------------------------------------------------------------------ VOICE_V2 screen (VOICE_V2_PLAN.md stage 1)
const LANGS = { hi: "हिंदी", mr: "मराठी" };
const TRANSCRIPT_KEY = "voiceTranscript";             // show / hide, remembered on this device
const readPref = () => { try { return localStorage.getItem(TRANSCRIPT_KEY) !== "0"; } catch { return true; } };
const savePref = (v) => { try { localStorage.setItem(TRANSCRIPT_KEY, v ? "1" : "0"); } catch { /* private window */ } };
const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

function Transcript({ voice }) {
  const end = useRef(null);
  const { transcript, state } = voice;
  useEffect(() => { end.current?.scrollIntoView?.({ block: "end" }); }, [transcript.length, state]);
  const partial = state === "hearing" || state === "interrupted" ? "…" : state === "transcribing" ? "…" : "";
  return (
    <ol className="voice-transcript" aria-label={tr("Transcript")}>
      {transcript.map((x, i) => (
        <li key={i} className={`vt-${x.who === "you" ? "you" : "ai"}`}>
          <b>{x.who === "you" ? tr("You") : "9paisa"}</b> <span>{x.text}</span>
        </li>
      ))}
      {partial && <li className="vt-you partial"><b>{tr("You")}</b> <span>{partial}</span></li>}
      <li ref={end} aria-hidden="true" className="vt-end" />
    </ol>
  );
}

/** The full voice screen (VOICE_V2 on): top bar, orb and status, transcript, and controls that each do one thing. */
function VoiceScreen({ voice, title }) {
  const [localText, setLocalText] = useState(readPref);
  const [settings, setSettings] = useState(false);
  const { state, handsFree } = voice;
  const paused = state === "paused";
  // stage 2: the account's setting when there is one (it follows the partner), else this device's
  const showText = voice.prefs ? voice.prefs.transcript !== false : localText;
  const toggleText = () => {
    if (voice.prefs) voice.savePrefs({ transcript: !showText });
    else setLocalText((v) => { savePref(!v); return !v; });
  };
  const typeInstead = () => {
    voice.setFull(false);
    setTimeout(() => document.querySelector(".composer textarea, .composer input[type=text]")?.focus(), 0);
  };
  const note = minutesLeft(voice.left);
  return (
    <div className="voice-full v2" role="dialog" aria-modal="true" aria-label={tr("Voice")} data-voice-state={state}>
      <header className="voice-top">
        <button type="button" className="voice-link" onClick={() => voice.setFull(false)} aria-label={tr("Back to chat")}>
          ← {tr("Back")}
        </button>
        <span className="voice-title" title={title || ""}>{title || tr("Voice conversation")}</span>
        <span className="voice-tag" aria-label={tr("Talking mode")}>{handsFree ? tr("Hands-free") : tr("Hold to talk")}</span>
        <span className="voice-tag" aria-label={tr("Language")}>{LANGS[voice.lang] || "English"}</span>
        {voice.prefs && (
          <button type="button" className="voice-ctl" onClick={() => setSettings(true)} aria-haspopup="dialog">
            {tr("Settings")}
          </button>
        )}
      </header>
      {settings && <VoiceSettings voice={voice} onClose={() => setSettings(false)} />}
      <div className="voice-centre">
        <Orb level={voice.micOff ? ZERO : voice.level} state={state} />
        <p className="voice-status big" role="status" aria-live="polite">
          {label(state, { handsFree, micOff: voice.micOff })}
        </p>
        {note && <p className="voice-left">{note}</p>}
        {voice.notice && <p className="voice-left voice-notice" role="status">{tr(voice.notice)}</p>}
        {state === "reconnecting" && (
          <p className="voice-left">{tr("The connection dropped. What you said is kept and sent when it is back.")}</p>
        )}
        {state === "error" && (
          <p className="voice-caption error" role="alert">
            {voice.error || tr("That did not work.")}{" "}
            <button type="button" className="voice-chip" onClick={voice.retry}>{tr("Retry")}</button>
          </p>
        )}
        {!showText && <div className="voice-full-captions"><Captions voice={voice} big /></div>}
      </div>
      {showText && <Transcript voice={voice} />}
      <div className="voice-row center voice-actions">
        {state === "speaking" && <button type="button" className="voice-chip" onClick={voice.silence}>{tr("Stop speaking")}</button>}
        {state === "confirming" && (
          <>
            <button type="button" className="voice-chip yes" onClick={voice.yes}>{tr("Yes, correct")}</button>
            <button type="button" className="voice-chip" onClick={voice.no}>{tr("Say it again")}</button>
          </>
        )}
        {!handsFree && !paused && !voice.micOff && (
          <button type="button" className="voice-chip hold big" aria-label={tr("Hold to talk")}
                  onPointerDown={(e) => { e.preventDefault(); voice.hold(true); }}
                  onPointerUp={() => voice.hold(false)} onPointerLeave={(e) => { if (e.buttons) voice.hold(false); }}
                  onKeyDown={(e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) voice.hold(true); }}
                  onKeyUp={(e) => { if (e.key === " " || e.key === "Enter") voice.hold(false); }}>
            <MicIcon size={18} /> {tr("Hold to talk")}
          </button>
        )}
      </div>
      <div className="voice-row center voice-controls">
        <button type="button" className={`voice-ctl${voice.micOff ? " off" : ""}`} aria-pressed={voice.micOff}
                onClick={voice.toggleMic}>{voice.micOff ? tr("Microphone on") : tr("Mute microphone")}</button>
        <button type="button" className={`voice-ctl${voice.speakerOff ? " off" : ""}`} aria-pressed={voice.speakerOff}
                onClick={voice.toggleSpeaker}>{voice.speakerOff ? tr("Sound on") : tr("Mute sound")}</button>
        <button type="button" className="voice-ctl" onClick={paused ? voice.resume : voice.pause}>
          {paused ? tr("Resume") : tr("Pause")}
        </button>
        <button type="button" className="voice-ctl" onClick={voice.replay} disabled={!voice.canReplay || paused}>
          {tr("Replay")}
        </button>
        {(handsFree || voice.handsFreeAllowed !== false) && (
          <button type="button" className="voice-ctl" onClick={() => voice.setHandsFree(!handsFree)}>
            {handsFree ? tr("Switch to hold-to-talk") : tr("Switch to hands-free")}
          </button>
        )}
        <button type="button" className="voice-ctl" aria-pressed={showText} onClick={toggleText}>
          {showText ? tr("Hide transcript") : tr("Show transcript")}
        </button>
        <button type="button" className="voice-ctl" onClick={typeInstead}>{tr("Type instead")}</button>
        <button type="button" className="voice-ctl end" onClick={voice.finish}>{tr("End voice")}</button>
      </div>
    </div>
  );
}
const ZERO = { current: 0 };

const minutesLeft = (s) => (s != null && s < 600 ? `${Math.floor(s / 60)} voice minute${Math.floor(s / 60) === 1 ? "" : "s"} left` : "");

/** Above the composer while voice is on (or why it could not start); "Full screen" opens the voice view over the
 *  chat, with the orb, large captions and the same buttons ("Keyboard" or Esc goes back to the bar). */
export function VoiceBar({ voice, title, history }) {
  // history (VOICE_V2 stage 5): this chat's voice summary; a voice chat offers "Continue in voice" (typing continues it
  // in text as always). Hidden for this visit once dismissed.
  const [hideHistory, setHideHistory] = useState(false);
  const full = !!voice?.full;
  const setFull = voice?.setFull;
  useEffect(() => {
    if (!full) return undefined;
    const onKey = (e) => { if (e.key === "Escape") setFull(false); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [full, setFull]);
  if (!voice) return null;
  if (!voice.on) {
    if (voice.v2 && voice.ended && !voice.error) {        // COMPLETED: what the session was, until dismissed
      const { turns, seconds } = voice.ended;
      return (
        <div className="voice-bar ended" role="status" data-voice-state="completed">
          <span>{tr("Voice conversation ended")} · {turns} {turns === 1 ? tr("question") : tr("questions")} · {clock(seconds)}</span>
          <span className="voice-spacer" />
          <button type="button" className="voice-link" onClick={voice.clearEnded}>{tr("Dismiss")}</button>
        </div>
      );
    }
    if (voice.error) {
      return (
        <div className="voice-bar error" role="alert">
          <span>{voice.error}</span>
          <button type="button" className="voice-link" onClick={voice.clearError}>{tr("Dismiss")}</button>
        </div>
      );
    }
    if (voice.v2 && voice.available && history && !hideHistory) {
      return (
        <div className="voice-bar resume" data-voice-state="history">
          <MicIcon size={15} />
          <span className="voice-history">{historyText(history)}</span>
          <span className="voice-spacer" />
          <button type="button" className="voice-chip yes" onClick={voice.start}>{tr("Continue in voice")}</button>
          <button type="button" className="voice-link" onClick={() => setHideHistory(true)}>{tr("Dismiss")}</button>
        </div>
      );
    }
    return null;
  }
  const { state } = voice;
  const listening = state === "listening" || state === "hearing" || state === "confirming";
  const note = minutesLeft(voice.left);
  if (full && voice.v2) return <VoiceScreen voice={voice} title={title} />;
  if (full) {
    return (
      <div className="voice-full" role="dialog" aria-modal="true" aria-label={tr("Voice")} data-voice-state={state}>
        <Orb level={voice.level} state={state} />
        <p className="voice-status big" role="status" aria-live="polite">{STATUS[state] || ""}</p>
        {note && <p className="voice-left">{note}</p>}
        <div className="voice-full-captions"><Captions voice={voice} big /></div>
        <div className="voice-row center"><Controls voice={voice} full onFull={() => setFull(false)} /></div>
      </div>
    );
  }
  return (
    <div className={`voice-bar state-${state}`} data-voice-state={state}>
      <div className="voice-row">
        <Meter level={voice.level} active={listening} />
        <span className="voice-status" role="status" aria-live="polite">
          {voice.v2 ? label(state, { handsFree: voice.handsFree, micOff: voice.micOff }) : STATUS[state] || ""}
        </span>
        {note && <span className="voice-left">{note}</span>}
        <span className="voice-spacer" />
        <Controls voice={voice} onFull={() => setFull(true)} />
      </div>
      <Captions voice={voice} />
    </div>
  );
}
