// Home: each account type's own dashboard (ACCOUNT_TYPES=on; AUTH_ROLES_AUDIT.md stage 4). Everything here is
// already loaded by the workspace (chats, Document Chat sessions, usage); nothing is fetched for it alone, and every
// card is shown only when can(feature) allows it (the server's /api/auth/me "features").
import Icon from "./Icon.jsx";
import { UsageBar, compact, shortDate } from "./Usage.jsx";
import { t as tr } from "../i18n.js";

const RECENT = 5;

function Action({ icon, title, hint, onClick }) {
  return (
    <button type="button" className="dash-action" onClick={onClick}>
      <span className="dash-action-icon" aria-hidden="true"><Icon name={icon} size={20} /></span>
      <span><b>{title}</b><small>{hint}</small></span>
    </button>
  );
}

function RecentList({ title, icon, items, empty, onOpen, more, onMore }) {
  return (
    <section className="panel dash-panel">
      <div className="panel-head"><h2><Icon name={icon} size={18} />{title}</h2>
        {onMore && items.length > 0 && <button className="link small" onClick={onMore}>{more}</button>}</div>
      {items.length === 0 ? <p className="muted small">{empty}</p> : (
        <ul className="dash-list">
          {items.slice(0, RECENT).map((x) => (
            <li key={x.id}><button type="button" className="link" onClick={() => onOpen(x.id)}>{x.title || tr("Untitled")}</button>
              <span className="muted small">{shortDate(x.updated || x.created)}</span></li>
          ))}
        </ul>
      )}
    </section>
  );
}

function UsagePanel({ usage, onOpen }) {
  if (!usage) return null;
  return (
    <section className="panel dash-panel">
      <div className="panel-head"><h2><Icon name="gauge" size={18} />{tr("Plan and usage")}</h2>
        {onOpen && <button className="link small" onClick={onOpen}>{tr("Usage & billing")}</button>}</div>
      <p className="dash-plan"><b>{usage.plan}{usage.is_trial ? " trial" : ""}</b>
        <span className="muted small">{usage.mode === "ai" ? `${Math.round(usage.remaining_percent)}% left`
          : `${compact(usage.used)} / ${compact(usage.limit)} tokens`}</span></p>
      <UsageBar usage={usage} />
    </section>
  );
}

export default function Dashboard({ user, partner, can, conversations, docSessions, usage, sidebarOpen, onOpenSidebar, go, partnerApply = false }) {
  const first = (user.name || "").split(" ")[0];
  const docs = can("doc_chat") ? docSessions || [] : null;
  return (
    <div className="chat-main admin-main">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label={tr("Open sidebar")} onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">{tr("Home")}</h1>
      </header>
      <div className="admin-scroll">
        <div className="admin-wrap dash">
          <section className="dash-hello">
            <h2>{first ? `${tr("Hello")}, ${first}` : tr("Hello")}</h2>
            <p className="muted">{partner
              ? tr("Your customers' cases, documents and your team, in one place.")
              : tr("Check your loan options, understand your documents and get help, step by step.")}</p>
          </section>

          <div className="dash-actions">
            {partner ? (
              <>
                <Action icon="compose" title={tr("New case")} hint={tr("Describe a customer's case and find suitable banks")} onClick={() => go("#/")} />
                {docs && <Action icon="file" title={tr("Analyse documents")} hint={tr("Bank statements, ITR, GST and salary slips")} onClick={() => go("#/docs")} />}
                {can("billing") && <Action icon="users" title={tr("Team and plan")} hint={tr("Seats, usage and invoices")} onClick={() => go("#/billing")} />}
                <Action icon="chat" title={tr("Help & Support")} hint={tr("Talk to the 9paisa team")} onClick={() => go("#/support")} />
              </>
            ) : (
              <>
                <Action icon="compose" title={tr("Ask about my loan")} hint={tr("Eligibility, EMI and which banks suit you")} onClick={() => go("#/")} />
                {docs && <Action icon="file" title={tr("Check my documents")} hint={tr("Upload your bank statement, ITR or salary slips")} onClick={() => go("#/docs")} />}
                <Action icon="chat" title={tr("Help & Support")} hint={tr("Talk to the 9paisa team")} onClick={() => go("#/support")} />
                {partnerApply && <Action icon="users" title={tr("Become a Channel Partner")} hint={tr("Handle your customers' loans with 9paisa")} onClick={() => go("#/partner-apply")} />}
              </>
            )}
          </div>

          <div className="dash-grid">
            <RecentList title={partner ? tr("Recent cases") : tr("My loan chats")} icon="compose" items={conversations || []}
                        empty={partner ? tr("No cases yet. Start one with New case.") : tr("No chats yet. Ask about your loan to begin.")}
                        onOpen={(id) => go(`#/c/${id}`)} />
            {docs && <RecentList title={partner ? tr("Document Chat files") : tr("My documents")} icon="file" items={docs}
                                 empty={tr("No documents yet.")} onOpen={(id) => go(`#/docs/${id}`)}
                                 more={tr("Open Document Chat")} onMore={() => go("#/docs")} />}
            {partner && <UsagePanel usage={usage} onOpen={can("billing") ? () => go("#/billing") : null} />}
          </div>
        </div>
      </div>
    </div>
  );
}
