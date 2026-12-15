import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { api, setUnauthorizedHandler } from "./api.js";
import { useConversation } from "./useConversation.js";
import { takeCase } from "./askHandoff.js";
import AuthScreen from "./components/AuthScreen.jsx";
import ChatView from "./components/ChatView.jsx";
import Icon from "./components/Icon.jsx";
import PasswordDialog from "./components/PasswordDialog.jsx";
import Sidebar from "./components/Sidebar.jsx";
import AccountNotices from "./components/AccountNotices.jsx";
import { setPreference, t as tr, useLanguage } from "./i18n.js";
import { loadSkinFonts, skinAttr } from "./skin.js";

const BankerRegistration = lazy(() => import("./components/BankerRegistration.jsx"));
const Marketplace = lazy(() => import("./marketplace/Marketplace.jsx"));

// Routes live in the hash: #/ (new chat), #/c/<id> (a saved chat), #/docs and #/docs/<id> (Document Chat),
// #/billing (usage & billing), #/keys (own AI provider keys), #/admin (admin console; #/admin/support its inbox),
// #/support, #/support/<id> and #/support/new[?conv=<chat id>&msg=<message id> | ?doc=<doc chat id>&dmsg=<answer id>]
// (Help & Support), #/home (each account type's dashboard, ACCOUNT_TYPES=on), #/tools and #/tools/<id> (Tools, TOOLS_PAGE).
function parseRoute(hash = window.location.hash) {
  const m = hash.match(/^#\/c\/([A-Za-z0-9]+)$/);
  if (m) return { page: "chat", id: m[1] };
  const d = hash.match(/^#\/docs(?:\/([a-f0-9]{24}))?$/);
  if (d) return { page: "docs", id: d[1] || null };
  const s = hash.match(/^#\/support(?:\/(new|\d+))?(?:\?(.*))?$/);
  if (s) {
    // about: the response the new conversation is about (New Chat: conv + msg; Document Chat: doc + dmsg)
    const q = new URLSearchParams(s[2] || "");
    const about = s[1] !== "new" ? null
      : q.get("conv") && q.get("msg") ? { kind: "chat", conv: q.get("conv"), msg: q.get("msg") }
      : q.get("doc") && /^\d+$/.test(q.get("dmsg") || "") ? { kind: "doc", doc: q.get("doc"), dmsg: Number(q.get("dmsg")) }
      : null;
    return { page: "support", id: s[1] || null, about };
  }
  const desk = hash.match(/^#\/support-desk(?:\/(\d+))?$/);          // Support Managers' inbox
  if (desk) return { page: "desk", supportId: desk[1] ? Number(desk[1]) : null };
  const ticket = hash.match(/^#\/admin\/support(?:\/(\d+))?$/);     // /<id>: from an instant alert
  if (ticket) return { page: "admin", tab: "support", supportId: ticket[1] ? Number(ticket[1]) : null };
  if (hash === "#/admin" || hash === "#admin") return { page: "admin" };
  const adminTab = hash.match(/^#\/admin\/([a-z_]+)$/);           // #/admin/ai_response: one section, linkable
  if (adminTab) return { page: "admin", tab: adminTab[1] };
  if (hash === "#/billing") return { page: "billing" };
  if (hash === "#/keys") return { page: "keys" };
  if (hash === "#/home") return { page: "home" };
  if (hash === "#/requests") return { page: "requests" };                // a General User's loan requests (LEADS_CRM)
  if (hash === "#/partner-apply") return { page: "partner-apply" };      // a General User applies (CHANNEL_PARTNER stage 4)
  const tool = hash.match(/^#\/tools(?:\/([a-z]+)(?:\/([a-z0-9-]+))?)?$/);   // #/tools/knowledge/<lesson>
  if (tool) return { page: "tools", tool: tool[1] || null, lesson: tool[2] || null };
  return { page: "chat", id: null };
}

// Links from the earlier version: /?case=ID#t=TOKEN open that saved case in a new chat.
function readLegacyLink() {
  const caseId = new URLSearchParams(window.location.search).get("case");
  const token = new URLSearchParams(window.location.hash.slice(1)).get("t");
  return caseId && token ? { caseId, token } : null;
}

// Admin and billing screens load on demand: partners never download the admin console.
const AdminConsole = lazy(() => import("./components/AdminConsole.jsx"));
const BillingPage = lazy(() => import("./components/BillingPage.jsx"));
const ApiKeys = lazy(() => import("./components/ApiKeys.jsx"));
const DocumentChat = lazy(() => import("./components/DocumentChat.jsx"));
const SupportPage = lazy(() => import("./components/SupportPage.jsx"));
const SupportDesk = lazy(() => import("./components/SupportDesk.jsx"));
const Dashboard = lazy(() => import("./components/Dashboard.jsx"));
const ToolsPage = lazy(() => import("./components/ToolsPage.jsx"));
const MyRequests = lazy(() => import("./components/MyRequests.jsx"));
const BankerPortal = lazy(() => import("./components/BankerPortal.jsx"));
const PartnerApplication = lazy(() => import("./components/PartnerApplication.jsx"));
// The page each route needs (app/core/permissions.py): a page the account may not use opens a new chat instead.
const PAGE_FEATURE = { billing: "billing", keys: "byok", docs: "doc_chat" };
const SUPPORT_STAFF = ["admin", "support_manager"];
const SUPPORT_POLL_MS = 30000;                   // unread replies (and, for admins, the support inbox) for the badges
const PageLoading = () => <main className="chat-main"><p className="muted page-loading" role="status">Loading…</p></main>;

const isNarrow = () => window.matchMedia("(max-width: 900px)").matches;

/** While answer monitoring is on: its notice, until the partner acknowledges this version. Nothing they ask is
 *  recorded for review before they do (app/services/answer_log.py). */
function MonitoringNotice() {
  const [n, setN] = useState(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => { api.monitoringNotice().then(setN).catch(() => {}); }, []);
  if (!n?.active || n.acknowledged) return null;
  // The admins' wording, unchanged: only laid out. The first sentence leads, the middle ones are a checklist, and
  // with three sentences or more the last one stands out as the tip.
  const parts = (n.text.match(/[^.!?]+[.!?]+(?=\s|$)/g) || [n.text]).map((x) => x.trim());
  const tip = parts.length >= 3 ? parts.pop() : "";
  const [lead, ...points] = parts;
  const acknowledge = () => {
    setSaving(true); setError("");
    api.monitoringAck(n.version).then(setN).catch((e) => setError(e.message)).finally(() => setSaving(false));
  };
  return (
    <section className="monitor-notice" role="region" aria-labelledby="monitor-notice-title" aria-describedby="monitor-notice-lead">
      <header className="monitor-head">
        <span className="monitor-badge" aria-hidden="true"><Icon name="shield" size={22} /></span>
        <div>
          <span className="monitor-kicker">Privacy notice</span>
          <h2 id="monitor-notice-title">How your chats are used</h2>
        </div>
      </header>
      <div className="monitor-body">
        <p className="monitor-lead" id="monitor-notice-lead">{lead}</p>
        {points.length > 0 && <ul className="monitor-points">
          {points.map((x, i) => <li key={i}><span className="monitor-dot" aria-hidden="true"><Icon name="check" size={13} /></span>{x}</li>)}
        </ul>}
        {tip && <p className="monitor-tip" role="note"><Icon name="alert" size={16} /><span>{tip}</span></p>}
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      <footer className="monitor-actions">
        <span className="monitor-foot">We will ask again only if this notice changes.</span>
        <button className="btn btn-primary" onClick={acknowledge} disabled={saving} aria-busy={saving}>
          {saving ? "Saving…" : "I understand"}</button>
      </footer>
    </section>
  );
}
const byUpdated = (a, b) => (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) || (b.updated || "").localeCompare(a.updated || "");

function Workspace({ user, access, onLogout, onAccessChanged }) {
  // access: /api/auth/me's "features" and "account_types". The menus and pages follow it; the server enforces it.
  const typesOn = !!access?.typesOn;
  const can = useCallback((f) => !access?.features || access.features.includes(f), [access]);
  const kind = access?.kind || "partner";             // partner / customer / banker (/api/auth/me "kind")
  // A Channel Partner applicant (CHANNEL_PARTNER_APPROVAL_PROMPT.md): their Home is the application, whatever the
  // switches say; every other page is closed to them by the server (and so by can()).
  const applicant = kind === "partner_pending";
  const partner = (!typesOn && !applicant) || kind === "partner";
  const banker = kind === "banker";                   // an approved Banking Partner: the portal is the home page
  // LEADS_CRM: a General User with at least one loan request gets "My loan requests" in the sidebar
  const [hasRequests, setHasRequests] = useState(false);
  useEffect(() => {
    if (kind !== "customer") { setHasRequests(false); return; }
    api.myLeads().then((r) => setHasRequests(!!r?.on && r.leads.length > 0)).catch(() => setHasRequests(false));
  }, [kind]);
  const homeOn = typesOn || banker || applicant;
  const chatsOn = can("new_chat");
  const skinOn = !!access?.designSkin;                // DESIGN_SKIN: the new look, on every page
  useLanguage();                                      // every screen re-renders when the language changes
  useEffect(() => {                                   // the account's preference (another device may have set it)
    api.language().then((r) => { if (r?.available) setPreference(r.preference); else setPreference("auto"); })
      .catch(() => {});
  }, []);
  const [route, setRoute] = useState(parseRoute);
  const [conversations, setConversations] = useState([]);
  const [listLoading, setListLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [archivedView, setArchivedView] = useState(false);
  const [voiceOnly, setVoiceOnly] = useState(false);      // VOICE_V2 stage 5: only the chats held by voice
  const [sidebarOpen, setSidebarOpen] = useState(() => !isNarrow());
  const [narrow, setNarrow] = useState(isNarrow);
  const drawer = narrow && sidebarOpen;           // the sidebar is a modal drawer over the page
  const [pwOpen, setPwOpen] = useState(false);
  const [health, setHealth] = useState({ text: "Checking service", ok: null });
  const [usage, setUsage] = useState(null);
  const [billingOn, setBillingOn] = useState(true);         // BILLING_ENABLED: off = no meter, warnings or billing page
  const billingRef = useRef(true);
  // The server's usage summary: set from a response that carries it, or fetched again (null).
  const refreshUsage = useCallback((u) => {
    if (!billingRef.current) return;
    if (u) setUsage(u);
    else api.usage().then((r) => {
      if (r.enabled === false) { billingRef.current = false; setBillingOn(false); setUsage(null); }
      else setUsage(r);
    }).catch(() => {});
  }, []);
  useEffect(() => { refreshUsage(null); }, [refreshUsage]);
  const [ownKeys, setOwnKeys] = useState(false);          // the admin offers own API keys (BYOK) to this user
  useEffect(() => { api.byok().then((o) => setOwnKeys(o.enabled && o.plan_allows)).catch(() => {}); }, []);
  const [docsOn, setDocsOn] = useState(false);              // Document Chat is switched on (DOC_CHAT_ENABLED)
  const [docSessions, setDocSessions] = useState([]);
  const refreshDocs = useCallback(() => {
    api.docSessions().then((r) => { setDocsOn(true); setDocSessions(r.sessions); }).catch(() => setDocsOn(false));
  }, []);
  useEffect(() => { refreshDocs(); }, [refreshDocs]);
  const [tools, setTools] = useState(null);                // Tools (TOOLS_PAGE): null until known; [] = no menu
  const toolsRef = useRef(null);                           // read by the route handler without re-running it
  toolsRef.current = tools;
  useEffect(() => { api.tools().then((r) => setTools(r.enabled ? r.tools : [])).catch(() => setTools([])); }, []);
  const [supportUnread, setSupportUnread] = useState(0);   // replies from support the user has not read
  const [inboxUnread, setInboxUnread] = useState(0);       // admins: support conversations with unread messages
  const [feedbackDue, setFeedbackDue] = useState(0);       // admins: disliked answers to review or overdue
  const refreshSupport = useCallback(() => {
    if (document.visibilityState !== "visible") return;
    api.supportUnread().then((r) => setSupportUnread(r.unread)).catch(() => {});
    if (SUPPORT_STAFF.includes(user.role)) api.adminSupportSummary().then((r) => setInboxUnread(r.counts.unread)).catch(() => {});
    if (user.role === "admin") api.ragFeedbackSummary().then((r) => setFeedbackDue(r.badge)).catch(() => {});
  }, [user.role]);
  useEffect(() => {
    refreshSupport();
    const t = setInterval(refreshSupport, SUPPORT_POLL_MS);
    document.addEventListener("visibilitychange", refreshSupport);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", refreshSupport); };
  }, [refreshSupport]);
  const queryRef = useRef(query);
  queryRef.current = query;
  const archivedRef = useRef(archivedView);
  archivedRef.current = archivedView;
  const voiceOnlyRef = useRef(voiceOnly);
  voiceOnlyRef.current = voiceOnly;

  const upsert = useCallback((summary) => {
    if (!summary?.id) return;
    setConversations((list) => {
      const others = list.filter((c) => c.id !== summary.id);
      const prev = list.find((c) => c.id === summary.id);
      // A chat archived (or unarchived) leaves this list, even if a late autosave reports it afterwards.
      if (summary.archived !== undefined && summary.archived !== archivedRef.current) return others;
      if (!prev && (queryRef.current || archivedRef.current || voiceOnlyRef.current)) return list;   // not into a filtered list
      return [{ ...prev, ...summary }, ...others].sort(byUpdated);
    });
  }, []);

  const onCreated = useCallback((conv, isCurrent) => {
    upsert({ id: conv.id, title: conv.title, created: conv.created, updated: conv.updated });
    if (isCurrent) {
      window.history.replaceState(null, "", `${window.location.pathname}#/c/${conv.id}`);
      setRoute({ page: "chat", id: conv.id });
    }
  }, [upsert]);

  const conv = useConversation({ onCreated, onSaved: upsert, onUsage: refreshUsage });
  const { open, newChat } = conv;
  // "Ask support about this answer": stable, so streaming an answer does not re-render the others.
  const convIdRef = useRef(conv.id);
  convIdRef.current = conv.id;
  const askSupport = useCallback((mid) => {
    if (convIdRef.current) {
      window.location.hash = `#/support/new?conv=${encodeURIComponent(convIdRef.current)}&msg=${encodeURIComponent(mid)}`;
    }
  }, []);

  // Route changes (sidebar clicks, back/forward) open the matching chat.
  const handleRoute = useCallback(async (r) => {
    if (r.page === "admin" && r.tab === "support" && user.role === "support_manager") r = { page: "desk", supportId: r.supportId };
    if ((r.page === "admin" && user.role !== "admin") || (r.page === "desk" && !SUPPORT_STAFF.includes(user.role))) r = { page: "chat", id: null };
    if ((PAGE_FEATURE[r.page] && !can(PAGE_FEATURE[r.page])) || (r.page === "home" && !homeOn)
        || (r.page === "partner-apply" && !access?.partnerApply)) r = { page: "chat", id: null };
    // No New Chat for this account (a Banking Partner): the chat pages open its home page instead
    if (r.page === "chat" && !chatsOn && homeOn) {
      window.history.replaceState(null, "", `${window.location.pathname}#/home`);
      r = { page: "home" };
    }
    // Tools: while the list is loading the page waits; with no tools (switched off) it opens a new chat
    const tl = toolsRef.current;
    if (r.page === "tools" && tl && (!tl.length || (r.tool && !tl.some((x) => x.id === r.tool)))) r = { page: "chat", id: null };
    setRoute(r);
    if (r.page !== "chat") return;
    if (r.id) { open(r.id); return; }
    const legacy = readLegacyLink();
    if (legacy) {
      window.history.replaceState(null, "", "/#/");
      try {
        const saved = await api.loadCase(legacy.caseId, legacy.token);
        newChat(saved.case, "I opened your saved case. Here is where we left off.");
        return;
      } catch { /* fall through to a blank chat */ }
    }
    const handed = takeCase();                    // Tools > CIBIL Check "Use in New Chat"
    if (handed) { newChat(handed.fields, handed.note); return; }
    newChat();
  }, [open, newChat, user.role, can, homeOn, chatsOn, access?.partnerApply]);

  useEffect(() => {                             // the tools list arrived while a Tools link was open: check it now
    if (tools && route.page === "tools") handleRoute(parseRoute());
  }, [tools]);                                   // eslint-disable-line react-hooks/exhaustive-deps

  const landed = useRef(false);
  useEffect(() => {
    // Opening the app without a page: account types on, each type starts on its dashboard (#/ is still New Chat).
    if (!landed.current && homeOn && !readLegacyLink() && ["", "#"].includes(window.location.hash)) {
      window.history.replaceState(null, "", `${window.location.pathname}#/home`);
    }
    landed.current = true;
    handleRoute(parseRoute());
    const onHash = () => handleRoute(parseRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [handleRoute]);

  useEffect(() => {                             // the sidebar is an overlay on narrow screens: close it when shrinking
    const mq = window.matchMedia("(max-width: 900px)");
    const onChange = (e) => { setSidebarOpen(!e.matches); setNarrow(e.matches); };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  // The drawer is modal: focus moves into it, Escape closes it, and focus goes back to the menu button.
  const wasDrawer = useRef(false);
  useEffect(() => {
    if (drawer) {
      document.querySelector(".sidebar button")?.focus({ preventScroll: true });
      const onKey = (e) => { if (e.key === "Escape" && !e.defaultPrevented && !document.querySelector("dialog[open], .menu")) setSidebarOpen(false); };
      document.addEventListener("keydown", onKey);
      wasDrawer.current = true;
      return () => document.removeEventListener("keydown", onKey);
    }
    if (wasDrawer.current) {
      wasDrawer.current = false;
      if (!document.activeElement || document.activeElement === document.body) {
        document.querySelector('[aria-label="Open sidebar"]')?.focus({ preventScroll: true });
      }
    }
    return undefined;
  }, [drawer]);

  useEffect(() => {
    api.health()
      .then((h) => setHealth((h.llm_configured ?? h.groq_configured)
        ? { text: `Ready: ${h.structured_programs} programs, ${h.vector_store} knowledge base`, ok: true, checklist: !!h.loan_checklist }
        : { text: `Rules only: add ${h.llm_provider === "openai" ? "OPENAI_API_KEY" : "GROQ_API_KEY"} for explanations, free-text intake and chat`, ok: false,
            checklist: !!h.loan_checklist }))
      .catch(() => setHealth({ text: "Service offline", ok: false }));
  }, []);

  useEffect(() => {                             // conversation list, filtered by the search box
    let live = true;
    const t = setTimeout(() => {
      setListLoading(true);
      api.conversations(query.trim(), archivedView, voiceOnly)
        .then((r) => live && setConversations(r.conversations))
        .catch(() => {})
        .finally(() => live && setListLoading(false));
    }, query ? 250 : 0);
    return () => { live = false; clearTimeout(t); };
  }, [query, archivedView, voiceOnly]);

  function go(hash) {
    if (isNarrow()) setSidebarOpen(false);
    if (window.location.hash === hash) handleRoute(parseRoute(hash));
    else window.location.hash = hash;
  }

  async function remove(id) {
    await api.deleteConversation(id);
    conv.forget(id);
    setConversations((list) => list.filter((c) => c.id !== id));
    if (route.page === "chat" && route.id === id) go("#/");
  }

  async function rename(id, title) {
    upsert(await conv.rename(id, title));
  }

  async function pin(id, pinned) {
    upsert(await api.updateConversation(id, { pinned }));
  }

  async function archive(id, archived) {
    upsert(await api.updateConversation(id, { archived }));
    if (archived && route.page === "chat" && route.id === id) go("#/");
  }

  const active = conversations.find((c) => c.id === conv.id);
  const title = active?.title || (conv.id ? "Chat" : "New chat");
  const currentSummary = conv.id ? active || { id: conv.id, title, pinned: false } : null;

  const page = route.page === "admin" && user.role === "admin"
        ? <AdminConsole me={user} sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)}
                        initialTab={route.tab || "overview"} supportUnread={inboxUnread} feedbackDue={feedbackDue}
                        supportId={route.supportId} />
        : route.page === "desk" && SUPPORT_STAFF.includes(user.role)
        ? <SupportDesk me={user} ticket={route.supportId} sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)} />
        : route.page === "support"
        ? <SupportPage route={route} sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)}
                       onUnreadChanged={refreshSupport} go={go} />
        : (route.page === "home" && applicant) || (route.page === "partner-apply" && access?.partnerApply)
        ? <PartnerApplication key={route.page} user={user} mode={applicant ? "status" : "apply"} sidebarOpen={sidebarOpen}
                              onOpenSidebar={() => setSidebarOpen(true)} go={go}
                              onChanged={applicant ? null : () => { onAccessChanged(); go("#/home"); }} />
        : route.page === "home" && banker
        ? <BankerPortal user={user} sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)} go={go}
                        hasTools={!!tools?.length} />
        : route.page === "home" && typesOn
        ? <Dashboard user={user} partner={partner} can={can} conversations={conversations} docSessions={docsOn ? docSessions : []}
                     usage={usage} sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)} go={go} />
        : route.page === "requests" && kind === "customer"
        ? <MyRequests sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)} go={go} />
        : route.page === "tools"
        ? (tools ? <ToolsPage toolId={route.tool} lesson={route.lesson} tools={tools} canAsk={can("new_chat")}
                              sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)} go={go} />
                 : <PageLoading />)
        : route.page === "billing" && billingOn && can("billing")
        ? <BillingPage sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)} onUsageChanged={refreshUsage} />
        : route.page === "keys" && can("byok")
        ? <ApiKeys sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)} />
        : route.page === "docs" && can("doc_chat")
        ? <DocumentChat sid={route.id} isAdmin={user.role === "admin"} sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)}
                        onSid={(id) => { window.history.replaceState(null, "", `${window.location.pathname}#/docs/${id}`);
                                         setRoute({ page: "docs", id }); refreshDocs(); }}
                        onChanged={refreshDocs} onNew={() => go("#/docs")} onUsage={refreshUsage}
                        onDeleted={() => { refreshDocs(); go("#/docs"); }} />
        : <ChatView c={conv} conv={currentSummary} title={title} health={health} isAdmin={user.role === "admin"}
                    isCustomer={kind === "customer" || kind === "banker"}
                    onAskSupport={askSupport}
                    usage={usage} onViewUsage={can("billing") ? () => go("#/billing") : null} can={can}
                    sidebarOpen={sidebarOpen} onOpenSidebar={() => setSidebarOpen(true)} onNewChat={() => go("#/")}
                    onRename={(t) => rename(conv.id, t)} onPin={(p) => pin(conv.id, p)}
                    onArchive={(a) => archive(conv.id, a)} onDelete={() => remove(conv.id)}
                    onVoiceHistory={(id, v) => v && setConversations((list) =>
                      list.map((x) => (x.id === id ? { ...x, voice: v } : x)))} />;
  // DESIGN_SKIN: every page takes the new look when it is on, New Chat and Document Chat included (their own rules
  // are the "Stage 6" block of skin-pb.css). The sidebar and the password dialog take it too (DESIGN_REFRESH_AUDIT.md
  // decision 1). With the switch off nothing carries data-skin and every screen keeps its original look.

  return (
    <div className={`app${sidebarOpen ? " side-open" : ""}`}>
      {sidebarOpen && (
        <div className="skin-slot" data-skin={skinAttr(skinOn)}>
          <div className="scrim side-scrim" onClick={() => setSidebarOpen(false)} />
          <Sidebar user={user} page={route.page} conversations={conversations} loading={listLoading} activeId={conv.id}
                   query={query} onQuery={setQuery} onNew={() => go("#/")} onOpen={(id) => go(`#/c/${id}`)}
                   onRename={rename} onDelete={remove} onPin={pin} onArchive={archive}
                   archivedView={archivedView} onArchivedView={(v) => { setArchivedView(v); setQuery(""); }}
                   voiceOnly={voiceOnly} onVoiceOnly={setVoiceOnly}
                   onAdmin={() => go("#/admin")} onBilling={billingOn && can("billing") ? () => go("#/billing") : null} usage={usage}
                   onKeys={ownKeys && can("byok") ? () => go("#/keys") : null}
                   onDocs={docsOn && can("doc_chat") ? () => go("#/docs") : null} docSessions={docSessions}
                   onHome={homeOn ? () => go("#/home") : null} chats={chatsOn} typeLabel={homeOn ? (banker ? tr("Banking Partner") : applicant ? tr("Channel Partner (applied)") : partner ? tr("Channel Partner") : tr("General User")) : null}
                   onTools={tools?.length ? () => go("#/tools") : null}
                   onRequests={hasRequests || route.page === "requests" ? () => go("#/requests") : null}
                   onSupport={() => go("#/support")} supportUnread={supportUnread} inboxUnread={inboxUnread}
                   feedbackDue={feedbackDue} onFeedback={() => go("#/admin/rag")}
                   onInbox={() => go("#/admin/support")} onDesk={() => go("#/support-desk")}
                   activeDocId={route.page === "docs" ? route.id : null} onOpenDoc={(id) => go(`#/docs/${id}`)}
                   onPassword={() => setPwOpen(true)}
                   onLogout={onLogout} onCollapse={() => setSidebarOpen(false)} />
        </div>
      )}
      <div className="main-slot" inert={drawer || undefined} data-skin={skinAttr(skinOn)}>
      <MonitoringNotice />
      {/* on Home only: a floating card over a chat could cover the message box on a phone */}
      {!applicant && route.page === "home" && <AccountNotices user={user} access={access} go={go} />}
      <Suspense fallback={<PageLoading />}>
      {page}
      </Suspense>
      </div>
      {pwOpen && (
        <div className="skin-slot" data-skin={skinAttr(skinOn)}>
          <PasswordDialog onClose={() => setPwOpen(false)} />
        </div>
      )}
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState(undefined);       // undefined = checking the session, null = logged out
  const [access, setAccess] = useState(null);        // { features, typesOn } from /api/auth/me
  const [adminTrial, setAdminTrial] = useState(() => window.location.hash === "#/banker-apply");
  useEffect(() => {
    const on = () => setAdminTrial(window.location.hash === "#/banker-apply");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  const loadMe = useCallback(() => api.me().then((r) => {
    setAccess({ features: r.features || null, typesOn: !!r.account_types, kind: r.kind || "partner",
                designSkin: !!r.design_skin, partnerApply: !!r.partner_apply, approvedAt: r.approved_at || null });
    if (r.design_skin) loadSkinFonts();
    setUser(r.user);
  }), []);
  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null));
    loadMe().catch(() => setUser(null));
  }, [loadMe]);
  // After logging in: the features come with /me (the login reply has only the account)
  const authed = useCallback((u) => {
    if (window.location.pathname === "/sign-in") {
      window.history.replaceState(null, "", "/copilot");
    }
    loadMe().catch(() => setUser(u));
  }, [loadMe]);

  async function logout() {
    try { await api.logout(); } catch { /* the session is gone either way */ }
    window.history.replaceState(null, "", "/");
    setHasWorkspaceLink(false);
    setUser(null);
  }

  const splash = <div className="splash"><span className="logo xl" aria-hidden="true"></span></div>;
  const path = window.location.pathname.replace(/\/$/, "") || "/";
  const workspaceLink = path === "/" && (window.location.hash.startsWith("#/") || window.location.hash === "#admin" || readLegacyLink());
  const [hasWorkspaceLink, setHasWorkspaceLink] = useState(workspaceLink);
  useEffect(() => {
    const update = () => setHasWorkspaceLink(path === "/" && (
      window.location.hash.startsWith("#/") || window.location.hash === "#admin" || !!readLegacyLink()
    ));
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, [path]);
  const onMarketplace = (path === "/" && !hasWorkspaceLink) || path.startsWith("/marketplace/");
  // The server gives "/" the Marketplace home's title; the workspace (/#/..., /copilot, /sign-in) uses the app's own.
  useEffect(() => {
    if (!onMarketplace) document.title = "9paisa Loan Copilot";
  }, [onMarketplace]);
  if (onMarketplace) {
    return <Suspense fallback={splash}><Marketplace path={path} signedIn={!!user} /></Suspense>;
  }
  if (user === undefined) return splash;
  if (!user) return <AuthScreen onAuthed={authed} />;
  // A Banking Partner sees only the application until an admin approves it (status, or editing when changes were
  // asked for). An admin can try the registration at #/banker-apply (BANKING_PARTNER=admin).
  const bankerWaiting = access?.kind === "banker" && user.review_status !== "approved";
  if (bankerWaiting || (adminTrial && user.role === "admin")) {
    return (
      <main className="auth" data-skin={skinAttr(access?.designSkin)}>
        <Suspense fallback={splash}>
          <BankerRegistration key={user.id} user={bankerWaiting ? user : null}
                              onLogout={bankerWaiting ? logout : null}
                              onExit={bankerWaiting ? null : () => { window.location.hash = "#/admin"; }}
                              onSubmitted={bankerWaiting ? () => loadMe().catch(() => {}) : null} />
        </Suspense>
      </main>
    );
  }
  return <Workspace key={user.id} user={user} access={access} onLogout={logout}
                    onAccessChanged={() => loadMe().catch(() => {})} />;
}
