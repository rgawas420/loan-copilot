// Help & Support (#/support): the partner's conversations with the 9paisa support team. A new conversation can be
// about one response: a New Chat answer, recommendation or error (#/support/new?conv=<chat id>&msg=<message id>) or a
// Document Chat answer (#/support/new?doc=<doc chat id>&dmsg=<answer id>). The server copies that response from the
// partner's own chat; the preview here only shows what will be attached. Replies are fetched every few seconds.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, uploadSupportFile } from "../api.js";
import Icon from "./Icon.jsx";
import SupportThread, { ContextBody, EarlierMessages, PendingFiles, StatusTag, fileProblem, listTime, useDrop, usePoll } from "./SupportThread.jsx";

const BUCKETS = [["all", "All"], ["unread", "Unread replies"], ["open", "Open"], ["resolved", "Resolved"]];
const OPEN_POLL_MS = 5000;
const LIST_POLL_MS = 20000;
const ACTIVE = ["open", "in_progress", "waiting_user"];
// Quick reasons: they fill the subject. "doc" ones only for Document Chat, "chat" ones only for New Chat.
const REASONS = [["Wrong figure"], ["Wrong lender or product", "chat"], ["Calculation looks wrong", "chat"],
                 ["Incomplete answer"], ["Document read incorrectly", "doc"], ["App error"], ["Other"]];
const CATEGORY_FOR = { answer: "ai_answer", result: "eligibility", error: "technical", doc_answer: "documents" };

function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false);
    window.addEventListener("online", on); window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);
  return online;
}

const before = (msgs, i) => [...msgs.slice(0, i)].reverse().find((m) => m.role === "user")?.text || "";

/** What will be attached, read from the partner's own chat in the same shape as the saved context (ContextBody),
 *  plus the Document Chat's files (for the opt-in), whether the chat has case details, and an open support
 *  conversation already about this response. */
function useAboutPreview(about) {
  const [preview, setPreview] = useState(null);
  useEffect(() => {
    setPreview(null);
    if (!about) return undefined;
    let live = true;
    const done = (p) => live && setPreview(p);
    const openLink = (links, id) => { const l = links[String(id)]; return l && ACTIVE.includes(l.status) ? l : null; };
    if (about.kind === "chat") {
      Promise.all([api.conversation(about.conv), api.supportLinks({ conversation_id: about.conv }).catch(() => ({ links: {} }))])
        .then(([c, l]) => {
          const msgs = c.data?.messages || [];
          const i = msgs.findIndex((m) => String(m.id) === about.msg);
          const m = msgs[i];
          if (!m || m.role !== "assistant" || !["answer", "result", "error"].includes(m.kind || "answer")) { done({ missing: true }); return; }
          const kind = m.kind || "answer";
          const r = m.result || {};
          done({ kind, open: openLink(l.links, about.msg), hasCase: Object.keys(c.data?.case || {}).length > 0,
                 ctx: { source: "chat", kind, conversation_title: c.title,
                        question: kind === "result" ? "Lender recommendation for this case" : before(msgs, i),
                        answer: m.text || "",
                        result_summary: kind === "result" ? { status: r.status, top_lender: r.top_lender, program: r.program,
                          indicative_eligibility: r.indicative_eligibility, message: r.message,
                          comparison: (r.comparison || []).map(({ lender, program, status, max_loan }) => ({ lender, program, status, max_loan })) }
                          : undefined } });
        }).catch(() => done({ missing: true }));
    } else {
      Promise.all([api.docSession(about.doc), api.docMessages(about.doc),
                   api.supportLinks({ doc_session_id: about.doc }).catch(() => ({ links: {} }))])
        .then(([s, d, l]) => {
          const msgs = d.messages;
          const i = msgs.findIndex((m) => m.id === about.dmsg);
          if (i < 0 || msgs[i].role !== "assistant") { done({ missing: true }); return; }
          done({ kind: "doc_answer", open: openLink(l.links, about.dmsg), files: s.files,
                 ctx: { source: "doc", kind: "doc_answer", doc_session_title: s.title || "Document Chat",
                        question: before(msgs, i), answer: msgs[i].text,
                        doc_sources: (msgs[i].sources || []).map((x) => ({ ref: x.ref, file: x.file, label: x.label, excerpt: (x.excerpt || "").slice(0, 400) })),
                        doc_files: s.files.map((f) => f.name) } });
        }).catch(() => done({ missing: true }));
    }
    return () => { live = false; };
  }, [about?.kind, about?.conv, about?.msg, about?.doc, about?.dmsg]);   // eslint-disable-line react-hooks/exhaustive-deps
  return preview;
}

