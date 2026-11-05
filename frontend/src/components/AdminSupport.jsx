// Admin console > Support: the support inbox. Counts, lists (new, unassigned, mine, waiting...), filters and search;
// a conversation opens beside the list with its AI answer, replies, internal notes (never shown to the partner),
// files both ways, and status / priority / category / assignee. New messages arrive by polling.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { disablePush, enablePush, pushState } from "../adminPush.js";
import Icon from "./Icon.jsx";
import SupportThread, { StatusTag, initials, listTime, usePoll, when } from "./SupportThread.jsx";

const BUCKETS = [["all", "All"], ["new", "New"], ["unassigned", "Unassigned"], ["mine", "Assigned to me"],
                 ["waiting_admin", "Waiting for support"], ["in_progress", "In progress"],
                 ["waiting_user", "Waiting for user"], ["resolved", "Resolved"], ["unread", "Unread"]];
const COUNTED = ["new", "unassigned", "mine", "waiting_admin", "unread"];   // lists whose chip shows how many need action
const PRIORITY_TONE = { urgent: "bad", high: "warn", normal: "", low: "" };
const EMPTY = { bucket: "all", q: "", status: "", priority: "", category: "", assignee: "", source: "", date_from: "",
                date_to: "", sort: "recent" };
const PAGE = 50;

