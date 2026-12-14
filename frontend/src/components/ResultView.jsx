import { useState } from "react";
import { CHECK_LABEL, CHECK_MARK, badgeClass, label, money, statusLabel } from "../format.js";
import NextActionCard from "./NextActionCard.jsx";
import ScreeningView from "./ScreeningView.jsx";
import DecisionCard from "./DecisionCard.jsx";
import LeadContact from "./LeadContact.jsx";

// The recommendation, in the same seven sections as a typed customer case (app/rag/profile.py PROFILE_RULES): case
// summary, missing information, eligibility calculation, suitable lenders, documents required, banker contacts and
// UM codes, sources and verification status. The full comparison and the agent's steps are folded away underneath.

const NOT_IN_KB = "Not available in KB";
const TEXT_ONLY = /^Matched from policy text only/i;
const known = (v) => v && v !== NOT_IN_KB && v !== "Unknown";
// A tap-to-call link for a number copied from the knowledge base: only a complete Indian number (10 digits, with an
// optional +91 / 0 prefix); anything else stays plain text rather than dialling a guessed number.
function telHref(v) {
  const d = String(v).replace(/[\s()-]/g, "").replace(/^(\+91|0091|0)/, "");
  return /^[6-9]\d{9}$/.test(d) ? `tel:+91${d}` : null;
}

const STATUS_TEXT = {
  "Strong Match": "Policy Match: meets the lender's loaded rules",
  "Possible - Credit Check Required": "Conditional Match: credit check or deviation required",
  "Not Suitable": "Not Suitable: fails a lender rule",
  "More Information Required": "Unverified: more information required",
};

function Section({ title, items }) {
  if (!items?.length) return null;
  return (
    <>
      <h3 className="md-h">{title}</h3>
      <ul>{items.map((x, i) => <li key={i}>{x}</li>)}</ul>
    </>
  );
}

function Fold({ title, children }) {
  return (
    <details className="res-fold">
      <summary>{title}</summary>
      <div className="res-fold-body">{children}</div>
    </details>
  );
}

function ComparisonRow({ row, top }) {
  const [open, setOpen] = useState(false);
  const n = (r) => row.checks.filter((c) => c.result === r).length;
  return (
    <>
      <tr className={top ? "best" : ""}>
        <td><b>{row.lender}</b><br /><span className="muted">{row.program}</span>{row.sample && <span className="sample">sample</span>}</td>
        <td data-label="Status"><span className={`badge small ${badgeClass(row.status)}`}>{statusLabel(row.status)}</span></td>
        <td data-label="Indicative max" className="nowrap">{money(row.max_loan)}</td>
        <td data-label="Checks">
          {n("pass")} pass, {n("fail")} fail, {n("deviation") + n("unknown")} open{" "}
          <button type="button" className="linkish" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Hide" : "Details"}
          </button>
        </td>
      </tr>
      {open && (
        <tr className="detail">
          <td colSpan={4}>
            <ul className="checks">
              {row.checks.map((c, i) => (
                <li key={i}>
                  <span className={`chk chk-${c.result}`} title={CHECK_LABEL[c.result]} aria-label={CHECK_LABEL[c.result]}>
                    {CHECK_MARK[c.result]}
                  </span>
                  <b>{c.criterion}</b> {c.detail}
                </li>
              ))}
            </ul>
          </td>
        </tr>
      )}
    </>
  );
}

function ComparisonTable({ rows }) {
  return (
    <div className="md-table">
      <table className="cmp">
        <thead>
          <tr><th scope="col">Lender and program</th><th scope="col">Status</th><th scope="col">Indicative max</th><th scope="col">Checks</th></tr>
        </thead>
        <tbody>{rows.map((r, i) => <ComparisonRow key={`${r.lender}-${r.program}`} row={r} top={i === 0} />)}</tbody>
      </table>
    </div>
  );
}

export function Trace({ steps }) {
  return <ol className="res-steps">{steps.map((t, i) => <li key={i}>{t}</li>)}</ol>;
}

