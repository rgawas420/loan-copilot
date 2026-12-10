import { useState } from "react";
import Icon from "./Icon.jsx";
import { t as tr } from "../i18n.js";

/** KNOWLEDGE_GAPS (app/intelligence/next_action.py): what to do when lenders cannot be concluded on. Built by the
 *  server from the rules engine's results; this only shows it. onAnswer(prefill) puts the question's short label in
 *  the composer (New Chat); without it the question is shown as text (a questionnaire result). */
export default function NextActionCard({ n, onAnswer, disabled }) {
  const [open, setOpen] = useState(false);
  if (!n) return null;
  const q = n.question;
  return (
    <section className="next-action" aria-label={tr("Next step")}>
      <p className="na-title"><Icon name="checks" size={15} /><b>{tr("Next step")}</b></p>
      {n.why && <p className="na-why">{n.why}</p>}
      {q && (
        <div className="na-question">
          <p><b>{q.question}</b>
            {q.lenders > 0 && <span className="na-count"> {tr("Needed by")} {q.lenders} {q.lenders === 1 ? tr("lender") : tr("lenders")}</span>}
          </p>
          {onAnswer && (
            <button type="button" className="chip ghost" disabled={disabled} onClick={() => onAnswer(q.prefill || "")}>
              {tr("Answer this")}</button>
          )}
        </div>
      )}
      {n.action && <p className="na-action">{n.action}</p>}
      {(n.knows?.length > 0 || n.verified?.length > 0 || n.unverified?.length > 0 || n.others?.length > 0) && (
        <>
          <button type="button" className="link na-more" aria-expanded={open} onClick={() => setOpen(!open)}>
            <Icon name="chevron" size={14} />{open ? tr("Hide details") : tr("Show details")}</button>
          {open && (
            <div className="na-detail">
              {n.knows?.length > 0 && <p><b>{tr("What we know")}:</b> {n.knows.join(", ")}</p>}
              {n.verified?.length > 0 && (
                <>
                  <p><b>{tr("Checked on a verified policy")}</b></p>
                  <ul>{n.verified.map((g) => <li key={g.code}>{tr(g.label)}: {g.lenders.join(", ")}</li>)}</ul>
                </>
              )}
              {n.unverified?.length > 0 && (
                <>
                  <p><b>{tr("Not concluded (not a rejection)")}</b></p>
                  <ul>{n.unverified.map((g) => (
                    <li key={g.code}>{tr(g.label)}: {g.lenders.join(", ")}<br /><small>{g.meaning}</small></li>
                  ))}</ul>
                </>
              )}
              {n.others?.length > 0 && (
                <>
                  <p><b>{tr("Other details that would help")}</b></p>
                  <ul>{n.others.map((x) => <li key={x}>{x}</li>)}</ul>
                </>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
