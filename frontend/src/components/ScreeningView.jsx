import { t as tr } from "../i18n.js";

// LENDER_RULES (app/services/screening.py): the lender screening options the app worked out by code from the
// admin-approved screening rules, checked against each lender's own loaded rules. Shown as given: nothing here is
// decided in the browser. Screening and referral options, never an approval.

const CLASSES = ["Screening option", "Verification required", "Credit deviation confirmation required"];
const TONE = {
  "Screening option": "ok", "Verification required": "info",
  "Credit deviation confirmation required": "warn", "Not shown": "bad",
};
const STATUS_TONE = { Found: "bad", "None found": "ok", "Not known": "info" };

function Badge({ text, tone }) {
  return <span className={`scr-badge ${tone || TONE[text] || "info"}`}>{tr(text)}</span>;
}

function Rows({ head, rows }) {
  return (
    <div className="md-table">
      <table className="scr-table">
        <thead><tr>{head.map((h) => <th key={h} scope="col">{tr(h)}</th>)}</tr></thead>
        <tbody>{rows.map((row, i) => (
          <tr key={i}>{row.map((c, j) => <td key={j} data-label={tr(head[j])}>{c}</td>)}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function Lender({ l }) {
  return (
    <details className="scr-lender">
      <summary>
        <strong>{l.lender}</strong>
        {l.programs?.length > 0 && <span className="muted"> {l.programs.join(", ")}</span>}
        <Badge text={l.class} />
      </summary>
      <div className="scr-why">
        <p className="scr-h">{tr("Why this lender matched")}</p>
        <ul>
          {l.why.map((w) => (
            <li key={w.rule}>
              <strong>{w.rule}</strong>
              {w.met?.length > 0 && <div><span className="muted">{tr("Met")}:</span> {w.met.join("; ")}</div>}
              {w.unknown?.length > 0 && <div><span className="muted">{tr("Not known yet")}:</span> {w.unknown.join("; ")}</div>}
            </li>
          ))}
          {l.met_property && <li>{l.met_property}</li>}
        </ul>
        {l.to_verify?.length > 0 && (
          <>
            <p className="scr-h">{tr("Still to verify")}</p>
            <ul>{l.to_verify.map((v) => <li key={v}>{v}</li>)}</ul>
          </>
        )}
        {l.notes?.length > 0 && <p className="muted">{l.notes.join(" · ")}</p>}
      </div>
    </details>
  );
}

function CibilCall({ c }) {
  return (
    <div className="scr-panel">
      <p className="scr-title">{tr("CIBIL Call")}</p>
      {c.band && <p><strong>{c.band.label}:</strong> {c.band.action}</p>}
      {c.issues?.length > 0 && <p><span className="muted">{tr("Adverse issues found")}:</span> {c.issues.join(", ")}</p>}
      <Rows head={["Credit check", "Status", "Detail"]}
            rows={c.checks.map((k) => [k.name, <Badge key={k.name} text={k.status} tone={STATUS_TONE[k.status]} />, k.detail])} />
      {c.lenders?.length > 0 && (
        <Rows head={["Lender", "Screening floor", "Note", "Class"]}
              rows={c.lenders.map((l) => [<strong key={l.lender}>{l.lender}{l.program ? ` (${l.program})` : ""}</strong>,
                l.floor, l.note, <Badge key={`${l.lender}-c`} text={l.class} />])} />
      )}
    </div>
  );
}

function Special({ s }) {
  return (
    <div className="scr-panel">
      <p className="scr-title">{s.rule}</p>
      <Rows head={["Lender", "Product", "Condition", "Class"]}
            rows={s.lenders.map((l) => [<strong key={l.lender}>{l.lender}</strong>, l.product, l.condition,
              <Badge key={`${l.lender}-c`} text={l.class} />])} />
    </div>
  );
}

function Age({ a, warnings }) {
  return (
    <div className="scr-panel scr-warn">
      <p className="scr-title">{tr("Age")}</p>
      <ul>{warnings.map((w) => <li key={w}>{w}</li>)}</ul>
      {a.tenure?.length > 0 && (
        <Rows head={["Lender", "Program", "Longest tenure at this age", "Basis"]}
              rows={a.tenure.map((x) => [x.lender, x.program, `${x.years} ${tr("years")}`, x.basis])} />
      )}
    </div>
  );
}

export default function ScreeningView({ s, isAdmin = false }) {
  if (!s) return null;
  const open = (s.rules || []).filter((r) => r.outcome === "needs answers" && r.missing?.length);
  const asks = [...new Set(open.flatMap((r) => r.missing))];
  const byClass = CLASSES.map((c) => [c, (s.lenders || []).filter((l) => l.class === c)]).filter(([, ls]) => ls.length);
  return (
    <section className="scr" aria-label={tr("Lender screening")}>
      <h3 className="md-h">{tr("Lender screening")}</h3>
      {s.mode === "admin" && <p className="scr-note">{tr("Admins only: partners do not see this yet.")}</p>}
      {s.band && !s.cibil_call_panel && <p><strong>{tr("CIBIL band")}: {s.band.label}</strong> ({s.band.action})</p>}
      {s.cibil_call_panel && <CibilCall c={s.cibil_call_panel} />}
      {(s.special || []).map((x) => <Special key={x.rule} s={x} />)}
      {s.age && <Age a={s.age} warnings={s.warnings || []} />}
      {!s.age && s.warnings?.length > 0 && <ul>{s.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      {byClass.length ? byClass.map(([c, ls]) => (
        <div key={c} className="scr-group">
          <p className="scr-group-h"><Badge text={c} /> <span className="muted">{ls.length}</span></p>
          {ls.map((l) => <Lender key={l.lender} l={l} />)}
        </div>
      )) : <p>{tr("No screening rule has brought in a lender for this case yet.")}</p>}
      {asks.length > 0 && (
        <p className="muted">{tr("Answers that would decide more rules")}: {asks.join(", ")}</p>
      )}
      {isAdmin && s.not_shown?.length > 0 && (
        <details className="res-fold">
          <summary>{tr("Not shown")} ({s.not_shown.length}), {tr("admins only")}</summary>
          <div className="res-fold-body">
            <Rows head={["Lender", "Why not"]} rows={s.not_shown.map((n) => [<strong key={n.lender}>{n.lender}</strong>, n.reasons.join("; ")])} />
          </div>
        </details>
      )}
      <p className="muted"><em>{tr("Screening and referral options, not approvals.")} {s.disclaimer}</em></p>
    </section>
  );
}
