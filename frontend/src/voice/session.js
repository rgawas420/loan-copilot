// VOICE_V2_PLAN.md stage 3: what keeps a voice session honest when things arrive late or the line drops. No browser
// APIs here (tests/test_voice_v2.py runs it in Node).
//
// Response ids: every voice session and every partner turn gets an id. Anything that comes back from the server
// (a transcript, a read-back, the speakable answer) is used only while its ids are still the current ones: a result
// that belongs to a turn the partner talked over, paused out of or ended is dropped, never said and never sent.
//
// Acknowledgement (decision D2): the answer is spoken only after its figures are checked, so the moment a question
// goes to the answer engine a short phrase says what is being done, worded for the route already known.

export class Ids {
  constructor() { this.session = 0; this.turn = 0; }
  /** A new voice session (start or End): every older result is stale. */
  newSession() { this.session += 1; this.turn += 1; return this.session; }
  /** A new partner turn (they started talking): results of the previous turn are stale. */
  newTurn() { this.turn += 1; return { session: this.session, turn: this.turn }; }
  /** The ids now, to check against later. */
  now() { return { session: this.session, turn: this.turn }; }
  /** Whether a result for these ids may still be used. */
  fresh(id) { return !!id && id.session === this.session && id.turn === this.turn; }
  /** Whether these ids belong to the current session (any turn in it). */
  sameSession(id) { return !!id && id.session === this.session; }
}

const BANKERS = /\b(rm|rms|banker|bankers|relationship manager|contact|phone|mobile number|email|whatsapp|sales manager|branch manager)\b/i;
const FIND = /\b(find|suggest|recommend|which|best|suitable|compare)\b.*\b(banks?|lenders?|nbfcs?)\b|\b(banks?|lenders?) (dikhao|batao|dhundo|sujhao)\b/i;

/** The acknowledgement for a question about to go to the answer engine (a phrases.js key), or null for none (an
 *  answer to the questionnaire goes on at once; nothing to wait for). */
export function ackKey({ mode, text = "", find = false } = {}) {
  if (find) return "ackBanks";
  if (mode === "answer") return null;
  if (mode === "doc") return "ackDoc";
  if (mode === "describe") return "ackCase";
  if (mode === "ask") return "ackResult";
  if (BANKERS.test(text)) return "ackBankers";
  if (FIND.test(text)) return "ackBanks";
  return "ackPolicy";
}

/** A request that failed because the network did (the server was never reached: fetch's own TypeError, worded
 *  differently by each browser), not because the server refused it or the code broke. A stop is not a failure. */
export function networkFailed(err) {
  if (!err || err.name === "AbortError" || err.status != null) return false;
  if (err.network === true) return true;
  return err.name === "TypeError" && /failed to fetch|load failed|networkerror|network request failed/i.test(err.message || "");
}

// Waits before trying a lost recording again while the browser says it is online (the server unreachable); offline,
// the retry waits for the browser's "online" instead. After the last one the turn is given up (error, with Retry).
export const RETRY_MS = [1500, 4000, 9000];
