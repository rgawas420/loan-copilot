// A question handed from another screen to New Chat's message box (Tools > Knowledge Series "Ask in New Chat").
// It is only placed in the box, never sent: the partner reads it, adds the case and sends it themselves.
// Kept in memory for a few seconds, so a later visit to a chat does not pick up an old question.
let pending = null;

export function setAsk(text) {
  pending = { text, at: Date.now() };
}

/** The handed-over question, once (null when there is none or it is older than 5 seconds). */
export function takeAsk() {
  const p = pending;
  pending = null;
  return p && Date.now() - p.at < 5000 ? p.text : null;
}
