// Help & Support: one conversation (messages, the AI answer it is about, files) and its composer, shared by the
// partner's page (SupportPage.jsx) and the admins' inbox (AdminSupport.jsx). viewer: "user" | "admin".
// Files upload as soon as they are picked (with progress, and cancel); a message names the ones that finished.
import { useEffect, useRef, useState } from "react";
import { api, uploadSupportFile } from "../api.js";
import Icon from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
import "./support.css";

export const STATUS_TONE = { open: "info", in_progress: "info", waiting_user: "warn", resolved: "ok", closed: "" };

export function fileSize(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function when(iso) {
  if (!iso) return "";
  const d = new Date(iso), now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  return d.toLocaleString(undefined, sameDay ? { timeStyle: "short" } : { dateStyle: "medium", timeStyle: "short" });
}

/** In a conversation list: the time today, "Yesterday", the weekday within a week, else the date. */
export function listTime(iso) {
  if (!iso) return "";
  const d = new Date(iso), now = new Date();
  const days = Math.round((new Date(now.toDateString()) - new Date(d.toDateString())) / 86400000);
  if (days === 0) return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  if (days === 1) return "Yesterday";
  if (days < 7) return d.toLocaleDateString(undefined, { weekday: "short" });
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "2-digit" });
}

export const initials = (name) => (name || "?").split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();

export function StatusTag({ conv }) {
  return <span className={`tag ${STATUS_TONE[conv.status] || ""}`}>{conv.status_label}</span>;
}

/** Runs fn every ms while the page is visible, and again when it becomes visible (replies arrive by polling). */
export function usePoll(fn, ms, active = true) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (!active) return undefined;
    const tick = () => { if (document.visibilityState === "visible") ref.current(); };
    const t = setInterval(tick, ms);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", tick); };
  }, [ms, active]);
}

const ext = (name) => (name.match(/\.[^.]+$/)?.[0] || "").toLowerCase();

/** Checks done in the browser first (the server checks again, by content): type and size. */
export function fileProblem(file, config) {
  if (!config) return "";
  if (!config.file_types.includes(ext(file.name))) {
    return `This file type cannot be sent. Use ${config.file_types.map((t) => t.slice(1).toUpperCase()).join(", ")}.`;
  }
  if (file.size > config.max_file_mb * 1024 * 1024) return `Larger than ${config.max_file_mb} MB.`;
  if (!file.size) return "The file is empty.";
  return "";
}

const KIND_TITLE = { answer: "About this 9paisa answer", result: "About this lender recommendation", error: "About this error",
                     doc_answer: "About this Document Chat answer" };
const money = (n) => (typeof n === "number" ? `Rs ${n.toLocaleString("en-IN")}` : n || "—");

