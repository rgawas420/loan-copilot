import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import AdminBilling from "./AdminBilling.jsx";
import AdminPage from "./AdminPage.jsx";
import KnowledgeBase from "./KnowledgeBase.jsx";
import RagQuality from "./RagQuality.jsx";
import CustomerTemplates from "./CustomerTemplates.jsx";
import DocumentVerification from "./DocumentVerification.jsx";
import DataQuality from "./DataQuality.jsx";
import AdsAdmin from "./AdsAdmin.jsx";
import SeoAdmin from "./SeoAdmin.jsx";
import TrafficAdmin from "./TrafficAdmin.jsx";
import EnquiriesAdmin from "./EnquiriesAdmin.jsx";
import LeadsAdmin from "./LeadsAdmin.jsx";
import LearnAdmin from "./LearnAdmin.jsx";
import DocChatAdmin from "./DocChatAdmin.jsx";
import NewChatAdmin from "./NewChatAdmin.jsx";
import VoiceAdmin from "./VoiceAdmin.jsx";
import AdminSupport from "./AdminSupport.jsx";
import AnswerQuality from "./AnswerQuality.jsx";
import Institutions from "./Institutions.jsx";
import AIRules from "./AIRules.jsx";
import ReportPatterns from "./ReportPatterns.jsx";
import AIPlayground from "./AIPlayground.jsx";
import KnowledgeAdmin from "./KnowledgeAdmin.jsx";
import ToolsAdmin from "./ToolsAdmin.jsx";
import LenderLists from "./LenderLists.jsx";
import LenderRules from "./LenderRules.jsx";
import BankerReview from "./BankerReview.jsx";
import PartnerReview from "./PartnerReview.jsx";
import KnowledgeGaps from "./KnowledgeGaps.jsx";
import Icon from "./Icon.jsx";
import "./admin-console.css";

// The side nav, in groups. desc is the line under the section's title.
const GROUPS = [
  { label: "Workspace", tabs: [
    { id: "overview", label: "Overview", icon: "pulse", desc: "Usage across the workspace at a glance." },
    { id: "activity", label: "Activity", icon: "gauge", desc: "Every sign-in, question and admin change, newest first." },
    { id: "traffic", label: "Traffic", icon: "pulse",
      desc: "Website visitors and page views, where they come from, their devices, the signed-in accounts that visited, and Google Analytics." },
  ] },
  { label: "Customers", tabs: [
    { id: "users", label: "Users", icon: "users", desc: "Accounts, roles and access." },
    { id: "partners", label: "Channel Partners", icon: "check",
      desc: "Channel Partners who signed up: check, approve, ask for changes or reject; deactivate an account." },
    { id: "bankers", label: "Banking Partners", icon: "check", flag: "bankers",
      desc: "Bank and NBFC employees' registrations: check, approve, reject or ask for changes; add an approved policy to the Knowledge Base." },
    { id: "support", label: "Support", icon: "chat", desc: "Conversations with partners from Help & Support." },
    { id: "leads", label: "Leads", icon: "users", flag: "leads",
      desc: "General Users' loan requests from New Chat and Find suitable banks: the case, call or WhatsApp once they ask, log calls, notes, stage and follow-ups." },
    { id: "enquiries", label: "Enquiries", icon: "users",
      desc: "\"Talk to a loan expert\" requests from the Credit Health pages: call or WhatsApp, follow up, and reply with the solution." },
    { id: "billing", label: "Billing & usage", icon: "card", desc: "Plans, AI spend, seats and invoices." },
  ] },
  { label: "Loan management", tabs: [
    { id: "templates", label: "Customer input templates", icon: "sheet", desc: "Loan-wise questions partners answer in New Chat (9PAISA templates): wording, order, conditions, versions." },
    { id: "documents", label: "Document verification", icon: "check", desc: "Case documents partners uploaded: open, verify or reject with a reason." },
  ] },
  { label: "Content", tabs: [
    { id: "kb", label: "Knowledge base", icon: "book", desc: "Lender policies and documents the answers come from." },
    { id: "newchat", label: "New Chat", icon: "chat", desc: "General User contact numbers, answer settings and token metrics." },
    { id: "docchat", label: "Document Chat", icon: "file", desc: "Settings, metrics, formulas and lender parameters." },
    { id: "tools", label: "Tools", icon: "calc",
      desc: "Switch each tool off, admins-only or on; the FOIR calculator's default limit; which account types see each tool." },
    { id: "knowledge", label: "Knowledge Series", icon: "book", flag: "knowledge",
      desc: "Short loan lessons under Tools: write, translate, approve, hide and order. Readers see only approved versions." },
    { id: "lender_lists", label: "Lender lists", icon: "sheet", flag: "lists",
      desc: "Lenders' company lists and PIN code lists for the Tools and New Chat's checks: import, check, approve, versions." },
    { id: "lender_rules", label: "Lender rules", icon: "shield", flag: "rules",
      desc: "Screening rules and the lender lists they show: edit, approve, versions, try a case, recent runs. Screening, never approval." },
    { id: "policies", label: "Policies and audit", icon: "folder", desc: "Lender policies, structured programs and recent recommendations." },
    { id: "institutions", label: "Institutions", icon: "book", desc: "Banks, NBFCs and HFCs: official domains and the pages to monitor." },
    { id: "ads", label: "Ads", icon: "spark", desc: "Promotions shown to partners." },
    { id: "seo", label: "SEO", icon: "book",
      desc: "The public Marketplace pages' search text (draft, publish, versions), the health report and Search Console settings." },
    { id: "learn", label: "Learn articles", icon: "file",
      desc: "Guides under Learn & Resources: write, edit the code's articles, publish, unpublish, versions." },
  ] },
  { label: "AI Intelligence", tabs: [
    { id: "ai_response", label: "Instructions", title: "Response instructions", icon: "spark", desc: "How answers are presented. Never their figures, results or permissions." },
    { id: "ai_lender", label: "Lender preferences", icon: "sheet", desc: "The order of lenders inside an eligibility band. Never who is eligible." },
    { id: "ai_reports", label: "Report patterns", icon: "file", desc: "Approved report blueprints for customer-case answers: approve, preview, roll back, assumptions." },
    { id: "ai_playground", label: "Playground", icon: "shield", desc: "Try a draft on a made-up customer before publishing it." },
    { id: "ai_voice", label: "Voice", title: "Voice management", icon: "chat", desc: "Voice switches, providers and their health, usage and cost, and the voice audit." },
  ] },
  { label: "Quality", tabs: [
    { id: "quality", label: "Answer quality", icon: "check", desc: "Monitored answers, feedback and gaps to fix." },
    { id: "rag", label: "RAG quality", icon: "shield", desc: "Test questions, traces, partner feedback and golden tests." },
    { id: "data", label: "Data quality", icon: "sheet", desc: "Eligibility rules, bankers, name aliases, policy facts and checklists." },
    { id: "knowledge_gaps", label: "Knowledge gaps", icon: "shield", flag: "kg",
      desc: "Lender policy the app is missing: verification requests to RMs, checked and published by admins." },
  ] },
];
const TABS = GROUPS.flatMap((g) => g.tabs);

