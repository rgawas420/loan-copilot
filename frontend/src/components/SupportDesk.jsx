// Support desk (#/support-desk, #/support-desk/<id>): the support inbox for Support Managers, who have no Admin console.
// The same screen as Admin console > Support; what they may do is decided by the server. "Answer feedback" is the
// partners' rated answers (read, notes, partner messages; reviewing them is for admins).
import { useState } from "react";
import AdminSupport from "./AdminSupport.jsx";
import Icon from "./Icon.jsx";
import { FeedbackReview } from "./RagQuality.jsx";
import "./support.css";

export default function SupportDesk({ me, ticket, sidebarOpen, onOpenSidebar }) {
  const [view, setView] = useState("inbox");
  return (
    <main className="chat-main sup-page">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label="Open sidebar" onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">Support desk</h1>
        <div className="fb-views" role="tablist" style={{ margin: "0 0 0 12px" }}>
          <button role="tab" aria-selected={view === "inbox"} className={view === "inbox" ? "on" : ""} onClick={() => setView("inbox")}>Inbox</button>
          <button role="tab" aria-selected={view === "feedback"} className={view === "feedback" ? "on" : ""} onClick={() => setView("feedback")}>Answer feedback</button>
        </div>
      </header>
      {view === "inbox"
        ? <div className="sup-desk-body"><AdminSupport me={me} ticket={ticket} /></div>
        : <div className="sup-desk-body" style={{ overflow: "auto", padding: 16 }}><FeedbackReview deskLinks /></div>}
    </main>
  );
}
