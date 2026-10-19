import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, streamDocChat } from "../api.js";
import Icon from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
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

function PassageDialog({ src, onClose }) {
  const ref = useRef(null);
  useEffect(() => { const d = ref.current; d?.showModal(); return () => d?.close(); }, []);
  return (
    <dialog ref={ref} className="dialog wide" onClose={onClose} onCancel={onClose} aria-labelledby="dsrc-title">
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id="dsrc-title"><Icon name="file" size={18} /> {src.file}</h2>
          <button className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="x" /></button>
        </div>
        <p className="hint">{[src.ref, src.label].filter(Boolean).join(" · ")}</p>
        <p className="hint">The passage the answer used:</p>
        <blockquote className="excerpt">{src.excerpt || "No excerpt available."}</blockquote>
      </div>
    </dialog>
  );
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

function Answer({ m }) {
  const [src, setSrc] = useState(null);
  const openCite = useCallback((ref) => setSrc((m.sources || []).find((s) => s.ref === ref) || null), [m.sources]);
  return (
    <div className="msg assistant kind-answer">
      <span className={`logo${m.streaming ? " live" : ""}`} aria-hidden="true">₹</span>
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
        {src && <PassageDialog src={src} onClose={() => setSrc(null)} />}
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
  const fileRef = useRef(null);
  const abortRef = useRef(null);
  const scroller = useRef(null);
  const sidRef = useRef(sid);
  sidRef.current = sid;

  useEffect(() => { api.docConfig().then(setCfg).catch(() => {}); }, []);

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

  async function send(q) {
    const question = (q ?? text).trim();
    if (!question || streaming) return;
    setText("");
    setError("");
    let id;
    try { id = await ensureSession(); } catch (e) { setError(e.message); return; }
    const key = Math.random().toString(36).slice(2);
    setMessages((m) => [...m, { key: `u${key}`, role: "user", text: question },
                        { key, role: "assistant", text: "", streaming: true, stage: "Thinking" }]);
    const patch = (fn) => setMessages((m) => m.map((x) => (x.key === key ? { ...x, ...fn(x) } : x)));
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setStreaming(true);
    try {
      await streamDocChat(id, question, {
        signal: ctrl.signal,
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
            <span className="logo xl" aria-hidden="true">₹</span>
            <h2>Chat with your documents</h2>
            <p className="doc-intro">
              Upload a sanction letter, policy, bank statement or financials and ask anything. Answers come only from
              your files, with the file and page for every fact.
            </p>
            <div className="hero-composer">{composer}</div>
            <p className="doc-privacy">
              <Icon name="shield" size={14} /> Files are read on our server and are <b>temporary</b>: this chat and its files are
              deleted {hours} hours after its last use, unless you save a file (pin). Only the passages needed for an answer are
              sent to the AI model.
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
            {messages.map((m) => (m.role === "user"
              ? <div key={m.key} className="msg user"><div className="user-col"><div className="bubble">{m.text}</div></div></div>
              : <Answer key={m.key} m={m} />))}
          </div>
        )}
      </div>

      {!empty && status === "ready" && (
        <div className="composer-wrap">
          {error && <p className="msg-error">{error}</p>}
          {composer}
          <p className="fineprint">Answers come only from your documents and can still be wrong: check the cited page.</p>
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
