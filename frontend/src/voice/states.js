// The voice states and the moves allowed between them (VOICE_V2_PLAN.md stage 1). useVoice enforces this table only
// with VOICE_V2=on; with it off every move v1 makes is kept exactly as before (the table is only logged against).
//
// v1 state        prompt state(s) (master prompt section 4)
// off             IDLE, COMPLETED (after End: the screen shows the ended summary)
// starting        INITIALIZING, REQUESTING_MIC_PERMISSION
// listening       LISTENING; WAITING_FOR_USER in hold-to-talk (the label differs, the state does not)
// hearing         USER_SPEAKING
// transcribing    PROCESSING_AUDIO, TRANSCRIBING
// thinking        AI_THINKING
// speaking        AI_SPEAKING
// confirming      (9paisa's own: a read-back waiting for yes / no)
// interrupted     INTERRUPTED: the partner talked over the answer; it stopped, their words are being recorded
// paused          PAUSED: nothing heard, nothing said, until Resume
// error           ERROR: a turn failed; voice keeps listening and Retry is offered
// reconnecting    RECONNECTING (stage 3): the network dropped; nothing heard or said until it is back, then the lost
//                 recording is sent again

export const STATES = ["off", "starting", "listening", "hearing", "transcribing", "thinking", "speaking", "confirming",
  "interrupted", "paused", "error", "reconnecting"];

const TALK = ["hearing", "interrupted"];                     // the partner has started talking
// from: the states reachable from it. "off" (End) and "error" are reachable from everywhere but off.
export const MOVES = {
  off: ["starting"],
  starting: ["listening", "thinking", "speaking", "off"],
  listening: ["hearing", "transcribing", "thinking", "speaking", "confirming", "paused"],
  hearing: ["transcribing", "listening", "confirming", "speaking", "thinking", "paused"],
  interrupted: ["transcribing", "listening", "confirming", "thinking", "paused"],
  transcribing: ["listening", "confirming", "thinking", "speaking", ...TALK, "paused"],
  thinking: ["speaking", "listening", "confirming", ...TALK, "transcribing", "paused"],
  speaking: ["listening", "confirming", "thinking", "speaking", ...TALK, "transcribing", "paused"],
  confirming: ["thinking", "speaking", "listening", ...TALK, "transcribing", "paused"],
  paused: ["listening", "thinking", "speaking", "confirming"],
  error: ["listening", "confirming", ...TALK, "transcribing", "speaking", "thinking", "paused"],
  // back online: the lost recording is sent again (transcribing), or voice goes on where it was
  reconnecting: ["transcribing", "listening", "thinking", "confirming", "paused"],
};

/** Whether the voice may move from one state to another. */
export function canGo(from, to) {
  if (from === to) return true;
  if (!MOVES[from] || !MOVES[to]) return false;
  if (to === "off") return true;                              // End, from anywhere
  if (to === "error") return from !== "off";
  if (to === "reconnecting") return from !== "off" && from !== "starting";
  return MOVES[from].includes(to);
}

export const LANGUAGE_NAMES = { "": "English", en: "English", hi: "हिंदी", "hi-latn": "Hinglish", mr: "मराठी",
  "mr-latn": "Marathi (English letters)" };

/** A chat's voice history in a few words (stage 5): "Voice · 3 questions · 4:12 · हिंदी · Home Loan". */
export function historyText(v) {
  if (!v) return "";
  const s = Math.round(v.seconds || 0);
  const parts = ["Voice", `${v.turns} question${v.turns === 1 ? "" : "s"}`, `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`];
  if (v.language && LANGUAGE_NAMES[v.language] && v.language !== "en") parts.push(LANGUAGE_NAMES[v.language]);
  if (v.loan_type) parts.push(v.loan_type);
  return parts.join(" · ");
}

/** The words shown for a state (v2 screen). handsFree: listening in hold-to-talk is "waiting for you". */
export function label(state, { handsFree = true, micOff = false } = {}) {
  if (micOff && (state === "listening" || state === "confirming")) return "Microphone off";
  switch (state) {
    case "starting": return "Starting the microphone…";
    case "listening": return handsFree ? "Listening…" : "Hold the button to talk";
    case "hearing": return "Listening…";
    case "interrupted": return "Go ahead, I'm listening";
    case "transcribing": return "Got it…";
    case "thinking": return "Thinking…";
    case "speaking": return "Speaking";
    case "confirming": return "Is that correct? Say yes or no";
    case "paused": return "Paused";
    case "error": return "Something went wrong";
    case "reconnecting": return "Reconnecting…";
    default: return "";
  }
}
