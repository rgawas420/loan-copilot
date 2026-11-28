// The microphone button (in the composer, also Ctrl+Shift+Space) and the voice bar above the composer while voice is
// on: what is happening now, the partner's last words and what is being said (captions), a level meter, the minutes
// left when few remain, and Stop / Yes / Say it again / hold-to-talk / Full screen / End. The full view shows the
// same over the chat with a large orb and large captions.
import { useEffect, useRef } from "react";
import "./voice.css";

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
      if (v.on) v.end(); else if (!disabled) v.start();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [disabled]);
  if (!voice?.available) return null;
  return (
    <button type="button" className={`mic-btn${voice.on ? " on" : ""}`} disabled={disabled && !voice.on}
            aria-label={voice.on ? "End voice" : "Talk to 9paisa"} aria-keyshortcuts="Control+Shift+Space"
            title={`${voice.on ? "End voice" : "Talk (voice)"} · ${SHORTCUT}`}
            aria-pressed={voice.on} onClick={() => (voice.on ? voice.end() : voice.start())}>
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
          <button type="button" className="voice-link" onClick={() => voice.setHandsFree(true)}>{tr("Hands-free")}</button>
        </>
      )}
      <button type="button" className="voice-link" onClick={onFull}>{full ? "Keyboard" : "Full screen"}</button>
      <button type="button" className="voice-link" onClick={voice.end}>{tr("End voice")}</button>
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
    </>
  );
}

const minutesLeft = (s) => (s != null && s < 600 ? `${Math.floor(s / 60)} voice minute${Math.floor(s / 60) === 1 ? "" : "s"} left` : "");

/** Above the composer while voice is on (or why it could not start); "Full screen" opens the voice view over the
 *  chat, with the orb, large captions and the same buttons ("Keyboard" or Esc goes back to the bar). */
export function VoiceBar({ voice }) {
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
    return voice.error ? (
      <div className="voice-bar error" role="alert">
        <span>{voice.error}</span>
        <button type="button" className="voice-link" onClick={voice.clearError}>{tr("Dismiss")}</button>
      </div>
    ) : null;
  }
  const { state } = voice;
  const listening = state === "listening" || state === "hearing" || state === "confirming";
  const note = minutesLeft(voice.left);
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
        <span className="voice-status" role="status" aria-live="polite">{STATUS[state] || ""}</span>
        {note && <span className="voice-left">{note}</span>}
        <span className="voice-spacer" />
        <Controls voice={voice} onFull={() => setFull(true)} />
      </div>
      <Captions voice={voice} />
    </div>
  );
}
