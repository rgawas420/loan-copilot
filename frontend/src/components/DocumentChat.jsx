import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { api, streamDocChat } from "../api.js";
import { withoutCites } from "../sources.js";
import { useVoice } from "../voice/useVoice.js";
import { MicButton, VoiceBar } from "../voice/VoiceControls.jsx";
import Icon from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
import SupportNote, { useSupportLinks } from "./SupportNote.jsx";
import VerificationStatus from "./VerificationStatus.jsx";
import "./document-chat.css";

import { t as tr } from "../i18n.js";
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
    <dialog ref={ref} className="dialog wide doc-sheet" onClose={onClose} onCancel={onClose} aria-labelledby="dsrc-title">
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id="dsrc-title"><Icon name="file" size={18} /> {src.file}</h2>
          <button className="icon-btn" aria-label={tr("Close")} onClick={onClose}><Icon name="x" /></button>
        </div>
        {!page ? (
          <>
            <p className="hint">{[src.ref, src.label].filter(Boolean).join(" · ")}</p>
            <p className="hint">{tr("The passage the answer used:")}</p>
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
      <h4>{tr("Sources")}</h4>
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

function Answer({ m, sid, isAdmin, isLast, busy, onRegenerate, onRate, onDownload, supportLink, onAskSupport }) {
  const canAsk = m.id && !m.error && !m.streaming;
  const [src, setSrc] = useState(null);
  const [copied, copy] = useCopy();
  const [saving, setSaving] = useState(false);
  const openCite = useCallback((ref) => setSrc((m.sources || []).find((s) => s.ref === ref) || null), [m.sources]);
  const text = isAdmin ? m.text : withoutCites(m.text);   // sources and their [D#] markers: admins only
  return (
    <div className="msg assistant kind-answer">
      <span className={`logo${m.streaming ? " live" : ""}`} aria-hidden="true"></span>
      <div className="msg-body">
        {m.streaming && !m.text && (
          <p className="thinking" role="status"><span className="dots"><i /><i /><i /></span>{m.stage || "Thinking"}</p>
        )}
        {text && <Markdown text={text} streaming={m.streaming} onCite={m.streaming || !isAdmin ? null : openCite} />}
        {!m.streaming && <VerificationStatus v={m.verification_status} />}
        {m.unsupported?.length > 0 && (
          <p className="msg-flag">Check these figures against the document: {m.unsupported.join(", ")}</p>
        )}
        {m.error && (
          <div className="msg-alert" role="alert"><Icon name="alert" size={18} /><div><b>{tr("Something went wrong.")}</b><p>{m.error}</p></div></div>
        )}
        {!m.streaming && isAdmin && <Sources sources={m.sources} onOpen={setSrc} />}
        {!m.streaming && m.files?.length > 0 && (       /* the user's own files this answer used */
          <p className="doc-used" title={m.files.join(", ")}>From: {m.files.map((n) => shortName(n, 32)).join(", ")}</p>
        )}
        {!m.streaming && (m.text || m.error) && (
          <div className={`msg-actions${isLast ? " show" : ""}`}>
            {m.id && !m.error && (
              <>
                <button className={`icon-btn subtle${m.feedback === "up" ? " on" : ""}`} aria-pressed={m.feedback === "up"}
                        aria-label={tr("Good response")} title={tr("Good response")} onClick={() => onRate(m, "up")}><Icon name="up" size={16} /></button>
                <button className={`icon-btn subtle${m.feedback === "down" ? " on" : ""}`} aria-pressed={m.feedback === "down"}
                        aria-label={tr("Bad response")} title={tr("Bad response")} onClick={() => onRate(m, "down")}><Icon name="down" size={16} /></button>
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
              <button className="icon-btn subtle" aria-label={saving ? "Preparing PDF" : "Download as PDF report"}
                      title={saving ? "Preparing PDF…" : "Download as PDF report"} disabled={saving}
                      onClick={async () => { setSaving(true); try { await onDownload(m); } finally { setSaving(false); } }}>
                <Icon name="download" size={16} /></button>
            )}
            {canAsk && (
              <button className="icon-btn subtle" aria-label={tr("Ask support about this answer")} title={tr("Ask support about this answer")}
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

// Attached files, like the ChatGPT app: a single row of compact chips above the text box (type, a shortened name and
// one word of status), and a Files panel (a bottom sheet on a phone) with everything else: full name, size, pages,
// temporary or saved, the error of a failed file, retry, save and remove.
const BUSY = new Set(["uploading", "uploaded", "processing"]);
const TYPES = { pdf: "PDF", doc: "DOC", docx: "DOC", xls: "XLS", xlsx: "XLS", xlsb: "XLS", xlsm: "XLS", csv: "CSV",
                txt: "TXT", md: "TXT", png: "IMG", jpg: "IMG", jpeg: "IMG", webp: "IMG", gif: "IMG", tif: "IMG", tiff: "IMG", bmp: "IMG" };

function fileType(name) {
  const dot = name.lastIndexOf(".");
  const ext = dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
  return TYPES[ext] || (ext ? ext.slice(0, 4).toUpperCase() : "FILE");
}

// "9paisa_Professional_GSTR3B_Credit_Appraisal.pdf" -> "9paisa_Profess…praisal.pdf": the start and the extension stay
function shortName(name, max = 24) {
  if (name.length <= max) return name;
  const dot = name.lastIndexOf(".");
  const ext = dot > 0 && name.length - dot <= 6 ? name.slice(dot) : "";
  const base = ext ? name.slice(0, dot) : name;
  const keep = Math.max(max - ext.length - 1, 6);
  const tail = Math.floor(keep * 0.45);                 // the end often tells similar files apart (…_GSTR3B, …_Report)
  return `${base.slice(0, keep - tail)}…${tail ? base.slice(-tail) : ""}${ext}`;
}

function TypeIcon({ f }) {
  const t = fileType(f.name);
  return (
    <span className={`doc-type t-${t.toLowerCase()}`} aria-hidden="true">
      {BUSY.has(f.status) ? <span className="spinner" /> : f.status === "failed" ? <Icon name="alert" size={15} /> : t}
      {f.mode === "retained" && f.status === "ready" && <span className="doc-saved-mark"><Icon name="pin" size={9} /></span>}
    </span>
  );
}

// A phone's chips are narrower: their names are shortened more, so CSS never cuts them a second time.
const NARROW = "(max-width:600px)";
const watchNarrow = (cb) => { const m = window.matchMedia(NARROW); m.addEventListener("change", cb); return () => m.removeEventListener("change", cb); };
const useNarrow = () => useSyncExternalStore(watchNarrow, () => window.matchMedia(NARROW).matches, () => false);

function Chip({ f, onOpen, onRemove }) {
  const narrow = useNarrow();
  const failed = f.status === "failed";
  const state = failed ? "Failed" : f.superseded_by ? "Replaced" : BUSY.has(f.status) ? STATUS[f.status] : f.pages ? `${f.pages} pages` : size(f.size);
  return (
    <li className={`doc-chip ${f.status}${f.superseded_by ? " superseded" : ""}`}>
      <button type="button" className="doc-chip-main" title={f.name} onClick={() => onOpen(f)}
              aria-label={`${f.name}, ${failed ? "failed" : (STATUS[f.status] || f.status).toLowerCase()}${f.mode === "retained" ? ", saved" : ""}: show details`}>
        <TypeIcon f={f} />
        <span className="doc-chip-text"><b>{shortName(f.name, narrow ? 15 : 22)}</b><small>{state}</small></span>
      </button>
      {(f.id || failed) && (
        <button type="button" className="doc-chip-x" aria-label={`Remove ${f.name} from this chat`} title={tr("Remove")} onClick={() => onRemove(f)}>
          <Icon name="x" size={12} />
        </button>
      )}
    </li>
  );
}

function FileRow({ f, expires, canSave, focused, onRemove, onRetain, onRetry, onUseAgain, files = [] }) {
  const ref = useRef(null);
  useEffect(() => { if (focused) ref.current?.scrollIntoView({ block: "nearest" }); }, [focused]);
  const failed = f.status === "failed";
  return (
    <li ref={ref} className={`doc-row ${f.status}${focused ? " focused" : ""}`}>
      <TypeIcon f={f} />
      <span className="doc-row-text">
        <b>{f.name}</b>
        <small>
          {[size(f.size), f.pages ? `${f.pages} pages` : "", STATUS[f.status] || f.status].filter(Boolean).join(" · ")}
          {f.id && !failed && (
            <span className={`doc-badge ${f.mode}`}>{f.mode === "retained" ? "Saved" : `Temporary · ${timeLeft(expires)}`}</span>
          )}
        </small>
        {failed && <span className="doc-row-error">{f.error || "This file could not be read."}</span>}
        {f.superseded_by && (
          <span className="doc-row-note">
            Replaced by {files.find((x) => x.id === f.superseded_by)?.name || "a newer copy"}: kept, not used for answers.
          </span>
        )}
      </span>
      <span className="doc-row-acts">
        {f.superseded_by && onUseAgain && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onUseAgain(f)}>{tr("Use again")}</button>
        )}
        {f.id && failed && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onRetry(f)}><Icon name="refresh" size={14} />{tr("Retry")}</button>
        )}
        {f.id && f.status === "ready" && (canSave || f.mode === "retained") && (
          <button type="button" className={`icon-btn subtle${f.mode === "retained" ? " on" : ""}`} aria-pressed={f.mode === "retained"}
                  title={f.mode === "retained" ? "Saved for future chats (click to make temporary)" : "Save for future chats"}
                  aria-label={f.mode === "retained" ? `Make ${f.name} temporary` : `Save ${f.name} for future chats`}
                  onClick={() => onRetain(f, f.mode !== "retained")}><Icon name="pin" size={16} /></button>
        )}
        {(f.id || failed) && (
          <button type="button" className="icon-btn subtle" aria-label={`Remove ${f.name} from this chat`} title={tr("Remove from this chat")}
                  onClick={() => onRemove(f)}><Icon name="x" size={16} /></button>
        )}
      </span>
    </li>
  );
}

function FilesDialog({ files, focus, expires, canSave, canAdd, max, onClose, onAdd, onSaved, ...acts }) {
  const ref = useRef(null);
  useEffect(() => { const d = ref.current; d?.showModal(); return () => d?.close(); }, []);
  const temporary = files.some((f) => f.id && f.mode !== "retained");
  return (
    <dialog ref={ref} className="dialog wide doc-sheet" onClose={onClose} onCancel={onClose} aria-labelledby="dfiles-title">
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id="dfiles-title"><Icon name="file" size={18} /> Files in this chat ({files.length})</h2>
          <button className="icon-btn" aria-label={tr("Close")} onClick={onClose}><Icon name="x" /></button>
        </div>
        <div className="doc-files-tools">
          <button type="button" className="btn btn-sm" disabled={!canAdd} onClick={onAdd}><Icon name="plus" size={15} />{tr("Add files")}</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onSaved}><Icon name="folder" size={15} />{tr("Saved documents")}</button>
          <span className="hint">{files.length} of {max}</span>
        </div>
        {temporary && expires && (
          <p className="hint">Temporary files and this chat are deleted {timeLeft(expires)} after its last use. Pin a file to keep it for future chats.</p>
        )}
        {files.length ? (
          <ul className="doc-rows">
            {files.map((f) => <FileRow key={f.id || f.key} f={f} expires={expires} canSave={canSave}
                                       focused={focus != null && (f.id || f.key) === focus} files={files} {...acts} />)}
          </ul>
        ) : <p className="hint">{tr("No files in this chat yet.")}</p>}
      </div>
    </dialog>
  );
}

// Closes a menu on a click or tap outside it, or on Escape.
function useDismiss(open, setOpen) {
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const out = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", out);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", out); document.removeEventListener("keydown", esc); };
  }, [open, setOpen]);
  return ref;
}

