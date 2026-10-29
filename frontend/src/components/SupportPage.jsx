// Help & Support (#/support): the partner's conversations with the 9paisa support team. A new conversation can
// carry one AI answer ("Ask support about this answer": #/support/new?conv=<chat id>&msg=<answer id>); the server
// attaches it from the partner's own saved chat. Replies are fetched every few seconds while a conversation is open.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, uploadSupportFile } from "../api.js";
import Icon from "./Icon.jsx";
import SupportThread, { PendingFiles, StatusTag, fileProblem, useDrop, usePoll, when } from "./SupportThread.jsx";

const BUCKETS = [["all", "All"], ["unread", "Unread replies"], ["open", "Open"], ["resolved", "Resolved"]];
const OPEN_POLL_MS = 5000;
const LIST_POLL_MS = 20000;

function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false);
    window.addEventListener("online", on); window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);
  return online;
}

/** The chosen AI answer and the question before it, from the partner's own chat (only to show what is attached). */
function useAnswerPreview(ai) {
  const [preview, setPreview] = useState(null);
  useEffect(() => {
    if (!ai) { setPreview(null); return; }
    api.conversation(ai.conv).then((c) => {
      const msgs = c.data?.messages || [];
      const i = msgs.findIndex((m) => String(m.id) === ai.msg);
      if (i < 0) { setPreview({ missing: true }); return; }
      const q = [...msgs.slice(0, i)].reverse().find((m) => m.role === "user");
      setPreview({ title: c.title, question: q?.text || "", answer: msgs[i].text || "" });
    }).catch(() => setPreview({ missing: true }));
  }, [ai?.conv, ai?.msg]);   // eslint-disable-line react-hooks/exhaustive-deps
  return preview;
}

