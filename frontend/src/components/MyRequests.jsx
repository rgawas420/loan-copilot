import { useEffect, useState } from "react";
import { api } from "../api.js";
import { t as tr, useLanguage } from "../i18n.js";
import Icon from "./Icon.jsx";
import LeadContact from "./LeadContact.jsx";
import "./decision-card.css";
import "./leads-admin.css";

// "My loan requests" (#/requests, LEADS_CRM, app/services/leads.py for_user): a General User's own loan requests,
// with a simple stage and the lenders' simple status. The team's internal notes, owner and call log never appear.
const STEPS = ["new", "contacted", "documents", "logged_in", "sanctioned", "disbursed"];
const when = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");

function Steps({ stage }) {
  if (stage === "lost") return null;
  const at = STEPS.indexOf(stage);
  return (
    <ol className="mr-steps" aria-label={tr("Progress")}>
      {STEPS.map((s, i) => <li key={s} className={i <= at ? "done" : ""} aria-current={i === at ? "step" : undefined} />)}
    </ol>
  );
}

function Request({ r }) {
  return (
    <section className="panel mr-req" aria-labelledby={`mr-${r.id}`}>
      <div className="mr-head">
        <h2 id={`mr-${r.id}`}>{r.cases[0]?.loan_type || tr("Loan request")}{r.cases[0]?.city ? ` · ${r.cases[0].city}` : ""}</h2>
        <span className={`tag ${r.stage === "lost" ? "off" : r.stage === "sanctioned" || r.stage === "disbursed" ? "ok" : ""}`}>{tr(r.stage_label)}</span>
      </div>
      <p className="small muted">{r.ref} · {tr("Sent")} {when(r.created)} · {tr("Last update")} {when(r.updated)}</p>
      <Steps stage={r.stage} />
      {r.cases.length > 0 && (
        <ul className="mr-cases">
          {r.cases.map((c, i) => (
            <li key={i}>{c.loan_type}{c.city ? `, ${c.city}` : ""}{c.amount_asked ? ` · ${tr("asked")} ${c.amount_asked}` : ""}
              <span className="muted small"> · {tr(c.source)} · {when(c.date)}</span></li>
          ))}
        </ul>
      )}
      {r.lenders.length > 0 && (
        <>
          <p className="lda-grp">{tr("With lenders")}</p>
          <ul className="mr-lenders">
            {r.lenders.map((l) => <li key={l.lender}><b>{l.lender}</b>: {tr(l.status)}{l.amount ? ` · ${l.amount}` : ""}</li>)}
          </ul>
        </>
      )}
      {!r.consented && r.stage !== "lost" && (
        <div className="dc-team">
          <p><b>{tr("Want the 9paisa team to help with this loan?")}</b></p>
          <LeadContact lead={r} />
        </div>
      )}
    </section>
  );
}

export default function MyRequests({ sidebarOpen, onOpenSidebar, go }) {
  useLanguage();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.myLeads().then(setData).catch((e) => setError(e.message)); }, []);
  return (
    <div className="chat-main admin-main">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label={tr("Open sidebar")} onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        <h1 className="top-title">{tr("My loan requests")}</h1>
      </header>
      <div className="admin-scroll">
        <div className="admin-wrap mr-wrap">
          <p className="hint">{tr("The loans you asked about in New Chat or with the Credit Health team, and where each one is. The 9paisa team updates this as your request moves.")}</p>
          {error && <p className="err" role="alert">{error}</p>}
          {!data && !error && <p className="muted">{tr("Loading…")}</p>}
          {data && data.leads.length === 0 && (
            <section className="panel">
              <p>{tr("No loan requests yet. Describe your loan in New Chat to see your eligibility and the lenders that suit you.")}</p>
              <button className="btn btn-primary btn-sm" onClick={() => go("#/")}>{tr("Ask in New Chat")}</button>
            </section>
          )}
          {data?.leads.map((r) => <Request key={r.id} r={r} />)}
          <p className="small muted">{tr("Questions? Use Help & Support. 9paisa never asks for OTPs, passwords or advance fees.")}</p>
        </div>
      </div>
    </div>
  );
}
