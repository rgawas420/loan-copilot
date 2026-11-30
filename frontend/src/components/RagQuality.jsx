import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { LOAN_TYPES } from "../format.js";
import Markdown from "./Markdown.jsx";

// Admin: RAG quality. Shows exactly how each answer was produced (question understanding, every retrieved
// passage with its scores, filtering, reranking, the evidence check, prompt, model, answer, citations), so a
// wrong answer can be traced to the stage that caused it: extraction, chunking, retrieval, filtering,
// reranking, context, prompt or generation.

const SECTIONS = [
  ["test", "Test a question"], ["log", "Question log"], ["feedback", "Feedback"], ["golden", "Golden tests"], ["config", "Configuration"],
];
const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
const num = (x, d = 3) => (x == null ? "–" : Number(x).toFixed(d));
const VERDICT = { GOOD: "ok", CORRECT: "ok", PARTIAL: "warn", MISSED: "off", WRONG: "off", NONE: "warn", SKIPPED: "info", "n/a": "" };

function Verdict({ label, value }) {
  return <span className={`tag ${VERDICT[value] ?? ""}`} title={label}>{label}: {value}</span>;
}

function Collapse({ title, children, open = false }) {
  return (
    <details className="trace-sec" open={open}>
      <summary>{title}</summary>
      <div className="trace-body">{children}</div>
    </details>
  );
}

function Diagnosis({ stages }) {
  if (!stages?.length) return null;
  return (
    <ol className="diagnosis">
      {stages.map((s, i) => (
        <li key={i} className={`stage-${s.status}`}>
          <b>{s.stage}</b> <span className={`tag ${s.status === "ok" ? "ok" : s.status === "problem" ? "off" : ""}`}>{s.status}</span>
          <div className="small">{s.detail}</div>
        </li>
      ))}
    </ol>
  );
}

