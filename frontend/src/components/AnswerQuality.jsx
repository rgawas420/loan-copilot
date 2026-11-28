import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Markdown from "./Markdown.jsx";
import { BarChart } from "./Usage.jsx";

// Admin: Answer quality. Every New Chat and Document Chat answer (redacted) once monitoring is switched on, with
// its signals, trends, unanswered questions, a review workflow, and the way from a wrong answer to a fix: a golden
// test, a knowledge-base task or a policy-gap task. Settings hold the partner notice (approved before monitoring
// can start), retention, Document Chat logging and the optional AI-graded spot checks.

const SECTIONS = [["overview", "Overview"], ["answers", "Answers"], ["unanswered", "Unanswered"], ["top", "Top questions"],
                  ["tasks", "Tasks"], ["settings", "Settings"]];
const SIGNALS = { not_found: ["Not found", "warn"], flagged: ["Unchecked figures", "warn"], error: ["Error", "bad"],
                  thumbs_down: ["Thumbs down", "bad"], support: ["Support raised", "info"], low_confidence: ["Low confidence", "warn"],
                  regenerated: ["Regenerated", ""], judge_fail: ["Spot check failed", "bad"] };
const REVIEW_TONE = { unreviewed: "", correct: "ok", incorrect: "bad", incomplete: "warn", misleading: "bad", irrelevant: "warn" };
const SOURCE = { chat: "New Chat", doc: "Document Chat" };
const KIND = { answer: "Answer", result: "Recommendation", error: "Error" };
// the answer's language (MULTILINGUAL, app/rag/language.py codes) and why that language was used
export const LANGUAGE = { en: "English", hi: "Hindi (Devanagari)", "hi-latn": "Hindi (English letters)",
                          mr: "Marathi (Devanagari)", "mr-latn": "Marathi (English letters)" };
const LANGUAGE_SOURCE = { message: "the partner wrote in it", conversation: "the chat's language (a short reply)",
                          asked: "the partner asked for it", preference: "the partner's account setting",
                          default: "nothing to go on: English" };
