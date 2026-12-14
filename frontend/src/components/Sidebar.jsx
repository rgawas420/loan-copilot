import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";
import { UsageMeter } from "./Usage.jsx";
import { useInstallPrompt } from "../pwa.js";
import { THEMES, getTheme, setTheme } from "../theme.js";
import { historyText } from "../voice/states.js";

import { LANGUAGES, setPreference, t as tr, useLanguage } from "../i18n.js";
function groupOf(iso) {
  const d = new Date(iso), now = new Date();
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 86400000);
  if (diff <= 0) return "Today";
  if (diff === 1) return "Yesterday";
  if (diff < 7) return "Previous 7 days";
  if (diff < 30) return "Previous 30 days";
  return d.toLocaleString(undefined, { month: "long", year: "numeric" });
}

function useOutside(ref, onOutside, active) {
  useEffect(() => {
    if (!active) return;
    const h = (e) => { if (ref.current && !ref.current.contains(e.target)) onOutside(); };
    const k = (e) => { if (e.key === "Escape") onOutside(); };
    document.addEventListener("mousedown", h);
    document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [ref, onOutside, active]);
}

function ChatItem({ conv, active, archivedView, onOpen, onRename, onDelete, onPin, onArchive }) {
  const [menu, setMenu] = useState(false);
  const [mode, setMode] = useState(null);           // null | "rename" | "delete"
  const [title, setTitle] = useState(conv.title);
  const [error, setError] = useState("");
  const ref = useRef(null);
  useOutside(ref, () => setMenu(false), menu);

  async function rename(e) {
    e?.preventDefault();
    const t = title.trim();
    if (!t || t === conv.title) { setMode(null); setTitle(conv.title); return; }
    try { await onRename(conv.id, t); setMode(null); setError(""); }
    catch (err) { setError(err.message); }
  }

  if (mode === "rename") {
    return (
      <li className="chat-item editing">
        <form onSubmit={rename}>
          <label className="sr-only" htmlFor={`rn-${conv.id}`}>{tr("Chat name")}</label>
          <input id={`rn-${conv.id}`} autoFocus maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)}
                 onBlur={rename} onKeyDown={(e) => { if (e.key === "Escape") { setMode(null); setTitle(conv.title); } }} />
        </form>
        {error && <p className="side-error">{error}</p>}
      </li>
    );
  }
  if (mode === "delete") {
    return (
      <li className="chat-item confirming">
        <p>Delete “{conv.title}”?</p>
        <div className="confirm-row">
          <button className="btn btn-danger btn-sm" onClick={async () => {
            try { await onDelete(conv.id); } catch (err) { setError(err.message); setMode(null); }
          }}>{tr("Delete")}</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setMode(null)}>{tr("Cancel")}</button>
        </div>
      </li>
    );
  }
  return (
    <li className={`chat-item${active ? " active" : ""}${menu ? " menu-open" : ""}`} ref={ref}>
      <a href={`#/c/${conv.id}`} onClick={(e) => { e.preventDefault(); onOpen(conv.id); }}
         aria-current={active ? "page" : undefined} title={conv.voice ? `${conv.title} · ${historyText(conv.voice)}` : conv.title}>
        {conv.pinned && <Icon name="pin" size={13} className="pin-mark" />}
        {conv.voice && <span className="voice-mark" role="img" aria-label={tr("Voice chat")}><Icon name="mic" size={13} /></span>}
        {conv.title}
      </a>
      <button className="icon-btn item-more" aria-label={`Options for ${conv.title}`} aria-haspopup="menu"
              aria-expanded={menu} onClick={() => setMenu((m) => !m)}><Icon name="more" /></button>
      {menu && (
        <div className="menu" role="menu">
          {!archivedView && (
            <button role="menuitem" onClick={() => { setMenu(false); onPin(conv.id, !conv.pinned).catch((e) => setError(e.message)); }}>
              <Icon name="pin" />{conv.pinned ? "Unpin" : "Pin"}
            </button>
          )}
          <button role="menuitem" onClick={() => { setMenu(false); setTitle(conv.title); setMode("rename"); }}><Icon name="edit" />{tr("Rename")}</button>
          <button role="menuitem" onClick={() => { setMenu(false); onArchive(conv.id, !archivedView).catch((e) => setError(e.message)); }}>
            <Icon name="archive" />{archivedView ? "Unarchive" : "Archive"}
          </button>
          <button role="menuitem" className="danger-text" onClick={() => { setMenu(false); setMode("delete"); }}>
            <Icon name="trash" />Delete
          </button>
        </div>
      )}
      {error && <p className="side-error">{error}</p>}
    </li>
  );
}

