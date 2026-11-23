import { Fragment, useEffect, useRef } from "react";
import Icon from "./Icon.jsx";

// The car-loan intake's completeness check (app/rag/car_intake.py check()): ready, not complete, or in progress.
function CaseCheck({ check }) {
  const list = (title, items) => items?.length > 0 && (
    <><dt>{title}</dt><dd><ul>{items.map((x) => <li key={x}>{x}</li>)}</ul></dd></>
  );
  return (
    <section className={`case-check ${check.status}`} aria-label="Case check">
      <p className="case-check-title">
        <Icon name={check.status === "ready" ? "check" : "alert"} size={16} />{check.title}
        {check.status === "in_progress" && <span>{check.to_ask} to answer</span>}
      </p>
      <dl>
        {list("Missing answers", check.skipped)}
        {check.conflict !== null && list("Conflict with documents", [check.conflict || "Reported"])}
        {list("Documents to follow", check.pending_documents)}
        {(check.skipped.length > 0 || check.pending_documents.length > 0) && (check.owner || check.due) &&
          list("Provided by", [`${check.owner || "Not recorded"}, by ${check.due || "no date"}`])}
        {list("Points to review", check.exceptions)}
      </dl>
    </section>
  );
}

// Consecutive answers of one flowchart section (car intake) go under one heading; other cases have no sections.
function sections(items) {
  const out = [];
  for (const it of items) {
    if (out.length && out.at(-1).section === (it.section || null)) out.at(-1).rows.push(it);
    else out.push({ section: it.section || null, rows: [it] });
  }
  return out;
}

// The answers so far, as a side panel. "Change" asks that question again in the chat.
export default function CaseSheet({ items, answered, total, check, onChange, onClose, disabled, tabs }) {
  const pct = Math.round((answered / Math.max(total, 1)) * 100);
  const closeRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  useEffect(() => {                       // below 1280px the sheet covers the chat: focus it, Escape closes it
    if (!window.matchMedia("(max-width: 1279px)").matches) return undefined;
    const opener = document.activeElement;
    closeRef.current?.focus({ preventScroll: true });
    const onKey = (e) => { if (e.key === "Escape" && !document.querySelector("dialog[open], .menu")) onCloseRef.current(); };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); if (opener?.isConnected) opener.focus({ preventScroll: true }); };
  }, []);
  return (
    <aside className="sheet" aria-label="Case sheet">
      <div className="sheet-head">
        {tabs || <h2>Case sheet</h2>}
        <button ref={closeRef} className="icon-btn" aria-label="Close case sheet" onClick={onClose}><Icon name="x" /></button>
      </div>
      <div className="sheet-progress">
        <div className="bar" role="progressbar" aria-label="Questions answered" aria-valuemin={0} aria-valuemax={100}
             aria-valuenow={pct}><i style={{ width: `${pct}%` }} /></div>
        <span>{answered} of {total} answered</span>
      </div>
      {items.length === 0 ? <p className="sheet-empty">Answers appear here as you go.</p> : (
        <div className="ledger">
          {check && <CaseCheck check={check} />}
          {sections(items).map(({ section, rows }) => (
            <Fragment key={section || rows[0].key}>
              {section && <h3 className="ledger-section">{section}</h3>}
              <dl>
                {rows.map((it) => (
                  <div key={it.key} className={it.skipped ? "row skipped" : "row"}>
                    <dt>{it.label}</dt>
                    <dd>
                      <span>{it.value}</span>
                      <button type="button" className="link small" disabled={disabled} aria-label={`Change ${it.label}`}
                              onClick={() => onChange(it.key)}>Change</button>
                    </dd>
                  </div>
                ))}
              </dl>
            </Fragment>
          ))}
        </div>
      )}
    </aside>
  );
}