const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
const pct = (x) => `${(x ?? 0).toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;

function Signals({ list }) {
  if (!list?.length) return <span className="muted small">—</span>;
  return <span className="aq-tags">{list.map((s) => <span key={s} className={`tag ${SIGNALS[s]?.[1] || ""}`}>{SIGNALS[s]?.[0] || s}</span>)}</span>;
}

function OffNotice({ onSettings }) {
  return (
    <p className="aq-off" role="status">Monitoring is off. Nothing is recorded until it is switched on.{" "}
      <button className="link" onClick={onSettings}>Open settings</button></p>
  );
}

// ------------------------------------------------------------------ overview
function Breakdown({ title, rows }) {
  if (!rows?.length) return null;
  return (
    <div className="panel aq-break">
      <h3>{title}</h3>
      <div className="table-wrap"><table className="table">
        <thead><tr><th>{title}</th><th>Answers</th><th>Not found</th><th>Unchecked</th><th>Errors</th><th>👎</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.name || "(none)"}><td>{SOURCE[r.name] || KIND[r.name] || LANGUAGE[r.name] || r.name || <span className="muted">not stated</span>}</td>
            <td>{r.answers}</td><td>{r.not_found ?? 0}</td><td>{r.flagged ?? 0}</td><td>{r.errors ?? 0}</td><td>{r.thumbs_down ?? 0}</td></tr>
        ))}</tbody>
      </table></div>
    </div>
  );
}

function Overview({ active, onSettings }) {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.qualityOverview(days).then(setData).catch((e) => setError(e.message)); }, [days]);
  if (error) return <p className="err" role="alert">{error}</p>;
  if (!data) return <p className="empty">Loading…</p>;
  const t = data.totals, r = data.rates;
  return (
    <>
      {!active && <OffNotice onSettings={onSettings} />}
      <div className="filters">
        <select value={days} aria-label="Period" onChange={(e) => setDays(Number(e.target.value))}>
          {[7, 30, 90, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}
        </select>
        <span className="muted small">Counts are kept after answers are deleted at the end of the retention period.</span>
      </div>
      <div className="stats">
        <div className="stat"><span>Answers</span><b>{t.answers}</b></div>
        <div className="stat"><span>Not found</span><b>{pct(r.not_found)}</b></div>
        <div className="stat"><span>Unchecked figures</span><b>{pct(r.flagged)}</b></div>
        <div className="stat"><span>Errors</span><b>{pct(r.errors)}</b></div>
        <div className="stat"><span>Thumbs down</span><b>{pct(r.thumbs_down)}</b></div>
        <div className="stat"><span>Support raised</span><b>{t.support}</b></div>
        <div className="stat"><span>Regenerated</span><b>{pct(r.regenerated)}</b></div>
        <div className="stat"><span>Open tasks</span><b>{data.open_tasks}</b></div>
      </div>
      <section className="panel">
        <h2>Answers per day</h2>
        <BarChart unit="answers" data={data.daily.map((d) => ({ key: d.day, label: d.day.slice(5), value: d.answers,
          detail: `${d.not_found} not found · ${d.errors} errors · ${d.thumbs_down} 👎` }))} />
      </section>
      <div className="aq-grid">
        <Breakdown title="Source" rows={data.by.source} />
        <Breakdown title="Type" rows={data.by.kind} />
        <Breakdown title="Loan type" rows={data.by.loan_type} />
        <Breakdown title="Lender asked about" rows={data.by.lender} />
        <Breakdown title="AI key" rows={data.by.provider?.map((x) => ({ ...x, name: x.name === "user_key" ? "Partner's own key" : "App (plan)" }))} />
        <Breakdown title="Question language" rows={data.by.language} />
        <Breakdown title="Answer language" rows={data.by.answer_language} />
      </div>
    </>
  );
}

// ------------------------------------------------------------------ answer list and detail
const EMPTY = { q: "", source: "", kind: "", signal: "", review_status: "", answer_language: "", loan_type: "", lender: "",
                date_from: "", date_to: "" };
const PAGE = 50;

function Detail({ id, labels, onChanged, onClose }) {
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [status, setStatus] = useState("unreviewed");
  const [note, setNote] = useState("");
  const [corrected, setCorrected] = useState("");
  const [expected, setExpected] = useState({ expected_answer: "", expected_document: "" });
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.qualityAnswer(id).then((x) => {
    setD(x); setStatus(x.review_status); setNote(x.review_note || ""); setCorrected(x.corrected_answer || "");
  }).catch((e) => setError(e.message)), [id]);
  useEffect(() => { setD(null); setMsg(""); load(); }, [load]);

  async function run(fn, done) {
    setBusy(true); setError(""); setMsg("");
    try { await fn(); setMsg(done); await load(); onChanged(); } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  if (error && !d) return <section className="panel"><p className="err">{error}</p></section>;
  if (!d) return <section className="panel"><p className="empty">Loading…</p></section>;
  const wrong = ["incorrect", "incomplete", "misleading"].includes(status);
  const task = (kind) => api.qualityCreateTask({ kind, answer_id: d.id, title: `${kind === "kb" ? "Fix KB" : "Policy gap"}: ${d.question.slice(0, 150)}`,
    detail: [note, corrected && `Correct answer: ${corrected}`].filter(Boolean).join("\n"),
    lender: (d.lenders || "").split(", ")[0] || "", loan_type: d.loan_type || "" });
  return (
    <section className="panel aq-detail" aria-label={`Answer ${d.id}`}>
      <div className="panel-head">
        <h2>Answer #{d.id}</h2>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
      </div>
      <p className="small muted">{when(d.ts)} · {d.user_name || "Deleted user"}{d.user_email ? ` (${d.user_email})` : ""} · {SOURCE[d.source]}
        · {KIND[d.kind]}{d.loan_type ? ` · ${d.loan_type}` : ""}{d.lenders ? ` · ${d.lenders}` : ""}
        {d.provider === "user_key" ? " · partner's own AI key" : ""}{d.latency_ms ? ` · ${(d.latency_ms / 1000).toFixed(1)} s` : ""}
        {d.report_pattern ? ` · report blueprint ${d.report_pattern}` : ""}
        {d.via === "voice" ? " · asked by voice (the answer was read aloud)" : ""}</p>
      <Signals list={d.signals} />
      {(d.answer_language && d.answer_language !== "en") || (d.language && d.language !== "en") ? (
        <p className="small aq-lang">Answered in <b>{LANGUAGE[d.answer_language] || d.answer_language || "English"}</b>
          {LANGUAGE_SOURCE[d.language_source] ? ` (${LANGUAGE_SOURCE[d.language_source]})` : ""}
          {d.language && d.language !== d.answer_language ? ` · question written in ${LANGUAGE[d.language] || d.language}` : ""}</p>
      ) : null}
      <h3>Question</h3>
      <p className="aq-q">{d.question}</p>
      {d.working_text && d.working_text !== d.question && (
        <>
          <h3>English the app worked from</h3>
          <p className="aq-q aq-english" lang="en">{d.working_text}</p>
          <p className="hint">The app's translation of the question, used for search, routing and the rules. Check it when
            a non-English answer is wrong: a mistranslated figure or name shows here.</p>
        </>
      )}
      <h3>Answer</h3>
      <div className="aq-answer">{d.answer ? <Markdown text={d.answer} /> : <span className="muted">(no answer text)</span>}</div>
      {d.unsupported && <p className="small">Unchecked figures: {d.unsupported}</p>}
      {d.error_state && <p className="small">Error: {d.error_state}</p>}
      {d.sources.length > 0 && (
        <details><summary className="small">Sources ({d.sources.length})</summary>
          <ul className="small">{d.sources.map((s, i) => <li key={i}>{s.ref ? `[${s.ref}] ` : ""}{s.file}{s.label ? ` · ${s.label}` : ""}
            {s.excerpt && <span className="block muted">{s.excerpt}</span>}</li>)}</ul>
        </details>
      )}
      <p className="small muted">
        {d.rating ? `Partner rated it ${d.rating === "down" ? "👎" : "👍"}${d.rating_reason ? ` (${d.rating_reason})` : ""}. ` : ""}
        {d.support_id ? `Support conversation SUP-${String(d.support_id).padStart(6, "0")} (Support tab). ` : ""}
        {d.trace_id ? `Trace ${d.trace_id} (RAG quality › Question log). ` : ""}
        {d.judge_verdict ? `Spot check: ${d.judge_verdict}. ` : ""}
      </p>

      <h3>Review</h3>
      <div className="form-grid">
        <label>Verdict
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            {Object.entries(labels.review).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></label>
        <label>Note
          <input value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder="What is wrong, and why" /></label>
      </div>
      {wrong && (
        <label className="aq-field">Correct answer
          <textarea rows={3} value={corrected} maxLength={8000} onChange={(e) => setCorrected(e.target.value)}
                    placeholder="What the answer should have said (used for a golden test)" /></label>
      )}
      <div className="row-gap">
        <button className="btn btn-primary btn-sm" disabled={busy}
                onClick={() => run(() => api.qualityReview([d.id], status, note, corrected || null), "Review saved.")}>Save review</button>
        {d.reviewer && <span className="muted small">Last reviewed by {d.reviewer}, {when(d.reviewed_at)}</span>}
      </div>
      {wrong && (
        <div className="aq-fix">
          <h3>Fix it</h3>
          <div className="form-grid">
            <label>Value the answer must contain (optional)
              <input value={expected.expected_answer} onChange={(e) => setExpected((x) => ({ ...x, expected_answer: e.target.value }))} /></label>
            <label>Document it is in (optional)
              <input value={expected.expected_document} onChange={(e) => setExpected((x) => ({ ...x, expected_document: e.target.value }))} /></label>
          </div>
          <div className="row-gap">
            <button className="btn btn-ghost btn-sm" disabled={busy || !corrected.trim()}
                    title={corrected.trim() ? "" : "Write the correct answer first"}
                    onClick={() => run(async () => { await api.qualityReview([d.id], status, note, corrected); await api.qualityGolden(d.id, { reference_answer: corrected, ...expected }); },
                                       "Added as a golden test (RAG quality › Golden tests).")}>Add as golden test</button>
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => run(() => task("kb"), "Knowledge-base task created.")}>Create KB task</button>
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => run(() => task("policy"), "Policy-gap task created.")}>Mark as policy gap</button>
          </div>
        </div>
      )}
      {d.tasks.length > 0 && <p className="small muted">Tasks: {d.tasks.map((t) => `#${t.id} ${t.status}`).join(", ")}</p>}
      {msg && <p className="ok-note" role="status">{msg}</p>}
      {error && <p className="err" role="alert">{error}</p>}
    </section>
  );
}