/** Auto, English, हिंदी or मराठी for this account (MULTILINGUAL): the screens' language, and the first language of a
 *  new chat. Shown only when the server offers it (GET /api/language says available). */
function LanguagePicker() {
  const lang = useLanguage();
  const [available, setAvailable] = useState(false);
  useEffect(() => {
    let live = true;
    api.language().then((r) => { if (live) setAvailable(!!r?.available); }).catch(() => {});
    return () => { live = false; };
  }, []);
  if (!available) return null;
  const choose = (v) => {
    setPreference(v);                                  // at once on screen; the server keeps it for the account
    api.setLanguage(v).catch(() => {});
  };
  return (
    <div className="theme-row" role="group" aria-label={tr("Language")}>
      <span>{tr("Language")}</span>
      <div className="theme-opts lang-opts">
        {LANGUAGES.map(([id, name]) => (
          <button key={id} type="button" role="menuitemradio" aria-checked={lang === id} title={name} aria-label={name}
                  className={lang === id ? "on" : ""} onClick={() => choose(id)}>{id === "auto" ? "A" : id === "en" ? "En" : name}</button>
        ))}
      </div>
    </div>
  );
}

/** Light, Dark or System, on this browser. The menu stays open, so the choice can be seen and changed. */
function ThemePicker() {
  const [theme, pick] = useState(getTheme);
  return (
    <div className="theme-row" role="group" aria-label={tr("Theme")}>
      <span>{tr("Theme")}</span>
      <div className="theme-opts">
        {THEMES.map(([id, name, icon]) => (
          <button key={id} type="button" role="menuitemradio" aria-checked={theme === id} aria-label={`${name} theme`} title={name}
                  className={theme === id ? "on" : ""} onClick={() => { setTheme(id); pick(id); }}><Icon name={icon} size={16} /></button>
        ))}
      </div>
    </div>
  );
}

function UserMenu({ user, page, onAdmin, onChat, onPassword, onLogout, onBilling, onKeys, typeLabel }) {
  const [open, setOpen] = useState(false);
  const [iosHelp, setIosHelp] = useState(false);
  const { canInstall, iosHint, install } = useInstallPrompt();
  const ref = useRef(null);
  useOutside(ref, () => setOpen(false), open);
  const initials = user.name.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
  return (
    <div className="user-menu" ref={ref}>
      {open && (
        <div className="menu up" role="menu">
          <div className="menu-head"><b>{user.name}</b><span>{user.email}</span></div>
          <ThemePicker />
          <LanguagePicker />
          {user.role === "admin" && (page === "admin"
            ? <button role="menuitem" onClick={() => { setOpen(false); onChat(); }}><Icon name="compose" />{tr("Back to chats")}</button>
            : <button role="menuitem" onClick={() => { setOpen(false); onAdmin(); }}><Icon name="shield" />Admin console</button>)}
          {onBilling && <button role="menuitem" onClick={() => { setOpen(false); onBilling(); }}><Icon name="card" />{tr("Usage & billing")}</button>}
          {onKeys && <button role="menuitem" onClick={() => { setOpen(false); onKeys(); }}><Icon name="key" />{tr("AI provider keys")}</button>}
          <button role="menuitem" onClick={() => { setOpen(false); onPassword(); }}><Icon name="key" />{tr("Change password")}</button>
          {canInstall && (
            <button role="menuitem" onClick={() => { setOpen(false); install(); }}><Icon name="download" />{tr("Install app")}</button>
          )}
          {iosHint && (
            <button role="menuitem" onClick={() => setIosHelp((v) => !v)} aria-expanded={iosHelp}>
              <Icon name="download" />Install app
            </button>
          )}
          {iosHint && iosHelp && (
            <p className="menu-note">In Safari, tap <b>{tr("Share")}</b>, then <b>{tr("Add to Home Screen")}</b>.</p>
          )}
          <button role="menuitem" onClick={onLogout}><Icon name="logout" />{tr("Log out")}</button>
        </div>
      )}
      <button className="user-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="avatar">{initials}</span>
        <span className="user-name"><span>{user.name}</span>{user.role === "admin" && <small>Admin</small>}{user.role === "support_manager" && <small>{tr("Support")}</small>}{user.role === "user" && typeLabel && <small>{typeLabel}</small>}</span>
      </button>
    </div>
  );
}