function Candidates({ rows }) {
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState(null);
  const shown = all ? rows : rows.slice(0, 15);
  return (
    <>
      <div className="table-wrap">
        <table className="table trace-table">
          <thead>
            <tr><th>#</th><th>Passage</th><th className="num" title="Cosine similarity">Vector</th>
              <th className="num" title="BM25 keyword score">Keyword</th><th title="Found by">Found by</th>
              <th className="num" title="Reciprocal-rank fusion">Fused</th><th className="num" title="Reranker relevance 0-1">Rerank</th>
              <th className="num">Final</th><th>Decision</th></tr>
          </thead>
          <tbody>
            {shown.map((c, i) => (
              <tr key={c.id} className={c.selected ? "selected" : c.dropped ? "inactive" : ""}>
                <td className="num">{i + 1}</td>
                <td>
                  <button className="link small doc-link" onClick={() => setOpen(open === c.id ? null : c.id)}>{c.title || c.source}</button>
                  <small className="block muted">{[c.page && `Page ${c.page}`, c.section, c.version && `v${c.version}`, c.bank].filter(Boolean).join(" · ")}</small>
                  {open === c.id && <pre className="trace-pre">{c.text}</pre>}
                </td>
                <td className="num">{num(c.vector_score)}</td>
                <td className="num">{num(c.keyword_score, 2)}</td>
                <td className="small">{c.found_by.join(", ")}{c.exact ? " (exact)" : ""}</td>
                <td className="num">{num(c.fused, 4)}</td>
                <td className="num">{num(c.rerank)}</td>
                <td className="num">{num(c.score)}</td>
                <td className="small">{c.selected ? <span className="tag ok">used</span> : c.dropped ? <span className="tag off">{c.dropped}</span>
                  : <span className="muted">ranked lower</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 15 && !all && <button className="btn btn-ghost btn-sm more" onClick={() => setAll(true)}>Show all {rows.length}</button>}
    </>
  );
}

export function TraceView({ data }) {
  if (!data) return null;
  const r = data.retrieval || {};
  const plan = r.plan || {};
  const gen = data.generation;
  const passes = r.passes || [];
  return (
    <div className="rtrace">
      <Collapse title="1. Question understanding" open>
        <dl className="kv">
          <dt>Original question</dt><dd>{data.question}</dd>
          <dt>Interpreted as</dt><dd>{plan.standalone}</dd>
          <dt>Rewrite</dt><dd>{plan.rewrite}{plan.followup ? " (follow-up)" : ""}</dd>
          <dt>Search queries</dt><dd>{(plan.queries || []).map((q, i) => <code key={i} className="block">{q}</code>)}</dd>
          <dt>Banks</dt><dd>{plan.banks?.join(", ") || "–"}</dd>
          <dt>Products</dt><dd>{plan.products?.join(", ") || "–"}</dd>
          <dt>Asked for</dt><dd>{plan.metrics?.join(", ") || "–"}</dd>
          {plan.loan_type && <><dt>Loan type</dt><dd>{plan.loan_type}</dd></>}
        </dl>
      </Collapse>
      <Collapse title={`2. Retrieval, filtering and reranking (${passes.length} pass${passes.length === 1 ? "" : "es"})`} open>
        {passes.map((p) => (
          <p key={p.pass} className="small">
            <b>Pass {p.pass}</b>{p.why ? ` (expanded because: ${p.why})` : ""}: {p.k} candidates per search, {p.pool} reranked with{" "}
            <b>{p.reranker}</b>, threshold {p.threshold}, {p.selected.length} used.
            {" "}Filters: {p.filters.status}{p.filters.bank_filter ? `, bank = ${p.filters.banks.join(" / ")}` : ""}
            {Object.keys(p.filters.dropped || {}).length > 0 && ` — dropped: ${Object.entries(p.filters.dropped).map(([k, v]) => `${v} ${k}`).join(", ")}`}.
            {" "}<span className="muted">Search {p.search_s}s, rerank {p.rerank_s}s.</span>
          </p>
        ))}
        <Candidates rows={r.candidates || []} />
      </Collapse>
      <Collapse title={`3. Evidence check: ${r.validation?.sufficient ? "sufficient" : "insufficient"}`} open={!r.validation?.sufficient}>
        <ul className="checks">
          {(r.validation?.checks || []).map((c, i) => (
            <li key={i}><span className={`tag ${c.info ? "" : c.ok ? "ok" : "off"}`}>{c.info ? "info" : c.ok ? "pass" : "fail"}</span> <b>{c.check}</b>: {c.detail}</li>
          ))}
        </ul>
      </Collapse>
      <Collapse title="4. Final context sent to the model">
        <pre className="trace-pre tall">{data.prompt?.context || "(none)"}</pre>
      </Collapse>
      <Collapse title={`5. Prompt (${data.prompt?.version || "?"})`}>
        <pre className="trace-pre tall">{data.prompt?.full || data.prompt?.system}</pre>
      </Collapse>
      <Collapse title="6. Model and parameters">
        {gen ? (
          <dl className="kv">
            <dt>Model</dt><dd>{gen.model}</dd><dt>Temperature</dt><dd>{gen.temperature}</dd>
            <dt>Max tokens</dt><dd>{gen.max_tokens}</dd><dt>Top P</dt><dd>{gen.top_p}</dd>
            <dt>Reasoning effort</dt><dd>{gen.reasoning_effort}</dd>
            {gen.stopped && <><dt>Stopped</dt><dd>The user stopped the answer early</dd></>}
          </dl>
        ) : <p className="hint">The model was not called ({data.not_found ? "no reliable evidence: answered “not found”" : "no LLM configured"}).</p>}
        <p className="small muted">Config {data.config?.hash} · embeddings {data.config?.embedding_model} · reranker {data.config?.reranker_in_use}
          {" "}· timings: {Object.entries(data.timings || {}).map(([k, v]) => `${k.replace("_s", "")} ${v}s`).join(", ")}</p>
      </Collapse>
      <Collapse title="7. Answer and citations" open>
        {data.answer ? <div className="md trace-answer"><Markdown text={data.answer} /></div> : <p className="hint">No answer generated.</p>}
        {data.unsupported_figures?.length > 0 && <p className="err">Figures not found in the sources: {data.unsupported_figures.join(", ")}</p>}
        {data.invalid_citations?.length > 0 && <p className="err">Citations to passages that do not exist: {data.invalid_citations.join(", ")}</p>}
        <ul className="checks">
          {(data.citations || []).map((s) => (
            <li key={s.ref}><span className="cite-num">{s.ref}</span> {s.title}{s.location && ` — ${s.location}`}
              {s.uncited && <span className="tag warn">not cited by the answer</span>}</li>
          ))}
        </ul>
        {data.attachments?.length > 0 && <p className="small muted">Attachments: {data.attachments.join(", ")}</p>}
      </Collapse>
    </div>
  );
}

function Expectations({ value, onChange }) {
  const set = (k) => (e) => onChange({ ...value, [k]: e.target.value });
  return (
    <div className="form-grid">
      <label>Expected answer (optional)<input type="text" value={value.expected_answer} onChange={set("expected_answer")} placeholder="e.g. ₹50 lakh" /></label>
      <label>Expected document (optional)<input type="text" value={value.expected_document} onChange={set("expected_document")} placeholder="e.g. HDFC Business Loan Policy" /></label>
      <label>Expected page (optional)<input type="number" min="1" value={value.expected_page} onChange={set("expected_page")} /></label>
    </div>
  );
}

const NO_EXPECT = { expected_answer: "", expected_document: "", expected_page: "" };
const expectBody = (e) => ({ ...e, expected_page: e.expected_page ? Number(e.expected_page) : null });

function TestBench() {
  const [q, setQ] = useState("");
  const [lt, setLt] = useState("");
  const [exp, setExp] = useState(NO_EXPECT);
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  async function run(e) {
    e.preventDefault();
    setBusy(true); setError(""); setSaved("");
    try { setRes(await api.ragTest({ question: q.trim(), loan_type: lt || null, ...expectBody(exp) })); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  async function saveGolden() {
    try {
      await api.ragGoldenSave({ question: q.trim(), loan_type: lt || null, notes: "", active: true, ...expectBody(exp) });
      setSaved("Saved as a golden test.");
    } catch (err) { setSaved(err.message); }
  }
  const ev = res?.evaluation;
  return (
    <>
      <section className="panel">
        <h2>Test a question</h2>
        <p className="hint">Runs the full pipeline (not saved to any chat). Add what the answer should be to see which stage fails.</p>
        <form onSubmit={run}>
          <div className="row-gap">
            <input className="grow-input" type="search" required minLength={2} placeholder="e.g. What is the maximum HDFC business loan amount?"
                   aria-label="Test question" value={q} onChange={(e) => setQ(e.target.value)} />
            <select value={lt} aria-label="Loan type" onChange={(e) => setLt(e.target.value)}>
              <option value="">Any loan type</option>{LOAN_TYPES.map((t) => <option key={t}>{t}</option>)}
            </select>
          </div>
          <Expectations value={exp} onChange={setExp} />
          <div className="row-gap">
            <button className="btn btn-primary btn-sm" disabled={busy || q.trim().length < 2}>{busy ? "Running…" : "Run"}</button>
            {res && <button type="button" className="btn btn-ghost btn-sm" onClick={saveGolden}>Save as golden test</button>}
            {saved && <span className="small muted" role="status">{saved}</span>}
          </div>
        </form>
        {error && <p className="err" role="alert">{error}</p>}
      </section>
      {res && (
        <section className="panel">
          <div className="panel-head">
            <h2>Result</h2>
            {ev && <><Verdict label="Retrieval" value={ev.retrieval} /><Verdict label="Answer" value={ev.answer} />
              <Verdict label="Citations" value={ev.citations} /></>}
          </div>
          {res.llm_skipped && <p className="hint">No LLM is configured, so only retrieval was run.</p>}
          {res.not_found && <p className="hint">The evidence check found no reliable evidence, so the user would be told the information was not found.</p>}
          <h3 className="sub-h">Diagnosis</h3>
          <Diagnosis stages={res.diagnosis} />
          <TraceView data={res.trace} />
        </section>
      )}
    </>
  );
}

function QuestionLog() {
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [only, setOnly] = useState("");
  const [sel, setSel] = useState(null);
  const [detail, setDetail] = useState(null);
  const [exp, setExp] = useState(NO_EXPECT);
  const [error, setError] = useState("");
  const load = useCallback(() => api.ragTraces(q.trim(), only).then((r) => setRows(r.traces)).catch((e) => setError(e.message)), [q, only]);
  useEffect(() => { load(); }, [load]);
  const open = useCallback((id, e = NO_EXPECT) => {
    setSel(id); setDetail(null);
    api.ragTrace(id, expectBody(e)).then(setDetail).catch((err) => setError(err.message));
  }, []);
  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Question log</h2>
          <input type="search" className="search" placeholder="Search questions" aria-label="Search questions" value={q} onChange={(e) => setQ(e.target.value)} />
          <select value={only} aria-label="Filter" onChange={(e) => setOnly(e.target.value)}>
            <option value="">All answers</option><option value="not_found">Answered “not found”</option>
            <option value="insufficient">Insufficient evidence</option><option value="flagged">Unmatched figures</option>
          </select>
          <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
        </div>
        <p className="hint">Every knowledge-base answer, with how it was produced. Click one to see its full trace.</p>
        {error && <p className="err" role="alert">{error}</p>}
        {rows && (rows.length === 0 ? <p className="empty">No questions yet.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Time</th><th>Question</th><th>Who</th><th>Outcome</th></tr></thead>
              <tbody>
                {rows.map((t) => (
                  <tr key={t.id} className={sel === t.id ? "selected" : ""}>
                    <td className="nowrap small">{when(t.ts)}</td>
                    <td><button className="link doc-link" onClick={() => open(t.id)}>{t.question}</button>
                      {t.rewritten && t.rewritten !== t.question && <small className="block muted">→ {t.rewritten}</small>}</td>
                    <td className="small">{t.origin === "chat" ? (t.email || "user") : t.origin}{t.mode === "ask" ? " · follow-up" : ""}</td>
                    <td className="small">
                      {t.not_found ? <span className="tag warn">not found</span> : <span className="tag ok">answered</span>}
                      {!t.sufficient && !t.not_found && <span className="tag warn">weak evidence</span>}
                      {t.flagged ? <span className="tag off">unmatched figures</span> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </section>
      {sel && (
        <section className="panel">
          <h2>Trace</h2>
          {!detail ? <p className="muted">Loading…</p> : (
            <>
              <form className="inline-form" onSubmit={(e) => { e.preventDefault(); open(sel, exp); }}>
                <p className="hint">Was this answer wrong? Enter what it should have been to find the stage that failed.</p>
                <Expectations value={exp} onChange={setExp} />
                <button className="btn btn-ghost btn-sm">Diagnose</button>
              </form>
              <Diagnosis stages={detail.diagnosis} />
              <TraceView data={detail.data} />
            </>
          )}
        </section>
      )}
    </>
  );
}

// ------------------------------------------------------------------ answer feedback review (FEEDBACK_REVIEW.md)
// The queue of rated answers (New Chat and Document Chat), a review drawer per item (what the partner saw, how it was
// produced, re-run, triage, lifecycle actions, partner messages, timeline) and insights. Support Managers see it
// read-only plus notes and partner messages (meta.can_review false); the server enforces the same.
const STATUS_TONE = { new: "warn", in_review: "info", needs_info: "info", confirmed: "off", fix_in_progress: "warn",
                      resolved: "ok", verified: "ok", dismissed: "", duplicate: "" };
const PRIORITY_TONE = { urgent: "off", high: "warn", normal: "", low: "" };
const ACTION_LABEL = { in_review: "Start review", needs_info: "Waiting on partner", confirmed: "Confirm mistake",
                       fix_in_progress: "Fix in progress", resolved: "Mark resolved", verified: "Verify", dismissed: "Dismiss",
                       duplicate: "Mark duplicate", new: "Reopen" };
const EVENT_LABEL = { rated: "Partner rated the answer", re_rated: "Partner changed the rating", imported: "Imported (before the workflow)",
                      status: "Status changed", reopened: "Reopened", note: "Note", assigned: "Assigned", priority: "Priority",
                      root_cause: "Root cause", fix_type: "Fix", lender: "Lender", rerun: "Re-ran the question",
                      golden: "Golden test added", asked_partner: "Asked the partner", partner_reply: "Partner replied",
                      notify: "Told the partner it is fixed" };
// a disliked answer's reason -> the golden-test category it most likely belongs to
const REASON_CATEGORY = { wrong_contact: "banker", outdated: "outdated", not_found_but_exists: "missing", wrong_lender: "policy" };
const EMPTY_FILTERS = { status: "", rating: "down", reason: "", root_cause: "", assignee: "", priority: "", lender: "",
                        source: "", since: "", until: "", q: "", overdue: "" };
const PAGE = 50;

function age(iso) {
  if (!iso) return "";
  const h = (Date.now() - new Date(iso).getTime()) / 3.6e6;
  return h < 1 ? `${Math.max(1, Math.round(h * 60))}m` : h < 48 ? `${Math.round(h)}h` : `${Math.round(h / 24)}d`;
}

function StatusTag({ meta, s }) {
  return <span className={`tag ${STATUS_TONE[s] ?? ""}`}>{meta?.statuses?.[s] || s}</span>;
}

function Choice({ label, value, options, onChange, empty = "—", disabled }) {
  return (
    <label>{label}
      <select value={value ?? ""} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        <option value="">{empty}</option>
        {Object.entries(options || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
    </label>
  );
}

function eventText(e, meta) {
  const d = e.data || {};
  const lab = (map, v) => (v == null || v === "" ? "none" : meta?.[map]?.[v] || v);
  switch (e.kind) {
    case "status": case "reopened":
      return `${meta?.statuses?.[e.from_status] || e.from_status || ""} → ${meta?.statuses?.[e.to_status] || e.to_status}`
        + (d.dismiss_reason ? ` (${lab("dismiss_reasons", d.dismiss_reason)})` : "") + (d.duplicate_of ? ` of #${d.duplicate_of}` : "");
    case "assigned": return `→ ${meta?.admins?.find((a) => a.id === d.to)?.label || (d.to ? `#${d.to}` : "nobody")}`;
    case "priority": return `${d.from || ""} → ${d.to}`;
    case "root_cause": return lab("root_causes", d.to);
    case "fix_type": return lab("fix_types", d.to);
    case "lender": return d.to || "none";
    case "rated": case "re_rated": return `${d.rating === "up" ? "liked" : "disliked"}${d.reason ? ` · ${meta?.reasons?.[d.reason] || d.reason}` : ""}`;
    case "golden": return `test #${d.golden_id}`;
    default: return "";
  }
}

function Timeline({ events, meta }) {
  return (
    <ol className="fb-timeline">
      {events.map((e) => (
        <li key={e.id}>
          <div className="small"><b>{EVENT_LABEL[e.kind] || e.kind}</b> {eventText(e, meta)}
            <span className="muted"> · {e.actor || "partner"} · {when(e.at)}</span></div>
          {e.note && <div className="fb-note">{e.note}</div>}
          {e.kind === "rerun" && e.data?.answer && (
            <details><summary className="small">Answer then</summary><div className="md"><Markdown text={e.data.answer} /></div></details>
          )}
        </li>
      ))}
    </ol>
  );
}

function FeedbackDrawer({ id, meta, onClose, onChanged, deskLinks }) {
  const [f, setF] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");              // saved with a status change
  const [inote, setInote] = useState("");            // an internal note on its own
  const [act, setAct] = useState(null);              // the action whose extra fields are open
  const [dismiss, setDismiss] = useState("");
  const [dup, setDup] = useState("");
  const [trace, setTrace] = useState(null);
  const [golden, setGolden] = useState(false);
  const [msg, setMsg] = useState("");
  const [msgKind, setMsgKind] = useState(null);      // "ask" | "notify"
  const [lender, setLender] = useState("");
  const can = !!meta?.can_review;
  const load = useCallback(() => api.ragFeedbackDetail(id).then((d) => { setF(d); setLender(d.lender || ""); })
    .catch((e) => setErr(e.message)), [id]);
  useEffect(() => { setF(null); setTrace(null); setAct(null); setGolden(false); setMsgKind(null); setErr(""); load(); }, [load]);
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  async function run(label, fn) {
    setErr(""); setBusy(label);
    try { await fn(); await load(); onChanged(); } catch (e) { setErr(e.message); } finally { setBusy(""); }
  }
  const move = (status, extra = {}) => run(status, async () => {
    await api.ragFeedbackStatus(id, { status, note, ...extra }); setNote(""); setAct(null);
  });
  const triage = (fields) => run("triage", () => api.ragFeedbackTriage(id, fields));
  function clickAction(to) {
    if (to === "dismissed" || to === "duplicate" || to === "resolved") { setAct(act === to ? null : to); return; }
    move(to);
  }
  async function openMsg(kind) {
    setMsgKind(kind); setMsg("");
    if (kind === "notify") api.ragFeedbackNotifyText(id).then((r) => setMsg(r.text)).catch((e) => setErr(e.message));
  }
  function showTrace() {
    if (trace) { setTrace(null); return; }
    api.ragTrace(f.trace_id).then((t) => setTrace(t.data)).catch((e) => setErr(e.message));
  }

  const next = f ? (meta?.transitions?.[f.status] || []) : [];
  const reruns = f ? f.events.filter((e) => e.kind === "rerun") : [];
  const lastRerun = reruns[reruns.length - 1];
  const supportHref = f?.support ? (deskLinks ? `#/support-desk/${f.support.id}` : `#/admin/support/${f.support.id}`) : null;
  return (
    <>
      <div className="scrim fb-scrim" onClick={onClose} />
      <aside className="fb-drawer" role="dialog" aria-modal="true" aria-label={`Feedback #${id}`}>
        <div className="fb-drawer-head">
          <h3>Feedback #{id}</h3>
          {f && <><StatusTag meta={meta} s={f.status} />
            <span className={`tag ${PRIORITY_TONE[f.priority] || ""}`}>{f.priority}</span>
            <span className="tag">{meta?.sources?.[f.source] || f.source}</span>
            {f.overdue && <span className="tag off">overdue</span>}</>}
          <button className="icon-btn fb-close" aria-label="Close" onClick={onClose}>✕</button>
        </div>
        {err && <p className="err" role="alert">{err}</p>}
        {!f ? <p className="empty">Loading…</p> : (
          <div className="fb-drawer-body">
            <section>
              <h4>What the partner saw</h4>
              <p className="small muted">{f.email || "partner"} · {when(f.created)}{f.language ? ` · ${f.language}` : ""}
                {f.lender ? ` · ${f.lender}` : ""}</p>
              <p className="small"><span className={`tag ${f.rating === "up" ? "ok" : "off"}`}>{f.rating === "up" ? "liked" : "disliked"}</span>
                {f.reason_label && <> {f.reason_label}</>}</p>
              {f.comment && <p className="fb-note"><b>Partner's note:</b> {f.comment}</p>}
              {f.purged ? <p className="hint">The Document Chat was deleted, so its question and answer were removed from here too.</p> : <>
                {f.history && <p className="small muted">Earlier in the chat: {f.history.split("\n").join(" · ")}</p>}
                <p className="fb-question">{f.question || "(question not saved)"}</p>
                {!lastRerun && <div className="md trace-answer fb-answer"><Markdown text={f.answer || "(answer not saved)"} /></div>}
                {f.files?.length > 0 && <p className="small muted">Files used: {f.files.join(", ")}</p>}
              </>}
              {lastRerun && (
                <div className="fb-compare">
                  <div><h5>What the partner saw</h5><div className="md fb-answer"><Markdown text={f.answer || "(answer not saved)"} /></div></div>
                  <div><h5>Re-run {when(lastRerun.at)}</h5>
                    <div className="md fb-answer"><Markdown text={lastRerun.data?.answer || (lastRerun.data?.llm_skipped ? "(no AI model: retrieval only)" : "(empty)")} /></div>
                    {lastRerun.data?.sources?.length > 0 && <p className="small muted">Sources: {lastRerun.data.sources.join(", ")}</p>}</div>
                </div>
              )}
              <div className="row-gap">
                {f.trace_id && <button className="link small" onClick={showTrace}>{trace ? "Hide how it was answered" : "Show how it was answered"}</button>}
                {can && f.can_rerun && <button className="btn btn-ghost btn-sm" disabled={!!busy}
                  onClick={() => run("rerun", () => api.ragFeedbackRerun(id))}>{busy === "rerun" ? "Running…" : "Re-run now"}</button>}
              </div>
              {trace && <TraceView data={trace} />}
            </section>

            {can && (
              <section>
                <h4>Triage</h4>
                <div className="form-grid">
                  <label>Assignee
                    <select value={f.assignee ?? ""} onChange={(e) => triage({ assignee: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">Unassigned</option>
                      {meta.admins.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
                    </select></label>
                  <label>Priority
                    <select value={f.priority} onChange={(e) => triage({ priority: e.target.value })}>
                      {meta.priorities.map((p) => <option key={p}>{p}</option>)}
                    </select></label>
                  <Choice label="Root cause" value={f.root_cause} options={meta.root_causes} onChange={(v) => triage({ root_cause: v })} />
                  <Choice label="Fix" value={f.fix_type} options={meta.fix_types} onChange={(v) => triage({ fix_type: v })} />
                  <label>Lender<input type="text" value={lender} list="fb-lenders" onChange={(e) => setLender(e.target.value)}
                    onBlur={() => lender !== (f.lender || "") && triage({ lender })} /></label>
                </div>
                <datalist id="fb-lenders">{(meta.lenders || []).map((l) => <option key={l} value={l} />)}</datalist>
                <p className="small muted">Fix it at the source: <a href="#/admin/kb">Knowledge base</a> · <a href="#/admin/ai_lender">Lender preferences</a> · <a href="#/admin/ai_response">Instructions</a>
                  {f.golden_id && <> · golden test #{f.golden_id}</>}</p>
              </section>
            )}

            {can && (
              <section>
                <h4>Decide</h4>
                <label className="fb-label">Note (saved with the change)
                  <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)}
                    placeholder="What was wrong and what you changed (document, rule, prompt…)" /></label>
                <div className="row-gap">
                  {next.map((to) => (
                    <button key={to} disabled={!!busy} className={`btn btn-sm ${to === "verified" || to === "resolved" ? "btn-primary" : "btn-ghost"}`}
                      onClick={() => clickAction(to)}>{ACTION_LABEL[to] || meta.statuses[to]}</button>
                  ))}
                  {!f.golden_id && <button className="btn btn-ghost btn-sm" onClick={() => setGolden(true)}>Create golden test</button>}
                </div>
                {f.status === "resolved" && !reruns.some((e) => e.at >= (f.resolved_at || "")) &&
                  <p className="small muted">To verify: re-run the question and check the new answer.</p>}
                {act === "dismissed" && (
                  <div className="row-gap fb-act">
                    <select value={dismiss} onChange={(e) => setDismiss(e.target.value)} aria-label="Why dismiss">
                      <option value="">Why?</option>
                      {Object.entries(meta.dismiss_reasons).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    </select>
                    <button className="btn btn-primary btn-sm" disabled={!dismiss} onClick={() => move("dismissed", { dismiss_reason: dismiss })}>Dismiss</button>
                  </div>
                )}
                {act === "duplicate" && (
                  <div className="row-gap fb-act">
                    <input type="number" min="1" placeholder="Original feedback #" value={dup} onChange={(e) => setDup(e.target.value)} />
                    <button className="btn btn-primary btn-sm" disabled={!dup} onClick={() => move("duplicate", { duplicate_of: Number(dup) })}>Mark duplicate</button>
                  </div>
                )}
                {act === "resolved" && (
                  <div className="fb-act">
                    <p className="small muted">Resolving needs the root cause and the fix (set above), and a note unless the fix is a golden test.</p>
                    <button className="btn btn-primary btn-sm" onClick={() => move("resolved")}>Resolve</button>
                  </div>
                )}
                {golden && (
                  <GoldenForm title="Create golden test" initial={{ question: f.question, history: f.history, category: REASON_CATEGORY[f.reason] || "" }}
                    save={(item) => api.ragFeedbackGolden(id, item)} onSaved={() => { setGolden(false); load(); onChanged(); }}
                    onCancel={() => setGolden(false)} />
                )}
              </section>
            )}

            <section>
              <h4>Partner</h4>
              {f.support && <p className="small">Help &amp; Support: <a href={supportHref}>{f.support.number}</a>
                {f.partner_notified_at && <span className="muted"> · told it is fixed {when(f.partner_notified_at)}</span>}</p>}
              {meta?.notify ? (
                <>
                  <div className="row-gap">
                    <button className="btn btn-ghost btn-sm" onClick={() => openMsg("ask")}>Ask the partner</button>
                    {["resolved", "verified"].includes(f.status) &&
                      <button className="btn btn-ghost btn-sm" onClick={() => openMsg("notify")}>Tell them it is fixed</button>}
                  </div>
                  {msgKind && (
                    <div className="fb-act">
                      <textarea rows={3} value={msg} onChange={(e) => setMsg(e.target.value)} aria-label="Message to the partner"
                        placeholder={msgKind === "ask" ? "Your question (goes to their Help & Support inbox)" : ""} />
                      <div className="row-gap">
                        <button className="btn btn-primary btn-sm" disabled={!msg.trim() || !!busy}
                          onClick={() => run("msg", async () => {
                            await (msgKind === "ask" ? api.ragFeedbackAsk(id, msg) : api.ragFeedbackNotify(id, msg));
                            setMsgKind(null);
                          })}>Send</button>
                        <button className="btn btn-ghost btn-sm" onClick={() => setMsgKind(null)}>Cancel</button>
                      </div>
                    </div>
                  )}
                </>
              ) : <p className="small muted">Messages to partners are off (FEEDBACK_NOTIFY).</p>}
            </section>

            <section>
              <h4>Timeline</h4>
              <div className="row-gap fb-act">
                <input type="text" value={inote} placeholder="Add an internal note" aria-label="Internal note"
                  onChange={(e) => setInote(e.target.value)} onKeyDown={(e) => e.key === "Enter" && inote.trim() &&
                    run("note", async () => { await api.ragFeedbackNote(id, inote); setInote(""); })} />
                <button className="btn btn-ghost btn-sm" disabled={!inote.trim() || !!busy}
                  onClick={() => run("note", async () => { await api.ragFeedbackNote(id, inote); setInote(""); })}>Add note</button>
              </div>
              <Timeline events={[...f.events].reverse()} meta={meta} />
              {f.duplicates?.length > 0 && <p className="small muted">Duplicates of this: {f.duplicates.map((d) => `#${d.id}`).join(", ")}</p>}
            </section>
          </div>
        )}
      </aside>
    </>
  );
}

function FeedbackQueue({ meta, deskLinks }) {
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);
  const [sel, setSel] = useState([]);
  const [bulk, setBulk] = useState({ action: "", value: "" });
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const can = !!meta?.can_review;
  const query = { ...filters, limit: PAGE, offset };
  const key = JSON.stringify(query);
  const latest = useRef(0);       // typing in the search sends a request per key: only the newest fills the list
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.ragFeedback(JSON.parse(key)).then((d) => { if (n === latest.current) { setData(d); setError(""); } })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, [key]);
  useEffect(() => { load(); }, [load]);
  const set = (k) => (e) => { setOffset(0); setSel([]); setFilters((f) => ({ ...f, [k]: e.target.type === "checkbox" ? (e.target.checked ? "true" : "") : e.target.value })); };
  const quick = (patch) => { setOffset(0); setSel([]); setFilters({ ...EMPTY_FILTERS, ...patch }); };
  const sm = data?.summary;
  async function applyBulk() {
    setInfo(""); setError("");
    try {
      const r = await api.ragFeedbackBulk(sel, bulk.action, bulk.value);
      const bad = Object.entries(r.errors);
      setInfo(`${r.done.length} updated${bad.length ? `; not changed: ${bad.map(([i, m]) => `#${i} (${m})`).join(", ")}` : ""}`);
      setSel([]); load();
    } catch (e) { setError(e.message); }
  }
  const items = data?.items || [];
  const allSel = items.length > 0 && items.every((f) => sel.includes(f.id));
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Partner feedback {sm?.to_review > 0 && <span className="count">{sm.to_review} to review</span>}</h2>
        <a className="btn btn-ghost btn-sm" href={api.ragFeedbackCsvUrl(filters)}>Export CSV</a>
        <button className="btn btn-ghost btn-sm" onClick={load}>Refresh</button>
      </div>
      <p className="hint">Every disliked answer is reviewed, its cause found and fixed at the source, then re-run and verified.
        Click a question to review it.</p>
      {sm && (
        <div className="fb-counts" role="group" aria-label="Quick filters">
          {[["new", "To review"], ["in_review", "In review"], ["needs_info", "Asked the partner"], ["confirmed", "Confirmed"],
            ["fix_in_progress", "Fix in progress"], ["resolved", "Awaiting verify"]].map(([s, l]) => (
            <button key={s} className={filters.status === s ? "on" : ""} onClick={() => quick({ status: s })}>
              <b>{sm.by_status?.[s] ?? 0}</b><span>{l}</span></button>
          ))}
          <button className={`${filters.overdue ? "on " : ""}warn`} onClick={() => quick({ overdue: "true" })}><b>{sm.overdue}</b><span>Overdue</span></button>
          <button className={filters.assignee === "none" ? "on" : ""} onClick={() => quick({ status: "open", assignee: "none" })}><b>{sm.unassigned}</b><span>Unassigned</span></button>
        </div>
      )}
      <div className="fb-filters">
        <input type="search" placeholder="Search question, answer, notes" value={filters.q} onChange={set("q")} aria-label="Search" />
        <select value={filters.status} onChange={set("status")} aria-label="Status">
          <option value="">Any status</option><option value="open">All open</option>
          {Object.entries(meta?.statuses || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select value={filters.rating} onChange={set("rating")} aria-label="Rating">
          <option value="down">Disliked</option><option value="up">Liked</option><option value="">Both</option>
        </select>
        <select value={filters.source} onChange={set("source")} aria-label="Source">
          <option value="">Both chats</option>
          {Object.entries(meta?.sources || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select value={filters.reason} onChange={set("reason")} aria-label="Reason">
          <option value="">Any reason</option>
          {Object.entries(meta?.reasons || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select value={filters.root_cause} onChange={set("root_cause")} aria-label="Root cause">
          <option value="">Any root cause</option>
          {Object.entries(meta?.root_causes || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select value={filters.priority} onChange={set("priority")} aria-label="Priority">
          <option value="">Any priority</option>
          {(meta?.priorities || []).map((p) => <option key={p}>{p}</option>)}
        </select>
        <select value={filters.assignee} onChange={set("assignee")} aria-label="Assignee">
          <option value="">Anyone</option><option value="me">Mine</option><option value="none">Unassigned</option>
          {(meta?.admins || []).map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
        </select>
        <input type="text" placeholder="Lender" value={filters.lender} onChange={set("lender")} list="fb-lender-filter" aria-label="Lender" />
        <datalist id="fb-lender-filter">{(meta?.lenders || []).map((l) => <option key={l} value={l} />)}</datalist>
        <label className="small">From <input type="date" value={filters.since} onChange={set("since")} /></label>
        <label className="small">To <input type="date" value={filters.until} onChange={set("until")} /></label>
        <label className="check small"><input type="checkbox" checked={!!filters.overdue} onChange={set("overdue")} /> Overdue</label>
        <button className="link small" onClick={() => quick({})}>Clear</button>
      </div>
      {can && sel.length > 0 && (
        <div className="fb-bulk row-gap">
          <b className="small">{sel.length} selected</b>
          <select value={bulk.action} onChange={(e) => setBulk({ action: e.target.value, value: "" })} aria-label="Bulk action">
            <option value="">Action…</option><option value="assign">Assign</option><option value="priority">Set priority</option>
            <option value="dismiss">Dismiss</option><option value="duplicate">Mark duplicate of</option>
          </select>
          {bulk.action === "assign" && <select value={bulk.value} onChange={(e) => setBulk({ ...bulk, value: e.target.value })} aria-label="Assignee">
            <option value="">Unassigned</option>{meta.admins.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}</select>}
          {bulk.action === "priority" && <select value={bulk.value} onChange={(e) => setBulk({ ...bulk, value: e.target.value })} aria-label="Priority">
            <option value="">Choose…</option>{meta.priorities.map((p) => <option key={p}>{p}</option>)}</select>}
          {bulk.action === "dismiss" && <select value={bulk.value} onChange={(e) => setBulk({ ...bulk, value: e.target.value })} aria-label="Why dismiss">
            <option value="">Why?</option>{Object.entries(meta.dismiss_reasons).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>}
          {bulk.action === "duplicate" && <input type="number" min="1" placeholder="Original #" value={bulk.value}
            onChange={(e) => setBulk({ ...bulk, value: e.target.value })} />}
          <button className="btn btn-primary btn-sm" onClick={applyBulk}
            disabled={!bulk.action || (bulk.action !== "assign" && !bulk.value)}>Apply</button>
          <button className="link small" onClick={() => setSel([])}>Clear selection</button>
        </div>
      )}
      {info && <p className="small">{info}</p>}
      {error && <p className="err" role="alert">{error}</p>}
      {data && (items.length === 0 ? <p className="empty">Nothing here.</p> : (
        <div className="table-wrap">
          <table className="table fb-table">
            <thead><tr>
              {can && <th><input type="checkbox" aria-label="Select all on this page" checked={allSel}
                onChange={() => setSel(allSel ? [] : items.map((f) => f.id))} /></th>}
              <th>Age</th><th>Question</th><th>Who</th><th>Feedback</th><th>Priority</th><th>Assignee</th><th>Status</th></tr></thead>
            <tbody>
              {items.map((f) => (
                <tr key={f.id} className={`${open === f.id ? "selected" : ""}${f.overdue ? " fb-overdue" : ""}`}>
                  {can && <td><input type="checkbox" aria-label={`Select #${f.id}`} checked={sel.includes(f.id)}
                    onChange={() => setSel((s) => (s.includes(f.id) ? s.filter((x) => x !== f.id) : [...s, f.id]))} /></td>}
                  <td className="nowrap small" title={when(f.created)}>{age(f.created)}{f.overdue && <div className="tag off">overdue</div>}</td>
                  <td><button className="link doc-link" onClick={() => setOpen(f.id)}>{f.question || (f.purged ? "(removed with the Document Chat)" : "(question not saved)")}</button>
                    <div className="small muted">#{f.id} · {meta?.sources?.[f.source] || f.source}{f.lender ? ` · ${f.lender}` : ""}</div></td>
                  <td className="small">{f.email || "user"}</td>
                  <td className="small">
                    <span className={`tag ${f.rating === "up" ? "ok" : "off"}`}>{f.rating === "up" ? "liked" : "disliked"}</span>
                    {f.reason_label && <div>{f.reason_label}</div>}
                  </td>
                  <td className="small"><span className={`tag ${PRIORITY_TONE[f.priority] || ""}`}>{f.priority}</span></td>
                  <td className="small">{f.assignee_label || <span className="muted">—</span>}</td>
                  <td className="small"><StatusTag meta={meta} s={f.status} />
                    {f.root_cause && <div className="muted">{meta?.root_causes?.[f.root_cause]}</div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
      {data && data.total > PAGE && (
        <div className="row-gap fb-pager">
          <button className="btn btn-ghost btn-sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</button>
          <span className="small muted">{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
          <button className="btn btn-ghost btn-sm" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</button>
        </div>
      )}
      {open && <FeedbackDrawer id={open} meta={meta} deskLinks={deskLinks} onClose={() => setOpen(null)} onChanged={load} />}
    </section>
  );
}

function Bars({ rows }) {
  if (!rows?.length) return <p className="empty">None yet.</p>;
  const max = Math.max(...rows.map((r) => r.count));
  return (
    <ul className="fb-bars">
      {rows.map((r) => (
        <li key={r.key}><span className="small">{r.label}</span>
          <span className="fb-bar"><i style={{ width: `${(100 * r.count) / max}%` }} /></span><b className="small">{r.count}</b></li>
      ))}
    </ul>
  );
}

function FeedbackInsights() {
  const [d, setD] = useState(null);
  const [weeks, setWeeks] = useState(12);
  const [error, setError] = useState("");
  useEffect(() => { api.ragFeedbackInsights(weeks).then(setD).catch((e) => setError(e.message)); }, [weeks]);
  const rate = (s) => (s?.rate_all != null ? `${s.rate_all}% of ${s.answers}` : s?.rate_rated != null ? `${s.rate_rated}% of rated` : "–");
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Feedback insights</h2>
        <select value={weeks} onChange={(e) => setWeeks(Number(e.target.value))} aria-label="Period">
          <option value={4}>4 weeks</option><option value={12}>12 weeks</option><option value={26}>26 weeks</option><option value={52}>52 weeks</option>
        </select>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {d && <>
        <div className="stats">
          <div className="stat"><span>Disliked answers</span><b>{d.disliked}</b></div>
          <div className="stat"><span>Resolved</span><b>{d.resolved}</b></div>
          <div className="stat"><span>Verified (of resolved)</span><b>{d.verified_pct == null ? "–" : `${d.verified_pct}%`}</b></div>
          <div className="stat"><span>Average time to resolve</span><b>{d.avg_hours_to_resolve == null ? "–" : d.avg_hours_to_resolve < 48 ? `${d.avg_hours_to_resolve} h` : `${Math.round(d.avg_hours_to_resolve / 24)} days`}</b></div>
          <div className="stat"><span>Reopened</span><b>{d.reopened}</b></div>
        </div>
        <h3>Dislikes per week</h3>
        {d.weeks.length === 0 ? <p className="empty">No ratings in this period.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Week of</th><th className="num">New Chat 👎</th><th>New Chat rate</th><th className="num">Document Chat 👎</th><th>Document Chat rate</th></tr></thead>
              <tbody>{d.weeks.map((w) => (
                <tr key={w.week}><td className="nowrap">{w.week}</td>
                  <td className="num">{w.new_chat.down}</td><td className="small">{rate(w.new_chat)}</td>
                  <td className="num">{w.doc_chat.down}</td><td className="small">{rate(w.doc_chat)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
        <div className="fb-insight-grid">
          <div><h3>Root causes</h3><Bars rows={d.root_causes} /></div>
          <div><h3>Partner reasons</h3><Bars rows={d.reasons} /></div>
          <div><h3>Lenders with confirmed mistakes</h3><Bars rows={d.lenders} /></div>
        </div>
      </>}
    </section>
  );
}

/** The whole Feedback section: queue and insights. deskLinks: Support desk (Support Managers) links. */
export function FeedbackReview({ deskLinks = false }) {
  const [meta, setMeta] = useState(null);
  const [view, setView] = useState("queue");
  const [error, setError] = useState("");
  useEffect(() => { api.ragFeedbackMeta().then(setMeta).catch((e) => setError(e.message)); }, []);
  if (error) return <p className="err" role="alert">{error}</p>;
  if (!meta) return <p className="empty">Loading…</p>;
  return (
    <>
      <div className="fb-views" role="tablist">
        <button role="tab" aria-selected={view === "queue"} className={view === "queue" ? "on" : ""} onClick={() => setView("queue")}>Queue</button>
        <button role="tab" aria-selected={view === "insights"} className={view === "insights" ? "on" : ""} onClick={() => setView("insights")}>Insights</button>
      </div>
      {view === "queue" ? <FeedbackQueue meta={meta} deskLinks={deskLinks} /> : <FeedbackInsights />}
    </>
  );
}

const Feedback = FeedbackReview;

const EMPTY_GOLDEN = { question: "", expected_answer: "", expected_document: "", expected_page: "", loan_type: "", notes: "", active: true,
                       category: "", reference_answer: "", history: "", approved_by: "" };

// save: how the test is stored (default: create / update a golden test; feedback review uses its own endpoint).
function GoldenForm({ initial, onSaved, onCancel, save = api.ragGoldenSave, title }) {
  const filled = Object.fromEntries(Object.entries(initial || {}).map(([k, v]) => [k, v ?? ""]));   // database nulls -> ""
  const [f, setF] = useState({ ...EMPTY_GOLDEN, ...filled, active: initial?.active ?? true });
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  async function submit(e) {
    e.preventDefault();
    try {
      await save({ ...f, expected_page: f.expected_page ? Number(f.expected_page) : null, loan_type: f.loan_type || null,
                   active: !!f.active }, initial?.id);
      onSaved();
    } catch (x) { setErr(x.message); }
  }
  return (
    <form className="panel inline-form" onSubmit={submit}>
      <h3>{title || (initial?.id ? "Edit golden test" : "New golden test")}</h3>
      <div className="form-grid">
        <label className="span-2">Question<input type="text" required minLength={2} value={f.question} onChange={set("question")} /></label>
        <label className="span-2">Earlier questions in the chat (follow-up tests, one per line)
          <textarea rows={2} value={f.history} onChange={set("history")} /></label>
        <label className="span-2">Reference answer (signed off; the judge checks the answer against it, "(not found)" if the knowledge base has none)
          <textarea rows={3} value={f.reference_answer} onChange={set("reference_answer")} /></label>
        <label>Must contain<input type="text" value={f.expected_answer} onChange={set("expected_answer")} placeholder="₹50 lakh" /></label>
        <label>Category<input type="text" value={f.category} onChange={set("category")} placeholder="banker, payout, policy…" /></label>
        <label>Approved by<input type="text" value={f.approved_by} onChange={set("approved_by")} /></label>
        <label>Expected document<input type="text" value={f.expected_document} onChange={set("expected_document")} /></label>
        <label>Expected page<input type="number" min="1" value={f.expected_page} onChange={set("expected_page")} /></label>
        <label>Loan type<select value={f.loan_type} onChange={set("loan_type")}><option value="">Any</option>{LOAN_TYPES.map((t) => <option key={t}>{t}</option>)}</select></label>
        <label className="span-2">Notes<input type="text" value={f.notes} onChange={set("notes")} /></label>
      </div>
      <label className="check"><input type="checkbox" checked={!!f.active} onChange={set("active")} /> Include in runs</label>
      <div className="row-gap">
        <button className="btn btn-primary btn-sm">Save</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      </div>
      {err && <p className="err" role="alert">{err}</p>}
    </form>
  );
}

const JUDGE_TAG = { PASS: "ok", WARN: "warn", FAIL: "off", ERROR: "warn" };
const pct = (v) => (v == null ? "–" : `${v}%`);

function Scores({ scores }) {
  if (!scores) return null;
  const o = scores.overall;
  const cats = Object.entries(scores.by_category || {});
  return (
    <>
      <div className="stats">
        <div className="stat"><span>Passed</span><b>{pct(o.pass_rate)}</b></div>
        <div className="stat"><span>Faithfulness (claims supported)</span><b>{pct(o.faithfulness)}</b></div>
        <div className="stat"><span>Correct vs reference</span><b>{pct(o.correct)}</b></div>
        <div className="stat"><span>Unsupported claims</span><b>{o.unsupported_claims}</b></div>
        <div className="stat"><span>Wrong citations</span><b>{o.citation_errors}</b></div>
        <div className="stat"><span>False refusals</span><b>{o.false_refusals}</b></div>
        <div className="stat"><span>Correct refusals</span><b>{pct(o.correct_refusals)}</b></div>
      </div>
      {o.errors > 0 && <p className="err">{o.errors} case(s) did not run (see the errors below).</p>}
      {cats.length > 1 && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Category</th><th>Cases</th><th>Passed</th><th>Faithfulness</th><th>Correct</th><th>Unsupported claims</th><th>False refusals</th></tr></thead>
            <tbody>
              {cats.map(([c, s]) => (
                <tr key={c}><td>{c}</td><td>{s.ran}/{s.cases}</td><td>{pct(s.pass_rate)}</td><td>{pct(s.faithfulness)}</td>
                  <td>{pct(s.correct)}</td><td>{s.unsupported_claims}</td><td>{s.false_refusals}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

const GATE = { PASS: ["Passes the release gate", "ok"], FAIL: ["Fails the release gate", "off"],
               INCOMPLETE: ["Not finished", "warn"], NO_BASELINE: ["No baseline set", "warn"], BASELINE: ["Baseline", "info"],
               UNTESTED: ["Not tested", "warn"] };
const GATE_METRICS = { faithfulness: ["Faithfulness", "%"], correct: ["Correct vs reference", "%"], correct_refusals: ["Correct refusals", "%"],
                       unsupported_claims: ["Unsupported claims", ""], false_refusals: ["False refusals", ""] };

function GatePanel({ g, canBaseline, onBaseline }) {
  if (!g) return null;
  const [label, tone] = GATE[g.verdict] ?? [g.verdict, ""];
  return (
    <div className="gate">
      <div className="row-gap">
        <span className={`tag ${tone}`}>{label}</span>
        {g.baseline_id && g.verdict !== "BASELINE" && <span className="small muted">compared with baseline run {g.baseline_id}
          {g.compared != null && ` on ${g.compared} shared test(s)`}{g.new_cases ? ` · ${g.new_cases} new` : ""}</span>}
        {canBaseline && <button className="btn btn-ghost btn-sm" onClick={onBaseline}
          title="Later runs must do at least as well as this one">Set as baseline</button>}
      </div>
      {g.reasons?.length > 0 && <ul className="small">{g.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
      {g.deltas && Object.keys(g.deltas).length > 0 && (
        <p className="small muted">{Object.entries(g.deltas).map(([k, [b, n]]) => {
          const [name, unit] = GATE_METRICS[k] ?? [k, ""];
          return `${name}: ${b ?? "–"}${b != null ? unit : ""} → ${n ?? "–"}${n != null ? unit : ""}`;
        }).join(" · ")}</p>
      )}
      {g.regressions?.length > 0 && <p className="small err-text">Now failing: {g.regressions.map((c) => c.question).join(" · ")}</p>}
      {g.fixed?.length > 0 && <p className="small">Now passing: {g.fixed.map((c) => c.question).join(" · ")}</p>}
    </div>
  );
}

function JudgeCell({ j }) {
  if (!j) return <span className="muted">not judged</span>;
  if (j.verdict === "ERROR") return <span className="tag warn" title={j.error}>judge error</span>;
  return (
    <>
      <span className={`tag ${JUDGE_TAG[j.verdict] ?? ""}`}>{j.verdict}</span>
      <div>{j.faithfulness != null && `faithfulness ${Math.round(j.faithfulness * 100)}% (${j.supported}/${j.claims} claims) · `}
        correctness {j.correctness}</div>
      {j.correctness_reason && j.correctness !== "correct" && <div className="muted">{j.correctness_reason}</div>}
      {(j.problems || []).map((p, i) => (
        <div key={i} className={p.verdict === "unsupported" ? "err-text" : "muted"}>
          {p.verdict === "supported" ? "wrong citation" : p.verdict}: {p.claim}{p.cited?.length ? ` [${p.cited.join("][")}]` : ""}
          {p.reason && ` — ${p.reason}`}</div>
      ))}
      {j.missing?.length > 0 && <div className="muted">missing: {j.missing.join("; ")}</div>}
    </>
  );
}

function RunDetail({ id, onChanged }) {
  const [run, setRun] = useState(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.ragRun(id).then(setRun).catch(() => setRun(null)), [id]);
  useEffect(() => { load(); }, [load]);
  async function makeBaseline() {
    setErr("");
    try { await api.ragRunBaseline(id); load(); onChanged?.(); } catch (e) { setErr(e.message); }
  }
  if (!run) return <p className="muted">Loading…</p>;
  const judge = run.config.judge;
  return (
    <>
      <p className="small muted">Run {run.id} · {run.trigger} · {when(run.started)} · config {run.config_hash} · model {run.config.model}
        {" "}· reranker {run.config.reranker_in_use} · prompt {run.config.system_prompt_version}
        {judge && (judge.enabled ? ` · judge ${judge.model} (${judge.reasoning_effort}, ${judge.prompt_version})` : " · judge off")}</p>
      <GatePanel g={run.gate} canBaseline={run.status === "finished" && !run.baseline} onBaseline={makeBaseline} />
      {err && <p className="err" role="alert">{err}</p>}
      <Scores scores={run.scores} />
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Question</th><th>Result</th><th>Judge</th><th>Answer</th><th>Sources cited</th></tr></thead>
          <tbody>
            {run.results.map((x) => (
              <tr key={x.id} className={x.passed ? "" : "inactive"}>
                <td>{x.question}{x.category && <small className="block muted">{x.category}</small>}
                  {x.expected_answer && <small className="block muted">expected: {x.expected_answer}{x.expected_document && ` · ${x.expected_document}`}</small>}
                  {x.reference_answer && <small className="block muted">reference: {x.reference_answer}</small>}</td>
                <td className="small">
                  <span className={`tag ${x.passed ? "ok" : "off"}`}>{x.passed ? "pass" : "fail"}</span>
                  {x.regression && <span className="tag off">regression</span>}
                  {x.error ? <div className="err-text">{x.error}</div> : (
                    <div>retrieval {x.retrieval}{x.rank ? ` (#${x.rank})` : ""} · answer {x.answer} · citations {x.citations}</div>)}
                </td>
                <td className="small">{!x.error && <JudgeCell j={x.judge} />}</td>
                <td className="small">{x.answer_text}</td>
                <td className="small">{(x.sources || []).join("; ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Golden() {
  const [data, setData] = useState(null);
  const [edit, setEdit] = useState(null);       // null | {} (new) | test
  const [runId, setRunId] = useState(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => api.ragGolden().then((d) => { setData(d); setRunId((r) => r ?? d.runs[0]?.id ?? null); })
    .catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!data?.state?.running) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [data?.state?.running, load]);
  async function runAll() {
    setMsg("");
    try { await api.ragGoldenRun(); setRunId(null); load(); }
    catch (e) { setMsg(e.message); }
  }
  async function resume(id) {
    setMsg("");
    try { await api.ragRunResume(id); setRunId(null); load(); }
    catch (e) { setMsg(e.message); }
  }
  async function remove(t) {
    try { await api.ragGoldenDelete(t.id); load(); } catch (e) { setMsg(e.message); }
  }
  if (!data) return <p className="muted">Loading…</p>;
  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Golden tests <span className="count">{data.tests.length}</span></h2>
          <button className="btn btn-primary btn-sm" onClick={() => setEdit({})}>Add test</button>
          <button className="btn btn-ghost btn-sm" disabled={data.state.running || !data.tests.length} onClick={runAll}>
            {data.state.running ? `Running ${data.state.progress}…` : "Run all"}</button>
        </div>
        <p className="hint">Questions with known answers. Run them after changing the model, prompt, embeddings, reranker, chunking
          or documents (automatically when RAG_EVAL_AUTORUN is on). Each run is compared with the approved baseline run: the
          release gate fails if a test that passed now fails or a score gets worse, and deploy/upload.sh refuses to ship it.</p>
        {msg && <p className="err" role="alert">{msg}</p>}
        {edit && <GoldenForm initial={edit} onSaved={() => { setEdit(null); load(); }} onCancel={() => setEdit(null)} />}
        {data.tests.length > 0 && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Question</th><th>Category</th><th>Expected answer</th><th>Expected source</th><th /></tr></thead>
              <tbody>
                {data.tests.map((t) => (
                  <tr key={t.id} className={t.active ? "" : "inactive"}>
                    <td>{t.question}{t.loan_type && <small className="block muted">{t.loan_type}</small>}
                      {t.history && <small className="block muted">follows: {t.history.split("\n")[0]}</small>}</td>
                    <td className="small">{t.category || "–"}</td>
                    <td>{t.expected_answer || "–"}
                      <small className="block muted">{t.reference_answer ? `reference${t.approved_by ? ` · approved by ${t.approved_by}` : ""}` : "no reference answer"}</small></td>
                    <td className="small">{t.expected_document || "–"}{t.expected_page ? ` — Page ${t.expected_page}` : ""}</td>
                    <td className="actions">
                      <button className="link small" onClick={() => setEdit(t)}>Edit</button>
                      <button className="link small danger-text" onClick={() => remove(t)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {data.runs.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h2>Runs</h2>
            <select aria-label="Run" value={runId ?? ""} onChange={(e) => setRunId(Number(e.target.value))}>
              {data.runs.map((r) => (
                <option key={r.id} value={r.id}>{r.baseline ? "★ baseline · " : ""}{when(r.started)} · {r.trigger} · {r.status === "finished" ? `${r.passed}/${r.total} passed` : r.status}</option>
              ))}
            </select>
            {data.runs.find((r) => r.id === runId)?.status?.startsWith("stopped") && (
              <button className="btn btn-ghost btn-sm" disabled={data.state.running} onClick={() => resume(runId)}
                title="Keep the cases that ran and run only the rest">Resume</button>)}
          </div>
          {runId && <RunDetail key={runId} id={runId} onChanged={load} />}
        </section>
      )}
    </>
  );
}

function Config() {
  const [c, setC] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api.ragConfig().then(setC).catch((e) => setError(e.message)); }, []);
  if (error) return <p className="err">{error}</p>;
  if (!c) return <p className="muted">Loading…</p>;
  return (
    <section className="panel">
      <h2>Configuration</h2>
      <p className="hint">Every answer is produced with these settings (set in the server's .env; nothing changes per request).
        Each answer and golden-test run records this configuration ({c.hash}); a change re-runs the golden tests.
        {c.last_run_hash && c.last_run_hash !== c.hash && " The configuration changed since the last golden-test run."}</p>
      {c.gate && (
        <div className="gate">
          <span className={`tag ${(GATE[c.gate.verdict] ?? [])[1] ?? ""}`}>
            Release gate: {(GATE[c.gate.verdict] ?? [c.gate.verdict])[0]}</span>
          {c.gate.run_id && <span className="small muted"> (run {c.gate.run_id}{c.gate.baseline_id ? ` vs baseline run ${c.gate.baseline_id}` : ""})</span>}
          {c.gate.reasons?.length > 0 && <ul className="small">{c.gate.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
        </div>
      )}
      <dl className="kv">
        {Object.entries(c.config).map(([k, v]) => <Fragment key={k}><dt>{k.replace(/_/g, " ")}</dt><dd>{String(v)}</dd></Fragment>)}
      </dl>
    </section>
  );
}

export default function RagQuality({ initial = "test" }) {
  const [sec, setSec] = useState(initial);
  return (
    <div className="admin-section">
      <nav className="seg seg-sub" aria-label="RAG quality sections">
        {SECTIONS.map(([id, label]) => (
          <button key={id} className={sec === id ? "on" : ""} aria-current={sec === id ? "page" : undefined} onClick={() => setSec(id)}>{label}</button>
        ))}
      </nav>
      {sec === "test" && <TestBench />}
      {sec === "log" && <QuestionLog />}
      {sec === "golden" && <Golden />}
      {sec === "feedback" && <Feedback />}
      {sec === "config" && <Config />}
    </div>
  );
}