function CaseOption({ conv, on, onChange }) {
  const [fields, setFields] = useState(null);
  useEffect(() => {
    if (on && !fields) api.supportCasePreview(conv).then((r) => setFields(r.fields)).catch(() => setFields([]));
  }, [on, conv, fields]);
  return (
    <div className="sup-option">
      <label className="check"><input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked)} />
        Include the case details</label>
      <p className="muted small">Loan and income details only. Names, phone numbers, PAN, Aadhaar and addresses are never shared.</p>
      {on && (!fields ? <p className="muted small">Loading the case…</p>
        : !fields.length ? <p className="muted small">This chat has no case details to share.</p>
        : <dl className="sup-case">{fields.map((f) => <div key={f.key}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>)}
    </div>
  );
}

/** The earlier messages, shown as the server would save them. Ticked by default: support needs them to understand
 *  a follow-up question. Nothing shows when the question was the first in the chat. */
function HistoryOption({ about, on, onChange }) {
  const [items, setItems] = useState(null);
  useEffect(() => {
    const chat = about.kind === "chat" ? { conversation_id: about.conv, message_id: about.msg }
      : { doc_session_id: about.doc, doc_message_id: about.dmsg };
    api.supportHistoryPreview(chat).then((r) => setItems(r.messages)).catch(() => setItems([]));
  }, [about.kind, about.conv, about.msg, about.doc, about.dmsg]);
  if (!items?.length) return null;
  return (
    <div className="sup-option">
      <label className="check"><input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked)} />
        Include the earlier messages in this chat ({items.length})</label>
      <p className="muted small">Helps support understand your question. Phone numbers, emails, PAN, Aadhaar, GSTIN and account numbers are hidden. Names you typed may still show: untick this if they should not be shared.</p>
      {on && <details className="sup-details"><summary className="small">See what will be shared</summary><EarlierMessages items={items} /></details>}
    </div>
  );
}

function DocFilesOption({ files, chosen, onChange }) {
  if (!files?.length) return null;
  const toggle = (id) => onChange(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id]);
  return (
    <fieldset className="sup-option">
      <legend className="small"><b>Also send these files to support</b> (optional)</legend>
      <p className="muted small">They may contain KYC and bank details. Only the files you tick are copied; support can then open them.</p>
      {files.map((f) => (
        <label key={f.id} className="check"><input type="checkbox" checked={chosen.includes(f.id)} onChange={() => toggle(f.id)} />
          {f.name}</label>
      ))}
    </fieldset>
  );
}

