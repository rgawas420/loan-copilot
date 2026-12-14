// Support desk (#/support-desk, #/support-desk/<id>): the support inbox for Support Managers, who have no Admin console.
// The same screen as Admin console > Support; what they may do is decided by the server. "Answer feedback" is the
// partners' rated answers (read, notes, partner messages; reviewing them is for admins). "Banking Partners" (shown
// while BANKING_PARTNER is on) is the registrations queue, view only (decision 7). "Channel Partners" is the partner
// applicants, view only and masked (CHANNEL_PARTNER_AUDIT.md decision D7).
import { useEffect, useState } from "react";
import { api } from "../api.js";
import AdminSupport from "./AdminSupport.jsx";
import BankerReview from "./BankerReview.jsx";
import Icon from "./Icon.jsx";
import LeadsAdmin from "./LeadsAdmin.jsx";
import PartnerReview from "./PartnerReview.jsx";
import { VerificationRequests } from "./KnowledgeGaps.jsx";
import { FeedbackReview } from "./RagQuality.jsx";
import "./support.css";

export default function SupportDesk({ me, ticket, sidebarOpen, onOpenSidebar }) {
  const [view, setView] = useState("inbox");
  const [bankers, setBankers] = useState(false);
  const [kg, setKg] = useState(false);                 // KNOWLEDGE_GAPS=on: verification requests (404 otherwise)
  const [leads, setLeads] = useState(false);           // LEADS_CRM=on: their own and unassigned leads (404 / 403 otherwise)
  useEffect(() => { api.adminLeads({ view: "hot" }).then(() => setLeads(true)).catch(() => {}); }, []);
  useEffect(() => { api.adminBankers().then(() => setBankers(true)).catch(() => {}); }, []);
  useEffect(() => { api.kgRequests({ status: "open" }).then(() => setKg(true)).catch(() => {}); }, []);
  const tab = (id, label) => (
    <button role="tab" aria-selected={view === id} className={view === id ? "on" : ""} onClick={() => setView(id)}>{label}</button>
  );
  return (
    <main className="chat-main sup-page">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label="Open sidebar" onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">Support desk</h1>
        <div className="fb-views" role="tablist" style={{ margin: "0 0 0 12px" }}>
          {tab("inbox", "Inbox")}
          {tab("feedback", "Answer feedback")}
          {tab("partners", "Channel Partners")}
          {bankers && tab("bankers", "Banking Partners")}
          {kg && tab("kg", "Verification requests")}
          {leads && tab("leads", "Leads")}
        </div>
      </header>
      {view === "inbox"
        ? <div className="sup-desk-body"><AdminSupport me={me} ticket={ticket} /></div>
        : view === "leads"
        ? <div className="sup-desk-body admin-main" style={{ overflow: "auto", padding: 16 }}><LeadsAdmin /></div>
        : view === "kg"
        ? <div className="sup-desk-body admin-main" style={{ overflow: "auto", padding: 16 }}><VerificationRequests /></div>
        : view === "partners"
        ? <div className="sup-desk-body admin-main" style={{ overflow: "auto", padding: 16 }}><PartnerReview /></div>
        : view === "bankers"
        ? <div className="sup-desk-body admin-main" style={{ overflow: "auto", padding: 16 }}><BankerReview /></div>
        : <div className="sup-desk-body" style={{ overflow: "auto", padding: 16 }}><FeedbackReview deskLinks /></div>}
    </main>
  );
}