export default function Sidebar({ user, page, conversations, loading, activeId, query, onQuery, onNew, onOpen, onRename,
                                  onDelete, onPin, onArchive, archivedView, onArchivedView, voiceOnly = false,
                                  onVoiceOnly, onAdmin, onPassword,
                                  onLogout, onCollapse, onBilling, onKeys, usage,
                                  onDocs, docSessions = [], activeDocId, onOpenDoc,
                                  onSupport, supportUnread = 0, inboxUnread = 0, onInbox, onDesk,
                                  feedbackDue = 0, onFeedback, onHome, typeLabel, onTools, onRequests, chats = true }) {
  // chats: false for an account without New Chat (a Banking Partner): no New chat, search or chat list
  const docsPage = page === "docs";
  // VOICE_V2 stage 5: the server marks every chat ("voice": null or its summary) only when voice history is on
  const voiceHistory = voiceOnly || conversations.some((c) => "voice" in c);
  const groups = [];
  for (const c of conversations) {
    const g = c.pinned && !archivedView ? "Pinned" : groupOf(c.updated);
    if (!groups.length || groups.at(-1).name !== g) groups.push({ name: g, items: [] });
    groups.at(-1).items.push(c);
  }

  return (
    <nav className="sidebar" aria-label={tr("Chats")}>
      <div className="side-top">
        <button className="icon-btn" aria-label={tr("Close sidebar")} title={tr("Close sidebar")} onClick={onCollapse}>
          <Icon name="sidebar" size={20} />
        </button>
        {chats && <button className="icon-btn" aria-label={tr("New chat")} title={tr("New chat")} onClick={onNew}><Icon name="compose" size={20} /></button>}
      </div>

      {onHome && (                                   // ACCOUNT_TYPES=on: each account type's dashboard, first in the list
        <button className={`side-link${page === "home" ? " active" : ""}`} onClick={onHome}>
          <Icon name="gauge" /><span>{tr("Home")}</span>
        </button>
      )}
      {chats && (
        <button className="side-new" onClick={onNew}>
          <span className="logo" aria-hidden="true"></span><span>{tr("New chat")}</span><Icon name="compose" />
        </button>
      )}
      {onDocs && (
        <button className={`side-link${docsPage ? " active" : ""}`} onClick={onDocs}>
          <Icon name="file" /><span>{tr("Document Chat")}</span>
        </button>
      )}
      {onRequests && (                               // LEADS_CRM: a General User's loan requests
        <button className={`side-link${page === "requests" ? " active" : ""}`} onClick={onRequests}>
          <Icon name="file" /><span>{tr("My loan requests")}</span>
        </button>
      )}
      {onTools && (                                  // TOOLS_PAGE: calculators and other tools
        <button className={`side-link${page === "tools" ? " active" : ""}`} onClick={onTools}>
          <Icon name="calc" /><span>{tr("Tools")}</span>
        </button>
      )}
      {onSupport && (
        <button className={`side-link${page === "support" ? " active" : ""}`} onClick={onSupport}
                aria-label={supportUnread ? `Help & Support, ${supportUnread} unread` : undefined}>
          <Icon name="chat" /><span>{tr("Help & Support")}</span>
          {supportUnread > 0 && <span className="sup-count" aria-hidden="true">{supportUnread}</span>}
        </button>
      )}
      {user.role === "support_manager" && (
        <button className={`side-link${page === "desk" ? " active" : ""}`} onClick={onDesk}
                aria-label={inboxUnread ? `Support desk, ${inboxUnread} conversations unread` : undefined}>
          <Icon name="shield" /><span>Support desk</span>
          {inboxUnread > 0 && <span className="sup-count" aria-hidden="true">{inboxUnread}</span>}
        </button>
      )}
      {user.role === "admin" && (
        <button className={`side-link${page === "admin" ? " active" : ""}`}
                onClick={inboxUnread ? onInbox : feedbackDue && onFeedback ? onFeedback : onAdmin}
                aria-label={inboxUnread || feedbackDue ? `Admin console, ${inboxUnread} support conversations unread, ${feedbackDue} answer feedback to review or overdue` : undefined}>
          <Icon name="shield" /><span>Admin console</span>
          {inboxUnread + feedbackDue > 0 && <span className="sup-count" aria-hidden="true"
            title={`${inboxUnread} unread support conversations · ${feedbackDue} answer feedback to review or overdue`}>{inboxUnread + feedbackDue}</span>}
        </button>
      )}

      {docsPage ? (
        <div className="side-list">
          <section>
            <h2>{tr("Document chats")}</h2>
            {!docSessions.length && <p className="side-empty">{tr("Your document chats appear here until they expire.")}</p>}
            <ul>
              {docSessions.map((s) => (
                <li key={s.id} className={`chat-item${s.id === activeDocId ? " active" : ""}`}>
                  <a href={`#/docs/${s.id}`} onClick={(e) => { e.preventDefault(); onOpenDoc(s.id); }}
                     aria-current={s.id === activeDocId ? "page" : undefined} title={s.title || "Untitled document chat"}>
                    {s.title || "Untitled document chat"}
                    <span className="side-doc-meta">deleted in {Math.max(1, Math.round((s.expires_at - Date.now() / 1000) / 3600))} h if unused</span>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        </div>
      ) : !chats ? <div className="side-list" /> : (<>
      <div className="side-search">
        <Icon name="search" />
        <label htmlFor="chat-search" className="sr-only">{tr("Search chats")}</label>
        <input id="chat-search" type="search" placeholder={tr("Search chats")} value={query} onChange={(e) => onQuery(e.target.value)} />
        {voiceHistory && onVoiceOnly && (
          <button type="button" className={`icon-btn voice-filter${voiceOnly ? " on" : ""}`} aria-pressed={voiceOnly}
                  aria-label={tr("Voice chats only")} title={tr("Voice chats only")} onClick={() => onVoiceOnly(!voiceOnly)}>
            <Icon name="mic" size={16} />
          </button>
        )}
      </div>

      <div className="side-list">
        {loading && !conversations.length && <p className="side-empty">{tr("Loading chats…")}</p>}
        {archivedView && (
          <button className="side-back" onClick={() => onArchivedView(false)}><Icon name="back" size={16} />{tr("Archived chats")}</button>
        )}
        {!loading && !conversations.length && (
          <p className="side-empty">{voiceOnly ? tr("No voice chats yet.") : query ? "No chats match your search." : archivedView ? "No archived chats." : "Your chats will appear here."}</p>
        )}
        {groups.map((g) => (
          <section key={g.name}>
            <h2>{g.name}</h2>
            <ul>
              {g.items.map((c) => (
                <ChatItem key={c.id} conv={c} active={page === "chat" && c.id === activeId} archivedView={archivedView}
                          onOpen={onOpen} onRename={onRename} onDelete={onDelete} onPin={onPin} onArchive={onArchive} />
              ))}
            </ul>
          </section>
        ))}
        {!archivedView && (
          <button className="side-archived" onClick={() => onArchivedView(true)}><Icon name="archive" size={15} />{tr("Archived chats")}</button>
        )}
      </div>
      </>)}

      {chats && <UsageMeter usage={usage} onOpen={onBilling} />}
      <UserMenu user={user} page={page} onAdmin={onAdmin} onChat={onNew} onPassword={onPassword} onLogout={onLogout}
                onBilling={onBilling} onKeys={onKeys} typeLabel={typeLabel} />
    </nav>
  );
}