function NewConversation({ config, about, onCreated, onCancel }) {
  const [category, setCategory] = useState("");
  const [touched, setTouched] = useState(false);       // the partner picked a category: no longer preselected
  const [subject, setSubject] = useState("");
  const [text, setText] = useState("");
  const [attach, setAttach] = useState(!!about);
  const [includeCase, setIncludeCase] = useState(false);
  const [includeHistory, setIncludeHistory] = useState(true);
  const [docFiles, setDocFiles] = useState([]);
  const [queued, setQueued] = useState([]);           // files sent once the conversation exists
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(null);             // created, with problems to show before leaving the form
  const preview = useAboutPreview(about);
  const input = useRef(null);
  useEffect(() => {
    if (!touched && preview?.kind) setCategory(attach ? CATEGORY_FOR[preview.kind] : "");
  }, [preview?.kind, attach, touched]);
  const add = (list) => {
    // copied now: the input is cleared right after, and the FileList with it
    const picked = [...list].map((file) => ({ key: `${file.name}-${Math.random()}`, file,
      status: fileProblem(file, config) ? "error" : "queued", error: fileProblem(file, config) }));
    setQueued((q) => [...q, ...picked].slice(0, config?.max_files_per_message || 5));
  };
  const drop = useDrop(add);
  const view = { items: queued, remove: (x) => setQueued((q) => q.filter((y) => y.key !== x.key)) };
  const sending = attach && about && preview && !preview.missing;
  const reasons = REASONS.filter(([, only]) => !only || (about && only === about.kind));

  async function submit(e) {
    e.preventDefault();
    if (!category) { setError("Choose what your question is about."); return; }
    if (!text.trim()) { setError("Write your question or describe the problem."); return; }
    setError(""); setBusy("Sending…");
    const target = !sending ? {} : about.kind === "chat"
      ? { ai_conversation_id: about.conv, ai_message_id: about.msg, include_case: includeCase, include_history: includeHistory }
      : { doc_session_id: about.doc, doc_message_id: about.dmsg, doc_file_ids: docFiles, include_history: includeHistory };
    let conv;
    try {
      conv = await api.supportCreate({ category, subject: subject.trim(), text: text.trim(), ...target });
    } catch (err) { setError(err.message); setBusy(""); return; }
    const problems = [...(conv.file_errors || [])];
    const files = queued.filter((x) => x.status === "queued");
    const ids = [];
    for (const [i, x] of files.entries()) {
      setBusy(`Uploading ${i + 1} of ${files.length}: ${x.file.name}`);
      try {
        ids.push((await uploadSupportFile(`/api/support/conversations/${conv.id}/attachments`, x.file).promise).id);
      } catch (err) { problems.push(`${x.file.name}: ${err.message} Attach it again in the conversation.`); }
    }
    if (ids.length) await api.supportSend(conv.id, "", ids).catch((err) => problems.push(err.message));
    setBusy("");
    if (problems.length) setDone({ conv, problems });
    else onCreated(conv.id);
  }

  if (done) {
    return (
      <div className="sup-new">
        <h2>{done.conv.existing ? `Added to ${done.conv.number}` : `Sent as ${done.conv.number}`}</h2>
        <p className="err" role="alert">Some files were not sent:</p>
        <ul className="err">{done.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        <div className="row-gap"><button className="btn btn-primary" onClick={() => onCreated(done.conv.id)}>Open the conversation</button></div>
      </div>
    );
  }

  return (
    <form className={`sup-new${drop.over ? " drop-over" : ""}`} onSubmit={submit} {...drop.props}>
      <h2>New conversation</h2>
      <p className="hint">The 9paisa support team answers here. You will see a badge on Help &amp; Support when they reply.</p>
      {about && (
        attach ? (
          <section className="sup-context">
            {!preview ? <p className="muted small">Loading what you are asking about…</p>
              : preview.missing ? <p className="err">This response could not be found. It may not be saved yet, or the chat has expired: wait a moment and try again, or remove it.</p>
              : <ContextBody ctx={preview.ctx} />}
            {preview?.open && (
              <p className="sup-open-note small">You already have an open conversation about this:{" "}
                <a href={`#/support/${preview.open.id}`}>{preview.open.number} · {preview.open.status_label}</a>. Your message will be added to it.</p>
            )}
            <p className="muted small">This response{about.kind === "doc" ? ", the passages it cites and the file names are" : " and its question are"} shared with support{includeHistory ? ", with the earlier messages if you keep them ticked below." : ", not the rest of the chat."}</p>
            {sending && <HistoryOption about={about} on={includeHistory} onChange={setIncludeHistory} />}
            {sending && about.kind === "chat" && preview.hasCase && <CaseOption conv={about.conv} on={includeCase} onChange={setIncludeCase} />}
            {sending && about.kind === "doc" && <DocFilesOption files={preview.files} chosen={docFiles} onChange={setDocFiles} />}
            <button type="button" className="link small" onClick={() => setAttach(false)}>Don’t attach this response</button>
          </section>
        ) : <button type="button" className="link small" onClick={() => setAttach(true)}>Attach the response again</button>
      )}
      <div className="chips sup-reasons" role="group" aria-label="What is wrong?">
        {reasons.map(([r]) => (
          <button key={r} type="button" className={`chip${subject === r ? " on" : ""}`} aria-pressed={subject === r}
                  onClick={() => setSubject((s) => (s === r ? "" : r))}>{r}</button>
        ))}
      </div>
      <div className="form-grid">
        <label>What is it about?
          <select value={category} onChange={(e) => { setTouched(true); setCategory(e.target.value); }} required>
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
        <button className="btn btn-primary btn-cta" disabled={!!busy}>{busy || (preview?.open && sending ? "Add to the open conversation" : "Send to support")}</button>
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
              <span className="sup-avatar support" aria-hidden="true"><Icon name="chat" size={20} /></span>
              <span className="sup-item-body">
                <span className="sup-item-top"><b>{c.subject}</b>
                  <time dateTime={c.last_message_at} className={c.unread ? "unread" : ""}>{listTime(c.last_message_at)}</time></span>
                <span className="sup-item-bottom">
                  <span className="sup-item-preview">{c.last_sender === "user" && <Icon name="check" size={15} className="sup-preview-tick" />}{c.last_preview}</span>
                  {c.unread > 0 && <span className="sup-count" aria-label={`${c.unread} unread`}>{c.unread}</span>}
                </span>
                <span className="sup-item-foot"><StatusTag conv={c} /><span>{c.number}</span></span>
              </span>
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
  const about = route.about;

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
  const aboutKey = about ? [about.kind, about.conv, about.msg, about.doc, about.dmsg].join("-") : "none";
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
              <NewConversation key={aboutKey} config={config} about={about}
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
                                 <span className="sup-avatar support" aria-hidden="true"><Icon name="chat" size={20} /></span>
                                 <div><h2>{conv.subject}</h2>
                                   <p className="small">9paisa Support · {conv.number} · {conv.category_label}</p></div>
                                 <StatusTag conv={conv} />
                               </div>} />
          ) : (
            <div className="sup-blank">
              <Icon name="chat" size={28} />
              <h2>Talk to the 9paisa support team</h2>
              <p className="hint">Ask about an answer, eligibility, a lender or a document, or report a problem with the app. You can send screenshots and documents.</p>
              <button className="btn btn-primary btn-cta" onClick={() => go("#/support/new")}>Start a conversation</button>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