function NewConversation({ config, ai, onCreated, onCancel }) {
  const [category, setCategory] = useState(ai ? "ai_answer" : "");
  const [subject, setSubject] = useState("");
  const [text, setText] = useState("");
  const [attach, setAttach] = useState(!!ai);
  const [queued, setQueued] = useState([]);           // files sent once the conversation exists
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const preview = useAnswerPreview(attach ? ai : null);
  const input = useRef(null);
  const add = (list) => {
    // copied now: the input is cleared right after, and the FileList with it
    const picked = [...list].map((file) => ({ key: `${file.name}-${Math.random()}`, file,
      status: fileProblem(file, config) ? "error" : "queued", error: fileProblem(file, config) }));
    setQueued((q) => [...q, ...picked].slice(0, config?.max_files_per_message || 5));
  };
  const drop = useDrop(add);
  const view = { items: queued, remove: (x) => setQueued((q) => q.filter((y) => y.key !== x.key)) };

  async function submit(e) {
    e.preventDefault();
    if (!category) { setError("Choose what your question is about."); return; }
    if (!text.trim()) { setError("Write your question or describe the problem."); return; }
    setError(""); setBusy("Sending…");
    let conv;
    try {
      conv = await api.supportCreate({ category, subject: subject.trim(), text: text.trim(),
                                       ...(attach && ai ? { ai_conversation_id: ai.conv, ai_message_id: ai.msg } : {}) });
    } catch (err) { setError(err.message); setBusy(""); return; }
    const files = queued.filter((x) => x.status === "queued");
    const ids = [];
    for (const [i, x] of files.entries()) {
      setBusy(`Uploading ${i + 1} of ${files.length}: ${x.file.name}`);
      try {
        ids.push((await uploadSupportFile(`/api/support/conversations/${conv.id}/attachments`, x.file).promise).id);
      } catch (err) { setError(`${x.file.name}: ${err.message} Attach it again in the conversation.`); }
    }
    if (ids.length) await api.supportSend(conv.id, "", ids).catch((err) => setError(err.message));
    setBusy("");
    onCreated(conv.id);
  }

  return (
    <form className={`sup-new${drop.over ? " drop-over" : ""}`} onSubmit={submit} {...drop.props}>
      <h2>New conversation</h2>
      <p className="hint">The 9paisa support team answers here. You will see a badge on Help &amp; Support when they reply.</p>
      {ai && (
        attach ? (
          <section className="sup-context">
            <h3><Icon name="spark" size={15} />AI answer attached{preview?.title && <span className="muted small"> · from “{preview.title}”</span>}</h3>
            {!preview ? <p className="muted small">Loading the answer…</p>
              : preview.missing ? <p className="err">This answer could not be found. It may not be saved yet: wait a moment and try again, or remove it.</p>
              : <>{preview.question && <p className="sup-q"><b>Question:</b> {preview.question}</p>}
                  <div className="sup-answer">{preview.answer}</div></>}
            <p className="muted small">Only this question and answer are shared with support, not the rest of the chat.</p>
            <button type="button" className="link small" onClick={() => setAttach(false)}>Don’t attach this answer</button>
          </section>
        ) : <button type="button" className="link small" onClick={() => setAttach(true)}>Attach the AI answer again</button>
      )}
      <div className="form-grid">
        <label>What is it about?
          <select value={category} onChange={(e) => setCategory(e.target.value)} required>
            <option value="">Choose…</option>
            {config && Object.entries(config.categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label>Subject (optional)
          <input value={subject} maxLength={120} onChange={(e) => setSubject(e.target.value)} placeholder="A few words" />
        </label>
      </div>
      <label className="sup-field">Your message
        <textarea rows={5} value={text} maxLength={5000} onChange={(e) => setText(e.target.value)}
                  placeholder="Describe the question or problem. Include the lender, product or error you saw." />
      </label>
      <PendingFiles files={view} />
      <div className="row-gap">
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => input.current?.click()}><Icon name="plus" size={15} />Attach files</button>
        <input ref={input} type="file" multiple hidden accept={config?.file_types.join(",")}
               onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        {config && <span className="muted small">{config.file_types.map((t) => t.slice(1).toUpperCase()).join(", ")} · up to {config.max_file_mb} MB each</span>}
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="row-gap">
        <button className="btn btn-primary" disabled={!!busy}>{busy || "Send to support"}</button>
        <button type="button" className="btn btn-ghost" disabled={!!busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function ConversationList({ items, bucket, onBucket, activeId, onOpen, loading, error }) {
  return (
    <aside className="sup-list" aria-label="Your support conversations">
      <nav className="seg small-seg" aria-label="Show">
        {BUCKETS.map(([k, l]) => (
          <button key={k} className={bucket === k ? "on" : ""} aria-current={bucket === k ? "true" : undefined}
                  onClick={() => onBucket(k)}>{l}</button>
        ))}
      </nav>
      {error && <p className="err" role="alert">{error}</p>}
      {loading && !items.length && <p className="empty">Loading…</p>}
      {!loading && !items.length && !error && (
        <p className="empty">{bucket === "all" ? "No conversations yet. Start one when you need help." : "Nothing here."}</p>
      )}
      <ul>
        {items.map((c) => (
          <li key={c.id}>
            <a href={`#/support/${c.id}`} className={`sup-item${c.id === activeId ? " active" : ""}${c.unread ? " unread" : ""}`}
               aria-current={c.id === activeId ? "page" : undefined} onClick={(e) => { e.preventDefault(); onOpen(c.id); }}>
              <span className="sup-item-top"><b>{c.subject}</b>{c.unread > 0 && <span className="sup-count" aria-label={`${c.unread} unread`}>{c.unread}</span>}</span>
              <span className="sup-item-preview">{c.last_sender === "user" ? "You: " : ""}{c.last_preview}</span>
              <span className="sup-item-foot"><StatusTag conv={c} /><span className="muted">{c.number}</span>
                <time className="muted" dateTime={c.last_message_at}>{when(c.last_message_at)}</time></span>
            </a>
          </li>
        ))}
      </ul>
    </aside>
  );
}

export default function SupportPage({ route, sidebarOpen, onOpenSidebar, onUnreadChanged, go }) {
  const [config, setConfig] = useState(null);
  const [bucket, setBucket] = useState("all");
  const [list, setList] = useState({ items: [], loading: true, error: "" });
  const [conv, setConv] = useState(null);
  const [convError, setConvError] = useState("");
  const online = useOnline();
  const openId = route.id && route.id !== "new" ? Number(route.id) : null;

  useEffect(() => { api.supportConfig().then(setConfig).catch(() => {}); }, []);

  const loadList = useCallback(() => api.supportList(bucket)
    .then((r) => setList({ items: r.conversations, loading: false, error: "" }))
    .catch((e) => setList((l) => ({ ...l, loading: false, error: e.message }))), [bucket]);
  useEffect(() => { setList((l) => ({ ...l, loading: true })); loadList(); }, [loadList]);
  usePoll(loadList, LIST_POLL_MS);

  const loadConv = useCallback(async () => {
    if (!openId) return;
    try {
      let c = await api.supportGet(openId);
      if (c.unread > 0 && document.visibilityState === "visible") {      // the partner is looking at it: read
        await api.supportRead(openId);
        c = { ...c, unread: 0 };
        onUnreadChanged?.();
        setList((l) => ({ ...l, items: l.items.map((x) => (x.id === openId ? { ...x, unread: 0 } : x)) }));
      }
      setConv(c); setConvError("");
    } catch (e) { setConvError(e.status === 404 ? "This conversation was not found." : e.message); }
  }, [openId, onUnreadChanged]);
  useEffect(() => { setConv(null); setConvError(""); loadConv(); }, [loadConv]);
  usePoll(loadConv, OPEN_POLL_MS, !!openId);

  async function send(text, ids) {
    await api.supportSend(openId, text, ids);
    await loadConv();
    loadList();
  }

  const showPane = openId || route.id === "new";
  const closed = conv?.status === "closed";
  return (
    <main className="chat-main sup-page">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label="Open sidebar" onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">Help &amp; Support</h1>
        <button className="btn btn-ghost btn-sm sup-new-btn" onClick={() => go("#/support/new")}><Icon name="plus" size={15} />New conversation</button>
      </header>
      {!online && <p className="sup-offline" role="status"><Icon name="alert" size={15} />You are offline. Messages will not send until you reconnect.</p>}
      <div className={`sup-layout${showPane ? " has-open" : ""}`}>
        <ConversationList items={list.items} bucket={bucket} onBucket={setBucket} activeId={openId}
                          onOpen={(id) => go(`#/support/${id}`)} loading={list.loading} error={list.error} />
        <section className="sup-pane">
          {route.id === "new" ? (
            <div className="sup-scroll">
              <button className="side-back sup-back" onClick={() => go("#/support")}><Icon name="back" size={16} />Conversations</button>
              <NewConversation key={`${route.ai?.conv}-${route.ai?.msg}`} config={config} ai={route.ai}
                               onCreated={(id) => { loadList(); go(`#/support/${id}`); }} onCancel={() => go("#/support")} />
            </div>
          ) : openId ? (
            convError ? <p className="err sup-pad" role="alert">{convError}</p>
            : !conv ? <p className="empty sup-pad">Loading…</p>
            : <SupportThread key={conv.id} conv={conv} viewer="user" config={config} closed={closed}
                             uploadPath={`/api/support/conversations/${conv.id}/attachments`} onSend={send}
                             composerNote={closed ? "This conversation is closed. Start a new conversation for anything else."
                                           : conv.awaiting_support && !conv.replied ? "Support has not replied yet. You will see a badge when they do." : ""}
                             header={
                               <div className="sup-head">
                                 <button className="icon-btn sup-back" aria-label="Back to conversations" onClick={() => go("#/support")}><Icon name="back" size={18} /></button>
                                 <div><h2>{conv.subject}</h2>
                                   <p className="muted small">{conv.number} · {conv.category_label} · started {when(conv.created)}</p></div>
                                 <StatusTag conv={conv} />
                               </div>} />
          ) : (
            <div className="sup-blank">
              <Icon name="users" size={28} />
              <h2>Talk to the 9paisa support team</h2>
              <p className="hint">Ask about an answer, eligibility, a lender or a document, or report a problem with the app. You can send screenshots and documents.</p>
              <button className="btn btn-primary" onClick={() => go("#/support/new")}>Start a conversation</button>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