function ResultSummary({ s }) {
  return (
    <div className="sup-result">
      <p className="small">
        {s.top_lender ? <><b>{s.top_lender}</b>{s.program ? ` · ${s.program}` : ""} · {s.status}</> : <b>{s.status}</b>}
        {s.indicative_eligibility && <span className="block muted">{s.indicative_eligibility}</span>}
        {s.message && <span className="block muted">{s.message}</span>}
      </p>
      {s.comparison?.length > 0 && (
        <div className="table-wrap"><table className="table sup-table">
          <thead><tr><th>Lender</th><th>Program</th><th>Status</th><th>Max loan</th></tr></thead>
          <tbody>{s.comparison.map((r, i) => (
            <tr key={i}><td>{r.lender}</td><td>{r.program}</td><td>{r.status}</td><td className="nowrap">{money(r.max_loan)}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      {s.concerns_or_deviations?.length > 0 && <p className="small muted">Concerns: {s.concerns_or_deviations.join("; ")}</p>}
    </div>
  );
}

/** The messages before the question, as they were saved (identifiers already hidden by the server). */
export function EarlierMessages({ items }) {
  return (
    <ol className="sup-history">{items.map((m, i) => (
      <li key={i} className={m.role === "user" ? "from-user" : "from-ai"}><b>{m.role === "user" ? "Partner" : "AI"}:</b> {m.text}</li>
    ))}</ol>
  );
}

/** What a conversation is about: the response (answer, recommendation, error or Document Chat answer) and what
 *  came with it. Used for the saved context and, before sending, for the preview built from the same fields. */
export function ContextBody({ ctx, viewer = "user" }) {
  const [open, setOpen] = useState(false);
  const long = (ctx.answer || "").length > 400;
  const from = ctx.conversation_title || ctx.doc_session_title;
  return (
    <>
      <h3><Icon name={ctx.source === "doc" ? "file" : "spark"} size={15} />{KIND_TITLE[ctx.kind] || "About this 9paisa answer"}
        {from && <span className="muted small"> · {ctx.source === "doc" ? "Document Chat" : "from"} “{from}”</span>}</h3>
      {ctx.history?.length > 0 && (
        <details className="sup-details" open={viewer === "admin"}><summary className="small">Earlier in this chat ({ctx.history.length})</summary>
          <EarlierMessages items={ctx.history} />
        </details>
      )}
      {ctx.question && <p className="sup-q"><b>Question:</b> {ctx.question}</p>}
      {ctx.result_summary ? <ResultSummary s={ctx.result_summary} /> : ctx.answer && <>
        <div className={`sup-answer${open || !long ? " open" : ""}`}><Markdown text={ctx.answer} /></div>
        {long && <button type="button" className="link small" onClick={() => setOpen((o) => !o)}>{open ? "Show less" : "Show the whole answer"}</button>}
      </>}
      {ctx.doc_sources?.length > 0 && (
        <details className="sup-details"><summary className="small">Passages the answer cites ({ctx.doc_sources.length})</summary>
          <ul className="sup-sources">{ctx.doc_sources.map((s, i) => (
            <li key={i}><b>{s.ref ? `[${s.ref}] ` : ""}{s.file}</b>{s.label ? ` · ${s.label}` : ""}{s.excerpt && <span className="block muted">{s.excerpt}</span>}</li>
          ))}</ul>
        </details>
      )}
      {ctx.doc_files?.length > 0 && <p className="small muted">Files in that chat: {ctx.doc_files.join(", ")}</p>}
      {ctx.case?.length > 0 && (
        <details className="sup-details"><summary className="small">Case details shared ({ctx.case.length})</summary>
          <dl className="sup-case">{ctx.case.map((f) => <div key={f.key}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>
        </details>
      )}
      {viewer === "admin" && (ctx.trace_id || ctx.doc_message_id) && (
        <p className="muted small">
          {ctx.trace_id && <>Answer trace: {ctx.trace_id} (Admin console › RAG quality). </>}
          {ctx.doc_message_id && <>Document Chat answer #{ctx.doc_message_id}.</>}
        </p>
      )}
    </>
  );
}

function ContextCard({ ctx, viewer }) {
  if (!ctx) return null;
  if (!ctx.answer && !ctx.result_summary && ctx.doc_session_title) {            // a Document Chat named, no answer
    return <section className="sup-context"><p className="small"><Icon name="file" size={14} /> Document Chat: {ctx.doc_session_title}</p></section>;
  }
  return <section className="sup-context" aria-label="What this conversation is about"><ContextBody ctx={ctx} viewer={viewer} /></section>;
}

function Attachment({ a }) {
  if (a.removed) return <span className="sup-file removed"><Icon name="file" size={15} />{a.name} <small>(removed)</small></span>;
  const url = api.supportFileUrl(a.id);
  return (
    <span className="sup-att">
      {a.image && <a href={api.supportFileUrl(a.id, true)} target="_blank" rel="noopener noreferrer" className="sup-thumb">
        <img src={api.supportFileUrl(a.id, true)} alt={a.name} loading="lazy" /></a>}
      <a className="sup-file" href={url} download={a.name} title={`Download ${a.name}`}>
        <Icon name={a.image ? "image" : "file"} size={15} /><span className="sup-file-name">{a.name}</span>
        <small>{fileSize(a.size)}</small><Icon name="download" size={14} />
      </a>
    </span>
  );
}

const clock = (iso) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

/** The day divider: Today, Yesterday, the weekday within a week, else the date. */
function dayLabel(iso) {
  const d = new Date(iso), now = new Date();
  const days = Math.round((new Date(now.toDateString()) - new Date(d.toDateString())) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return d.toLocaleDateString(undefined, { weekday: "long" });
  return d.toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
}

/** Sent (one grey tick) or read by the other side (two blue ticks). Never "delivered": that cannot be verified. */
function Ticks({ read, viewer }) {
  const label = read ? (viewer === "user" ? "Read by support" : "Seen by the partner") : "Sent";
  return <span className={`sup-ticks${read ? " read" : ""}`} role="img" aria-label={label} title={label}>
    <Icon name={read ? "checks" : "check"} size={16} /></span>;
}

const GROUP_MS = 5 * 60 * 1000;       // messages from one sender this close together share one bubble tail and name

// Messages like a messaging app: the viewer's own on the right, the other side on the left, a divider for each day,
// consecutive messages from one sender grouped, the time and read ticks inside each bubble.
function Messages({ conv, viewer }) {
  const mine = (m) => (viewer === "user" ? m.sender_role === "user" : m.sender_role === "admin");
  const readUpto = viewer === "user" ? conv.support_read_upto : conv.user_read_upto;
  const out = [];
  let prev = null, lastDay = "";
  for (const m of conv.messages) {
    const day = new Date(m.created).toDateString();
    if (day !== lastDay) {
      out.push(<li key={`day-${m.id}`} className="sup-day"><span>{dayLabel(m.created)}</span></li>);
      lastDay = day;
      prev = null;
    }
    if (m.kind === "system_event") {
      out.push(<li key={m.id} className={`sup-event${m.internal ? " internal" : ""}`}><span>{m.text} · {clock(m.created)}</span></li>);
      prev = null;
      continue;
    }
    const side = mine(m) ? "me" : "them";
    const first = !prev || prev.sender_id !== m.sender_id || prev.internal !== m.internal
      || new Date(m.created) - new Date(prev.created) > GROUP_MS;
    const name = m.internal ? `Internal note · ${m.sender_name}` : side === "them" || viewer === "admin" ? m.sender_name || "Support" : "";
    const onlyImages = !m.text && m.attachments.length > 0 && m.attachments.every((a) => a.image && !a.removed);
    out.push(
      <li key={m.id} className={`sup-msg ${side}${m.internal ? " note" : ""}${first ? " first" : ""}`}>
        <div className={`sup-bubble${onlyImages ? " media" : ""}`}>
          {first && name && <b className="sup-name">{name}</b>}
          {m.attachments.length > 0 && <div className="sup-atts">{m.attachments.map((a) => <Attachment key={a.id} a={a} />)}</div>}
          {m.text && <p>{m.text}</p>}
          <span className="sup-stamp">
            <time dateTime={m.created} title={when(m.created)}>{clock(m.created)}</time>
            {side === "me" && !m.internal && <Ticks read={readUpto >= m.id} viewer={viewer} />}
          </span>
        </div>
      </li>,
    );
    prev = m;
  }
  return <ol className="sup-msgs">{out}</ol>;
}

/** Files picked for the next message: each uploads at once; cancel stops it, or removes it from the server. */
export function usePendingFiles(uploadPath, config) {
  const [items, setItems] = useState([]);
  const items$ = useRef(items);
  items$.current = items;
  const patch = (key, p) => setItems((list) => list.map((x) => (x.key === key ? { ...x, ...p } : x)));

  function add(files) {
    const room = (config?.max_files_per_message || 5) - items$.current.length;
    [...files].slice(0, Math.max(room, 0)).forEach((file) => {
      const key = `${file.name}-${file.size}-${Math.random().toString(36).slice(2)}`;
      const problem = fileProblem(file, config);
      if (problem || !uploadPath) {
        setItems((list) => [...list, { key, file, status: "error", error: problem || "Send the first message, then attach files." }]);
        return;
      }
      const up = uploadSupportFile(uploadPath, file, (p) => patch(key, { progress: p }));
      setItems((list) => [...list, { key, file, status: "uploading", progress: 0, abort: up.abort }]);
      up.promise.then((att) => patch(key, { status: "done", att, progress: 1 }))
        .catch((e) => (e.name === "AbortError" ? setItems((list) => list.filter((x) => x.key !== key))
                                                : patch(key, { status: "error", error: e.message })));
    });
  }

  function remove(item) {
    if (item.status === "uploading") item.abort();
    else {
      if (item.status === "done") api.supportDiscard(item.att.id).catch(() => {});   // unsent: removed after a day anyway
      setItems((list) => list.filter((x) => x.key !== item.key));
    }
  }

  const uploading = items.some((x) => x.status === "uploading");
  const ready = items.filter((x) => x.status === "done").map((x) => x.att.id);
  // clear(ids): the files a message took (ones picked meanwhile stay)
  const clear = (ids) => setItems((list) => list.filter((x) => !(x.status === "done" && ids.includes(x.att.id))));
  return { items, add, remove, uploading, ready, clear };
}

export function PendingFiles({ files }) {
  if (!files.items.length) return null;
  return (
    <ul className="sup-pending" aria-label="Files to send">
      {files.items.map((x) => (
        <li key={x.key} className={x.status}>
          <Icon name={/\.(png|jpe?g)$/i.test(x.file.name) ? "image" : "file"} size={15} />
          <span className="sup-file-name" title={x.file.name}>{x.file.name}</span>
          <small>{ext(x.file.name).slice(1).toUpperCase()} · {fileSize(x.file.size)}</small>
          {x.status === "uploading" && (
            <span className="sup-progress" role="progressbar" aria-label={`Uploading ${x.file.name}`} aria-valuemin={0}
                  aria-valuemax={100} aria-valuenow={Math.round((x.progress || 0) * 100)}>
              <i style={{ width: `${Math.round((x.progress || 0) * 100)}%` }} /></span>
          )}
          {x.status === "error" && <span className="sup-file-err" role="alert">{x.error}</span>}
          <button type="button" className="icon-btn subtle" onClick={() => files.remove(x)}
                  aria-label={x.status === "uploading" ? `Cancel upload of ${x.file.name}` : `Remove ${x.file.name}`}
                  title={x.status === "uploading" ? "Cancel upload" : "Remove"}><Icon name="x" size={14} /></button>
        </li>
      ))}
    </ul>
  );
}

/** Text box with attach and send: Enter sends, Shift+Enter starts a new line. */
export function SupportComposer({ files, config, onSend, disabled, placeholder, note, toolbar }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const input = useRef(null);
  const canSend = !busy && !disabled && !files.uploading && (text.trim() || files.ready.length);

  async function send(e) {
    e?.preventDefault();
    if (!canSend) return;
    // The box empties at once, so what is typed while this message is sending is kept; it comes back on failure.
    const sent = text.trim(), ids = files.ready;
    setBusy(true); setError(""); setText("");
    try {
      await onSend(sent, ids);
      files.clear(ids);
    } catch (err) {
      setError(err.message);
      setText((t) => t || sent);
    } finally { setBusy(false); }
  }

  return (
    <form className="sup-composer" onSubmit={send}>
      {toolbar}
      <PendingFiles files={files} />
      {error && <p className="err" role="alert">{error}</p>}
      <div className="sup-input">
        <button type="button" className="icon-btn sup-attach" aria-label="Attach files" title="Attach files" disabled={disabled}
                onClick={() => input.current?.click()}><Icon name="clip" size={22} /></button>
        <input ref={input} type="file" multiple hidden accept={config?.file_types.join(",")}
               onChange={(e) => { files.add(e.target.files); e.target.value = ""; }} />
        <label className="sr-only" htmlFor="sup-text">Message</label>
        <textarea id="sup-text" rows={1} value={text} maxLength={5000} disabled={disabled}
                  placeholder={placeholder || "Write a message"} onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) send(e); }} />
        <button type="submit" className="send-btn sup-send" aria-label="Send" title={files.uploading ? "Wait for the upload to finish" : "Send"}
                disabled={!canSend}><Icon name="navigate" size={20} /></button>
      </div>
      {note && <p className="sup-note">{note}</p>}
    </form>
  );
}

/** Files dropped anywhere on el go to add (a highlight shows while dragging over it). */
export function useDrop(add, enabled = true) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  const props = enabled ? {
    onDragEnter: (e) => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); depth.current += 1; setOver(true); } },
    onDragOver: (e) => { if ([...e.dataTransfer.types].includes("Files")) e.preventDefault(); },
    onDragLeave: () => { depth.current = Math.max(0, depth.current - 1); if (!depth.current) setOver(false); },
    onDrop: (e) => { e.preventDefault(); depth.current = 0; setOver(false); if (e.dataTransfer.files.length) add(e.dataTransfer.files); },
  } : {};
  return { over, props };
}

/** The conversation itself: header (given), the AI answer it is about, the messages and the composer. */
export default function SupportThread({ conv, viewer, config, uploadPath, onSend, header, toolbar, composerNote,
                                        placeholder, closed }) {
  const files = usePendingFiles(uploadPath, config);
  const drop = useDrop(files.add, !closed);
  const scroller = useRef(null);
  const count = conv.messages.length;
  useEffect(() => {                 // the newest message in view (this pane only, never the page around it)
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [conv.id, count]);
  return (
    <div className={`sup-thread${drop.over ? " drop-over" : ""}`} {...drop.props}>
      {header}
      <div className="sup-scroll" ref={scroller}>
        <ContextCard ctx={conv.context} viewer={viewer} />
        <Messages conv={conv} viewer={viewer} />
      </div>
      {drop.over && <div className="sup-drop" aria-hidden="true"><Icon name="download" size={22} />Drop files to attach</div>}
      <SupportComposer files={files} config={config} onSend={onSend} disabled={closed} toolbar={toolbar}
                       placeholder={placeholder} note={composerNote} />
    </div>
  );
}
