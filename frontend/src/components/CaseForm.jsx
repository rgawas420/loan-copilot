import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { t as tr } from "../i18n.js";

// New Chat: "Fill the form" (QUESTION_TEMPLATES=on; CUSTOMER_TEMPLATES_PROMPT.md section 5). The whole template for
// the case: required questions open, optional ones folded under "More details", the answers already given filled in
// (from the chat, the description or an earlier draft). Saved through the chat's own checks, so the case, the case
// sheet and the chat stay one. Save draft keeps the form open; Review shows everything before saving and closing.

const SKIP = "Skip";
const show = (v) => (Array.isArray(v) ? v.join(", ") : v ?? "");

const DOC_TONE = { pending: "warn", verified: "ok", rejected: "off" };

// A document row's uploads: status (an upload is never "verified" until an admin says so), open, remove.
function DocFiles({ q, docs, onUpload, onRemove, busy }) {
  const input = useRef(null);
  return (
    <div className="cf-docs">
      {docs.map((d) => (
        <div key={d.id} className="cf-doc">
          <a href={api.caseDocUrl(d.id)} target="_blank" rel="noopener noreferrer" className="small">{d.name}</a>
          <span className={`tag ${DOC_TONE[d.status] || ""}`}>{tr(d.status_label)}</span>
          {d.status === "rejected" && d.rejection_reason && <span className="small err">{d.rejection_reason}</span>}
          {d.status !== "verified" && <button type="button" className="link small" disabled={busy} onClick={() => onRemove(d)}>{tr("Remove")}</button>}
        </div>
      ))}
      <input ref={input} type="file" hidden accept=".pdf,.jpg,.jpeg,.png,.doc,.docx,.xls,.xlsx,.csv"
             aria-label={`${tr("Upload")} ${q.label}`}
             onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onUpload(f); }} />
      <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => input.current?.click()}>
        {docs.length ? tr("Upload another") : tr("Upload")}</button>
    </div>
  );
}

function Field({ q, value, onChange, error, confirm, onConfirm, confirmed, highlighted, docs, onUpload, onRemove, docBusy }) {
  const id = `cf-${q.key}`;
  const empty = value === undefined || value === null || value === "";
  let input;
  if (q.kind === "multi" && q.options) {
    const vals = String(value || "").split(",").map((s) => s.trim()).filter(Boolean);
    input = (
      <div className="cf-ticks" role="group" aria-labelledby={`${id}-l`}>
        {q.options.map((o, i) => (
          <label key={o} className="check small"><input type="checkbox" checked={vals.includes(o)}
            onChange={(e) => onChange((e.target.checked ? [...vals, o] : vals.filter((x) => x !== o)).join(", "))} /> {q.option_labels?.[i] || o}</label>
        ))}
      </div>
    );
  } else if (q.options) {
    input = (
      <select id={id} aria-label={q.label} aria-required={q.required || undefined} value={empty ? "" : value}
              onChange={(e) => onChange(e.target.value)}>
        <option value="">{tr("Choose…")}</option>
        {q.options.map((o, i) => <option key={o} value={o}>{q.option_labels?.[i] || o}</option>)}
      </select>
    );
  } else {
    input = <input id={id} type="text" aria-label={q.label} aria-required={q.required || undefined}
      aria-invalid={error ? true : undefined} value={value ?? ""} placeholder={q.placeholder || ""} inputMode={
      ["money", "count", "percent", "age", "years", "year", "pin", "mobile", "cibil", "months_long"].includes(q.kind) ? "decimal" : undefined}
      onChange={(e) => onChange(e.target.value)} />;
  }
  return (
    <div className={`cf-field${error ? " bad" : ""}${highlighted ? " read" : ""}${q.skipped && empty ? " skipped" : ""}`}>
      <label id={`${id}-l`} htmlFor={id}>{q.label}{q.required && <span className="req-dot" aria-label={tr("required")}>*</span>}
        {q.needed_for_lenders && <span className="tag info">{tr("needed to match lenders")}</span>}
        {highlighted && <span className="tag warn">{tr("read from your description: check it")}</span>}</label>
      {q.help && <span className="small muted">{q.help}</span>}
      <div className="cf-input">
        {input}
        {!q.required && (
          <button type="button" className="link small" onClick={() => onChange(SKIP)}>{q.skipped && empty ? tr("Skipped") : tr("Skip")}</button>
        )}
      </div>
      {q.doc && docs && <DocFiles q={q} docs={docs} onUpload={onUpload} onRemove={onRemove} busy={docBusy} />}
      {error && <span className="err small" role="alert">{error}</span>}
      {confirm && (
        <label className="check small cf-confirm"><input type="checkbox" checked={confirmed} onChange={(e) => onConfirm(e.target.checked)} />
          {confirm} {tr("Tick if it is correct, then save again.")}</label>
      )}
    </div>
  );
}