function Table({ head, rows }) {
  return (
    <div className="md-table">
      <table>
        <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{rows.map((row, i) => <tr key={i}>{row.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

const pct = (v) => (typeof v === "number" ? `${Math.round(v * 1000) / 10}%` : null);

// "**Approach first: X** (...)": the app's own recommendation lines, bold where the app made them bold.
function Bold({ text }) {
  return <>{String(text).split(/(\*\*[^*]+\*\*)/).map((s, i) =>
    s.startsWith("**") && s.endsWith("**") ? <strong key={i}>{s.slice(2, -2)}</strong> : s)}</>;
}

// BANK_COMPARE=on (app/intelligence/bank_recommend.py): the Bank Fit Score ranking and comparison, built by the app
// from lender rules and approved policy facts. Shown as given: nothing here is worked out in the browser.
function BankComparison({ b }) {
  const [all, setAll] = useState(false);
  if (!b?.rows?.length) return null;
  if (b.compact) return <CompactComparison b={b} all={all} setAll={setAll} />;
  const shown = all ? b.rows : b.rows.slice(0, b.top || 5);
  const fit = (r) => (/^\d/.test(r.score) ? `${r.band}, ${r.score.split(" (")[0]}` : r.band);
  const rows = shown.map((r) => [r.rank, <><strong>{r.lender}</strong>{r.type && <span className="muted"> ({r.type})</span>}</>,
    <span title={r.score}>{fit(r)}</span>, ...Object.values(r.cells || {}),
    r.rm === true ? "Yes" : r.rm === false ? "No" : ""]);
  const withRm = b.rows.some((r) => r.rm !== null && r.rm !== undefined);
  const whys = shown.filter((r) => r.why || r.conditions);
  return (
    <div className="bank-compare">
      {(b.recommendation || "").split("\n").filter(Boolean).map((l, i) => <p key={i} className={i === 0 ? "res-lead" : ""}><Bold text={l} /></p>)}
      <p><strong>Lender comparison</strong></p>
      <Table head={["#", "Lender", "Fit", ...(b.columns || []), ...(withRm ? ["RM in city"] : [])]}
             rows={withRm ? rows : rows.map((r) => r.slice(0, -1))} />
      <p className="muted"><em>{b.legend}{b.unstated?.length ? ` Not stated by any lender here: ${b.unstated.join(", ")}.` : ""}
        {(b.notes || []).map((n) => ` ${n}`)}</em></p>
      {b.rows.length > (b.top || 5) && (
        <button type="button" className="linkish" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show the first lenders only" : `Show all ${b.rows.length} lenders`}
        </button>
      )}
      {whys.length > 0 && (
        <>
          <p><strong>Why and what to clear:</strong></p>
          <ul>{whys.map((r) => <li key={r.lender}><strong>{r.lender}:</strong> {r.why && `Meets: ${r.why}. `}{r.conditions && `${r.conditions}.`}</li>)}</ul>
        </>
      )}
    </div>
  );
}

// KNOWLEDGE_GAPS (decision 12): one short row per lender (fit, status, next step); its policy values, the columns
// its policy does not state (one grouped line) and why, one click away. Built by the app, shown as given.
const STATUS_CLASS = { STRONG_MATCH: "ok", POSSIBLE_MATCH: "warn", MORE_INFORMATION_REQUIRED: "warn",
                       DOES_NOT_MATCH: "bad" };
function CompactComparison({ b, all, setAll }) {
  const [open, setOpen] = useState({});
  const shown = all ? b.rows : b.rows.slice(0, b.top || 5);
  const withRm = b.rows.some((r) => r.rm !== null && r.rm !== undefined);
  const fit = (r) => (/^\d/.test(r.score) ? r.score.split(" (")[0] : "Not scored");
  return (
    <div className="bank-compare compact">
      {(b.recommendation || "").split("\n").filter(Boolean).map((l, i) => <p key={i} className={i === 0 ? "res-lead" : ""}><Bold text={l} /></p>)}
      <p><strong>Lender comparison</strong></p>
      <div className="md-table">
        <table>
          <thead><tr><th>#</th><th>Lender</th><th>Fit</th><th>Status</th><th>Next step</th>{withRm && <th>RM in city</th>}</tr></thead>
          <tbody>
            {shown.map((r) => {
              const isOpen = !!open[r.lender];
              const has = r.details || r.why || r.conditions;
              return [
                <tr key={r.lender}>
                  <td>{r.rank}</td>
                  <td>{has ? (
                    <button type="button" className="linkish cc-toggle" aria-expanded={isOpen}
                            onClick={() => setOpen({ ...open, [r.lender]: !isOpen })}>
                      <strong>{r.lender}</strong><span aria-hidden="true">{isOpen ? " ▴" : " ▾"}</span></button>
                  ) : <strong>{r.lender}</strong>}{r.type && <span className="muted"> ({r.type})</span>}</td>
                  <td title={r.score}>{fit(r)}</td>
                  <td><span className={`cc-status ${STATUS_CLASS[r.status_code] || "muted"}`}>{r.status || r.band}</span></td>
                  <td>{r.next_step}</td>
                  {withRm && <td>{r.rm === true ? "Yes" : r.rm === false ? "No" : ""}</td>}
                </tr>,
                isOpen && (
                  <tr key={`${r.lender}-d`} className="cc-detail">
                    <td></td>
                    <td colSpan={withRm ? 5 : 4}>
                      {r.details && <p>{r.details}.</p>}
                      {r.why && <p>Meets: {r.why}.</p>}
                      {r.conditions && <p>{r.conditions}.</p>}
                    </td>
                  </tr>
                ),
              ];
            })}
          </tbody>
        </table>
      </div>
      <p className="muted"><em>{b.legend}{b.unstated?.length ? ` Not stated by any lender here: ${b.unstated.join(", ")}.` : ""}
        {(b.notes || []).map((n) => ` ${n}`)}</em></p>
      {b.rows.length > (b.top || 5) && (
        <button type="button" className="linkish" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show the first lenders only" : `Show all ${b.rows.length} lenders`}
        </button>
      )}
    </div>
  );
}

// C. Eligibility calculation: the inputs and assumptions the app used, then the result against the request.
function Eligibility({ r }) {
  const e = r.eligibility_calc || {};
  const f = r.foir_with_loan;
  const max = e.indicative_max_loan, asked = e.requested;
  const rows = [
    ["Monthly income used", typeof e.monthly_income_used === "number"
      ? <>{money(e.monthly_income_used)}{e.income_field && <span className="muted"> ({label(e.income_field)})</span>}</>
      : "Not captured"],
    ["Existing EMIs", e.existing_emi_known ? money(e.existing_emi) : "Not provided, none deducted"],
    pct(e.assumed_FOIR) && ["FOIR", pct(e.assumed_FOIR)],
    e["assumed_ROI_%"] != null && ["Rate of interest", `${e["assumed_ROI_%"]}%`],
    e.assumed_tenure_yrs != null && ["Tenure", `${e.assumed_tenure_yrs} years`],
    ["Indicative maximum loan", <strong>{money(max)}</strong>],
    asked ? ["Requested loan", money(asked)] : null,
    f ? ["EMI on the requested loan", <>{money(f.new_emi)} <span className="muted">(at an assumed {f.roi}% for {f.years} years)</span></>] : null,
    f ? ["FOIR with this loan", <>(existing EMIs {money(f.existing_emi)} + new EMI {money(f.new_emi)}) ÷ income {money(f.income)} = <strong>{pct(f.foir)}</strong>
      {typeof f.usual === "number" && <span className="muted"> (usual limit {pct(f.usual)})</span>}</>] : null,
  ].filter(Boolean);
  if (!e.method && !r.indicative_eligibility) return <p>Eligibility was not computed for this case.</p>;
  return (
    <>
      <p className="muted">Assumptions: {e.method || "FOIR"} method{r.evidence_source === "structured_policy"
        ? ", with the lender's FOIR, rate and tenure from its loaded rules" : ", with the app's standard FOIR, rate and tenure for this loan type"}.</p>
      {e.method ? <Table head={["Item", "Value"]} rows={rows} /> : <p>{r.indicative_eligibility}</p>}
      {typeof max === "number" && typeof asked === "number" && asked > 0 && (
        <p>The requested loan is <strong>{max >= asked ? "within" : `above by ${money(asked - max)}`}</strong> the
          indicative eligibility.</p>
      )}
      {(e.warnings || []).map((w) => <p key={w}>Check: {w}.</p>)}
      {e.note && <p className="muted small">{e.note}</p>}
    </>
  );
}

// The four business loans (NEW_LOAN_TYPES=on): the figures the app worked out from the intake answers, each with
// how it was worked out. Lender numbers in them are illustrative and say so.
function BusinessFigures({ b }) {
  if (!b?.rows?.length) return null;
  return (
    <>
      <p><strong>{b.loan_type}: figures from the answers</strong></p>
      <Table head={["Figure", "Value", "How it was worked out"]}
             rows={b.rows.map((x) => [x.label, <strong>{x.value}</strong>, <span className="muted">{x.how}</span>])} />
      {b.assumptions?.length > 0 && <p className="muted small">Assumptions: {b.assumptions.join("; ")}.</p>}
    </>
  );
}

// E. Commercial details: the payout row as written in the grid, and net revenue only where the app could compute it.
function Commercial({ c }) {
  if (!c) return null;
  return (
    <>
      <p><strong>Commercial details</strong></p>
      {c.payout_rows.length > 0 ? (
        <ul>{c.payout_rows.map((p, i) => (
          <li key={i}>Payout{p.product ? ` (${p.product})` : ""}: <strong>{p.value}</strong>
            <span className="muted"> · {p.source}{p.page ? `, ${p.page}` : ""}{p.effective_from ? ` · from ${p.effective_from}` : ""}</span></li>
        ))}</ul>
      ) : null}
      {c.net_revenue.map((n) => (
        <div key={n.channel} className="table-wrap">
          <table className="table small">
            <caption>Net revenue, {n.channel}</caption>
            <tbody>{n.rows.map(([k, v]) => <tr key={k}><td>{k}</td><td className="num">{v}</td></tr>)}</tbody>
          </table>
          {n.warnings.map((w) => <p key={w} className="muted small">{w}</p>)}
        </div>
      ))}
      {c.note && <p className="muted">{c.note}</p>}
    </>
  );
}

// E. Documents: the lender's own list when one is approved, and the standard checklist for the case.
function Documents({ d }) {
  const groups = Object.entries(d?.standard || {});
  return (
    <>
      <h3 className="md-h">Documents required</h3>
      {d?.lender_specific?.length > 0 ? (
        <>
          <p><strong>{d.lender}</strong>'s own list:</p>
          <ul>{d.lender_specific.map((x, i) => <li key={i}>{x.value} <span className="muted">· {x.source}{x.page ? `, ${x.page}` : ""}</span></li>)}</ul>
        </>
      ) : d?.lender && <p className="muted">No approved document list for {d.lender} yet: confirm the list with the RM.</p>}
      {groups.length > 0 ? (
        <>
          <p>Typically required for an initial lender discussion:</p>
          {groups.map(([g, items]) => (
            <div key={g}><b>{g}</b><ul>{items.map((x) => <li key={x}>{x}</li>)}</ul></div>
          ))}
        </>
      ) : !d?.lender_specific?.length && <p>No document checklist is loaded for this loan type yet: confirm the list with the RM.</p>}
    </>
  );
}

// The suggested lender and the next suitable ones, with the RMs the RM lists name for the case's loan type and city
// (app/rag/result_bankers.py). Copied from the RM lists only, never guessed.
function SuggestedRms({ c }) {
  if (!c?.lenders?.length) return null;
  const any = c.lenders.some((l) => l.bankers.length);
  const rows = c.lenders.flatMap((l) => (l.bankers.length ? l.bankers : [null]).map((b, i) => [
    i === 0 ? <><strong>{l.lender}</strong>{l.suggested && <><br /><span className="muted">Suggested</span></>}</> : "",
    b ? b.name : <span className="muted">No RM listed{c.city ? ` in ${c.city}` : ""}</span>,
    b ? (telHref(b.phone) ? <a href={telHref(b.phone)}>{b.phone}</a> : b.phone) : "",
    b ? [b.designation, b.branch].filter(Boolean).join(", ") || (b.listed ? `RM list ${b.listed}` : "") : "",
  ]));
  return (
    <div className="res-rms" aria-label="Suggested bank and RM">
      <p><strong>Suggested bank and RM to call</strong>{c.city && <> · {c.loan_type ? `${c.loan_type} RMs in ` : "RMs in "}{c.city}</>}</p>
      {c.note && <p className="muted">{c.note}</p>}
      {any || c.city ? <Table head={["Bank / Lender", "RM name", "Contact number", "Designation / branch"]} rows={rows} /> : null}
      {c.ask && <p className="muted">{c.ask}</p>}
    </div>
  );
}

// F. Banker contacts and UM codes: copied from the knowledge base only, never guessed.
function Bankers({ r }) {
  const has = known(r.banker_rm) || known(r.mobile) || known(r.urban_money_code);
  if (!has && r.rm_contacts?.lenders?.some((l) => l.bankers.length)) return null;   // the RMs are shown above
  const phone = known(r.mobile) ? (telHref(r.mobile) ? <a href={telHref(r.mobile)}>{r.mobile}</a> : r.mobile) : "Not in KB";
  return (
    <>
      <h3 className="md-h">Banker contacts and UM codes</h3>
      {has ? (
        <Table head={["Lender", "Banker / RM", "Mobile", "UM code"]}
               rows={[[<strong>{r.top_lender}</strong>, known(r.banker_rm) ? r.banker_rm : "Not in KB", phone,
                       known(r.urban_money_code) ? r.urban_money_code : "Not in KB"]]} />
      ) : (
        <p>The knowledge base has no RM, mobile number or UM code for {r.top_lender} yet. Ask your manager or the
          product team before logging the file.</p>
      )}
    </>
  );
}

const fileName = (s) => String(s || "").split(/[\\/]/).pop();

// G. Sources and verification status: what each source was used for, and how far it is verified. Non-admins get
// no document citations (source_policy), so for them this is the verification status of the case details and the
// calculation, without a Sources heading.
function Sources({ r, isAdmin }) {
  const seen = new Set();
  const rows = [];
  const sampleOf = (c) => (r.comparison || []).some((x) => x.lender === c.lender && x.program === c.program && x.sample);
  (r.citations || []).forEach((c, i) => {
    const name = fileName(c.source);
    if (!name || seen.has(name)) return;
    seen.add(name);
    const rules = r.evidence_source === "structured_policy" && i < Math.min(3, r.comparison?.length || 0);
    const used = [c.lender, c.program].filter(Boolean).join(" · ") || (rules ? "Lender rules" : "Policy text");
    const status = r.evidence_source === "web_general" ? "Public web, not verified"
      : rules ? (sampleOf(c) ? "Sample policy, not a real lender rule"
        : `Loaded lender rules${c.lender === r.top_lender && known(r.policy_last_verified) ? `, last verified ${r.policy_last_verified}` : ""}`)
      : r.evidence_source === "private_kb" ? "Policy text read by the AI; confirm the criteria with the RM"
      : "Knowledge base text, not verified for this case";
    rows.push([name, used, status]);
  });
  rows.push(["Customer details", "Case summary, eligibility", "As stated by the partner, not yet verified with documents"]);
  rows.push(["Eligibility calculation", "Indicative maximum loan", "App's indicative calculation; the lender's own FOIR, rate and tenure decide the final amount"]);
  return (
    <>
      <h3 className="md-h">{isAdmin ? "Sources and verification status" : "Verification status"}</h3>
      <Table head={[isAdmin ? "Source" : "Item", "Used for", "Status"]} rows={rows} />
    </>
  );
}

// The checks of one program from the rules engine (structured path), or null on the text-only path.
const rowFor = (r, lender, program) => (r.comparison || []).find((x) => x.lender === lender && x.program === program);
const checkText = (c) => `${c.criterion}: ${c.detail}`;

function lenderRows(r, concerns) {
  const rows = [];
  if (r.top_lender) {
    const top = rowFor(r, r.top_lender, r.program);
    const open = top ? top.checks.filter((c) => ["fail", "deviation", "warn"].includes(c.result)).map(checkText) : concerns;
    rows.push([<><strong>{r.top_lender}</strong>{r.program && <><br /><span className="muted">{r.program}</span></>}</>,
      statusLabel(r.status), (r.why_suitable || []).join("; ") || "—", open.join("; ") || "None from the loaded rules"]);
  }
  for (const a of (r.alternative_lenders || []).filter((x) => x.status !== "Not Suitable")) {
    const row = rowFor(r, a.lender, a.program);
    const pass = row ? row.checks.filter((c) => c.result === "pass").map((c) => c.criterion) : [];
    const open = row ? row.checks.filter((c) => c.result !== "pass").map(checkText) : [];
    rows.push([<><strong>{a.lender}</strong>{a.program && <><br /><span className="muted">{a.program}</span></>}</>,
      statusLabel(a.status), pass.length ? `Meets: ${pass.join(", ")}` : "Listed as another qualifying program",
      open.join("; ") || "Confirm the criteria with the RM"]);
  }
  return rows;
}

/** The recommendation as text for voice (/api/voice/speech makes it speakable): the status, the best fit, the
 *  eligibility figure, the other lenders by status, red flags and what is missing: the same values this card shows,
 *  never banker contacts or UM codes. Code only: nothing is recomputed or invented. */
export function resultSpeechText(r) {
  if (!r) return "";
  const lines = [`${STATUS_TEXT[r.status] || r.status || "Result"}.`];
  if (r.top_lender) {
    lines.push(`${r.top_lender}${r.program ? `, ${r.program},` : ""} is the best fit for this case` +
               (r.status === "Strong Match" ? "." : ", subject to the conditions on screen."));
  } else if (r.message) lines.push(r.message);
  if (r.indicative_eligibility) lines.push(`Indicative eligibility: ${r.indicative_eligibility}.`);
  const others = (r.alternative_lenders || []).filter((a) => a.lender && a.lender !== r.top_lender);
  if (others.length) {
    lines.push("", "| Lender | Status |", "|---|---|",
               ...others.map((a) => `| ${a.lender} | ${statusLabel(a.status)} |`), "");
  }
  if (r.red_flags?.length) lines.push("### Red flags", ...r.red_flags.map((x) => `- ${x}`));
  const missing = [...(r.missing_fields || []).map(label), ...(r.case_gaps?.unanswered || [])];
  if (missing.length) lines.push("### Missing information", ...missing.slice(0, 5).map((x) => `- ${x}`));
  lines.push("", "Indicative only. Not a sanction. The lender makes the final decision.");
  return lines.join("\n");
}

export default function ResultView({ result: r, isAdmin = false, onAsk = null }) {
  const textOnly = r.evidence_source === "private_kb";
  const concerns = (r.concerns_or_deviations || []).filter((c) => !TEXT_ONLY.test(c));
  const ruledOut = (r.alternative_lenders || []).filter((a) => a.status === "Not Suitable");
  const statusText = STATUS_TEXT[r.status] || r.status;
  const top = r.top_lender ? rowFor(r, r.top_lender, r.program) : null;
  // missing: what the engine asked for, and the top program's checks it could not decide for lack of a detail
  const missing = [...(r.missing_fields || []).map(label),
                   ...(top ? top.checks.filter((c) => c.result === "unknown").map(checkText) : [])];
  // LOAN_CHECKLIST=on: the top lender's checklist "details to ask", phrased as what to ask the customer
  for (const ask of r.checklist?.asks || []) if (!missing.includes(ask)) missing.push(ask);
  // the business loans: what a figure still needs (e.g. "the machine's independent valuation")
  for (const m of r.business_figures?.missing || []) { const t = `To work out every figure: ${m}`; if (!missing.includes(t)) missing.push(t); }
  // BANK_COMPARE=on: the details the lenders' rules could not check, most decisive first
  for (const m of r.bank_comparison?.missing || []) if (!missing.includes(m)) missing.push(m);
  // QUESTION_TEMPLATES=on: required questions a partial case left unanswered (9PAISA Part 4 section 6)
  for (const m of r.case_gaps?.unanswered || []) { const t = `Not answered yet: ${m}`; if (!missing.includes(t)) missing.push(t); }
  const lenders = lenderRows(r, concerns);

  return (
    <section className="result md" aria-label="Recommendation">
      <p className="res-status"><span className={`res-dot ${badgeClass(r.status)}`} aria-hidden="true" />{statusText}</p>
      {r.decision && <DecisionCard card={r.decision} disabled={!onAsk} onAsk={onAsk} />}
      {r.lead && !r.decision && (
        <div className="dc-team">
          <p><b>Want the 9paisa team to help with this loan?</b></p>
          <LeadContact lead={r.lead} />
        </div>
      )}

      <h3 className="md-h">Case summary</h3>
      {r.top_lender ? (
        <p className="res-lead">
          <strong>{r.top_lender}</strong>{r.program && <> — {r.program}</>} is the best fit for this case
          {r.status === "Strong Match" ? "." : ", subject to the conditions below."}
        </p>
      ) : r.message && <p className="res-lead">{r.message}</p>}
      {r.top_lender && (r.decision
        ? r.rm_contacts?.lenders?.some((l) => l.bankers.length > 0) && (
          <Fold title="All suggested RMs for these lenders"><SuggestedRms c={r.rm_contacts} /></Fold>)
        : <SuggestedRms c={r.rm_contacts} />)}
      {r.summary && <p>{r.summary}</p>}
      {textOnly && (
        <blockquote>
          This lender was matched from its policy text only (it has no structured rules yet), so treat the criteria as
          indicative and confirm them with the RM.
        </blockquote>
      )}
      {r.profile?.length > 0 && (
        <Fold title={`Customer profile (${r.profile.length} details)`}>
          <Table head={["Detail", "Value"]} rows={r.profile.map((p) => [p.label, p.value])} />
        </Fold>
      )}

      <NextActionCard n={r.next_action} />

      <h3 className="md-h">Missing information</h3>
      {missing.length ? <ul>{missing.map((x, i) => <li key={i}>{x}</li>)}</ul>
        : <p>Nothing essential is missing for an initial lender discussion.</p>}

      {r.red_flags?.length > 0 && (
        <>
          <h3 className="md-h">Points to check before logging the file</h3>
          <ul className="red-flags">{r.red_flags.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </>
      )}

      <h3 className="md-h">Eligibility calculation</h3>
      <Eligibility r={r} />
      <BusinessFigures b={r.business_figures} />

      <h3 className="md-h">Suitable lenders</h3>
      <BankComparison b={r.bank_comparison} />
      {r.evidence_source === "web_general" ? (
        <>
          <blockquote>
            General guidance from public web results. No lender is recommended because none in the knowledge base covers
            this loan type.
          </blockquote>
          {r.web_summary && <p>{r.web_summary}</p>}
          <Section title="Typical criteria" items={r.general_criteria} />
        </>
      ) : lenders.length ? (
        <Table head={["Lender", "Status", "Why this lender", "Conditions to confirm"]} rows={lenders} />
      ) : (
        <>
          <p>No lender in the knowledge base fits this case yet.</p>
          {concerns.length > 0 && <ul>{concerns.map((x, i) => <li key={i}>{x}</li>)}</ul>}
        </>
      )}
      {r.not_suitable?.length > 0 ? (
        <Fold title={`Not suitable (${r.not_suitable.length}) and why`}>
          <Table head={["Lender", "Why not, from the loaded rules"]}
                 rows={r.not_suitable.map((n) => [<><strong>{n.lender}</strong>{n.program && <><br /><span className="muted">{n.program}</span></>}</>,
                   n.reasons.length ? n.reasons.join("; ") : "Did not meet the program's rules"])} />
        </Fold>
      ) : ruledOut.length > 0 && <p className="muted">Not suitable: {ruledOut.map((a) => `${a.lender} (${a.program})`).join(", ")}.</p>}
      <ScreeningView s={r.screening} isAdmin={isAdmin} />
      {r.next_steps?.length > 0 && (
        <>
          <p><strong>Next steps:</strong></p>
          <ul>{r.next_steps.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </>
      )}
      {r.top_lender && <Commercial c={r.commercial} />}

      <Documents d={r.documents} />
      {r.top_lender && !r.contacts_hidden && <Bankers r={r} />}
      <Sources r={r} isAdmin={isAdmin} />

      {(r.comparison?.length > 0 || r.trace?.length > 0) && (
        <div className="res-folds">
          {r.comparison?.length > 0 && (
            <Fold title={`Compare all ${r.comparison.length} program${r.comparison.length === 1 ? "" : "s"} checked`}>
              <ComparisonTable rows={r.comparison} />
            </Fold>
          )}
          {r.trace?.length > 0 && <Fold title="How I decided"><Trace steps={r.trace} /></Fold>}
        </div>
      )}
      <p className="disclaimer">Indicative only, not a sanction. The lender makes the final decision.</p>
    </section>
  );
}