const ACTIONS = {
  register: "Signed up", login: "Logged in", logout: "Logged out", password_changed: "Changed password",
  conversation_created: "Started a chat", conversation_renamed: "Renamed a chat", conversation_deleted: "Deleted a chat",
  intake: "Described a case", recommendation: "Ran a recommendation", chat: "Asked a follow-up",
  kb_question: "Asked the knowledge base", admin_created_user: "Created a user", admin_updated_user: "Updated a user",
  admin_deleted_user: "Deleted a user", kb_upload: "Uploaded documents", kb_reprocess: "Reprocessed documents",
  kb_sync: "Synced the knowledge base", kb_delete: "Deleted documents", kb_archive: "Archived documents",
  kb_restore: "Restored documents", kb_metadata: "Edited document tags", kb_version_activated: "Re-activated a document version",
  rag_golden_saved: "Saved a golden test", rag_golden_deleted: "Deleted a golden test", rag_golden_run: "Ran golden tests",
  ad_created: "Created an ad", ad_updated: "Updated an ad", ad_deleted: "Deleted an ad",
  seo_draft_saved: "Saved an SEO draft", seo_published: "Published SEO edits", seo_draft_discarded: "Discarded an SEO draft",
  seo_reset: "Reset a page's SEO edits", seo_version_restored: "Restored an SEO version", seo_settings_saved: "Saved SEO settings",
  learn_draft_saved: "Saved a Learn article draft", learn_published: "Published a Learn article", learn_unpublished: "Unpublished a Learn article",
  learn_draft_discarded: "Discarded a Learn article draft", learn_version_restored: "Restored a Learn article version",
  checkout_started: "Started a checkout", trial_started: "Started a free trial", plan_downgrade_scheduled: "Scheduled a downgrade",
  subscription_canceled: "Canceled a subscription", admin_assigned_plan: "Assigned a plan", admin_plan_saved: "Saved a plan",
  admin_price_set: "Set a model price", admin_billing_settings: "Changed billing settings", admin_charge_updated: "Updated a charge",
  admin_rebuilt_usage_totals: "Recomputed usage counters", attachment: "Attached a file",
  admin_doc_chat_settings: "Changed Document Chat settings",
  admin_customer_contact_numbers: "Changed General User contact numbers",
  admin_chat_settings: "Changed New Chat settings", admin_chat_settings_reset: "Reset New Chat settings to defaults", admin_doc_chat_cleanup: "Ran the Document Chat cleanup",
  support_new: "Opened a support conversation", support_reply: "Replied to a support conversation",
  support_note: "Added a support note", support_update: "Changed a support conversation",
  ai_rule_created: "Created an AI rule", ai_rule_draft_saved: "Saved an AI rule draft", ai_rule_draft_discarded: "Discarded an AI rule draft",
  ai_rule_published: "Published an AI rule", ai_rule_deactivated: "Deactivated an AI rule", ai_rule_rolled_back: "Rolled back an AI rule",
  ai_playground_run: "Ran the AI Playground with AI",
  monitoring_settings: "Changed answer monitoring settings", monitoring_notice_approved: "Approved the monitoring notice",
  answer_log_view: "Opened a monitored answer", answer_log_export: "Exported monitored answers",
  answer_review: "Reviewed answers", answer_golden: "Added a golden test from an answer",
  quality_task_created: "Created a quality task", quality_task_updated: "Updated a quality task",
  answer_gap_fixed: "Marked a question group fixed", answer_gap_reopened: "Reopened a question group",
  lender_rules_seeded: "Loaded the starter lender rules", lender_rule_created: "Created a lender rule or list",
  lender_rule_edited: "Edited a lender rule draft", lender_rule_approved: "Approved a lender rule or list",
  lender_rule_rejected: "Rejected a lender rule draft", lender_rule_restored: "Restored a lender rule version",
  lender_rule_archived: "Archived a lender rule or list", lender_rule_copied: "Copied a lender rule as a draft",
};