function Controls({ conv, meta, me, onChange, busy }) {
  const set = (k) => (e) => onChange({ [k]: k === "assigned_admin_id" ? (e.target.value ? Number(e.target.value) : null) : e.target.value });
  return (
    <div className="sup-controls">
      <label>Status
        <select value={conv.status} disabled={busy} onChange={set("status")}>
          {Object.entries(meta.statuses).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select></label>
      <label>Priority
        <select value={conv.priority} disabled={busy} onChange={set("priority")}>
          {meta.priorities.map((p) => <option key={p} value={p}>{p[0].toUpperCase() + p.slice(1)}</option>)}
        </select></label>
      <label>Category
        <select value={conv.category} disabled={busy} onChange={set("category")}>
          {Object.entries(meta.categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select></label>
      <label>Assigned to
        <select value={conv.assigned_admin_id || ""} disabled={busy} onChange={set("assigned_admin_id")}>
          <option value="">Unassigned</option>
          {meta.admins.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select></label>
      {conv.assigned_admin_id !== me.id && (
        <button className="link small" disabled={busy} onClick={() => onChange({ assigned_admin_id: me.id })}>Assign to me</button>
      )}
      <p className="muted small">First reply: {conv.first_response_at ? when(conv.first_response_at) : "not yet"}
        {conv.resolved_at && <> · Resolved: {when(conv.resolved_at)}</>}</p>
    </div>
  );
}

const span = (m) => (m == null ? "no data yet" : m < 60 ? `${Math.round(m)} min` : m < 2880 ? `${(m / 60).toFixed(1)} hours` : `${(m / 1440).toFixed(1)} days`);

/** How the team is doing: what is waiting now, and response times over the last days. */
function Tracking({ meta }) {
  if (!meta?.timing) return null;
  const { counts: n, timing: t } = meta;
  return (
    <p className="sup-tracking muted small">
      {n.waiting_admin} waiting on support · {n.waiting_user} waiting on the partner · {n.resolved} resolved in all.
      {" "}Last {t.days} days: first reply {span(t.first_response_minutes)}, resolved in {span(t.resolution_minutes)} on average.
    </p>
  );
}

function Inbox({ items, total, activeId, onOpen, onMore, loading }) {
  if (loading && !items.length) return <p className="empty">Loading…</p>;
  if (!items.length) return <p className="empty">No conversations match.</p>;
  return (
    <>
      <ul className="sup-inbox">
        {items.map((c) => (
          <li key={c.id}>
            <a href={`#/admin`} className={`sup-item${c.id === activeId ? " active" : ""}${c.unread ? " unread" : ""}`}
               aria-current={c.id === activeId ? "true" : undefined} onClick={(e) => { e.preventDefault(); onOpen(c.id); }}>
              <span className="sup-avatar" aria-hidden="true">{initials(c.user_name)}</span>
              <span className="sup-item-body">
                <span className="sup-item-top"><b>{c.user_name}</b>
                  <time dateTime={c.last_message_at} className={c.unread ? "unread" : ""} title={when(c.last_message_at)}>{listTime(c.last_message_at)}</time></span>
                <span className="sup-item-subject">{c.subject}</span>
                <span className="sup-item-bottom">
                  <span className="sup-item-preview">{c.last_sender === "admin" && <Icon name="check" size={15} className="sup-preview-tick" />}{c.last_preview}</span>
                  {c.unread > 0 && <span className="sup-count" aria-label={`${c.unread} unread`}>{c.unread}</span>}
                </span>
                <span className="sup-item-foot">
                  <StatusTag conv={c} />
                  {c.priority !== "normal" && <span className={`tag ${PRIORITY_TONE[c.priority]}`}>{c.priority}</span>}
                  {c.source && <span className="tag info">{c.source === "doc" ? "Document Chat" : "New Chat"}</span>}
                  <span>{c.number}</span>
                  <span>{c.assignee_name || "Unassigned"}</span>
                </span>
              </span>
            </a>
          </li>
        ))}
      </ul>
      {items.length < total && <button className="btn btn-ghost btn-sm" onClick={onMore}>Show more ({total - items.length} more)</button>}
    </>
  );
}

/** Instant alerts for this browser. Turned on by a click: browsers ask for the permission only then. */
function PushAlerts() {
  const [state, setState] = useState(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { pushState().then(setState).catch(() => setState("unsupported")); }, []);
  async function run(work) {
    setBusy(true); setNote("");
    try { await work(); } catch (e) { setNote(e.message || "That did not work. Try again."); }
    finally { setBusy(false); }
  }
  const test = () => run(async () => {
    const r = await api.adminPushTest();
    setNote(r.sent ? "Test sent. It should appear in a moment." : "The test could not be delivered. Turn alerts off and on again.");
  });
  if (!state) return null;
  return (
    <div className="sup-push" role="region" aria-label="Instant alerts">
      <Icon name="alert" size={16} />
      {state === "on" && <>
        <span>Instant alerts are on for this browser.</span>
        <button className="link small" disabled={busy} onClick={test}>Send a test</button>
        <button className="link small" disabled={busy} onClick={() => run(async () => setState(await disablePush()))}>Turn off</button>
      </>}
      {state === "off" && <>
        <span>Get a popup the moment a partner raises a ticket, even with this tab closed.</span>
        <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => run(async () => setState(await enablePush()))}>Turn on instant alerts</button>
      </>}
      {state === "blocked" && <span>Alerts are blocked for this site. Allow notifications in the browser’s site settings, then reload this page.</span>}
      {state === "unsupported" && <span>This browser can’t show instant alerts.</span>}
      {note && <span className="muted small" role="status">{note}</span>}
    </div>
  );
}

export default function AdminSupport({ me, ticket = null }) {
  const [meta, setMeta] = useState(null);                 // counts, admins, labels
  const [config, setConfig] = useState(null);
  const [f, setF] = useState(EMPTY);
  const [limit, setLimit] = useState(PAGE);
  const [list, setList] = useState({ items: [], total: 0, loading: true });
  const [openId, setOpenId] = useState(null);
  const [conv, setConv] = useState(null);
  const [internal, setInternal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // An open conversation fills the whole width (the list, tiles and filters step aside); the admin can keep the
  // list beside it instead, remembered on this browser.
  const [wide, setWide] = useState(() => localStorage.getItem("sup-admin-wide") !== "0");
  function toggleWide() { setWide((w) => { localStorage.setItem("sup-admin-wide", w ? "0" : "1"); return !w; }); }
  const focus = !!openId && wide;
  const [info, setInfo] = useState(false);                // the "Conversation info" panel (status, assignee ...)
  const [showFilters, setShowFilters] = useState(false);
  useEffect(() => { setInfo(false); }, [openId]);
  useEffect(() => { if (ticket) setOpenId(ticket); }, [ticket]);       // opened from an instant alert
  useEffect(() => {
    if (!info) return;
    const esc = (e) => e.key === "Escape" && setInfo(false);
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [info]);

  const loadMeta = useCallback(() => api.adminSupportSummary().then(setMeta).catch((e) => setError(e.message)), []);
  useEffect(() => { loadMeta(); api.supportConfig().then(setConfig).catch(() => {}); }, [loadMeta]);
  usePoll(loadMeta, 30000);

  const loadList = useCallback(() => api.adminSupportList({ ...f, limit })
    .then((r) => { setList({ items: r.items, total: r.total, loading: false }); setError(""); })
    .catch((e) => { setList((l) => ({ ...l, loading: false })); setError(e.message); }), [f, limit]);
  useEffect(() => {
    setList((l) => ({ ...l, loading: true }));
    const t = setTimeout(loadList, f.q ? 300 : 0);
    return () => clearTimeout(t);
  }, [loadList, f.q]);
  usePoll(loadList, 15000);

  const loadConv = useCallback(async () => {
    if (!openId) return;
    try {
      let c = await api.adminSupportGet(openId);
      if (c.unread > 0 && document.visibilityState === "visible") {
        await api.adminSupportRead(openId);
        c = { ...c, unread: 0 };
        setList((l) => ({ ...l, items: l.items.map((x) => (x.id === openId ? { ...x, unread: 0 } : x)) }));
        loadMeta();
      }
      setConv(c);
    } catch (e) { setError(e.message); }
  }, [openId, loadMeta]);
  useEffect(() => { setConv(null); setInternal(false); loadConv(); }, [loadConv]);
  usePoll(loadConv, 5000, !!openId);

  async function change(patch) {
    setBusy(true); setError("");
    try { setConv(await api.adminSupportUpdate(openId, patch)); loadList(); loadMeta(); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  async function send(text, ids) {
    await api.adminSupportSend(openId, text, ids, internal);
    await loadConv();
    loadList(); loadMeta();
  }

  const set = (k) => (e) => { setLimit(PAGE); setF((x) => ({ ...x, [k]: e.target.value })); };
  const advanced = Object.keys(EMPTY).some((k) => k !== "bucket" && k !== "q" && f[k] !== EMPTY[k]);

  return (
    <section className={`sup-admin-wrap${focus ? " focus" : ""}`}>
      {error && <p className="err" role="alert">{error}</p>}
      <PushAlerts />
      <Tracking meta={meta} />

      <div className={`sup-admin${openId ? " has-open" : ""}${focus ? " wide" : ""}`}>
        <div className="sup-admin-list">
          {/* like WhatsApp: a search bar and list chips on top of the list; the other filters fold away */}
          <div className="sup-list-head">
            <div className="sup-search-row">
              <label className="sup-search">
                <Icon name="search" size={16} />
                <input type="search" placeholder="Search SUP number, partner, team or subject" aria-label="Search conversations"
                       value={f.q} onChange={set("q")} />
              </label>
              <button className={`icon-btn sup-filter-btn${advanced ? " on" : ""}`} aria-expanded={showFilters}
                      aria-label={advanced ? "Filters (some are on)" : "Filters"} title="Filters"
                      onClick={() => setShowFilters((s) => !s)}><Icon name="filter" size={18} /></button>
            </div>
            <nav className="seg small-seg sup-chips" aria-label="Support lists">
              {BUCKETS.map(([k, l]) => {
                const n = COUNTED.includes(k) ? meta?.counts[k] : 0;
                return (
                  <button key={k} className={f.bucket === k ? "on" : ""} onClick={() => { setLimit(PAGE); setF((x) => ({ ...x, bucket: k })); }}>
                    {l}{n > 0 && <span className="chip-n">{n}</span>}</button>
                );
              })}
            </nav>
            {showFilters && (
              <div className="filters sup-filters">
                <select value={f.status} aria-label="Status" onChange={set("status")}>
                  <option value="">Any status</option>
                  {meta && Object.entries(meta.statuses).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <select value={f.priority} aria-label="Priority" onChange={set("priority")}>
                  <option value="">Any priority</option>
                  {meta?.priorities.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
                <select value={f.category} aria-label="Category" onChange={set("category")}>
                  <option value="">Any category</option>
                  {meta && Object.entries(meta.categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <select value={f.assignee} aria-label="Assigned admin" onChange={set("assignee")}>
                  <option value="">Anyone</option><option value="0">Unassigned</option>
                  {meta?.admins.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </select>
                <select value={f.source} aria-label="Raised from" onChange={set("source")}>
                  <option value="">Any source</option>
                  {meta && Object.entries(meta.sources).map(([k, v]) => <option key={k} value={k}>From {v}</option>)}
                  <option value="none">Not about a response</option>
                </select>
                <label className="small muted">From <input type="date" value={f.date_from} onChange={set("date_from")} /></label>
                <label className="small muted">To <input type="date" value={f.date_to} onChange={set("date_to")} /></label>
                <select value={f.sort} aria-label="Sort" onChange={set("sort")}>
                  <option value="recent">Latest activity</option><option value="oldest">Oldest activity</option>
                  <option value="priority">Priority</option>
                </select>
                {advanced && <button className="link small" onClick={() => { setLimit(PAGE); setF((x) => ({ ...EMPTY, bucket: x.bucket, q: x.q })); }}>Clear filters</button>}
              </div>
            )}
          </div>
          <Inbox items={list.items} total={list.total} activeId={openId} loading={list.loading}
                 onOpen={setOpenId} onMore={() => setLimit((n) => n + PAGE)} />
        </div>
        <div className="sup-pane sup-admin-pane">
          {!openId ? <p className="empty sup-pad">Choose a conversation to read and reply.</p>
            : !conv ? <p className="empty sup-pad">Loading…</p>
            : meta && <SupportThread key={conv.id} conv={conv} viewer="admin" config={config} onSend={send}
                         uploadPath={`/api/admin/support/conversations/${conv.id}/attachments`}
                         placeholder={internal ? "Internal note: only support staff see this" : "Reply to the partner"}
                         composerNote={internal ? "Internal notes and their files are never shown to the partner." : ""}
                         toolbar={
                           <div className="seg small-seg sup-mode" role="group" aria-label="Message type">
                             <button type="button" className={!internal ? "on" : ""} aria-pressed={!internal} onClick={() => setInternal(false)}>Reply</button>
                             <button type="button" className={internal ? "on" : ""} aria-pressed={internal} onClick={() => setInternal(true)}>Internal note</button>
                           </div>}
                         header={
                           <div className="sup-head admin">
                             <button className="icon-btn sup-back" aria-label="Back to the list" onClick={() => setOpenId(null)}><Icon name="back" size={18} /></button>
                             {/* like a WhatsApp chat header: who, and what about; the details open from here */}
                             <button className="sup-head-who" onClick={() => setInfo(true)} title="Conversation info">
                               <span className="sup-avatar" aria-hidden="true">{initials(conv.user_name)}</span>
                               <span className="sup-head-text">
                                 <span className="sup-head-name">{conv.user_name}</span>
                                 <span className="sup-head-sub">{conv.subject} · {conv.number}</span>
                               </span>
                             </button>
                             <span className="sup-head-status"><StatusTag conv={conv} /></span>
                             {conv.assigned_admin_id !== me.id && (
                               <button className="link small sup-head-assign" disabled={busy}
                                       onClick={() => change({ assigned_admin_id: me.id })}>Assign to me</button>
                             )}
                             <button className="icon-btn sup-wide-btn" onClick={toggleWide} aria-pressed={!wide}
                                     aria-label={wide ? "Show the list beside the chat" : "Full-width chat"}
                                     title={wide ? "Show the list beside the chat" : "Full-width chat"}>
                               <Icon name="sidebar" size={18} />
                             </button>
                             <button className={`icon-btn${info ? " on" : ""}`} aria-label="Conversation info" aria-expanded={info}
                                     title="Conversation info" onClick={() => setInfo((i) => !i)}><Icon name="more" size={20} /></button>
                           </div>} />}
          {info && conv && meta && (
            <aside className="sup-info" aria-label="Conversation info">
              <div className="sup-info-head">
                <button className="icon-btn" aria-label="Close" onClick={() => setInfo(false)} autoFocus><Icon name="x" size={18} /></button>
                <b>Conversation info</b>
              </div>
              <div className="sup-info-body">
                <div className="sup-info-who">
                  <span className="sup-avatar" aria-hidden="true">{initials(conv.user_name)}</span>
                  <b>{conv.user_name}</b>
                  <span>{conv.user_email}</span>
                  {conv.org_name && <span>{conv.org_name}</span>}
                </div>
                <dl className="sup-info-facts">
                  <div><dt>Subject</dt><dd>{conv.subject}</dd></div>
                  <div><dt>Reference</dt><dd>{conv.number}</dd></div>
                  <div><dt>Started</dt><dd>{when(conv.created)}</dd></div>
                </dl>
                <Controls conv={conv} meta={meta} me={me} onChange={change} busy={busy} />
              </div>
            </aside>
          )}
        </div>
      </div>
    </section>
  );
}
