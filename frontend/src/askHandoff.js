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

// Case answers handed to a new New Chat (Tools > CIBIL Check "Use in New Chat"): the chat starts with them filled in
// and a note saying where they came from; the partner still answers the rest and can change any of them.
let pendingCase = null;

export function setCase(fields, note) {
  pendingCase = { fields, note, at: Date.now() };
}

/** The handed-over case answers, once ({fields, note} or null). */
export function takeCase() {
  const p = pendingCase;
  pendingCase = null;
  return p && Date.now() - p.at < 5000 ? p : null;
}