const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "Never");
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("en-IN"));

const BANKER_REVIEW = { pending: "Under review", changes_requested: "Changes requested", approved: "Approved", rejected: "Rejected" };
const WAITING = ["pending", "changes_requested", "rejected"];       // a Channel Partner with no partner feature yet
const maskMobile = (m) => (m && m.length === 10 ? `${m.slice(0, 2)}xxxxx${m.slice(-3)}` : m || "");

function ago(iso) {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "Just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} d ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

// Badge tone per action: questions and answers stand out, admin changes are blue, deletions red, the rest grey.
function tone(action) {
  if (/delete/.test(action)) return "bad";
  if (["intake", "recommendation", "chat", "kb_question", "attachment"].includes(action)) return "ok";
  if (/^(admin_|kb_|rag_|ad_|monitoring|quality|answer_)/.test(action)) return "info";
  return "";
}

const initials = (name) => (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

function Kpi({ icon, label, value, sub }) {
  return (
    <div className="kpi">
      <div className="kpi-top"><span className="kpi-icon"><Icon name={icon} size={16} /></span><span className="kpi-label">{label}</span></div>
      <b className="kpi-value">{value ?? "–"}</b>
      {sub && <span className="kpi-sub">{sub}</span>}
    </div>
  );
}

function ActivityTable({ rows, showUser = true }) {
  if (!rows.length) return <p className="empty">No activity yet.</p>;
  return (
    <div className="table-wrap">
      <table className="table activity-table stack-table">
        <thead><tr>{showUser && <th>User</th>}<th>Action</th><th>Detail</th><th className="num">Time</th></tr></thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.id}>
              {showUser && (
                <td className="stack-full">
                  {a.name ? (
                    <div className="who"><span className="avatar" aria-hidden="true">{initials(a.name)}</span>
                      <span><span className="who-name">{a.name}</span><small className="block muted">{a.email}</small></span></div>
                  ) : <span className="muted">Deleted user</span>}
                </td>
              )}
              <td data-label="Action"><span className={`badge ${tone(a.action)}`}>{ACTIONS[a.action] || a.action}</span></td>
              <td data-label="Detail" className={`muted detail-cell${a.detail ? "" : " stack-hide"}`}>{a.detail}</td>
              <td data-label="Time" className="num nowrap muted"><time dateTime={a.ts} title={when(a.ts)}>{ago(a.ts)}</time></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const DAYS = 14;
const dayKey = (d) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;

/** Events per day for the last two weeks, one bar a day, from the newest activity rows (the API returns at most 500,
 *  so on a busy workspace the oldest days can be cut short; the caption says so). */
function ActivityChart({ rows }) {
  const [hover, setHover] = useState(null);
  const days = [];
  const today = new Date(); today.setHours(0, 0, 0, 0);
  for (let i = DAYS - 1; i >= 0; i--) { const d = new Date(today); d.setDate(d.getDate() - i); days.push({ d, n: 0 }); }
  const idx = Object.fromEntries(days.map((x, i) => [dayKey(x.d), i]));
  for (const r of rows) { const i = idx[dayKey(new Date(r.ts))]; if (i != null) days[i].n++; }
  const max = Math.max(1, ...days.map((x) => x.n));
  const step = max <= 4 ? 1 : Math.ceil(max / 4 / 5) * 5 || 1;
  const top = Math.ceil(max / step) * step;
  const ticks = []; for (let v = 0; v <= top; v += step) ticks.push(v);
  const total = days.reduce((s, x) => s + x.n, 0);
  const oldest = rows.length ? new Date(rows[rows.length - 1].ts) : null;
  const clipped = rows.length >= 500 && oldest > days[0].d;
  const label = (d, long) => d.toLocaleDateString(undefined, long ? { weekday: "short", day: "numeric", month: "short" } : { day: "numeric", month: "short" });
  return (
    <section className="panel chart-panel">
      <div className="panel-head">
        <h2>Activity <span className="h-sub">last {DAYS} days</span></h2>
        <span className="chart-total"><b>{fmt(total)}</b> events</span>
      </div>
      <div className="bars" role="img" aria-label={`Events per day over the last ${DAYS} days: ${days.map((x) => `${label(x.d)} ${x.n}`).join(", ")}`}>
        <div className="bars-grid" aria-hidden="true">
          {ticks.slice().reverse().map((v) => <div key={v} className="grid-line"><span>{v}</span></div>)}
        </div>
        <div className="bars-cols" onMouseLeave={() => setHover(null)}>
          {days.map((x, i) => (
            <div key={i} className={`bar-col${hover === i ? " on" : ""}`} onMouseEnter={() => setHover(i)}
                 onClick={() => setHover(hover === i ? null : i)}>
              <div className="bar" style={{ height: `${(x.n / top) * 100}%` }} />
              {hover === i && (
                <div className={`bar-tip${i > DAYS - 4 ? " left" : i < 3 ? " right" : ""}`} role="tooltip">
                  <span className="muted">{label(x.d, true)}</span><b>{fmt(x.n)} {x.n === 1 ? "event" : "events"}</b>
                </div>
              )}
            </div>
          ))}
        </div>
        <div className="bars-x" aria-hidden="true">
          {days.map((x, i) => <span key={i}><time>{label(x.d)}</time></span>)}
        </div>
      </div>
      {clipped && <p className="hint">Counted from the latest 500 events, so days before {label(oldest)} are incomplete.</p>}
    </section>
  );
}

function TopActions({ rows }) {
  const counts = {};
  for (const r of rows) counts[r.action] = (counts[r.action] || 0) + 1;
  const list = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 6);
  const max = list[0]?.[1] || 1;
  return (
    <section className="panel">
      <div className="panel-head"><h2>Top actions <span className="h-sub">last {DAYS} days</span></h2></div>
      {!list.length ? <p className="empty">No activity yet.</p> : (
        <ul className="rank">
          {list.map(([a, n]) => (
            <li key={a}>
              <div className="rank-row"><span>{ACTIONS[a] || a}</span><b>{fmt(n)}</b></div>
              <div className="rank-track"><div className="rank-fill" style={{ width: `${(n / max) * 100}%` }} /></div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Overview({ onAll }) {
  const [stats, setStats] = useState(null);
  const [activity, setActivity] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([api.adminStats(), api.adminActivity(null, 500)])
      .then(([s, a]) => { setStats(s); setActivity(a.activity); })
      .catch((e) => setError(e.message));
  }, []);
  const s = stats || {};
  const since = new Date(); since.setHours(0, 0, 0, 0); since.setDate(since.getDate() - (DAYS - 1));
  const recent = (activity || []).filter((r) => new Date(r.ts) >= since);
  const fb = stats && (s.likes_24h || s.dislikes_24h) ? `${fmt(s.likes_24h)} up · ${fmt(s.dislikes_24h)} down` : "No ratings yet";
  return (
    <>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="kpis">
        <Kpi icon="users" label="Users" value={stats && fmt(s.users)}
             sub={stats && `${fmt(s.active_users)} active · ${fmt(s.admins)} ${s.admins === 1 ? "admin" : "admins"}`} />
        <Kpi icon="pulse" label="Active users" value={stats && fmt(s.active_users_24h)} sub="Last 24 hours" />
        <Kpi icon="chat" label="Questions asked" value={stats && fmt(s.questions_24h)} sub="Last 24 hours" />
        <Kpi icon="checks" label="Recommendations" value={stats && fmt(s.recommendations_24h)} sub="Last 24 hours" />
        <Kpi icon="file" label="Conversations" value={stats && fmt(s.conversations)} sub="All time" />
        <Kpi icon="key" label="Sign-ins" value={stats && fmt(s.logins_24h)} sub="Last 24 hours" />
        <Kpi icon="up" label="Answer feedback" value={stats && fmt((s.likes_24h || 0) + (s.dislikes_24h || 0))} sub={stats ? `${fb} · 24h` : null} />
      </div>
      {activity && (
        <div className="overview-grid">
          <ActivityChart rows={activity} />
          <TopActions rows={recent} />
        </div>
      )}
      <section className="panel">
        <div className="panel-head">
          <h2>Recent activity</h2>
          <button className="btn btn-ghost btn-sm" onClick={onAll}>View all</button>
        </div>
        {activity ? <ActivityTable rows={activity.slice(0, 12)} /> : !error && <div className="skeleton" aria-busy="true" />}
      </section>
    </>
  );
}

function NewUser({ onCreated }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ name: "", email: "", password: "", account_type: "partner", mobile: "" });
  const [msg, setMsg] = useState("");
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  async function submit(e) {
    e.preventDefault();
    try {
      const r = await api.adminCreateUser(f.email, f.name, f.password, f.account_type, f.mobile.trim());
      setMsg(`Created ${r.user.email}. Share the password with them securely.`);
      setF({ name: "", email: "", password: "", account_type: f.account_type, mobile: "" });
      onCreated();
    } catch (err) { setMsg(err.message); }
  }
  if (!open) return <button className="btn btn-primary btn-sm" onClick={() => setOpen(true)}>Add user</button>;
  return (
    <form className="panel inline-form" onSubmit={submit}>
      <h3>Add user</h3>
      <div className="form-grid">
        <label>Name<input type="text" required maxLength={80} value={f.name} onChange={set("name")} /></label>
        <label>Email<input type="email" required maxLength={200} value={f.email} onChange={set("email")} /></label>
        <label>Mobile (optional)<input type="tel" inputMode="numeric" maxLength={14} value={f.mobile} onChange={set("mobile")} /></label>
        <label>Temporary password<input type="text" required minLength={8} maxLength={200} value={f.password}
                                        autoComplete="off" onChange={set("password")} /></label>
        <label>Account type<select value={f.account_type} onChange={set("account_type")}>
          <option value="partner">Channel Partner</option><option value="customer">General User</option></select></label>
      </div>
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" type="submit">Create user</button>
        <button className="btn btn-ghost btn-sm" type="button" onClick={() => { setOpen(false); setMsg(""); }}>Cancel</button>
      </div>
      <p className="hint" role="status">{msg}</p>
    </form>
  );
}

function UserRow({ u, me, onChanged, onActivity, onReview }) {
  const [mode, setMode] = useState(null);       // null | "password" | "delete"
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const self = u.id === me.id;

  async function run(fn) {
    setErr("");
    try { await fn(); setMode(null); setPw(""); onChanged(); }
    catch (e) { setErr(e.message); }
  }

  return (
    <>
      <tr className={u.active ? "" : "inactive"}>
        <td className="stack-full"><b>{u.name}</b>{self && <span className="tag">You</span>}<small className="block muted">{u.email}</small>{u.mobile && <small className="block muted">+91 {maskMobile(u.mobile)}</small>}<small className="block muted">Account #{u.id}</small></td>
        <td data-label="Role">
          <label className="sr-only" htmlFor={`role-${u.id}`}>Role for {u.email}</label>
          <select id={`role-${u.id}`} value={u.role} disabled={self}
                  onChange={(e) => run(() => api.adminUpdateUser(u.id, { role: e.target.value }))}>
            <option value="user">Standard</option><option value="support_manager">Support Manager</option><option value="admin">Admin</option>
          </select>
        </td>
        <td data-label="Account type">
          {/* partner = DSA / channel partner (every feature); customer = a borrower, shown as "General User" (app/core/permissions.py) */}
          {u.account_type === "banker" ? (       // made only by the Banking Partner registration; its type never changes here
            <span>Banking Partner{u.review_status ? <span className="muted"> · {BANKER_REVIEW[u.review_status] || u.review_status}</span> : null}</span>
          ) : (<>
          <label className="sr-only" htmlFor={`type-${u.id}`}>Account type for {u.email}</label>
          <select id={`type-${u.id}`} value={u.account_type || "partner"}
                  onChange={(e) => run(() => api.adminUpdateUser(u.id, { account_type: e.target.value }))}>
            <option value="partner">Channel Partner</option><option value="customer">General User</option>
          </select>
          {u.account_type === "partner" && u.review_status && u.review_status !== "approved" && (
            <button className="link small block" onClick={() => onReview(u)}>{BANKER_REVIEW[u.review_status]}: review</button>
          )}
          </>)}
        </td>
        <td data-label="Status"><span className={`tag ${u.active ? "ok" : "off"}`}>{u.active ? "Active" : "Disabled"}</span></td>
        <td data-label="Chats" className="num">{u.conversations}</td>
        <td data-label="Last login" className="nowrap">{when(u.last_login)}</td>
        <td data-label="Joined" className="nowrap">{when(u.created)}</td>
        <td className="actions stack-full">
          <button className="link small" onClick={() => onActivity(u)}>Activity</button>
          {!self && (
            <button className="link small" onClick={() => run(() => api.adminUpdateUser(u.id, { active: !u.active }))}>
              {u.active ? "Disable" : "Enable"}
            </button>
          )}
          <button className="link small" onClick={() => setMode(mode === "password" ? null : "password")}>Reset password</button>
          {!self && <button className="link small danger-text" onClick={() => setMode("delete")}>Delete</button>}
        </td>
      </tr>
      {(mode || err) && (
        <tr className="row-detail">
          <td colSpan={8}>
            {mode === "password" && (
              <form className="row-gap" onSubmit={(e) => { e.preventDefault(); run(() => api.adminUpdateUser(u.id, { password: pw })); }}>
                <label className="sr-only" htmlFor={`pw-${u.id}`}>New password</label>
                <input id={`pw-${u.id}`} type="text" minLength={8} required placeholder="New password (8+ characters)"
                       autoComplete="off" value={pw} onChange={(e) => setPw(e.target.value)} />
                <button className="btn btn-primary btn-sm" type="submit">Set password</button>
                <button className="btn btn-ghost btn-sm" type="button" onClick={() => setMode(null)}>Cancel</button>
                <span className="muted small">This also signs them out everywhere.</span>
              </form>
            )}
            {mode === "delete" && (
              <div className="row-gap">
                <span>Delete {u.email} and all {u.conversations} of their chats? This cannot be undone.</span>
                <button className="btn btn-danger btn-sm" onClick={() => run(() => api.adminDeleteUser(u.id))}>Delete user</button>
                <button className="btn btn-ghost btn-sm" onClick={() => setMode(null)}>Cancel</button>
              </div>
            )}
            {err && <p className="err" role="alert">{err}</p>}
          </td>
        </tr>
      )}
    </>
  );
}

function Users({ me, onActivity, onReview }) {
  const [users, setUsers] = useState(null);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");                 // "" | "partner" | "customer"
  const [approval, setApproval] = useState("");         // "" | "waiting" | "approved" (Channel Partners only)
  const [error, setError] = useState("");
  const load = useCallback(() => api.adminUsers().then((r) => setUsers(r.users)).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const isPartner = (u) => (u.account_type || "partner") === "partner";
  const waits = (u) => isPartner(u) && WAITING.includes(u.review_status);   // no review status = approved (D2)
  const shown = (users || []).filter((u) => `${u.name} ${u.email} ${u.mobile || ""}`.toLowerCase().includes(q.trim().toLowerCase())
                                            && (!kind || (u.account_type || "partner") === kind)
                                            && (!approval || (approval === "waiting" ? waits(u) : isPartner(u) && !waits(u))));
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Users {users && <span className="count">{users.length}</span>}</h2>
        <input type="search" className="search" placeholder="Search users" aria-label="Search users" value={q}
               onChange={(e) => setQ(e.target.value)} />
        <select aria-label="Account type" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">All account types</option><option value="partner">Channel Partners</option><option value="customer">General Users</option><option value="banker">Banking Partners</option>
        </select>
        <select aria-label="Partner approval" value={approval} onChange={(e) => setApproval(e.target.value)}>
          <option value="">Any approval</option><option value="waiting">Partners not approved</option><option value="approved">Approved partners</option>
        </select>
        <NewUser onCreated={load} />
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {users && (
        <div className="table-wrap">
          <table className="table stack-table">
            <thead><tr><th>User</th><th>Role</th><th>Account type</th><th>Status</th><th className="num">Chats</th><th>Last login</th><th>Joined</th><th /></tr></thead>
            <tbody>{shown.map((u) => <UserRow key={u.id} u={u} me={me} onChanged={load} onActivity={onActivity} onReview={onReview} />)}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Activity({ user, onClear }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api.adminActivity(user?.id).then((r) => setRows(r.activity)).catch((e) => setError(e.message));
  }, [user]);
  useEffect(() => { load(); }, [load]);
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>{user ? `Activity: ${user.name}` : "All activity"}</h2>
        {user && <button className="btn btn-ghost btn-sm" onClick={onClear}>Show everyone</button>}
        <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
      </div>
      <p className="hint">The activity log records what happened and when. It never stores case details or customer data.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {rows && <ActivityTable rows={rows} showUser={!user} />}
    </section>
  );
}

export default function AdminConsole({ me, sidebarOpen, onOpenSidebar, initialTab = "overview", supportUnread = 0, feedbackDue = 0, supportId = null }) {
  const known = (id) => (TABS.some((t) => t.id === id) ? id : "overview");   // an old or mistyped address: Overview
  const [tab, setTab] = useState(known(initialTab));
  useEffect(() => { setTab(known(initialTab)); }, [initialTab]);
  useEffect(() => { if (supportId) setTab("support"); }, [supportId]);
  const [activityUser, setActivityUser] = useState(null);
  const [reviewUser, setReviewUser] = useState(null);   // Admin > Users "review" opens that applicant in Channel Partners
  const [reload, setReload] = useState(0);              // Refresh remounts the open section, so it loads again
  const [picker, setPicker] = useState(false);
  const [sectionQuery, setSectionQuery] = useState("");
  const pickerRef = useRef(null);
  // sections behind a switch (flag) are listed only while it is on: Knowledge Series with TOOL_KNOWLEDGE admin / on
  const [flags, setFlags] = useState({});
  useEffect(() => {
    api.adminKnowledgeStatus().then((s) => setFlags((f) => ({ ...f, knowledge: s.mode !== "off" }))).catch(() => {});
    api.adminListsStatus().then((s) => setFlags((f) => ({ ...f, lists: s.mode !== "off" }))).catch(() => {});
    api.adminRulesStatus().then((s) => setFlags((f) => ({ ...f, rules: s.mode !== "off" }))).catch(() => {});
    api.adminBankers().then(() => setFlags((f) => ({ ...f, bankers: true }))).catch(() => {});   // 404 while off
    api.kgRequests({ status: "open" }).then(() => setFlags((f) => ({ ...f, kg: true }))).catch(() => {});   // 404 while off
    api.adminLeads({ view: "hot" }).then(() => setFlags((f) => ({ ...f, leads: true }))).catch(() => {});   // 404 while LEADS_CRM is off
  }, []);
  const scroller = useRef(null);
  useEffect(() => {
    const desktop = window.matchMedia("(min-width:901px)");
    const closeOnDesktop = (event) => { if (event.matches) pickerRef.current?.close(); };
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, []);
  function open(id) {
    setTab(id); pickerRef.current?.close(); scroller.current?.scrollTo({ top: 0 });
    // the address follows the section (#/admin/ai_response), so it can be linked, bookmarked and kept on refresh;
    // replaceState: no hashchange, so the console does not reload, and Back leaves the console as before
    window.history.replaceState(null, "", id === "overview" ? "#/admin" : `#/admin/${id}`);
  }
  const cur = TABS.find((t) => t.id === tab) || TABS[0];
  function sectionList(query = "") {
    const term = query.trim().toLowerCase();
    return GROUPS.flatMap((g) => {
      const sections = g.tabs.filter((t) => (!t.flag || flags[t.flag] || tab === t.id)
        && [g.label, t.label, t.title].some((label) => label?.toLowerCase().includes(term)));
      if (!sections.length) return [];
      return (
        <div key={g.label} className="nav-group" role="group" aria-label={g.label}>
          <p className="nav-label" aria-hidden="true">{g.label}</p>
          {sections.map((t) => (
            <button key={t.id} className={tab === t.id ? "on" : ""} aria-current={tab === t.id ? "page" : undefined}
                    onClick={() => open(t.id)}>
              <Icon name={t.icon} size={16} /><span className="nav-text">{t.label}</span>
              {t.id === "support" && supportUnread > 0 && <span className="sup-count" aria-label={`${supportUnread} unread`}>{supportUnread}</span>}
              {t.id === "rag" && feedbackDue > 0 && <span className="sup-count" aria-label={`${feedbackDue} answer feedback to review or overdue`}>{feedbackDue}</span>}
            </button>
          ))}
        </div>
      );
    });
  }
  const pickerSections = picker ? sectionList(sectionQuery) : [];
  const title = tab === "activity" && activityUser ? `Activity: ${activityUser.name}` : cur.title || cur.label;
  return (
    <div className="chat-main admin-main console">
      <header className="topbar console-top">
        {!sidebarOpen && (
          <button className="icon-btn" aria-label="Open sidebar" onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>
        )}
        <h1 className="top-title">Admin console</h1>
        <span className="crumb" aria-hidden="true">/</span>
        <span className="crumb-cur">{title}</span>
        <button className="section-pick" aria-haspopup="dialog" aria-controls="admin-section-picker" aria-expanded={picker}
                onClick={() => { pickerRef.current?.showModal(); setPicker(true); }}>
          Sections
          {supportUnread > 0 && <span className="sup-count" aria-label={`${supportUnread} unread in Support`}>{supportUnread}</span>}
          <Icon name="chevron" size={16} />
        </button>
      </header>
      <div className="console-shell">
        <nav className="console-nav" aria-label="Admin sections">{sectionList()}</nav>
        <div className="admin-scroll" ref={scroller}>
          <div className={`admin-wrap${tab === "support" ? " wide-wrap" : ""}`}>
            <div className="page-head">
              <div className="page-title">
                <h2><Icon name={cur.icon} size={18} />{title}</h2>
                <p>{cur.desc}</p>
              </div>
              <button className="btn btn-ghost btn-sm refresh-btn" aria-label="Refresh" onClick={() => setReload((n) => n + 1)}>
                <Icon name="refresh" size={15} /><span>Refresh</span>
              </button>
            </div>
            <div key={`${tab}-${reload}`} className="console-body">
              {tab === "overview" && <Overview onAll={() => { setActivityUser(null); open("activity"); }} />}
              {tab === "support" && <AdminSupport me={me} ticket={supportId} />}
              {tab === "users" && <Users me={me} onActivity={(u) => { setActivityUser(u); open("activity"); }}
                                         onReview={(u) => { setReviewUser(u.id); open("partners"); }} />}
              {tab === "partners" && <PartnerReview key={reviewUser || "list"} initialOpen={reviewUser} />}
              {tab === "bankers" && <BankerReview />}
              {tab === "knowledge_gaps" && <KnowledgeGaps />}
              {tab === "billing" && <AdminBilling />}
              {tab === "kb" && <KnowledgeBase />}
              {tab === "ai_response" && <AIRules kind="response" />}
              {tab === "ai_lender" && <AIRules kind="lender" />}
              {tab === "ai_playground" && <AIPlayground />}
              {tab === "ai_reports" && <ReportPatterns />}
              {tab === "quality" && <AnswerQuality />}
              {tab === "rag" && <RagQuality initial={feedbackDue > 0 ? "feedback" : "test"} />}
              {tab === "data" && <DataQuality />}
              {tab === "templates" && <CustomerTemplates />}
              {tab === "documents" && <DocumentVerification />}
              {tab === "newchat" && <NewChatAdmin />}
              {tab === "ai_voice" && <VoiceAdmin />}
              {tab === "docchat" && <DocChatAdmin />}
              {tab === "tools" && <ToolsAdmin />}
              {tab === "knowledge" && <KnowledgeAdmin />}
              {tab === "lender_lists" && <LenderLists />}
              {tab === "lender_rules" && <LenderRules />}
              {tab === "ads" && <AdsAdmin />}
              {tab === "seo" && <SeoAdmin />}
              {tab === "traffic" && <TrafficAdmin />}
              {tab === "enquiries" && <EnquiriesAdmin />}
              {tab === "leads" && <LeadsAdmin />}
              {tab === "learn" && <LearnAdmin />}
              {tab === "activity" && <Activity user={activityUser} onClear={() => setActivityUser(null)} />}
              {tab === "policies" && <AdminPage />}
              {tab === "institutions" && <Institutions />}
            </div>
          </div>
        </div>
      </div>
      <dialog ref={pickerRef} id="admin-section-picker" className="pick-sheet" aria-labelledby="admin-section-title"
              onClose={() => { setPicker(false); setSectionQuery(""); }}
              onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.currentTarget.close(); } }}
              onClick={(e) => { if (e.target === e.currentTarget) e.currentTarget.close(); }}>
        <div className="pick-head">
          <h2 id="admin-section-title">Admin sections</h2>
          <button className="icon-btn" aria-label="Close sections" onClick={() => pickerRef.current?.close()} autoFocus>
            <Icon name="x" size={18} />
          </button>
        </div>
        <div className="pick-search">
          <input className="search" type="search" aria-label="Find a section" placeholder="Find a section"
                 value={sectionQuery} onChange={(e) => setSectionQuery(e.target.value)} />
        </div>
        <nav className="console-nav" aria-labelledby="admin-section-title">
          {pickerSections.length ? pickerSections : <p className="hint" role="status">No matching sections.</p>}
        </nav>
      </dialog>
    </div>
  );
}