function Answers({ labels, active, onSettings, preset }) {
  const [f, setF] = useState({ ...EMPTY, ...preset });
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState(null);
  const [bulk, setBulk] = useState("correct");
  const load = useCallback(() => api.qualityAnswers({ ...f, offset, limit: PAGE }).then((r) => { setData(r); setError(""); })
    .catch((e) => setError(e.message)), [f, offset]);
  useEffect(() => { const t = setTimeout(load, f.q || f.lender ? 300 : 0); return () => clearTimeout(t); }, [load, f.q, f.lender]);
  const set = (k) => (e) => { setOffset(0); setSel([]); setF((x) => ({ ...x, [k]: e.target.value })); };
  const toggle = (id) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <>
      {!active && <OffNotice onSettings={onSettings} />}
      <div className="filters">
        <input type="search" className="search" placeholder="Search questions and answers" aria-label="Search" value={f.q} onChange={set("q")} />
        <select value={f.source} aria-label="Source" onChange={set("source")}><option value="">Any source</option>
          {Object.entries(SOURCE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select value={f.kind} aria-label="Type" onChange={set("kind")}><option value="">Any type</option>
          {Object.entries(KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select value={f.signal} aria-label="Signal" onChange={set("signal")}><option value="">Any signal</option>
          {Object.entries(SIGNALS).map(([k, [v]]) => <option key={k} value={k}>{v}</option>)}</select>
        <select value={f.review_status} aria-label="Review" onChange={set("review_status")}><option value="">Any review</option>
          {Object.entries(labels.review).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select value={f.answer_language} aria-label="Answer language" onChange={set("answer_language")}><option value="">Any language</option>
          {Object.entries(LANGUAGE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <input className="search aq-small" placeholder="Lender" aria-label="Lender" value={f.lender} onChange={set("lender")} />
        <label className="small muted">From <input type="date" value={f.date_from} onChange={set("date_from")} /></label>
        <label className="small muted">To <input type="date" value={f.date_to} onChange={set("date_to")} /></label>
        <a className="btn btn-ghost btn-sm" href={api.qualityExportUrl(f)} download>Export CSV</a>
      </div>
      {sel.length > 0 && (
        <div className="row-gap aq-bulk">
          <span className="small">{sel.length} selected</span>
          <select value={bulk} aria-label="Mark selected as" onChange={(e) => setBulk(e.target.value)}>
            {Object.entries(labels.review).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          <button className="btn btn-ghost btn-sm" onClick={() => api.qualityReview(sel, bulk).then(() => { setSel([]); load(); })
            .catch((e) => setError(e.message))}>Mark selected</button>
        </div>
      )}
      {error && <p className="err" role="alert">{error}</p>}
      {!data ? <p className="empty">Loading…</p> : !data.items.length ? <p className="empty">No answers match.</p> : (
        <div className="table-wrap"><table className="table aq-table">
          <thead><tr><th><span className="sr-only">Select</span></th><th>When</th><th>Partner</th><th>Source</th><th>Question</th>
            <th>Signals</th><th>Review</th></tr></thead>
          <tbody>{data.items.map((r) => (
            <tr key={r.id} className={`aq-row${open === r.id ? " on" : ""}`} onClick={() => setOpen(r.id)}>
              <td onClick={(e) => e.stopPropagation()}>
                <input type="checkbox" aria-label={`Select answer ${r.id}`} checked={sel.includes(r.id)} onChange={() => toggle(r.id)} /></td>
              <td className="nowrap small">{when(r.ts)}</td>
              <td className="small">{r.user_name || <span className="muted">Deleted user</span>}</td>
              <td className="small nowrap">{SOURCE[r.source]}{r.kind !== "answer" ? ` · ${KIND[r.kind]}` : ""}</td>
              <td><button className="link aq-qlink" title="Open the full question and answer"
                          onClick={(e) => { e.stopPropagation(); setOpen(r.id); }}>{r.question || "(no question)"}</button>
                {r.answer_language && r.answer_language !== "en" && (
                  <span className="tag info" title={`Answered in ${LANGUAGE[r.answer_language] || r.answer_language}`}>
                    {r.answer_language.startsWith("hi") ? "HI" : "MR"}{r.answer_language.endsWith("-latn") ? " (Latin)" : ""}</span>)}</td>
              <td><Signals list={r.signals} /></td>
              <td><span className={`tag ${REVIEW_TONE[r.review_status]}`}>{labels.review[r.review_status]}</span></td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {data && data.total > PAGE && (
        <div className="row-gap">
          <button className="btn btn-ghost btn-sm" disabled={offset === 0} onClick={() => setOffset((o) => o - PAGE)}>Newer</button>
          <span className="muted small">{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
          <button className="btn btn-ghost btn-sm" disabled={offset + PAGE >= data.total} onClick={() => setOffset((o) => o + PAGE)}>Older</button>
        </div>
      )}
      {open && (() => {
        const ids = data?.items.map((r) => r.id) || [];
        const i = ids.indexOf(open);
        return (
          <Drawer onClose={() => setOpen(null)} label={`Answer ${open}`}
                  onPrev={i > 0 ? () => setOpen(ids[i - 1]) : null} onNext={i >= 0 && i < ids.length - 1 ? () => setOpen(ids[i + 1]) : null}>
            <Detail key={open} id={open} labels={labels} onChanged={load} onClose={() => setOpen(null)} />
          </Drawer>
        );
      })()}
    </>
  );
}

/** A panel from the right over the list (full screen on a phone): Escape or the backdrop closes it; ‹ › step
 *  through the answers in the list. */
function Drawer({ children, onClose, onPrev, onNext, label }) {
  const ref = useRef(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {                        // once per opening: focus moves in, and back to where it was on close
    const prev = document.activeElement;
    ref.current?.focus();
    const onKey = (e) => { if (e.key === "Escape") close.current(); };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); prev?.focus?.({ preventScroll: true }); };
  }, []);
  return (
    <>
      <div className="aq-scrim" onClick={onClose} aria-hidden="true" />
      <aside className="aq-drawer" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} ref={ref}>
        <div className="aq-drawer-nav">
          <button className="btn btn-ghost btn-sm" disabled={!onPrev} onClick={onPrev}>‹ Newer</button>
          <button className="btn btn-ghost btn-sm" disabled={!onNext} onClick={onNext}>Older ›</button>
        </div>
        {children}
      </aside>
    </>
  );
}

// ------------------------------------------------------------------ grouped questions
function Groups({ kind, onShow }) {
  const [days, setDays] = useState(30);
  const [showFixed, setShowFixed] = useState(false);
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [fixing, setFixing] = useState(null);
  const [note, setNote] = useState("");
  const [path, setPath] = useState("");
  const load = useCallback(() => api.qualityGroups(kind, days, showFixed).then((r) => setRows(r.groups)).catch((e) => setError(e.message)),
    [kind, days, showFixed]);
  useEffect(() => { load(); }, [load]);
  async function fix(g, fixed) {
    try { await api.qualityMarkFixed(g.group_key, note, path, fixed); setFixing(null); setNote(""); setPath(""); load(); }
    catch (e) { setError(e.message); }
  }
  return (
    <>
      <p className="hint">{kind === "unanswered"
        ? "Questions that got “not found” or an error, grouped when they differ only in wording details or figures. Mark a group fixed once the knowledge base or policy is updated; it comes back if it is asked and missed again."
        : "The questions partners ask most often."}</p>
      <div className="filters">
        <select value={days} aria-label="Period" onChange={(e) => setDays(Number(e.target.value))}>
          {[7, 30, 90].map((d) => <option key={d} value={d}>Last {d} days</option>)}</select>
        {kind === "unanswered" && <label className="check-inline small"><input type="checkbox" checked={showFixed}
          onChange={(e) => setShowFixed(e.target.checked)} />Show fixed</label>}
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {!rows ? <p className="empty">Loading…</p> : !rows.length ? <p className="empty">{kind === "unanswered" ? "No unanswered questions." : "No questions yet."}</p> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Question (example)</th><th>Asked</th><th>Partners</th><th>Last</th><th>Loan type / lender</th><th></th></tr></thead>
          <tbody>{rows.map((g) => (
            <tr key={g.group_key}>
              <td>{g.example}{g.fixed && <span className="tag ok">Fixed{g.fixed_note ? `: ${g.fixed_note}` : ""}</span>}
                {kind === "top" && (g.not_found > 0 || g.errors > 0) && <span className="tag warn">{g.not_found + g.errors} missed</span>}
                {fixing === g.group_key && (
                  <div className="row-gap aq-fixrow">
                    <input placeholder="What was fixed" value={note} onChange={(e) => setNote(e.target.value)} />
                    <input placeholder="KB document (optional)" value={path} onChange={(e) => setPath(e.target.value)} />
                    <button className="btn btn-primary btn-sm" onClick={() => fix(g, true)}>Mark fixed</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setFixing(null)}>Cancel</button>
                  </div>)}
              </td>
              <td>{g.asked}</td><td>{g.partners}</td><td className="nowrap small">{when(g.last_seen)}</td>
              <td className="small">{[g.loan_type, g.lenders].filter(Boolean).join(" · ") || "—"}</td>
              <td className="actions">
                <button className="link small" onClick={() => onShow(g.example.split(" ").slice(0, 6).join(" "))}>Answers</button>
                {kind === "unanswered" && (g.fixed
                  ? <button className="link small" onClick={() => fix(g, false)}>Reopen</button>
                  : <button className="link small" onClick={() => setFixing(g.group_key)}>Mark fixed</button>)}
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </>
  );
}

// ------------------------------------------------------------------ tasks
function Tasks({ labels }) {
  const [status, setStatus] = useState("open");
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ kind: "kb", title: "", detail: "", lender: "", kb_path: "" });
  const load = useCallback(() => api.qualityTasks(status).then((r) => setRows(r.tasks)).catch((e) => setError(e.message)), [status]);
  useEffect(() => { load(); }, [load]);
  const set = (k) => (e) => setForm((x) => ({ ...x, [k]: e.target.value }));
  return (
    <>
      <p className="hint">Fixes found while reviewing answers: knowledge-base documents to correct or add, and lender policy rules
        that are missing. Close a task when the change is made (and approved in the knowledge base).</p>
      <section className="panel">
        <h3>New task</h3>
        <div className="form-grid">
          <label>Type<select value={form.kind} onChange={set("kind")}>
            {Object.entries(labels.tasks).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <label>Title<input value={form.title} maxLength={200} onChange={set("title")} /></label>
          <label>Lender<input value={form.lender} maxLength={80} onChange={set("lender")} /></label>
          <label>KB document<input value={form.kb_path} maxLength={500} onChange={set("kb_path")} /></label>
        </div>
        <label className="aq-field">Detail<textarea rows={2} value={form.detail} maxLength={4000} onChange={set("detail")} /></label>
        <button className="btn btn-ghost btn-sm" disabled={!form.title.trim()} onClick={() => api.qualityCreateTask(form)
          .then(() => { setForm({ kind: form.kind, title: "", detail: "", lender: "", kb_path: "" }); load(); }).catch((e) => setError(e.message))}>Add task</button>
      </section>
      <div className="filters">
        <select value={status} aria-label="Status" onChange={(e) => setStatus(e.target.value)}>
          <option value="open">Open</option><option value="done">Done</option><option value="">All</option></select>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {!rows ? <p className="empty">Loading…</p> : !rows.length ? <p className="empty">No tasks.</p> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Task</th><th>Type</th><th>Lender</th><th>Created</th><th>Status</th><th></th></tr></thead>
          <tbody>{rows.map((t) => (
            <tr key={t.id}>
              <td><b>{t.title}</b>{t.detail && <small className="block muted aq-pre">{t.detail}</small>}
                {t.kb_path && <small className="block muted">KB: {t.kb_path}</small>}
                {t.answer_id && <small className="block muted">From answer #{t.answer_id}</small>}</td>
              <td className="small">{labels.tasks[t.kind]}</td><td className="small">{t.lender || "—"}</td>
              <td className="small nowrap">{when(t.created)}<small className="block muted">{t.created_by}</small></td>
              <td><span className={`tag ${t.status === "done" ? "ok" : "warn"}`}>{t.status === "done" ? "Done" : "Open"}</span>
                {t.done_by && <small className="block muted">{t.done_by}</small>}</td>
              <td className="actions"><button className="link small" onClick={() => api.qualitySetTask(t.id, t.status === "done" ? "open" : "done")
                .then(load).catch((e) => setError(e.message))}>{t.status === "done" ? "Reopen" : "Mark done"}</button></td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </>
  );
}

// ------------------------------------------------------------------ settings
function Settings({ onChanged }) {
  const [s, setS] = useState(null);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState({ text: "", error: false });
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.qualitySettings().then((x) => { setS(x); setText(x.notice_text); }).catch((e) => setMsg({ text: e.message, error: true })); }, []);
  async function save(values, done) {
    const before = s;
    setBusy(true); setMsg({ text: "", error: false });
    if (!("notice_text" in values)) setS((x) => ({ ...x, ...values }));        // the switch moves at once
    try { const x = await api.qualitySaveSettings(values); setS(x); setText(x.notice_text); setMsg({ text: done, error: false }); onChanged(x); }
    catch (e) { setS(before); setMsg({ text: e.message, error: true }); }        // and back if it was refused
    finally { setBusy(false); }
  }
  if (!s) return msg.text ? <p className="err">{msg.text}</p> : <p className="empty">Loading…</p>;
  const edited = text.trim() !== s.notice_text;
  return (
    <>
      {msg.text && <p className={msg.error ? "err" : "ok-note"} role={msg.error ? "alert" : "status"}>{msg.text}</p>}
      <section className="panel">
        <h2>1. Partner notice <span className="tag">Version {s.notice_version}</span></h2>
        <p className="hint">Partners see this while monitoring is on, and nothing they ask is recorded until they acknowledge it.
          Changing the wording creates a new version that partners acknowledge again. Keep it in line with the Privacy Policy.</p>
        <label className="aq-field"><span className="sr-only">Notice text</span>
          <textarea rows={6} value={text} maxLength={3000} onChange={(e) => setText(e.target.value)} /></label>
        <div className="row-gap">
          {edited && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => save({ notice_text: text.trim() }, "Notice saved as a new version.")}>Save wording</button>}
          {s.notice_approved && <span className="muted small">Last set by {s.notice_approved_by}, {when(s.notice_approved_at)}</span>}
        </div>
      </section>
      <section className="panel">
        <h2>2. Monitoring <span className={`tag ${s.active ? "ok" : "off"}`}>{s.active ? "On" : "Off"}</span></h2>
        <label className="check"><input type="checkbox" checked={s.enabled} disabled={busy}
          onChange={(e) => save({ enabled: e.target.checked }, e.target.checked ? "Monitoring switched on." : "Monitoring switched off.")} />
          Record New Chat answers</label>
        <label className="check"><input type="checkbox" checked={s.doc_chat} disabled={busy}
          onChange={(e) => save({ doc_chat: e.target.checked }, "Saved.")} />
          Include Document Chat answers (question, answer, cited file names, page labels and short redacted excerpts; never the documents)</label>
        <div className="form-grid">
          <label>Keep answers for (days)
            <input type="number" min={s.limits.retention_days[0]} max={s.limits.retention_days[1]} defaultValue={s.retention_days}
                   onBlur={(e) => Number(e.target.value) !== s.retention_days && save({ retention_days: Number(e.target.value) }, "Retention saved.")} /></label>
        </div>
        <p className="hint">After this, answers are deleted. Only daily counts without any user or text are kept.</p>
        <h3>Earlier chats</h3>
        <p className="hint">Copy the answers in partners' saved New Chat conversations from before monitoring was on, redacted the
          same way and within the retention period. Answers already in the list are skipped. Document Chat history cannot be
          imported: those chats are deleted after a day.</p>
        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={async () => {
          setBusy(true); setMsg({ text: "", error: false });
          try {
            const r = await api.qualityImportSaved();
            setMsg({ text: `Imported ${r.imported} answers from ${r.conversations} conversations (${r.skipped} already there, ${r.too_old} older than ${s.retention_days} days).`, error: false });
          } catch (e) { setMsg({ text: e.message, error: true }); } finally { setBusy(false); }
        }}>Import saved New Chat answers</button>
      </section>
      <section className="panel">
        <h2>3. AI-graded spot checks <span className={`tag ${s.judge_enabled ? "ok" : ""}`}>{s.judge_enabled ? "On" : "Off"}</span></h2>
        <p className="hint">A sample of new answers is checked against the passages they were given, using the app's AI provider
          ({s.judge_provider}). Only redacted text is sent. Answers made with a partner's own AI key are never sent. Each check
          costs money and counts toward the monthly AI budget. Checked this month: {s.judged_this_month}.</p>
        <label className="check"><input type="checkbox" checked={s.judge_provider_ack} disabled={busy}
          onChange={(e) => save({ judge_provider_ack: e.target.checked, ...(e.target.checked ? {} : { judge_enabled: false }) }, "Saved.")} />
          I confirm redacted questions and answers may be sent to {s.judge_provider} for these checks</label>
        <div className="form-grid">
          <label>Sample (% of new answers)
            <input type="number" min={0} max={s.limits.judge_sample_pct[1]} defaultValue={s.judge_sample_pct}
                   onBlur={(e) => Number(e.target.value) !== s.judge_sample_pct && save({ judge_sample_pct: Number(e.target.value) }, "Saved.")} /></label>
          <label>Most checks per month
            <input type="number" min={0} max={s.limits.judge_monthly_limit[1]} defaultValue={s.judge_monthly_limit}
                   onBlur={(e) => Number(e.target.value) !== s.judge_monthly_limit && save({ judge_monthly_limit: Number(e.target.value) }, "Saved.")} /></label>
        </div>
        <label className="check"><input type="checkbox" checked={s.judge_doc_chat} disabled={busy}
          onChange={(e) => save({ judge_doc_chat: e.target.checked }, "Saved.")} />Also check Document Chat answers</label>
        <label className="check"><input type="checkbox" checked={s.judge_enabled} disabled={busy || !s.judge_provider_ack}
          onChange={(e) => save({ judge_enabled: e.target.checked }, e.target.checked ? "Spot checks switched on." : "Spot checks switched off.")} />
          Switch spot checks on</label>
      </section>
    </>
  );
}

export default function AnswerQuality() {
  const [sec, setSec] = useState("overview");
  const [labels, setLabels] = useState(null);
  const [active, setActive] = useState(false);
  const [preset, setPreset] = useState({});
  const [error, setError] = useState("");
  useEffect(() => {
    api.qualityOverview(7).then((o) => { setLabels(o.labels); setActive(o.active); })
      .catch((e) => setError(e.status === 404 ? "The server does not have answer monitoring yet: restart it to load the update."
                                              : `Could not load answer quality: ${e.message}`));
  }, []);
  const go = (s) => () => setSec(s);
  if (error) return <p className="err" role="alert">{error}</p>;
  if (!labels) return <p className="empty">Loading…</p>;
  return (
    <div className="admin-section aq">
      <nav className="seg seg-sub" aria-label="Answer quality sections">
        {SECTIONS.map(([id, label]) => (
          <button key={id} className={sec === id ? "on" : ""} aria-current={sec === id ? "page" : undefined}
                  onClick={() => { setPreset({}); setSec(id); }}>{label}</button>
        ))}
      </nav>
      {sec === "overview" && <Overview active={active} onSettings={go("settings")} />}
      {sec === "answers" && <Answers key={JSON.stringify(preset)} labels={labels} active={active} onSettings={go("settings")} preset={preset} />}
      {(sec === "unanswered" || sec === "top") && <Groups key={sec} kind={sec} onShow={(q) => { setPreset({ q }); setSec("answers"); }} />}
      {sec === "tasks" && <Tasks labels={labels} />}
      {sec === "settings" && <Settings onChanged={(x) => setActive(x.active)} />}
    </div>
  );
}
