import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, streamDocChat } from "../api.js";
import Icon from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
import SupportNote, { useSupportLinks } from "./SupportNote.jsx";
import "./document-chat.css";

// Document Chat: questions about the user's own uploaded documents, answered only from them, with citations to
// the file and page. Files are temporary unless the user saves them (app/services/doc_chat_store.py).

const SUGGESTIONS = [
  { label: "Summarize", text: "Summarize this document" },
  { label: "Key terms", text: "What are the key terms, charges and conditions?" },
  { label: "Compare", text: "Compare the documents: what is different between them?" },
  { label: "Find a figure", text: "What is the loan amount, rate of interest and tenure?" },
];
const STATUS = { uploading: "Uploading…", uploaded: "Waiting to read…", processing: "Reading…", ready: "Ready", failed: "Failed" };

function size(n) {
  if (!n && n !== 0) return "";
  return n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`;
}

function timeLeft(ts) {
  if (!ts) return "";
  const s = ts - Date.now() / 1000;
  if (s <= 0) return "expiring";
  return s >= 3600 ? `${Math.floor(s / 3600)} h` : `${Math.max(1, Math.round(s / 60))} min`;
}

// The cited passage; "Show the whole page" opens the page (or section) around it, with the passage marked, and
// pages through the file from there (from the chat's extracted text: temporary originals are not kept).
function PassageDialog({ src, sid, onClose }) {
  const ref = useRef(null);
  const [page, setPage] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { const d = ref.current; d?.showModal(); return () => d?.close(); }, []);
  const canOpen = sid && src.file_id && Number.isInteger(src.order);
  async function load(order) {
    setLoading(true); setErr("");
    try { setPage(await api.docPage(sid, src.file_id, order)); } catch (e) { setErr(e.message); }
    finally { setLoading(false); }
  }
  return (
    <dialog ref={ref} className="dialog wide" onClose={onClose} onCancel={onClose} aria-labelledby="dsrc-title">
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id="dsrc-title"><Icon name="file" size={18} /> {src.file}</h2>
          <button className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="x" /></button>
        </div>
        {!page ? (
          <>
            <p className="hint">{[src.ref, src.label].filter(Boolean).join(" · ")}</p>
            <p className="hint">The passage the answer used:</p>
            <blockquote className="excerpt">{src.excerpt || "No excerpt available."}</blockquote>
            {canOpen && (
              <button className="btn btn-ghost btn-sm" disabled={loading} onClick={() => load(src.order)}>
                <Icon name="book" size={14} />{loading ? "Opening…" : "Show the whole page"}</button>
            )}
          </>
        ) : (
          <>
            <div className="page-nav">
              <button className="btn btn-ghost btn-sm" disabled={loading || page.prev == null} onClick={() => load(page.prev)}>‹ Previous</button>
              <b>{page.label || "Text"}</b>
              <button className="btn btn-ghost btn-sm" disabled={loading || page.next == null} onClick={() => load(page.next)}>Next ›</button>
            </div>
            <div className="excerpt page-text">
              {page.parts.map((p) => (
                <p key={p.order} className={p.order === src.order ? "cited" : undefined}>{p.text}</p>
              ))}
            </div>
            {page.parts.some((p) => p.order === src.order) && <p className="hint">The highlighted part is the passage the answer used ({src.ref}).</p>}
          </>
        )}
        {err && <p className="msg-error">{err}</p>}
      </div>
    </dialog>
  );
}

const plain = (text) => (text || "").replace(/\s*\[D\d+\]/g, "");    // copied text: without the [D#] markers

function useCopy() {
  const [done, setDone] = useState(false);
  const copy = (text) => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); });
  return [done, copy];
}

function Sources({ sources, onOpen }) {
  if (!sources?.length) return null;
  return (
    <div className="sources-block">
      <h4>Sources</h4>
      <div className="source-cards">
        {sources.map((s) => (
          <button key={s.ref} className="source-card" onClick={() => onOpen(s)} title={`${s.file}${s.label ? ` · ${s.label}` : ""}`}>
            <span className="cite-num">{s.ref}</span>
            <span><b>{s.file}</b>{s.label && <small>{s.label}</small>}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function Answer({ m, sid, isLast, busy, onRegenerate, onRate, supportLink, onAskSupport }) {
  const canAsk = m.id && !m.error && !m.streaming;
  const [src, setSrc] = useState(null);
  const [copied, copy] = useCopy();
  const openCite = useCallback((ref) => setSrc((m.sources || []).find((s) => s.ref === ref) || null), [m.sources]);
  return (
    <div className="msg assistant kind-answer">
      <span className={`logo${m.streaming ? " live" : ""}`} aria-hidden="true"></span>
      <div className="msg-body">
        {m.streaming && !m.text && (
          <p className="thinking" role="status"><span className="dots"><i /><i /><i /></span>{m.stage || "Thinking"}</p>
        )}
        {m.text && <Markdown text={m.text} streaming={m.streaming} onCite={m.streaming ? null : openCite} />}
        {m.unsupported?.length > 0 && (
          <p className="msg-flag">Check these figures against the document: {m.unsupported.join(", ")}</p>
        )}
        {m.error && (
          <div className="msg-alert" role="alert"><Icon name="alert" size={18} /><div><b>Something went wrong.</b><p>{m.error}</p></div></div>
        )}
        {!m.streaming && <Sources sources={m.sources} onOpen={setSrc} />}
        {!m.streaming && (m.text || m.error) && (
          <div className={`msg-actions${isLast ? " show" : ""}`}>
            {m.id && !m.error && (
              <>
                <button className={`icon-btn subtle${m.feedback === "up" ? " on" : ""}`} aria-pressed={m.feedback === "up"}
                        aria-label="Good response" title="Good response" onClick={() => onRate(m, "up")}><Icon name="up" size={16} /></button>
                <button className={`icon-btn subtle${m.feedback === "down" ? " on" : ""}`} aria-pressed={m.feedback === "down"}
                        aria-label="Bad response" title="Bad response" onClick={() => onRate(m, "down")}><Icon name="down" size={16} /></button>
              </>
            )}
            {isLast && (
              <button className="icon-btn subtle" aria-label={m.error ? "Try again" : "Regenerate"} title={m.error ? "Try again" : "Regenerate"}
                      disabled={busy} onClick={onRegenerate}><Icon name="refresh" size={16} /></button>
            )}
            {m.text && (
              <button className="icon-btn subtle" aria-label={copied ? "Copied" : "Copy"} title={copied ? "Copied" : "Copy (without the [D#] markers)"}
                      onClick={() => copy(plain(m.text))}><Icon name={copied ? "check" : "copy"} size={16} /></button>
            )}
            {canAsk && (
              <button className="icon-btn subtle" aria-label="Ask support about this answer" title="Ask support about this answer"
                      onClick={() => onAskSupport(m.id)}><Icon name="chat" size={16} /></button>
            )}
          </div>
        )}
        {canAsk && <SupportNote link={supportLink} offer={m.feedback === "down"} onAsk={() => onAskSupport(m.id)} />}
        {src && <PassageDialog src={src} sid={sid} onClose={() => setSrc(null)} />}
      </div>
    </div>
  );
}

function FileChip({ f, onRemove, onRetain, onRetry, expires, canSave = true }) {
  const status = STATUS[f.status] || f.status;
  const busy = f.status === "uploading" || f.status === "uploaded" || f.status === "processing";
  return (
    <li className={`att doc-file ${f.status}`} title={f.error || f.name}>
      <span className="att-icon">{busy ? <span className="spinner" /> : <Icon name={f.status === "failed" ? "alert" : "file"} size={16} />}</span>
      <span className="att-text">
        <b>{f.name}</b>
        <small>
          {size(f.size)}{f.pages ? ` · ${f.pages} pages` : ""} · {f.status === "failed" ? (f.error || status) : status}
          {f.id && f.status !== "failed" && (
            <span className={`doc-badge ${f.mode}`}>{f.mode === "retained" ? "Saved" : `Temporary · ${timeLeft(expires)}`}</span>
          )}
        </small>
      </span>
      {f.id && f.status === "failed" && (
        <button type="button" className="att-act" aria-label={`Retry ${f.name}`} title="Retry" onClick={() => onRetry(f)}>
          <Icon name="refresh" size={13} />
        </button>
      )}
      {f.id && f.status === "ready" && (canSave || f.mode === "retained") && (
        <button type="button" className={`att-act${f.mode === "retained" ? " on" : ""}`} aria-pressed={f.mode === "retained"}
                title={f.mode === "retained" ? "Saved for future chats (click to make temporary)" : "Save for future chats"}
                aria-label={f.mode === "retained" ? `Make ${f.name} temporary` : `Save ${f.name} for future chats`}
                onClick={() => onRetain(f, f.mode !== "retained")}>
          <Icon name="pin" size={13} />
        </button>
      )}
      {(f.id || f.status === "failed") && (
        <button type="button" className="att-remove" aria-label={`Remove ${f.name} from this chat`} onClick={() => onRemove(f)}>
          <Icon name="x" size={12} />
        </button>
      )}
    </li>
  );
}

function SavedDialog({ onClose, onAttach, attachedIds }) {
  const ref = useRef(null);
  const [lib, setLib] = useState(null);
  const [error, setError] = useState("");
  const load = () => api.docLibrary().then(setLib).catch((e) => setError(e.message));
  useEffect(() => { const d = ref.current; d?.showModal(); load(); return () => d?.close(); }, []);
  async function remove(f) {
    if (!window.confirm(`Delete "${f.name}" from your saved documents? It is removed from every chat.`)) return;
    try { await api.docDeleteSaved(f.id); load(); } catch (e) { setError(e.message); }
  }
  return (
    <dialog ref={ref} className="dialog wide" onClose={onClose} onCancel={onClose} aria-labelledby="saved-title">
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id="saved-title"><Icon name="folder" size={18} /> Saved documents</h2>
          <button className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="x" /></button>
        </div>
        {lib && <p className="hint">{size(lib.used_bytes)} of {size(lib.quota_bytes)} used. Saved documents stay until you delete them.</p>}
        {error && <p className="msg-error">{error}</p>}
        {lib && !lib.files.length && <p className="hint">Nothing saved yet. Use the pin on a file in a chat to save it.</p>}
        <ul className="saved-list">
          {lib?.files.map((f) => (
            <li key={f.id}>
              <Icon name="file" size={16} />
              <span><b>{f.name}</b><small>{size(f.size)}{f.pages ? ` · ${f.pages} pages` : ""}</small></span>
              <button className="btn btn-ghost btn-sm" disabled={attachedIds.includes(f.id)} onClick={() => onAttach(f)}>
                {attachedIds.includes(f.id) ? "In this chat" : "Add to chat"}</button>
              <button className="icon-btn" aria-label={`Delete ${f.name}`} onClick={() => remove(f)}><Icon name="trash" size={16} /></button>
            </li>
          ))}
        </ul>
      </div>
    </dialog>
  );
}

export default function DocumentChat({ sid, onSid, onChanged, onNew, onDeleted, sidebarOpen, onOpenSidebar, onUsage }) {
  const [cfg, setCfg] = useState(null);
  const [session, setSession] = useState(null);
  const [messages, setMessages] = useState([]);
  const [pending, setPending] = useState([]);            // uploads not yet known to the server
  const [status, setStatus] = useState(sid ? "loading" : "ready");
  const [text, setText] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [savedOpen, setSavedOpen] = useState(false);
  const [editing, setEditing] = useState(null);         // the last question's text while it is being edited
  const fileRef = useRef(null);
  const abortRef = useRef(null);
  const scroller = useRef(null);
  const sidRef = useRef(sid);
  sidRef.current = sid;

  useEffect(() => { api.docConfig().then(setCfg).catch(() => {}); }, []);
  const supportLinks = useSupportLinks({ doc_session_id: sid || "" });
  // "Ask support about this answer": the server copies the answer (and only what the user then picks) from this chat
  const askSupport = useCallback((mid) => {
    window.location.hash = `#/support/new?doc=${encodeURIComponent(sidRef.current)}&dmsg=${encodeURIComponent(mid)}`;
  }, []);

  const refresh = useCallback(async (id = sidRef.current) => {
    if (!id) return;
    try { setSession(await api.docSession(id)); }
    catch (e) { if (e.status === 404) setStatus("missing"); }
  }, []);

  useEffect(() => {                                     // open a chat (or a blank one)
    let live = true;
    setError(""); setPending([]);
    if (!sid) { setSession(null); setMessages([]); setStatus("ready"); return undefined; }
    if (session?.id === sid) return undefined;          // just created here: already loaded
    setStatus("loading");
    Promise.all([api.docSession(sid), api.docMessages(sid)])
      .then(([s, m]) => { if (!live) return; setSession(s); setMessages(m.messages.map((x) => ({ ...x, key: x.id }))); setStatus("ready"); })
      .catch((e) => live && setStatus(e.status === 404 ? "missing" : "error"));
    return () => { live = false; };
  }, [sid]); // eslint-disable-line react-hooks/exhaustive-deps

  const files = session?.files || [];
  const reading = files.some((f) => f.status === "uploaded" || f.status === "processing");
  useEffect(() => {                                     // poll while files are being read
    if (!reading) return undefined;
    const t = setTimeout(() => refresh(), 1500);
    return () => clearTimeout(t);
  }, [reading, session, refresh]);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages]);

  async function ensureSession() {
    if (sidRef.current) return sidRef.current;
    const s = await api.docCreate();
    sidRef.current = s.id;
    setSession(s);
    onSid(s.id);
    return s.id;
  }

  async function attach(list) {
    const picked = [...(list || [])];
    if (!picked.length) return;
    setError("");
    let id;
    try { id = await ensureSession(); } catch (e) { setError(e.message); return; }
    const added = picked.map((f) => ({ key: Math.random().toString(36).slice(2), name: f.name, size: f.size, status: "uploading" }));
    setPending((cur) => [...cur, ...added]);
    await Promise.all(picked.map(async (f, i) => {
      try {
        await api.docUpload(id, f);
        setPending((cur) => cur.filter((x) => x.key !== added[i].key));
      } catch (e) {
        setPending((cur) => cur.map((x) => (x.key === added[i].key ? { ...x, status: "failed", error: e.message } : x)));
      }
    }));
    refresh(id);
    onChanged?.();
  }

  async function act(fn) {
    setError("");
    try { await fn(); } catch (e) { setError(e.message); }
    refresh();
  }

  // replaceLast: regenerate or edit - the chat's last question and its answer are replaced (here and on the server).
  async function send(q, { replaceLast = false } = {}) {
    const question = (q ?? text).trim();
    if (!question || streaming) return;
    if (q == null) setText("");
    setError("");
    setEditing(null);
    let id;
    try { id = await ensureSession(); } catch (e) { setError(e.message); return; }
    const key = Math.random().toString(36).slice(2);
    setMessages((m) => {
      let cut = m.length;
      if (replaceLast) for (let i = m.length - 1; i >= 0; i -= 1) if (m[i].role === "user") { cut = i; break; }
      return [...m.slice(0, cut), { key: `u${key}`, role: "user", text: question },
              { key, role: "assistant", text: "", streaming: true, stage: "Thinking" }];
    });
    const patch = (fn) => setMessages((m) => m.map((x) => (x.key === key ? { ...x, ...fn(x) } : x)));
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setStreaming(true);
    try {
      await streamDocChat(id, question, {
        signal: ctrl.signal,
        replaceLast,
        onMessage: (d) => patch(() => ({ id: d.id })),
        onStatus: (s) => patch(() => ({ stage: s.text })),
        onToken: (t) => patch((x) => ({ text: x.text + t })),
        onReplace: (t) => patch(() => ({ text: t })),
        onSources: (s) => patch(() => ({ sources: s })),
        onVerification: (v) => patch(() => ({ unsupported: v.unsupported })),
        onUsage: (u) => onUsage?.(u?.usage || null),
      });
      patch(() => ({ streaming: false }));
    } catch (e) {
      patch(() => ({ streaming: false, ...(e.name === "AbortError" ? { stopped: true } : { error: e.message }) }));
    } finally {
      setStreaming(false);
      abortRef.current = null;
      onChanged?.();
      refresh(id);
    }
  }

  async function rate(m, rating) {
    const next = m.feedback === rating ? null : rating;      // a second click takes it back
    const set = (v) => setMessages((all) => all.map((x) => (x.key === m.key ? { ...x, feedback: v } : x)));
    set(next);
    try { await api.docFeedback(sid, m.id, next); } catch (e) { set(m.feedback); setError(e.message); }
  }

  const lastUser = [...messages].reverse().find((x) => x.role === "user");
  const regenerate = () => lastUser && send(lastUser.text, { replaceLast: true });

  async function deleteChat() {
    if (!sid || !window.confirm("Delete this chat? Its temporary files and answers are deleted now; saved documents stay in your library.")) return;
    try { await api.docDelete(sid); onDeleted?.(sid); } catch (e) { setError(e.message); }
  }

  const accept = (cfg?.extensions || []).join(",");
  const hours = cfg?.retention_hours ?? session?.retention_hours ?? 24;
  const empty = status === "ready" && !messages.length;
  const chips = [...files, ...pending];
  const composer = (
    <form className="composer doc-composer" onSubmit={(e) => { e.preventDefault(); send(); }}
          onDragOver={(e) => { if (e.dataTransfer?.types?.includes("Files")) e.preventDefault(); }}
          onDrop={(e) => { if (e.dataTransfer?.files?.length) { e.preventDefault(); attach(e.dataTransfer.files); } }}>
      {chips.length > 0 && (
        <ul className="attachments" aria-label="Documents in this chat">
          {chips.map((f) => (
            <FileChip key={f.id || f.key} f={f} expires={session?.expires_at} canSave={cfg?.save_enabled !== false}
                      onRemove={(x) => (x.id ? act(() => api.docRemoveFile(sid, x.id)) : setPending((c) => c.filter((p) => p.key !== x.key)))}
                      onRetain={(x, keep) => act(() => api.docRetain(sid, x.id, keep))}
                      onRetry={(x) => act(() => api.docRetry(sid, x.id))} />
          ))}
        </ul>
      )}
      <label htmlFor="doc-input" className="sr-only">Ask about your documents</label>
      <textarea id="doc-input" rows={1} value={text} maxLength={4000} enterKeyHint="send"
                placeholder={chips.length ? "Ask anything about these documents" : "Attach a document, then ask about it"}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
      <div className="composer-bar">
        <div className="composer-tools">
          <button type="button" className="tool-btn" aria-label="Attach files" title="Attach PDF, Word, Excel, CSV, text or images"
                  disabled={files.length + pending.length >= (cfg?.max_files || 10)} onClick={() => fileRef.current?.click()}>
            <Icon name="plus" size={18} />
          </button>
          <input ref={fileRef} type="file" multiple hidden accept={accept}
                 onChange={(e) => { attach(e.target.files); e.target.value = ""; }} />
          <button type="button" className="mode-btn" onClick={() => setSavedOpen(true)}>
            <Icon name="folder" size={15} />Saved documents
          </button>
        </div>
        {streaming ? (
          <button type="button" className="send-btn stop" aria-label="Stop generating" onClick={() => abortRef.current?.abort()}>
            <span className="stop-square" />
          </button>
        ) : (
          <button type="submit" className="send-btn" aria-label="Send" disabled={!text.trim()}><Icon name="send" size={18} /></button>
        )}
      </div>
    </form>
  );

  return (
    <div className={`chat-main doc-chat${empty ? " is-empty" : ""}`}>
      <header className="topbar">
        {!sidebarOpen && (
          <button className="icon-btn" aria-label="Open sidebar" onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>
        )}
        <h1 className="top-title" title={session?.title || "Document Chat"}>{session?.title || "Document Chat"}</h1>
        {session?.expires_at && files.some((f) => f.mode !== "retained") && (
          <span className="doc-expiry" title="Temporary files and this chat are deleted after this much inactivity">
            <Icon name="pulse" size={14} />Deleted in {timeLeft(session.expires_at)} if unused
          </span>
        )}
        <button className="icon-btn" aria-label="New document chat" title="New document chat" onClick={onNew}><Icon name="compose" size={20} /></button>
        {sid && <button className="icon-btn" aria-label="Delete this chat" title="Delete this chat" onClick={deleteChat}><Icon name="trash" size={18} /></button>}
      </header>

      <div className="thread-scroll" ref={scroller}>
        {status === "loading" && <div className="thread"><p className="thinking" role="status"><span className="dots"><i /><i /><i /></span>Loading chat</p></div>}
        {(status === "missing" || status === "error") && (
          <div className="thread"><p className="msg-error center">
            {status === "missing" ? "This chat has expired or was deleted. Its temporary files are no longer kept." : "The chat could not be loaded."}</p></div>
        )}
        {empty && (
          <div className="hero">
            <span className="logo xl" aria-hidden="true"></span>
            <h2>Chat with your documents</h2>
            <p className="doc-intro">
              Upload a sanction letter, policy, bank statement or financials and ask anything, or have it explained,
              summarized or drafted into a customer email. Every fact comes from your files, with its file and page.
            </p>
            <div className="hero-composer">{composer}</div>
            <p className="doc-privacy">
              <Icon name="shield" size={14} /> Files are read on our server and are <b>temporary</b>: this chat and its files are
              deleted {hours} hours after its last use, unless you save a file (pin). To answer, the AI model is sent the
              document text (the whole document, or the relevant parts of a long one).
            </p>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s.label} className="suggestion" disabled={!files.some((f) => f.status === "ready") || streaming}
                        onClick={() => send(s.text)}><b>{s.label}</b><span>{s.text}</span></button>
              ))}
            </div>
            {error && <p className="msg-error">{error}</p>}
          </div>
        )}
        {!empty && status === "ready" && (
          <div className="thread">
            {messages.map((m, i) => {
              const isLast = i === messages.length - 1;
              if (m.role !== "user") {
                return <Answer key={m.key} m={m} sid={sid} isLast={isLast} busy={streaming} onRegenerate={regenerate} onRate={rate}
                               supportLink={m.id ? supportLinks[String(m.id)] : null} onAskSupport={askSupport} />;
              }
              const editable = m === lastUser && !streaming;
              return (
                <div key={m.key} className="msg user">
                  <div className="user-col">
                    {editable && editing != null ? (
                      <form className="doc-edit" onSubmit={(e) => { e.preventDefault(); if (editing.trim()) send(editing, { replaceLast: true }); }}>
                        <label htmlFor="doc-edit-input" className="sr-only">Edit your question</label>
                        <textarea id="doc-edit-input" value={editing} maxLength={4000} rows={3} autoFocus
                                  onChange={(e) => setEditing(e.target.value)}
                                  onKeyDown={(e) => {
                                    if (e.key === "Escape") setEditing(null);
                                    else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (editing.trim()) send(editing, { replaceLast: true }); }
                                  }} />
                        <div className="doc-edit-bar">
                          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>Cancel</button>
                          <button type="submit" className="btn btn-sm" disabled={!editing.trim()}>Send</button>
                        </div>
                      </form>
                    ) : (
                      <>
                        <div className="bubble">{m.text}</div>
                        {editable && (
                          <div className="msg-actions">
                            <button className="icon-btn subtle" aria-label="Edit question" title="Edit question"
                                    onClick={() => setEditing(m.text)}><Icon name="edit" size={15} /></button>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {!empty && status === "ready" && (
        <div className="composer-wrap">
          {error && <p className="msg-error">{error}</p>}
          {composer}
          <p className="fineprint">Facts come from your documents (general explanations are marked) and can still be wrong: check the cited page.</p>
        </div>
      )}
      {savedOpen && (
        <SavedDialog attachedIds={files.map((f) => f.id)} onClose={() => setSavedOpen(false)}
                     onAttach={async (f) => {
                       try { const id = await ensureSession(); await api.docAttachSaved(id, f.id); refresh(id); onChanged?.(); }
                       catch (e) { setError(e.message); }
                     }} />
      )}
    </div>
  );
}
