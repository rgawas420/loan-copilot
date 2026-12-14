import Icon from "./Icon.jsx";
import LeadContact from "./LeadContact.jsx";
import { t as tr } from "../i18n.js";
import "./decision-card.css";

// The decision card (PARTNER_CARD, app/rag/decision_card.py): what a partner needs from a case answer, built by the
// app before the model writes: the eligible amount against the amount asked, three lenders with one RM each, the
// one thing to clear first and the follow-ups partners ask most. Shown above the written answer.
const STATUS_CLASS = { within: "ok", above: "warn", unknown: "info", no_amount: "info", not_calculated: "info" };

function Lender({ l, i, city, general }) {
  const rm = l.rm;
  return (
    <li className="dc-lender">
      <span className="dc-n" aria-hidden="true">{i + 1}</span>
      <div className="dc-lender-body">
        <p className="dc-lender-name">
          <strong>{l.lender}</strong>
          {l.fit && <span className="dc-tag">{tr("Funds this kind of case")}</span>}
          {l.code && <span className="dc-code" title={tr("UM code")}>{l.code}</span>}
        </p>
        {rm ? (
          <p className="dc-rm">
            <span>{rm.name}{rm.designation && <span className="muted"> · {rm.designation}</span>}</span>
            {rm.tel
              ? <a className="dc-call" href={`tel:${rm.tel}`} aria-label={`${tr("Call")} ${rm.name} ${rm.phone}`}>{rm.phone}</a>
              : <span className="dc-phone">{rm.phone}{rm.phone && <span className="muted"> ({tr("verify number")})</span>}</span>}
          </p>
        ) : general ? (
          <p className="dc-rm muted">{tr("Through the 9paisa team")}</p>
        ) : (
          <p className="dc-rm muted">{city ? `${tr("No RM for")} ${city} ${tr("in the lists")}` : tr("No RM in the lists")}</p>
        )}
      </div>
    </li>
  );
}

// A General User's card (CUSTOMER_CASE_ANSWERS): no RM anywhere; the 9paisa team's numbers and Help & Support.
function TeamContact({ c, onSupport, lead }) {
  return (
    <div className="dc-team">
      <p><b>{tr("To apply, contact the 9paisa team")}</b></p>
      {lead && <LeadContact lead={lead} />}
      <div className="dc-team-actions">
        {c?.phone && <a className="dc-call" href={`tel:${c.tel || c.phone}`}>{c.product ? `${tr(c.product)} · ` : ""}{c.phone}</a>}
        {c?.customer_care && <a className="dc-call" href={`tel:${c.customer_care_tel || c.customer_care}`}>{tr("Customer care")} · {c.customer_care}</a>}
        {onSupport
          ? <button type="button" className="btn btn-primary btn-sm" onClick={onSupport}>{tr("Help & Support")}</button>
          : <a className="btn btn-primary btn-sm" href="#/support">{tr("Help & Support")}</a>}
      </div>
    </div>
  );
}

export default function DecisionCard({ card, disabled, onAsk, onSupport }) {
  if (!card) return null;
  const a = card.amount || {};
  const title = card.scenario ? `${tr("What-if")}: ${card.scenario}` : card.more ? tr("More lenders") : tr("Decision");
  return (
    <aside className="dc" aria-label={tr("Decision card")}>
      <p className="dc-title">{title}{card.loan_type && <span className="muted"> · {card.loan_type}{card.city ? `, ${card.city}` : ""}</span>}</p>

      <div className={`dc-amount ${STATUS_CLASS[a.status] || "info"}`}>
        {a.headline ? (
          <>
            <p className="dc-big"><span className="dc-label">{tr("Eligible")}</span> {tr("about")} {a.headline}</p>
            <p className="dc-sub">
              {a.requested && <>{tr("Asked")} {a.requested} · </>}{a.text}
            </p>
          </>
        ) : <p className="dc-sub">{a.text}</p>}
      </div>

      {card.lenders?.length > 0 && (
        <div className="dc-block">
          <p className="dc-label">{card.more ? tr("Next lenders") : tr("Start with")}</p>
          <ol className="dc-lenders">{card.lenders.map((l, i) => <Lender key={l.lender} l={l} i={i} city={card.city} general={card.general} />)}</ol>
          {card.basis && <p className="dc-basis">{tr("Order")}: {card.basis}</p>}
        </div>
      )}

      {card.clear_first && (
        <p className="dc-clear"><Icon name="alert" size={16} /><span><b>{tr("Clear first")}:</b> {card.clear_first}</span></p>
      )}
      {card.missing?.length > 0 && (
        <p className="dc-missing"><b>{tr("Still missing")}:</b> {card.missing.join("; ")}</p>
      )}
      {card.note && <p className="dc-missing muted">{card.note}</p>}
      {card.general && <TeamContact c={card.contact} onSupport={onSupport} lead={card.lead} />}

      {onAsk && card.actions?.length > 0 && (
        <div className="dc-actions">
          {card.actions.map((x) => (
            <button key={x.label} type="button" className="btn btn-ghost btn-sm" disabled={disabled}
                    onClick={() => onAsk(x)}>{tr(x.label)}</button>
          ))}
        </div>
      )}
      <p className="dc-foot">{tr("Indicative, worked out by the app. No lender has accepted the case yet.")}</p>
    </aside>
  );
}
