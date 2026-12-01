import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { inputModeFor } from "../format.js";
import Icon from "./Icon.jsx";

import { t as tr } from "../i18n.js";
// Text only: files are read in Document Chat, not attached in chat.
export const MODES = {
  kb: { label: "Ask anything", short: "Ask", icon: "book",
        placeholder: "Ask anything about lenders, codes, RMs, payouts or policies" },
  ask: { label: "Ask about this result", short: "About the result", icon: "spark",
         placeholder: "Why not the other lenders? What if CIBIL is 720?" },
  answer: { label: "Answer the question", short: "Answer", icon: "check", placeholder: "Type your answer" },
  describe: { label: "Describe a loan case", short: "Describe a case", icon: "edit",
              placeholder: "Describe the case, e.g. Salaried, 32, 85k in hand, wants 40 lakh for a resale flat in Pune" },
};
// Unsent text per chat, kept while the app is open, so switching chats does not lose a half-typed question.
const drafts = new Map();
// Focusing the box on a touch screen opens the keyboard over the answer being read: only do it with a mouse.
const finePointer = () => window.matchMedia?.("(pointer: fine)").matches ?? true;

// mic: the voice button (app/voice), shown left of Send when voice can be used in this mode.
export default function Composer({ convKey, modes, defaultMode, question, busy, streaming, onSend, onStop, onMode,
                                   placeholder: heroPlaceholder, prefill, mic }) {
  const [text, setText] = useState("");
  const [override, setOverride] = useState(null);
  const [menu, setMenu] = useState(false);
  const [pinHint, setPinHint] = useState("");
  const ref = useRef(null);
  const menuRef = useRef(null);

  const mode = override && modes.includes(override) ? override : defaultMode;
  useEffect(() => { onMode?.(mode); }, [mode, onMode]);
  const textRef = useRef(text);
  textRef.current = text;
  useEffect(() => {                            // switching chats: keep this chat's draft, restore the other's
    setOverride(null); setText(drafts.get(convKey) || "");
    return () => { if (textRef.current.trim()) drafts.set(convKey, textRef.current); else drafts.delete(convKey); };
  }, [convKey]);
  useEffect(() => {                            // a suggestion chip to complete ("Change the city to ")
    if (!prefill) return;
    setText(prefill.text);
    const el = ref.current;
    if (el) { el.focus(); requestAnimationFrame(() => el.setSelectionRange(prefill.text.length, prefill.text.length)); }
  }, [prefill]);
  useEffect(() => { setOverride((o) => (o === "kb" || o === "ask" ? o : null)); }, [defaultMode]);
  useEffect(() => { if (!busy && finePointer()) ref.current?.focus({ preventScroll: true }); }, [busy, convKey, question?.key]);

  useLayoutEffect(() => {                      // grow with the text, up to the CSS max-height
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [text]);

  useEffect(() => {                            // PIN code: show the city it belongs to (existing lookup)
    const v = text.trim();
    if (mode !== "answer" || question?.kind !== "pin" || !/^\d{6}$/.test(v)) { setPinHint(""); return; }
    let live = true;
    api.pin(v).then((p) => live && setPinHint(`${p.city}, ${p.district}, ${p.state}`)).catch(() => live && setPinHint(""));
    return () => { live = false; };
  }, [text, mode, question]);

  useEffect(() => {
    if (!menu) return;
    const h = (e) => { if (!menuRef.current?.contains(e.target)) setMenu(false); };
    const k = (e) => { if (e.key === "Escape") setMenu(false); };
    document.addEventListener("mousedown", h);
    document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [menu]);

  const canSend = !busy && !streaming && text.trim().length > 0;

  function submit(e) {
    e?.preventDefault();
    if (!canSend) return;
    onSend(text.trim(), mode, []);
    drafts.delete(convKey);
    textRef.current = "";
    setText("");
  }

  const placeholder = mode === "answer" && question
    ? (question.options ? "Pick an option above, or type it" : question.placeholder || "Type your answer")
    : mode === "kb" && heroPlaceholder ? heroPlaceholder : tr(MODES[mode].placeholder);

  return (
    <form className={`composer${streaming ? " is-streaming" : ""}`} onSubmit={submit}
          onClick={(e) => {                     // a tap on the box's padding (not a button) goes to the text
            if (e.target === e.currentTarget || e.target.classList?.contains("composer-bar")) ref.current?.focus();
          }}>
      {pinHint && <p className="composer-hint">{pinHint}</p>}
      <label htmlFor="composer-input" className="sr-only">{tr(MODES[mode].label)}</label>
      <textarea id="composer-input" ref={ref} rows={1} value={text} maxLength={20000}
                placeholder={placeholder} inputMode={mode === "answer" ? inputModeFor(question?.kind) : "text"}
                enterKeyHint="send"
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e); }} />
      <div className="composer-bar">
        <div className="composer-tools">
          <div className="mode-pick" ref={menuRef}>
            <button type="button" className="mode-btn" aria-haspopup="menu" aria-expanded={menu}
                    disabled={modes.length < 2} onClick={() => setMenu((m) => !m)}>
              <Icon name={MODES[mode].icon} size={15} />
              {tr(MODES[mode].short)}
              {modes.length > 1 && <Icon name="chevron" size={14} />}
            </button>
            {menu && (
              <div className="menu up" role="menu">
                {modes.map((m) => (
                  <button key={m} type="button" role="menuitemradio" aria-checked={m === mode}
                          onClick={() => { setOverride(m); setMenu(false); ref.current?.focus(); }}>
                    {m === mode ? <Icon name="check" /> : <span className="icon-gap" />}{tr(MODES[m].label)}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
        <div className="composer-send">
          {mic}
          {streaming ? (
            <button type="button" className="send-btn stop" aria-label={tr("Stop generating")} title={tr("Stop")} onClick={onStop}>
              <span className="stop-square" />
            </button>
          ) : (
            <button type="submit" className="send-btn" aria-label={tr("Send")} disabled={!canSend}>
              {busy ? <span className="spinner light" /> : <Icon name="send" size={18} />}
            </button>
          )}
        </div>
      </div>
    </form>
  );
}
