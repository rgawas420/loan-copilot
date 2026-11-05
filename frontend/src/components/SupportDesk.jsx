// Support desk (#/support-desk, #/support-desk/<id>): the support inbox for Support Managers, who have no Admin console.
// The same screen as Admin console > Support; what they may do is decided by the server.
import AdminSupport from "./AdminSupport.jsx";
import Icon from "./Icon.jsx";
import "./support.css";

export default function SupportDesk({ me, ticket, sidebarOpen, onOpenSidebar }) {
  return (
    <main className="chat-main sup-page">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label="Open sidebar" onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">Support desk</h1>
      </header>
      <div className="sup-desk-body"><AdminSupport me={me} ticket={ticket} /></div>
    </main>
  );
}