const TOUCH = typeof window !== "undefined" && window.matchMedia?.("(pointer:coarse)").matches;
const UNDO_MS = 5000;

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
    <dialog ref={ref} className="dialog wide doc-sheet" onClose={onClose} onCancel={onClose} aria-labelledby="saved-title">
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id="saved-title"><Icon name="folder" size={18} /> Saved documents</h2>
          <button className="icon-btn" aria-label={tr("Close")} onClick={onClose}><Icon name="x" /></button>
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

export default function DocumentChat({ sid, isAdmin = false, onSid, onChanged, onNew, onDeleted, sidebarOpen, onOpenSidebar, onUsage }) {
  const [cfg, setCfg] = useState(null);
  const [session, setSession] = useState(null);
  const [messages, setMessages] = useState([]);
  const [loanCase, setLoanCase] = useState(null);      // the chat's customer case: loan type, customer (no figures)
  const [pending, setPending] = useState([]);            // uploads not yet known to the server
  const [status, setStatus] = useState(sid ? "loading" : "ready");
  const [text, setText] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [savedOpen, setSavedOpen] = useState(false);
  const [editing, setEditing] = useState(null);         // the last question's text while it is being edited
  const [filesOpen, setFilesOpen] = useState(false);    // the Files panel: true, or the file (id or key) to show
  const [addOpen, setAddOpen] = useState(false);        // the "+" menu
  const [moreOpen, setMoreOpen] = useState(false);      // the header's "..." menu (phones)
  const [hidden, setHidden] = useState([]);             // files removed a moment ago: gone here, removed after Undo time
  const [undo, setUndo] = useState(null);               // the last of them: { id, name }
  const [dragging, setDragging] = useState(false);
  const removals = useRef(new Map());                   // file id -> { timer, sid }
  const addRef = useDismiss(addOpen, setAddOpen);
  const moreRef = useDismiss(moreOpen, setMoreOpen);
  const fileRef = useRef(null);
  const cameraRef = useRef(null);
  const inputRef = useRef(null);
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
    if (!sid) { setSession(null); setMessages([]); setLoanCase(null); setStatus("ready"); return undefined; }
    if (session?.id === sid) return undefined;          // just created here: already loaded
    setStatus("loading");
    Promise.all([api.docSession(sid), api.docMessages(sid)])
      .then(([s, m]) => { if (!live) return; setSession(s); setMessages(m.messages.map((x) => ({ ...x, key: x.id }))); setLoanCase(m.case || null); setStatus("ready"); })
      .catch((e) => live && setStatus(e.status === 404 ? "missing" : "error"));
    return () => { live = false; };
  }, [sid]); // eslint-disable-line react-hooks/exhaustive-deps

  const files = session?.files || [];
  const reading = files.some((f) => f.status === "uploaded" || f.status === "processing");
  const shown = files.filter((f) => !hidden.includes(f.id));
  const chips = [...pending, ...shown];                 // uploads on their way first: they appear at once
  const maxFiles = cfg?.max_files || 10;
  const readyCount = shown.filter((f) => f.status === "ready").length;
  const stillReading = chips.filter((f) => BUSY.has(f.status));
  const waitForFiles = stillReading.length > 0 && readyCount === 0;   // nothing readable yet: Send waits
  useEffect(() => {                                     // poll while files are being read
    if (!reading) return undefined;
    const t = setTimeout(() => refresh(), 1500);
    return () => clearTimeout(t);
  }, [reading, session, refresh]);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages]);

  useLayoutEffect(() => {                               // the text box grows with the text, up to the CSS max-height
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [text]);

  // Removing a file: it leaves the chat here at once, and on the server after the Undo time (or at once before a
  // question is sent, or when the chat is left), so Undo needs nothing from the server.
  const commitRemove = useCallback(async (fid) => {
    const r = removals.current.get(fid);
    if (!r) return;
    clearTimeout(r.timer);
    removals.current.delete(fid);
    try { await api.docRemoveFile(r.sid, fid); } catch (e) { setError(e.message); }
    if (r.sid === sidRef.current) await refresh(r.sid);
    setHidden((h) => h.filter((x) => x !== fid));
    setUndo((u) => (u?.id === fid ? null : u));
  }, [refresh]);
  const flushRemovals = useCallback(() => Promise.all([...removals.current.keys()].map(commitRemove)), [commitRemove]);
  useEffect(() => () => { flushRemovals(); }, [sid, flushRemovals]);

  function removeFile(f) {
    if (!f.id) { setPending((c) => c.filter((p) => p.key !== f.key)); return; }   // an upload that never arrived
    removals.current.set(f.id, { sid: sidRef.current, timer: setTimeout(() => commitRemove(f.id), UNDO_MS) });
    setHidden((h) => [...h, f.id]);
    setUndo({ id: f.id, name: f.name });
  }

  function undoRemove() {
    const r = undo && removals.current.get(undo.id);
    if (r) { clearTimeout(r.timer); removals.current.delete(undo.id); }
    setHidden((h) => h.filter((x) => x !== undo?.id));
    setUndo(null);
  }
  useEffect(() => {                                     // the Undo offer goes with its timer
    if (!undo) return undefined;
    const t = setTimeout(() => setUndo((u) => (u === undo ? null : u)), UNDO_MS);
    return () => clearTimeout(t);
  }, [undo]);

  async function ensureSession() {
    if (sidRef.current) return sidRef.current;
    const s = await api.docCreate();
    sidRef.current = s.id;
    setSession(s);
    onSid(s.id);
    return s.id;
  }

  async function attach(list) {
    let picked = [...(list || [])];
    if (!picked.length) return;
    setError("");
    const room = maxFiles - chips.length;
    if (picked.length > room) {
      setError(room > 0 ? `A chat holds up to ${maxFiles} files: ${picked.length - room} of these were not added.`
                        : `This chat already has ${maxFiles} files. Remove one to add another.`);
      picked = picked.slice(0, Math.max(room, 0));
      if (!picked.length) return;
    }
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
  // via: "voice" when the question was spoken (answer monitoring marks it)
  async function send(q, { replaceLast = false, via = "" } = {}) {
    const question = (q ?? text).trim();
    if (!question || streaming || waitForFiles) return;
    if (q == null) setText("");
    setError("");
    setEditing(null);
    let id;
    try { id = await ensureSession(); } catch (e) { setError(e.message); return; }
    await flushRemovals();                              // a file just removed is not read for this question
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
        via,
        onMessage: (d) => patch(() => ({ id: d.id, files: d.files || [], verification_status: d.verification_status })),
        onCase: (c) => setLoanCase(c),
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

  async function downloadPdf(m) {
    setError("");
    try {
      const { blob, name } = await api.docAnswerPdf(sid, m.id);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    } catch (e) { setError(e.message); }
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
  const full = chips.length >= maxFiles;
  const camera = TOUCH && (cfg?.extensions || []).some((x) => /^\.(jpe?g|png)$/i.test(x));
  const expiring = session?.expires_at && shown.some((f) => f.mode !== "retained");
  const openFiles = (f) => { setAddOpen(false); setMoreOpen(false); setFilesOpen(f ? (f.id || f.key) : true); };
  const openSaved = () => { setAddOpen(false); setMoreOpen(false); setFilesOpen(false); setSavedOpen(true); };
  const pickFiles = (ref) => { setAddOpen(false); ref.current?.click(); };
  const hint = waitForFiles ? `Reading ${stillReading.length === 1 ? "your document" : `${stillReading.length} documents`}… you can ask once one is ready.`
    : stillReading.length ? `Still reading ${stillReading.map((f) => shortName(f.name, 28)).join(", ")}: this answer will not use ${stillReading.length === 1 ? "it" : "them"}.`
    : "";
  // Voice (VOICE_ASSISTANT_PROMPT.md stage 6): a spoken question goes through this chat's own send, its answer is
  // spoken once complete; while nothing is readable yet the question waits, and the partner is told so once.
  const voiceMessages = useMemo(() => messages.map((x) => (x.role === "assistant" ? { ...x, kind: "answer" } : x)),
    [messages]);
  const voice = useVoice({
    convKey: sid, langKey: sid ? `doc:${sid}` : null, messages: voiceMessages, busy: streaming || waitForFiles, send: (q) => send(q, { via: "voice" }),
    stop: () => abortRef.current?.abort(), mode: "doc", modes: ["doc"],
    waiting: waitForFiles ? "Still reading your document. I will ask as soon as it is ready." : null,
  });
  const composer = (
    <>
    <VoiceBar voice={voice} title="Document Chat" />
    <form className={`composer doc-composer${chips.length ? " has-files" : ""}`} onSubmit={(e) => { e.preventDefault(); send(); }}
          onClick={(e) => { if (e.target === e.currentTarget) inputRef.current?.focus(); }}>
      {undo && (
        <div className="doc-toast" role="status">
          <span>Removed {shortName(undo.name, 30)}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={undoRemove}>{tr("Undo")}</button>
        </div>
      )}
      {session?.suggestions?.[0] && (() => {             /* a newer copy of a file already here: the partner decides */
        const s = session.suggestions[0];
        return (
          <div className="doc-version" role="status">
            <span><b>{shortName(s.file_name, 30)}</b> looks like a newer copy of <b>{shortName(s.replaces_name, 30)}</b> ({s.reason}).</span>
            <span className="doc-version-acts">
              <button type="button" className="btn btn-primary btn-sm"
                      onClick={() => act(() => api.docReplaces(sid, s.file, s.replaces))}>{tr("Replace older")}</button>
              <button type="button" className="btn btn-ghost btn-sm"
                      onClick={() => act(() => api.docKeepBoth(sid, s.file, s.replaces))}>{tr("Keep both")}</button>
            </span>
          </div>
        );
      })()}
      {!session?.suggestions?.[0] && session?.people?.find((p) => !hidden.includes(p.file)) && (() => {
        /* a document for a different person than an earlier one: this chat is for one customer */
        const p = session.people.find((x) => !hidden.includes(x.file));
        return (
          <div className="doc-version" role="status">
            <span><b>{shortName(p.file_name, 30)}</b> is for a different person than <b>{shortName(p.other_name, 30)}</b> ({p.reason}).</span>
            <span className="doc-version-acts">
              <button type="button" className="btn btn-ghost btn-sm" title="A co-applicant's document: keep both in this chat"
                      onClick={() => act(() => api.docSameCase(sid, p.file, p.other))}>{tr("Same case")}</button>
              <button type="button" className="btn btn-ghost btn-sm" title="Take it out; start a new Document Chat for that customer"
                      onClick={() => { removeFile({ id: p.file, name: p.file_name }); setError("Removed. Start a new Document Chat for that customer's documents."); }}>
                Not this customer</button>
            </span>
          </div>
        );
      })()}
      {loanCase?.items?.length > 0 && (                 /* what the partner told us about this customer (no figures) */
        <p className="doc-case" role="status" title={tr("Follow-up questions in this chat are about this customer")}>
          <span className="loan-case-tag">{tr("Customer case")}</span>{loanCase.items.map((i) => i.value).join(" · ")}
          {loanCase.updated?.length > 0 && <span className="loan-case-note"> · Updated: {loanCase.updated.join(", ")}</span>}
        </p>
      )}
      {chips.length > 0 && (
        <ul className="doc-chips" aria-label={`Documents in this chat (${chips.length})`}>
          {chips.map((f) => <Chip key={f.id || f.key} f={f} onOpen={openFiles} onRemove={removeFile} />)}
        </ul>
      )}
      {hint && <p className="composer-hint doc-hint">{hint}</p>}
      <label htmlFor="doc-input" className="sr-only">{tr("Ask about your documents")}</label>
      <textarea id="doc-input" ref={inputRef} rows={1} value={text} maxLength={4000} enterKeyHint="send"
                placeholder={chips.length ? "Ask about these documents" : "Attach a document, then ask"}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
      <div className="composer-bar">
        <div className="composer-tools">
          <div className="doc-add" ref={addRef}>
            <button type="button" className="tool-btn" aria-label={tr("Add files")} title={tr("Add PDF, Word, Excel, CSV, text or images")}
                    aria-haspopup="menu" aria-expanded={addOpen} onClick={() => setAddOpen((o) => !o)}>
              <Icon name="plus" size={18} />
            </button>
            {addOpen && (
              <div className="menu up" role="menu">
                <button type="button" role="menuitem" disabled={full} onClick={() => pickFiles(fileRef)}>
                  <Icon name="file" />{TOUCH ? "Upload from device" : "Upload files"}</button>
                {camera && (
                  <button type="button" role="menuitem" disabled={full} onClick={() => pickFiles(cameraRef)}><Icon name="image" />{tr("Take a photo")}</button>
                )}
                <button type="button" role="menuitem" onClick={openSaved}><Icon name="folder" />{tr("Saved documents")}</button>
                {full && <p className="menu-note">This chat has {maxFiles} files, the most it can hold.</p>}
              </div>
            )}
          </div>
          <input ref={fileRef} type="file" multiple hidden accept={accept}
                 onChange={(e) => { attach(e.target.files); e.target.value = ""; }} />
          {camera && <input ref={cameraRef} type="file" hidden accept="image/*" capture="environment"
                            onChange={(e) => { attach(e.target.files); e.target.value = ""; }} />}
          <button type="button" className="mode-btn doc-wide-only" onClick={openSaved}>
            <Icon name="folder" size={15} />Saved documents
          </button>
          {chips.length > 0 && (
            <button type="button" className="mode-btn doc-wide-only" onClick={() => openFiles()}>
              <Icon name="file" size={15} />Files ({chips.length})
            </button>
          )}
        </div>
        <div className="composer-send">
          {/* never disabled: while an upload finishes there is a moment with no file chip, and a tap then was lost */}
          <MicButton voice={voice} />
          {streaming ? (
            <button type="button" className="send-btn stop" aria-label={tr("Stop generating")} onClick={() => abortRef.current?.abort()}>
              <span className="stop-square" />
            </button>
          ) : (
            <button type="submit" className="send-btn" aria-label={tr("Send")} disabled={!text.trim() || waitForFiles}><Icon name="send" size={18} /></button>
          )}
        </div>
      </div>
    </form>
    </>
  );

  const dragFiles = (e) => e.dataTransfer?.types?.includes("Files");
  return (
    <div className={`chat-main doc-chat${empty ? " is-empty" : ""}`}
         onDragEnter={(e) => { if (dragFiles(e)) { e.preventDefault(); setDragging(true); } }}
         onDragOver={(e) => { if (dragFiles(e)) e.preventDefault(); }}
         onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDragging(false); }}
         onDrop={(e) => { setDragging(false); if (e.dataTransfer?.files?.length) { e.preventDefault(); attach(e.dataTransfer.files); } }}>
      <header className="topbar doc-top">
        {!sidebarOpen && (
          <button className="icon-btn" aria-label={tr("Open sidebar")} onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>
        )}
        <div className="doc-titles">
          <h1 className="top-title" title={session?.title || "Document Chat"}>{session?.title || "Document Chat"}</h1>
          {expiring && (
            <small className="doc-expiry" title="Temporary files and this chat are deleted after this much inactivity">
              <Icon name="pulse" size={12} />Deleted in {timeLeft(session.expires_at)} if unused
            </small>
          )}
        </div>
        <span className="doc-top-acts">
          <button className="icon-btn" aria-label={tr("New document chat")} title={tr("New document chat")} onClick={onNew}><Icon name="compose" size={20} /></button>
          {sid && <button className="icon-btn" aria-label={tr("Delete this chat")} title={tr("Delete this chat")} onClick={deleteChat}><Icon name="trash" size={18} /></button>}
        </span>
        <div className="doc-more" ref={moreRef}>
          <button className="icon-btn" aria-label={tr("Chat options")} aria-haspopup="menu" aria-expanded={moreOpen}
                  onClick={() => setMoreOpen((o) => !o)}><Icon name="more" size={20} /></button>
          {moreOpen && (
            <div className="menu" role="menu">
              <button type="button" role="menuitem" onClick={() => { setMoreOpen(false); onNew(); }}><Icon name="compose" />{tr("New document chat")}</button>
              {chips.length > 0 && (
                <button type="button" role="menuitem" onClick={() => openFiles()}><Icon name="file" />Files ({chips.length})</button>
              )}
              <button type="button" role="menuitem" onClick={openSaved}><Icon name="folder" />{tr("Saved documents")}</button>
              {expiring && <p className="menu-note">Deleted in {timeLeft(session.expires_at)} if unused, except saved files.</p>}
              {sid && (
                <button type="button" role="menuitem" className="danger-text" onClick={() => { setMoreOpen(false); deleteChat(); }}>
                  <Icon name="trash" />{tr("Delete chat")}</button>
              )}
            </div>
          )}
        </div>
      </header>
      {dragging && <div className="doc-drop" aria-hidden="true"><Icon name="file" size={28} />{tr("Drop files to add them to this chat")}</div>}

      <div className="thread-scroll" ref={scroller}>
        {status === "loading" && <div className="thread"><p className="thinking" role="status"><span className="dots"><i /><i /><i /></span>{tr("Loading chat")}</p></div>}
        {(status === "missing" || status === "error") && (
          <div className="thread"><p className="msg-error center">
            {status === "missing" ? "This chat has expired or was deleted. Its temporary files are no longer kept." : "The chat could not be loaded."}</p></div>
        )}
        {empty && (
          <div className="hero">
            <span className="logo xl" aria-hidden="true"></span>
            <h2>{tr("Chat with your documents")}</h2>
            <p className="doc-intro">
              Upload a sanction letter, policy, bank statement or financials and ask anything, or have it explained,
              summarized or drafted into a customer email. Every fact comes from your files, with its file and page.
            </p>
            <div className="hero-composer">{composer}</div>
            {/* one <span> for the sentence: .doc-privacy is a flex row (icon + text), and loose text around the <b>
                would otherwise become three separate columns */}
            <p className="doc-privacy">
              <Icon name="shield" size={14} />
              <span>Files are read on our server and are <b>temporary</b>: this chat and its files are
                deleted {hours} hours after its last use, unless you save a file (pin). To answer, the AI model is sent the
                document text (the whole document, or the relevant parts of a long one).</span>
            </p>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s.label} className="suggestion" disabled={!readyCount || streaming}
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
                return <Answer key={m.key} m={m} sid={sid} isAdmin={isAdmin} isLast={isLast} busy={streaming} onRegenerate={regenerate} onRate={rate}
                               onDownload={downloadPdf} supportLink={m.id ? supportLinks[String(m.id)] : null} onAskSupport={askSupport} />;
              }
              const editable = m === lastUser && !streaming;
              return (
                <div key={m.key} className="msg user">
                  <div className="user-col">
                    {editable && editing != null ? (
                      <form className="doc-edit" onSubmit={(e) => { e.preventDefault(); if (editing.trim()) send(editing, { replaceLast: true }); }}>
                        <label htmlFor="doc-edit-input" className="sr-only">{tr("Edit your question")}</label>
                        <textarea id="doc-edit-input" value={editing} maxLength={4000} rows={3} autoFocus
                                  onChange={(e) => setEditing(e.target.value)}
                                  onKeyDown={(e) => {
                                    if (e.key === "Escape") setEditing(null);
                                    else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (editing.trim()) send(editing, { replaceLast: true }); }
                                  }} />
                        <div className="doc-edit-bar">
                          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(null)}>{tr("Cancel")}</button>
                          <button type="submit" className="btn btn-sm" disabled={!editing.trim()}>{tr("Send")}</button>
                        </div>
                      </form>
                    ) : (
                      <>
                        <div className="bubble">{m.text}</div>
                        {editable && (
                          <div className="msg-actions">
                            <button className="icon-btn subtle" aria-label={tr("Edit question")} title={tr("Edit question")}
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
          <p className="fineprint">{tr("Facts come from your documents (general explanations are marked) and can still be wrong: check the cited page.")}</p>
        </div>
      )}
      {filesOpen && (
        <FilesDialog files={chips} focus={filesOpen === true ? null : filesOpen} expires={session?.expires_at}
                     canSave={cfg?.save_enabled !== false} canAdd={!full} max={maxFiles}
                     onClose={() => setFilesOpen(false)} onAdd={() => fileRef.current?.click()} onSaved={openSaved}
                     onRemove={removeFile} onRetain={(x, keep) => act(() => api.docRetain(sid, x.id, keep))}
                     onRetry={(x) => act(() => api.docRetry(sid, x.id))}
                     onUseAgain={(x) => act(() => api.docUseAgain(sid, x.id))} />
      )}
      {savedOpen && (
        <SavedDialog attachedIds={shown.map((f) => f.id)} onClose={() => setSavedOpen(false)}
                     onAttach={async (f) => {
                       try { const id = await ensureSession(); await api.docAttachSaved(id, f.id); refresh(id); onChanged?.(); }
                       catch (e) { setError(e.message); }
                     }} />
      )}
    </div>
  );
}
