import { Fragment, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

// The 21-point loan checklist beside the chat (POST /api/checklist; worked out by code, never by the model).
// Rows say "met", "needs credit approval", "not met", "detail needed" or "no rule loaded": a checkpoint the lender
// has no loaded rule for is never shown as met.
const MARK = { met: "check", deviation: "alert", not_met: "x", needs_detail: "chat", rule_not_loaded: "more", info: "book" };
const SHORT = { met: "Met", deviation: "Approval", not_met: "Not met", needs_detail: "Detail", rule_not_loaded: "No rule",
                info: "Info", not_applicable: "N/A" };
const TOP = 5;

export function PanelTabs({ tab, onTab, checklistCount }) {
  const tabs = [["sheet", "Case sheet"], ["checklist", checklistCount ? `Checklist ${checklistCount}` : "Checklist"]];
  const onKey = (e) => {                  // arrow keys move between the two tabs (the WAI-ARIA tabs pattern)
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const i = tabs.findIndex(([id]) => id === tab);
    const next = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1
      : (i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length;
    onTab(tabs[next][0]);
    requestAnimationFrame(() => document.querySelector(`.panel-tabs [data-tab="${tabs[next][0]}"]`)?.focus());
  };
  return (
    <div className="panel-tabs" role="tablist" aria-label="Case panel" onKeyDown={onKey}>
      {tabs.map(([id, label]) => (
        <button key={id} role="tab" type="button" data-tab={id} aria-selected={tab === id} tabIndex={tab === id ? 0 : -1}
                className={tab === id ? "on" : ""} onClick={() => onTab(id)}>{label}</button>
      ))}
    </div>
  );
}

function Pairs({ title, data }) {
  const rows = Object.entries(data || {});
  if (!rows.length) return null;
  return (
    <div className="cl-pairs">
      <span>{title}</span>
      <dl>{rows.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}</dl>
    </div>
  );
}

function Row({ r, onAsk, disabled }) {
  const [open, setOpen] = useState(false);
  return (
    <li className={`cl-row ${r.result}`}>
      <button type="button" className="cl-row-head" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="cl-mark" aria-hidden="true"><Icon name={MARK[r.result] || "book"} size={13} /></span>
        <span className="cl-name">{r.id}. {r.name}</span>
        <span className="cl-tag">{SHORT[r.result] || r.label}</span>
      </button>
      {open && (
        <div className="cl-detail">
          {r.reason && <p>{r.reason}</p>}
          <Pairs title="Customer" data={r.customer} />
          <Pairs title="Lender rule" data={r.lender} />
          {r.result === "needs_detail" && r.ask && (
            <button type="button" className="link small" disabled={disabled} onClick={() => onAsk(r.ask)}>Ask in chat: {r.ask}</button>
          )}
        </div>
      )}
    </li>
  );
}

function LenderChecklist({ lender, onAsk, disabled }) {
  const [showMissing, setShowMissing] = useState(false);
  const rows = lender.checkpoints.filter((r) => r.result !== "not_applicable");
  const missing = rows.filter((r) => r.result === "rule_not_loaded");
  const shown = rows.filter((r) => r.result !== "rule_not_loaded" || showMissing);
  const groups = [];
  for (const r of shown) {
    if (groups.length && groups.at(-1).group === r.group) groups.at(-1).rows.push(r);
    else groups.push({ group: r.group, rows: [r] });
  }
  const s = lender.summary;
  return (
    <>
      <p className="cl-summary">
        <b>{s.met} of {s.applicable} met</b>
        {s.not_met > 0 && <span className="bad">{s.not_met} not met</span>}
        {s.deviation > 0 && <span className="warn">{s.deviation} need approval</span>}
        {s.needs_detail > 0 && <span className="info">{s.needs_detail} details needed</span>}
      </p>
      {groups.map(({ group, rows: rs }) => (
        <Fragment key={group + rs[0].id}>
          <h3 className="ledger-section">{group}</h3>
          <ul className="cl-list">{rs.map((r) => <Row key={r.id} r={r} onAsk={onAsk} disabled={disabled} />)}</ul>
        </Fragment>
      ))}
      {missing.length > 0 && (
        <button type="button" className="link small cl-missing" onClick={() => setShowMissing((v) => !v)}>
          {showMissing ? "Hide" : "Show"} {missing.length} checkpoint{missing.length === 1 ? "" : "s"} with no rule loaded for this lender
        </button>
      )}
    </>
  );
}

function Compare({ lenders }) {
  const ids = [];
  for (const l of lenders) for (const r of l.checkpoints) if (r.result !== "not_applicable" && !ids.some((x) => x.id === r.id)) ids.push(r);
  ids.sort((a, b) => a.id - b.id);
  const cell = (l, id) => l.checkpoints.find((r) => r.id === id);
  return (
    <div className="cl-compare" role="region" aria-label="Compare lenders" tabIndex={0}>
      <table>
        <thead><tr><th scope="col">Checkpoint</th>{lenders.map((l) => <th key={l.program_id} scope="col" title={l.program}>{l.lender}</th>)}</tr></thead>
        <tbody>
          {ids.map((r) => (
            <tr key={r.id}>
              <th scope="row">{r.id}. {r.name}</th>
              {lenders.map((l) => {
                const x = cell(l, r.id);
                return <td key={l.program_id} className={x?.result || ""} title={x?.reason || ""}>{x ? SHORT[x.result] : ""}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// The last lender picked, per chat (a per-browser convenience; the panel works without it)
const pickKey = (chatKey) => `um.checklist.lender.${chatKey}`;
function readPick(chatKey) {
  try { return (chatKey && localStorage.getItem(pickKey(chatKey))) || ""; } catch { return ""; }
}
function savePick(chatKey, id) {
  try { if (chatKey) localStorage.setItem(pickKey(chatKey), id); } catch { /* storage blocked */ }
}

// caseData: the chat's case sheet (the question flow); without a loan type there, the chat's typed loan case
// (loanCase: its context chip, refreshed when the case changes) is checked on the server by conversationId + id.
export default function ChecklistPanel({ caseData, loanCase, conversationId, chatKey, tabs, onClose, onAsk, disabled,
                                         onCounts }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [pick, setPickState] = useState(() => readPick(chatKey));
  const setPick = (id) => { setPickState(id); savePick(chatKey, id); };
  const [all, setAll] = useState(false);
  const [compare, setCompare] = useState(false);
  const closeRef = useRef(null);
  const typed = !caseData?.loan_type && loanCase?.id && !loanCase.paused && conversationId ? loanCase : null;
  const sig = JSON.stringify(typed ? [conversationId, typed] : caseData || {});
  const countsRef = useRef(onCounts);
  countsRef.current = onCounts;
  const hasCase = !!(caseData?.loan_type || typed);

  useEffect(() => {
    if (!hasCase) { setData(null); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      (typed ? api.caseChecklist(conversationId, typed.id) : api.loanChecklist(caseData))
        .then((d) => { if (!live) return; setData(d); setError(""); countsRef.current?.(d.lenders[0]?.summary || null); })
        .catch((e) => live && setError(e.message || "The checklist could not be loaded."));
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [sig]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {                       // below 1280px the panel covers the chat: Escape closes it
    if (!window.matchMedia("(max-width: 1279px)").matches) return undefined;
    closeRef.current?.focus({ preventScroll: true });
    const onKey = (e) => { if (e.key === "Escape" && !document.querySelector("dialog[open], .menu")) onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const lenders = data?.lenders || [];
  const listed = all ? lenders : lenders.slice(0, TOP);
  const lender = lenders.find((l) => l.program_id === pick) || lenders[0];

  return (
    <aside className="sheet wide" aria-label="Loan checklist">
      <div className="sheet-head">
        {tabs}
        <button ref={closeRef} className="icon-btn" aria-label="Close checklist" onClick={onClose}><Icon name="x" /></button>
      </div>
      <div className="ledger checklist">
        {!hasCase ? <p className="sheet-empty">Pick the loan type in the chat to start the checklist.</p> :
         error ? <p className="msg-error">{error}</p> :
         !data ? <p className="sheet-empty">Checking the case against lender rules…</p> :
         !data.loan_type ? <p className="sheet-empty">Tell me the loan type for this case to start the checklist.</p> : (
          <>
            {!data.ready && <p className="cl-note">Answer the remaining questions in the chat for a complete check. Results so far:</p>}
            {/* only once the questions are done: before that the chat asks these itself, and its box takes answers */}
            {data.ready && data.asks.length > 0 && (
              <section className="cl-asks" aria-label="Details to ask">
                <p className="case-check-title"><Icon name="chat" size={16} />Details to ask</p>
                <ul>
                  {data.asks.map((a) => (
                    <li key={a.id}>
                      <button type="button" className="link" disabled={disabled} onClick={() => onAsk(a.ask)}>{a.ask}</button>
                      <span>{a.id}. {a.name}, needed by {a.lenders.length} lender{a.lenders.length === 1 ? "" : "s"}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {lenders.length === 0 ? <p className="sheet-empty">No lender rules are loaded for {data.loan_type}.</p> : (
              <>
                <div className="cl-pick">
                  <label htmlFor="cl-lender">Lender</label>
                  <select id="cl-lender" value={lender.program_id} onChange={(e) => setPick(e.target.value)}>
                    {listed.map((l) => <option key={l.program_id} value={l.program_id}>{l.lender}: {l.status_label}</option>)}
                    {!listed.includes(lender) && <option value={lender.program_id}>{lender.lender}: {lender.status_label}</option>}
                  </select>
                  {lenders.length > TOP && (
                    <button type="button" className="link small" onClick={() => setAll((v) => !v)}>
                      {all ? `Top ${TOP} only` : `Show all ${lenders.length}`}</button>
                  )}
                  {lenders.length > 1 && (
                    <button type="button" className="link small" aria-pressed={compare} onClick={() => setCompare((v) => !v)}>
                      {compare ? "One lender" : "Compare lenders"}</button>
                  )}
                </div>
                {compare ? <Compare lenders={listed} /> :
                  <LenderChecklist key={lender.program_id} lender={lender} onAsk={onAsk} disabled={disabled} />}
              </>
            )}
            <p className="cl-note">{data.note}</p>
          </>
        )}
      </div>
    </aside>
  );
}