export default function CaseForm({ caseData, highlight = [], onSaved, onClose }) {
  const [form, setForm] = useState(null);
  const [kase, setKase] = useState(caseData);
  const [edits, setEdits] = useState({});
  const [errors, setErrors] = useState({});
  const [confirms, setConfirms] = useState({});
  const [confirmed, setConfirmed] = useState([]);
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [docs, setDocs] = useState([]);              // this case's uploads (stage 6)
  const [docBusy, setDocBusy] = useState(false);
  const body = useRef(null);
  const ref = form?.case_ref;
  useEffect(() => {
    api.caseForm(caseData).then((r) => { setForm(r.form); setKase(r.case); }).catch((e) => setErr(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (ref) api.caseDocs(ref).then((r) => setDocs(r.documents)).catch(() => {}); }, [ref]);
  async function upload(q, file) {
    setDocBusy(true); setErr("");
    try {
      const d = await api.caseDocUpload(ref, q.key, file);
      setDocs((x) => [...x, d]);
      if (valueOf(q) !== "Available") setEdits((e) => ({ ...e, [q.key]: "Available" }));   // uploaded: it is available
    } catch (e) { setErr(e.message); } finally { setDocBusy(false); }
  }
  async function removeDoc(d) {
    setDocBusy(true); setErr("");
    try { await api.caseDocRemove(d.id); setDocs((x) => x.filter((y) => y.id !== d.id)); }
    catch (e) { setErr(e.message); } finally { setDocBusy(false); }
  }
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  const hl = useMemo(() => new Set(highlight), [highlight]);
  const valueOf = (q) => (q.key in edits ? edits[q.key] : q.value ?? "");
  const changed = Object.keys(edits).length;

  async function save(close) {
    setBusy(true); setErr(""); setMsg("");
    try {
      const r = await api.caseFormSave(kase, edits, confirmed);
      setKase(r.case); setForm(r.form);
      const keep = Object.fromEntries(Object.entries(edits).filter(([k]) => r.errors[k] || r.confirm[k]));
      setEdits(keep); setErrors(r.errors); setConfirms(r.confirm); setConfirmed([]);
      if (r.saved.length) onSaved(r, r.saved);
      const left = Object.keys(r.errors).length + Object.keys(r.confirm).length;
      if (left) { setReview(false); setMsg(`${r.saved.length} saved. ${left} to check (marked below).`); }
      else if (close) onClose();
      else setMsg(r.saved.length ? `${r.saved.length} saved. The draft stays with this chat.` : "Nothing changed.");
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  const jump = (key) => {
    setReview(false);
    setTimeout(() => {
      const el = document.getElementById(`cf-${key}`);
      el?.closest("details")?.setAttribute("open", "");
      el?.scrollIntoView({ block: "center" }); el?.focus();
    }, 0);
  };

  return (
    <>
      <div className="scrim fb-scrim" onClick={onClose} />
      <aside className="fb-drawer cf-drawer" role="dialog" aria-modal="true" aria-label={tr("Customer details form")}>
        <div className="fb-drawer-head">
          <h3>{form?.template?.title || tr("Customer details")}</h3>
          {form && <span className="tag">{form.answered} / {form.total}</span>}
          <button className="icon-btn fb-close" aria-label={tr("Close")} onClick={onClose}>✕</button>
        </div>
        {err && <p className="err" role="alert">{err}</p>}
        {!form ? <p className="empty">{tr("Loading…")}</p> : (
          <div className="fb-drawer-body" ref={body}>
            <div className={`cf-status ${form.ready ? "ok" : ""}`}>
              {form.ready ? <span>{tr("Lenders can be matched. Answer more to sharpen the match, or close and select Find suitable banks.")}</span> : (
                <span>{tr("Needed to match lenders:")} {form.missing_for_lenders.map((m, i) => (
                  <span key={m.key}>{i ? ", " : ""}<button type="button" className="link" onClick={() => jump(m.key)}>{m.label}</button></span>))}</span>
              )}
              {form.missing_required.length > 0 && <span className="small muted"> · {form.missing_required.length} {tr("required questions unanswered")}</span>}
            </div>
            {review ? (
              <div className="cf-review">
                {form.sections.map((s) => {
                  const rows = s.questions.filter((q) => show(valueOf(q)) !== "");
                  return rows.length ? (
                    <section key={s.title}><h4>{s.title}</h4>
                      <dl>{rows.map((q) => (
                        <div key={q.key} className="cf-row"><dt>{q.label}</dt>
                          <dd>{show(valueOf(q))}{q.key in edits && <span className="tag warn">{tr("changed")}</span>}
                            <button type="button" className="link small" onClick={() => jump(q.key)}>{tr("Edit")}</button></dd></div>))}</dl>
                    </section>) : null;
                })}
              </div>
            ) : form.sections.map((s) => {
              const req = s.questions.filter((q) => q.required), opt = s.questions.filter((q) => !q.required);
              const field = (q) => (
                <Field key={q.key} q={q} value={valueOf(q)} error={errors[q.key]} confirm={confirms[q.key]} highlighted={hl.has(q.key)}
                       docs={ref ? docs.filter((d) => d.doc_key === q.key) : null} docBusy={docBusy}
                       onUpload={(f) => upload(q, f)} onRemove={removeDoc}
                       confirmed={confirmed.includes(q.key)}
                       onConfirm={(on) => setConfirmed((c) => (on ? [...c, q.key] : c.filter((k) => k !== q.key)))}
                       onChange={(v) => setEdits((e) => ({ ...e, [q.key]: v }))} />);
              const optOpen = opt.some((q) => hl.has(q.key) || errors[q.key] || confirms[q.key]);
              return (
                <section key={s.title} className="cf-section">
                  <h4>{s.title}</h4>
                  {req.map(field)}
                  {opt.length > 0 && (
                    <details open={optOpen || undefined}><summary className="small">{tr("More details")} ({opt.length})</summary>{opt.map(field)}</details>
                  )}
                </section>
              );
            })}
            {msg && <p className="small">{msg}</p>}
          </div>
        )}
        {form && (
          <div className="cf-actions">
            {review ? (
              <>
                <button className="btn btn-ghost btn-sm" onClick={() => setReview(false)}>{tr("Back to the form")}</button>
                <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => save(true)}>{tr("Save and close")}</button>
              </>
            ) : (
              <>
                <button className="btn btn-ghost btn-sm" disabled={busy || !changed} onClick={() => save(false)}>{tr("Save draft")}</button>
                <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => setReview(true)}>{tr("Review")}{changed ? ` (${changed})` : ""}</button>
              </>
            )}
          </div>
        )}
      </aside>
    </>
  );
}
