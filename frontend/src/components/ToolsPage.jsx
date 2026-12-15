// Tools (PARTNER_TOOLS_PROMPT.md): #/tools lists the tools this account can open; #/tools/<id> opens one;
// #/tools/knowledge/<lesson> opens a Knowledge Series lesson (Stage 2).
// Stage 1: the EMI, FOIR, LTV and DSCR calculators. Every figure comes from the server's formula code
// (app/rag/tools_calc.py), the same code New Chat uses; this screen only collects the inputs and lays out the result.
// Amounts may be typed the Indian way: "10 lakh", "1.5 cr", "10,00,000".
import { checkoutColor } from "../skin.js";
import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
import { setAsk, setCase } from "../askHandoff.js";
import { loadScript } from "../loadScript.js";
import { screenLanguage, t as tr, useLanguage } from "../i18n.js";

const TENURE_UNITS = [["years", "Years"], ["months", "Months"]];

// One calculator's form: fields in groups; "optional" groups are folded until opened.
const FORMS = {
  emi: [
    { fields: [
      { key: "amount", label: "Loan amount", hint: "e.g. 25 lakh" },
      { key: "rate", label: "Interest rate (% a year)", hint: "e.g. 9.5" },
      { key: "tenure", label: "Tenure", hint: "e.g. 20", unit: true },
    ] },
    { title: "Part-prepayment", optional: true, fields: [
      { key: "prepayment", label: "Prepayment amount", hint: "e.g. 2 lakh" },
      { key: "prepay_after", label: "After how many EMIs", hint: "e.g. 24" },
    ] },
  ],
  foir: [
    { fields: [
      { key: "income", label: "Monthly income", hint: "e.g. 1,20,000" },
      { key: "income_basis", label: "Income is", options: [["net", "Net (take-home)"], ["gross", "Gross"]] },
      { key: "foir_limit", label: "FOIR limit (%)", hint: "50 if blank" },
    ] },
    { title: "Existing EMIs", emis: true },
    { title: "New loan", fields: [
      { key: "loan_amount", label: "Loan amount", hint: "e.g. 20 lakh" },
      { key: "rate", label: "Interest rate (% a year)", hint: "e.g. 10.5" },
      { key: "tenure", label: "Tenure", hint: "e.g. 5", unit: true },
      { key: "proposed_emi", label: "Or the EMI, if known", hint: "e.g. 42,000" },
    ] },
  ],
  ltv: [
    { fields: [
      { key: "purpose", label: "Loan", options: [["home", "Home loan"], ["other", "Other (LAP, plot, commercial)"]] },
      { key: "market_value", label: "Market value (valuation)", hint: "e.g. 60 lakh" },
      { key: "agreement_value", label: "Agreement value", hint: "e.g. 55 lakh" },
      { key: "basis", label: "Value used", options: [["", "Lower of the two"], ["market_value", "Market value"],
                                                     ["agreement_value", "Agreement value"]] },
      { key: "loan_amount", label: "Loan amount", hint: "optional" },
      { key: "ltv_cap", label: "Lender's LTV cap (%)", hint: "RBI ceiling if blank (home loan)" },
    ] },
  ],
  dscr: [
    { title: "From the financials (one year)", fields: [
      { key: "pat", label: "Profit after tax (PAT)", hint: "e.g. 12 lakh; -2 lakh for a loss" },
      { key: "depreciation", label: "Depreciation", hint: "e.g. 3 lakh" },
      { key: "interest", label: "Interest paid", hint: "e.g. 2 lakh" },
      { key: "existing_emi", label: "Existing EMIs (monthly)", hint: "e.g. 40,000" },
      { key: "min_dscr", label: "Minimum DSCR", hint: "1.25 if blank" },
    ] },
    { title: "New loan", fields: [
      { key: "loan_amount", label: "Loan amount", hint: "e.g. 30 lakh" },
      { key: "rate", label: "Interest rate (% a year)", hint: "e.g. 11" },
      { key: "tenure", label: "Tenure", hint: "e.g. 7", unit: true },
    ] },
  ],
};
const START = { foir: { income_basis: "net", existing_emis: [{ name: "", amount: "" }] }, ltv: { purpose: "home", basis: "" } };
const EMI_EXAMPLE = { amount: "5,00,000", rate: "10", tenure: "3" };
const EMI_PRESETS = ["1,00,000", "5,00,000", "10,00,000", "25,00,000"];
const EMI_RANGES = {
  amount: { min: 10000, max: 5000000, step: 10000 },
  rate: { min: 0, max: 50, step: 0.1 },
  tenure: { min: 1, max: 40, step: 1 },
};
const saved = {};                                   // the inputs while the app is open: back and forth keeps them

const inr = (n) => "₹" + Math.round(n).toLocaleString("en-IN");

function Field({ f, values, set, withSlider }) {
  const id = `tool-${f.key}`;
  if (f.options) {
    return (
      <label htmlFor={id}>{tr(f.label)}
        <select id={id} value={values[f.key] ?? f.options[0][0]} onChange={(e) => set(f.key, e.target.value)}>
          {f.options.map(([v, l]) => <option key={v} value={v}>{tr(l)}</option>)}
        </select>
      </label>
    );
  }
  const inMonths = f.unit && values.tenure_unit === "months";
  const range = withSlider && EMI_RANGES[f.key];
  const max = inMonths ? 480 : range?.max;
  const raw = String(values[f.key] ?? "").trim().replace(/[₹,%]/g, "");
  const amount = raw.match(/^([\d.]+)\s*(lakh|lac|cr|crore)s?$/i);
  const numeric = amount
    ? Number(amount[1]) * (/^cr/i.test(amount[2]) ? 10000000 : 100000)
    : Number(raw);
  const rangeLabel = (n) => f.key === "amount" ? inr(n) : f.key === "rate" ? `${n}%` : n;
  return (
    <div className={range ? `calc-field calc-field-${f.key}` : undefined}>
      <label htmlFor={id}>{tr(f.label)}
      <span className={f.unit ? "tool-unit" : undefined}>
        <input id={id} inputMode="decimal" autoComplete="off" placeholder={tr(f.hint, f.hintVars)} value={values[f.key] ?? ""}
               onChange={(e) => set(f.key, e.target.value)} />
        {f.unit && (
          <select aria-label={tr("Tenure in")} value={values.tenure_unit || "years"}
                  onChange={(e) => set("tenure_unit", e.target.value)}>
            {TENURE_UNITS.map(([v, l]) => <option key={v} value={v}>{tr(l)}</option>)}
          </select>
        )}
      </span>
      </label>
      {range && (
        <>
          {f.key === "amount" && (
            <div className="calc-presets">
              {EMI_PRESETS.map((preset) => (
                <button type="button" key={preset} aria-pressed={numeric === Number(preset.replaceAll(",", ""))}
                        onClick={() => set(f.key, preset)}>₹{preset}</button>
              ))}
            </div>
          )}
          <input type="range" className="calc-range" aria-label={tr(f.label)}
                 min={range.min} max={max} step={range.step}
                 value={Number.isFinite(numeric) ? numeric : range.min}
                 style={{ "--calc-fill": `${Math.min(100, Math.max(0, ((Number.isFinite(numeric) ? numeric : range.min) - range.min) * 100 / (max - range.min)))}%` }}
                 onChange={(e) => set(f.key, f.key === "amount" ? Number(e.target.value).toLocaleString("en-IN") : e.target.value)} />
          <div className="calc-range-labels" aria-hidden="true"><span>{rangeLabel(range.min)}</span><span>{rangeLabel(max)}</span></div>
        </>
      )}
    </div>
  );
}

function Emis({ rows, onChange }) {
  const edit = (i, k, v) => onChange(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return (
    <div className="tool-emis">
      {rows.map((r, i) => (
        <div className="tool-emi-row" key={i}>
          <input aria-label={tr("Loan name")} placeholder={tr("Loan name")} value={r.name}
                 onChange={(e) => edit(i, "name", e.target.value)} />
          <input aria-label={tr("Monthly EMI")} inputMode="decimal" placeholder={tr("EMI, e.g. 15,000")} value={r.amount}
                 onChange={(e) => edit(i, "amount", e.target.value)} />
          <button type="button" className="icon-btn subtle" aria-label={tr("Remove this EMI")} title={tr("Remove")}
                  onClick={() => onChange(rows.length > 1 ? rows.filter((_, j) => j !== i) : [{ name: "", amount: "" }])}>
            <Icon name="x" size={16} />
          </button>
        </div>
      ))}
      {rows.length < 20 && (
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange([...rows, { name: "", amount: "" }])}>
          <Icon name="plus" size={16} /> {tr("Add an EMI")}
        </button>
      )}
    </div>
  );
}

function PaymentSplit({ principal, interest }) {
  const total = principal + interest;
  if (!(total > 0)) return null;
  const pp = (principal / total) * 100;
  const label = `${tr("Principal")} ${inr(principal)} (${pp.toFixed(0)}%), ${tr("Interest")} ${inr(interest)} (${(100 - pp).toFixed(0)}%)`;
  return (
    <figure className="split calc-split">
      <div className="calc-ring" role="img" aria-label={label} style={{ "--principal-share": `${pp}%` }} />
      <figcaption className="split-legend">
        <span><i className="split-a" aria-hidden="true" />{tr("Principal")} <b>{inr(principal)}</b> <small className="split-share">{pp.toFixed(0)}%</small></span>
        <span><i className="split-b" aria-hidden="true" />{tr("Interest")} <b>{inr(interest)}</b> <small className="split-share">{(100 - pp).toFixed(0)}%</small></span>
      </figcaption>
    </figure>
  );
}

function Schedule({ yearly, monthly }) {
  const [byMonth, setByMonth] = useState(false);
  const rows = byMonth ? monthly : yearly;
  return (
    <section className="tool-section">
      <div className="panel-head">
        <div className="panel-tabs" role="group" aria-label={tr("Schedule by")}>
          <button type="button" className={byMonth ? "" : "on"} aria-pressed={!byMonth} onClick={() => setByMonth(false)}>{tr("By year")}</button>
          <button type="button" className={byMonth ? "on" : ""} aria-pressed={byMonth} onClick={() => setByMonth(true)}>{tr("By month")}</button>
        </div>
      </div>
      <div className="table-wrap tool-schedule">
        <table className="table">
          <thead><tr><th>{tr(byMonth ? "Month" : "Year")}</th><th className="num">{tr("Paid")}</th>
            <th className="num">{tr("Principal")}</th><th className="num">{tr("Interest")}</th><th className="num">{tr("Balance")}</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={byMonth ? r.month : r.year}>
                <td>{byMonth ? r.month : r.year}</td><td className="num">{inr(r.emi)}</td><td className="num">{inr(r.principal)}</td>
                <td className="num">{inr(r.interest)}</td><td className="num">{inr(r.balance)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Result({ r, onShare, onCopy, onPdf, busy, note }) {
  const ref = useRef(null);
  useEffect(() => {                                 // on a phone the result is below the form: bring it into view
    if (window.matchMedia("(max-width: 1000px)").matches) ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [r]);
  return (
    <section ref={ref} className="panel tool-result" aria-live="polite">
      <div className={r.tool === "emi" ? "calc-summary calc-summary-chart" : "calc-summary"}>
        <p className="tool-headline"><span>{tr(r.headline.label)}</span><b>{r.headline.text}</b></p>
        {r.tool === "emi" && <PaymentSplit principal={r.extra.principal} interest={r.extra.interest} />}
      </div>
      <table className="table tool-rows">
        <tbody>{r.rows.map(([k, v]) => <tr key={k}><th scope="row">{tr(k)}</th><td className="num">{tr(v)}</td></tr>)}</tbody>
      </table>
      {r.sections.map((s) => (
        <section className="tool-section" key={s.title}>
          <h3>{tr(s.title)}</h3>
          <table className="table tool-rows">
            <tbody>{s.rows.map(([k, v]) => <tr key={k}><th scope="row">{tr(k)}</th><td className="num">{tr(String(v))}</td></tr>)}</tbody>
          </table>
        </section>
      ))}
      {r.warnings.length > 0 && (
        <div className="tool-warn" role="note">
          {r.warnings.map((w) => <p key={w}><Icon name="alert" size={16} /><span>{tr(w)}</span></p>)}
        </div>
      )}
      <details className="tool-how">
        <summary>{tr("How it is worked out")}</summary>
        <p className="tool-formula">{tr(r.formula)}</p>
        {r.assumptions.length > 0 && <ul>{r.assumptions.map((a) => <li key={a}>{tr(a)}</li>)}</ul>}
      </details>
      <p className="tool-disclaimer">{tr(r.disclaimer)}</p>
      <div className="tool-actions">
        <button type="button" className="btn btn-ghost btn-sm" onClick={onShare}><Icon name="send" size={16} /> {tr("Share on WhatsApp")}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCopy}><Icon name="copy" size={16} /> {tr("Copy")}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onPdf} disabled={busy}>
          <Icon name="download" size={16} /> {busy ? tr("Preparing PDF…") : tr("Download PDF")}
        </button>
        {note && <span className="ok-note" role="status">{note}</span>}
      </div>
    </section>
  );
}

// The WhatsApp / copy text in the screen's language: the server's share_text (app/rag/tools_calc.share_text) in
// English, the same lines translated otherwise.
function shareText(r) {
  if (!screenLanguage()) return r.share_text;
  const lines = [`*${tr(r.title)}*`, `${tr(r.headline.label)}: *${r.headline.text}*`, ""];
  r.rows.forEach(([k, v]) => lines.push(`${tr(k)}: ${tr(String(v))}`));
  r.sections.forEach((s) => { lines.push("", `_${tr(s.title)}_`); s.rows.forEach(([k, v]) => lines.push(`${tr(k)}: ${tr(String(v))}`)); });
  if (r.warnings.length) lines.push("", ...r.warnings.map((w) => `! ${tr(w)}`));
  lines.push("", tr(r.disclaimer), "- 9paisa Loan Copilot");
  return lines.join("\n");
}

function Calculator({ tool }) {
  const [values, setValues] = useState(() => saved[tool.id]?.values || { ...(tool.id === "emi" ? EMI_EXAMPLE : START[tool.id]) });
  const [result, setResult] = useState(() => saved[tool.id]?.result || null);
  const [problems, setProblems] = useState([]);
  const [open, setOpen] = useState({});
  const [busy, setBusy] = useState(false);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [note, setNote] = useState("");
  const keep = (v, r) => { saved[tool.id] = { values: v, result: r }; };
  const set = (k, v) => {
    const next = { ...values, [k]: v };
    setValues(next); setResult(null); setProblems([]); setNote(""); keep(next, null);
  };

  async function calculate(e) {
    e.preventDefault();
    setBusy(true); setProblems([]); setNote("");
    try {
      const r = await api.toolCalc(tool.id, values);
      setResult(r); keep(values, r);
    } catch (err) {
      setResult(null); keep(values, null);
      setProblems(err.data?.problems || [err.message]);
    } finally { setBusy(false); }
  }

  function clear() {
    const v = { ...(START[tool.id] || {}) };
    setValues(v); setResult(null); setProblems([]); setNote(""); keep(v, null);
  }

  async function copy() {
    try { await navigator.clipboard.writeText(shareText(result)); setNote(tr("Copied.")); }
    catch { setNote(tr("Copy did not work in this browser.")); }
  }

  async function pdf() {
    setPdfBusy(true); setNote("");
    try {
      const { blob, name } = await api.toolPdf(tool.id, values);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    } catch (err) { setProblems(err.data?.problems || [err.message]); }
    finally { setPdfBusy(false); }
  }

  return (
    <div className="tool-layout calc-workbench">
      <form className="panel tool-form" onSubmit={calculate} noValidate>
        <fieldset className="calc-inputs" disabled={busy || pdfBusy}>
        {FORMS[tool.id].map((g, i) => {
          const folded = g.optional && !open[i];
          return (
            <fieldset key={i} className="tool-group">
              {g.title && (g.optional
                ? <legend><button type="button" className="link" aria-expanded={!folded} onClick={() => setOpen({ ...open, [i]: !open[i] })}>
                    <Icon name="chevron" size={14} /> {tr(g.title)} <small className="muted">({tr("optional")})</small></button></legend>
                : <legend>{tr(g.title)}</legend>)}
              {g.emis && <Emis rows={values.existing_emis || []} onChange={(rows) => set("existing_emis", rows)} />}
              {!folded && g.fields && (
                <div className={tool.id === "emi" && i === 0 ? "form-grid calc-emi-grid" : "form-grid"}>
                  {g.fields.map((f) => <Field key={f.key} values={values} set={set} withSlider={tool.id === "emi" && i === 0}
                    f={f.key === "foir_limit" && tool.foir_default != null ? { ...f, hint: "{n} if blank", hintVars: { n: tool.foir_default } } : f} />)}
                </div>
              )}
            </fieldset>
          );
        })}
        {problems.length > 0 && (
          <div className="err" role="alert">{problems.map((p) => <p key={p}>{tr(p)}</p>)}</div>
        )}
        <div className="tool-actions">
          <button className="btn btn-primary btn-cta" disabled={busy}>{busy ? tr("Calculating…") : tr("Calculate")}</button>
          <button type="button" className="btn btn-ghost" onClick={clear}>{tr("Clear")}</button>
        </div>
        </fieldset>
      </form>
      {result ? <Result r={result} busy={pdfBusy} note={note} onCopy={copy} onPdf={pdf}
                         onShare={() => window.open(`https://wa.me/?text=${encodeURIComponent(shareText(result))}`, "_blank", "noopener")} />
        : <div className="panel calc-empty">
            <Icon name="calc" size={24} />
            <p>{tr("Enter your details and select Calculate to see your results.")}</p>
          </div>}
      {result?.tool === "emi" && (
        <details className="panel calc-schedule">
          <summary>{tr("Repayment schedule")}</summary>
          <Schedule yearly={result.extra.yearly} monthly={result.extra.monthly} />
        </details>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ 9paisa Knowledge Series (Stage 2)
// Lessons written and approved by admins (Admin > Content > Knowledge Series); the server sends the reader's language
// when the lesson has it, else English. Loans only: a search on anything else gets the server's notice.
const kcache = { list: {}, lesson: {} };            // by language (and search): back and forth does not reload

function PreviewNote({ tool, text = "Admin preview: partners and customers do not see the Knowledge Series yet." }) {
  return tool.preview ? <p className="tool-warn kn-note" role="note"><Icon name="alert" size={16} />
    <span>{tr(text)}</span></p> : null;
}

function KnowledgeHome({ tool, go }) {
  const lang = useLanguage();
  const [q, setQ] = useState(kcache.q || "");
  const [data, setData] = useState(() => kcache.list[`${lang}|${kcache.q || ""}`] || null);
  const [error, setError] = useState("");
  const load = (query) => {
    const key = `${lang}|${query}`;
    kcache.q = query;
    setError("");
    api.knowledge(query).then((d) => { kcache.list[key] = d; setData(d); }).catch((e) => setError(e.message));
  };
  useEffect(() => { load(kcache.q || ""); }, [lang]);   // eslint-disable-line react-hooks/exhaustive-deps

  const byTopic = data ? data.topics.map((t) => [t, data.lessons.filter((x) => x.topic === t)]).filter(([, l]) => l.length) : [];
  return (
    <div className="kn-home">
      <PreviewNote tool={tool} />
      <p className="muted tools-intro">{tr("Short lessons on loans for partners and their customers: credit score, FOIR, LTV, loan types, documents and the loan process.")}</p>
      <form className="kn-search" role="search" onSubmit={(e) => { e.preventDefault(); load(q.trim()); }}>
        <input type="search" aria-label={tr("Search the lessons")} placeholder={tr("Search the lessons, e.g. FOIR")} value={q}
               maxLength={100} onChange={(e) => { setQ(e.target.value); if (!e.target.value) load(""); }} />
        <button className="btn btn-ghost btn-sm">{tr("Search")}</button>
      </form>
      {error && <p className="err" role="alert">{error}</p>}
      {!data && !error && <p className="hint">{tr("Loading…")}</p>}
      {data?.notice && <p className="tool-warn kn-note" role="note"><Icon name="alert" size={16} /><span>{tr(data.notice)}</span></p>}
      {data && !data.lessons.length && !data.notice && (
        <p className="empty">{data.query ? tr("No lesson matches that search.") : tr("No lessons are published yet.")}</p>)}
      {byTopic.map(([topic, list]) => (
        <section key={topic}>
          <h2 className="tools-group">{tr(topic)}</h2>
          <div className="tool-cards">
            {list.map((x) => (
              <a key={x.slug} className="tool-card kn-card" href={`#/tools/knowledge/${x.slug}`}
                 onClick={(e) => { e.preventDefault(); go(`#/tools/knowledge/${x.slug}`); }}>
                <b>{x.title}</b>
                {x.summary && <small>{x.summary}</small>}
                <span className="kn-level">{tr(x.level)}</span>
              </a>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function LessonPage({ slug, tool, tools, canAsk, go }) {
  const lang = useLanguage();
  const key = `${lang}|${slug}`;
  const [lesson, setLesson] = useState(() => kcache.lesson[key] || null);
  const [error, setError] = useState("");
  useEffect(() => {
    setError("");
    api.knowledgeLesson(slug).then((d) => { kcache.lesson[key] = d; setLesson(d); })
      .catch((e) => setError(e.status === 404 ? tr("This lesson is not available.") : e.message));
  }, [key]);                                       // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <p className="err" role="alert">{error}</p>;
  if (!lesson) return <p className="hint">{tr("Loading…")}</p>;
  const calcs = lesson.tools.map((id) => tools.find((x) => x.id === id)).filter(Boolean);
  return (
    <article className="panel kn-lesson">
      <PreviewNote tool={tool} />
      <p className="kn-meta">{tr(lesson.topic)} · {tr(lesson.level)}</p>
      <h2 className="kn-title">{lesson.title}</h2>
      {lesson.lang === "en" && screenLanguage() && screenLanguage() !== "en" &&
        <p className="hint">{tr("This lesson is not translated yet: shown in English.")}</p>}
      <div className="kn-body"><Markdown text={lesson.body} /></div>
      <p className="tool-disclaimer">{tr("General information on loans, not advice for a particular case. Each lender's own policy decides.")}</p>
      {(calcs.length > 0 || canAsk) && (
        <div className="tool-actions">
          {calcs.map((c) => (
            <button key={c.id} type="button" className="btn btn-ghost btn-sm" onClick={() => go(`#/tools/${c.id}`)}>
              <Icon name="calc" size={16} /> {tr("Try the {name}", { name: tr(c.title) })}</button>))}
          {canAsk && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setAsk(`${lesson.title}: `); go("#/"); }}>
              <Icon name="chat" size={16} /> {tr("Ask in New Chat")}</button>)}
        </div>)}
    </article>
  );
}

// ------------------------------------------------------------------ Company Category Check (Stage 3)
// Each lender's admin-approved company list on one employer: exact name match only (code, app/rag/company_names.py);
// close names are offered as "Did you mean", never used. Never "approved" or "not approved": a company missing from a
// list is "Not in <lender>'s list loaded in the app".
const SALARY_CHECK = { meets: "Meets the minimum", below: "Below the minimum", not_given: "Salary not given",
                       no_minimum: "No minimum loaded" };
const csaved = {};

function CompanyCheck({ tool }) {
  const [company, setCompany] = useState(csaved.company || "");
  const [salary, setSalary] = useState(csaved.salary || "");
  const [result, setResult] = useState(csaved.result || null);
  const [problems, setProblems] = useState([]);
  const [busy, setBusy] = useState(false);
  const run = async (name) => {
    const q = (name ?? company).trim();
    if (name) setCompany(name);
    setBusy(true); setProblems([]);
    try {
      const r = await api.companyCheck(q, salary.trim());
      Object.assign(csaved, { company: q, salary, result: r });
      setResult(r);
    } catch (err) { setResult(null); setProblems(err.data?.problems || [err.message]); }
    finally { setBusy(false); }
  };
  const listed = result?.results.filter((r) => r.status === "listed") || [];
  const missing = result?.results.filter((r) => r.status === "not_listed") || [];
  return (
    <div className="tool-layout co-layout">
      <form className="panel tool-form" onSubmit={(e) => { e.preventDefault(); run(); }} noValidate>
        <PreviewNote tool={tool} text="Admin preview: partners do not see the Company Category Check yet." />
        <div className="form-grid">
          <label htmlFor="co-name">{tr("Company name")}
            <input id="co-name" autoComplete="off" maxLength={200} placeholder={tr("e.g. Infosys Ltd")} value={company}
                   onChange={(e) => setCompany(e.target.value)} /></label>
          <label htmlFor="co-salary">{tr("Take-home salary (monthly, optional)")}
            <input id="co-salary" inputMode="decimal" autoComplete="off" maxLength={30} placeholder={tr("e.g. 45,000")}
                   value={salary} onChange={(e) => setSalary(e.target.value)} /></label>
        </div>
        {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{tr(p)}</p>)}</div>}
        <div className="tool-actions">
          <button className="btn btn-primary btn-cta" disabled={busy || !company.trim()}>{busy ? tr("Checking…") : tr("Check")}</button>
        </div>
        <p className="tool-disclaimer">{tr("Only lenders' company lists checked and approved by 9paisa are used. The salary is compared here and not stored.")}</p>
      </form>
      {!result && (
        <div className="panel calc-empty tool-empty">
          <Icon name="users" size={24} />
          <p>{tr("Type the employer's name and select Check to see its category with each lender.")}</p>
        </div>)}
      {result && (
        <section className="panel tool-result" aria-live="polite">
          <p className="tool-headline"><span>{tr("Company")}</span><b>{result.query}</b></p>
          {result.suggestions.length > 0 && (
            <div className="co-suggest" role="group" aria-label={tr("Did you mean")}>
              <span>{tr("Did you mean:")}</span>
              {result.suggestions.map((s) => (
                <button key={s} type="button" className="chip" onClick={() => run(s)}>{s}</button>))}
            </div>)}
          {result.results.length === 0 && <p className="empty">{tr("No lender's company list is loaded yet.")}</p>}
          {listed.length > 0 && (
            <div className="table-wrap">
              <table className="table co-table">
                <thead><tr><th>{tr("Lender")}</th><th>{tr("Category")}</th><th className="num">{tr("Minimum salary")}</th>
                  <th>{tr("Salary check")}</th><th>{tr("List date")}</th></tr></thead>
                <tbody>
                  {listed.map((r) => (
                    <tr key={`${r.lender}-${r.category}`}>
                      <td data-label={tr("Lender")}><b>{r.lender}</b>{r.matched && r.matched.toLowerCase() !== result.query.toLowerCase() &&
                        <small className="muted co-as">{tr("listed as")} {r.matched}</small>}</td>
                      <td data-label={tr("Category")}>{r.category || tr("On the list")}</td>
                      <td data-label={tr("Minimum salary")} className="num">{r.min_salary ? inr(r.min_salary) : "–"}</td>
                      <td data-label={tr("Salary check")}><span className={`co-check co-${r.salary_check}`}>
                        {r.salary_check === "meets" && <Icon name="check" size={14} />}
                        {r.salary_check === "below" && <Icon name="alert" size={14} />}
                        {tr(SALARY_CHECK[r.salary_check] || "")}</span></td>
                      <td data-label={tr("List date")}>{r.list_date || "–"}</td>
                    </tr>))}
                </tbody>
              </table>
            </div>)}
          {missing.length > 0 && (
            <section className="tool-section">
              <h3>{tr("Not in these lenders' lists")}</h3>
              <ul className="co-list">
                {missing.map((r) => (
                  <li key={r.lender}>{tr("Not in {lender}'s list loaded in the app", { lender: r.lender })}
                    {r.kind === "approved" && <small className="muted"> · {tr("this lender lends only to companies on its list")}</small>}
                    {r.list_date && <small className="muted"> · {tr("list of {date}", { date: r.list_date })}</small>}</li>))}
              </ul>
            </section>)}
          {result.not_loaded.length > 0 && (
            <section className="tool-section">
              <h3>{tr("List not loaded")}</h3>
              <p className="muted co-notloaded">{result.not_loaded.join(", ")}</p>
            </section>)}
          <p className="tool-disclaimer">{tr(result.indicative)}</p>
        </section>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ CIBIL Check (Stage 5)
// Details -> the customer's consent and OTP -> Rs 100 + GST -> the report. The server moves each step (a payment
// only counts once the server has verified it); this screen shows where the check is and polls while it is pulled.
// No record / bureau failure: the server refunds in full. Lists show masked values only.
const cbsaved = { id: null };
const CB_BLANK = { name: "", pan: "", dob: "", mobile: "", gender: "", pin: "", for_self: false };
const NOTICE_ICON = { good: "check", watch: "alert", problem: "x" };
const rupees = (minor) => inr(minor / 100);

function CibilReport({ v, canAsk, go }) {
  const s = v.summary;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function pdf() {
    setBusy(true); setErr("");
    try {
      const { blob, name } = await api.cibilPdf(v.id);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = name; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  function useInChat() {
    setCase(v.case_fields, tr("Filled in from the CIBIL Check of {name} ({pan}): score, overdue, late payments, settled accounts and enquiries. Check them and answer the rest.",
                              { name: v.name_mask, pan: v.pan_mask }));
    go("#/");
  }
  return (
    <section className="panel tool-result cb-report" aria-live="polite">
      <div className="cb-score">
        <div className={`cb-dial cb-${s.ntc ? "ntc" : s.score >= 750 ? "good" : s.score >= 650 ? "watch" : "problem"}`}>
          <b>{s.ntc ? tr("NTC") : s.score}</b><small>{tr(s.band)}</small></div>
        <div>
          <p className="tool-headline"><span>{v.name_mask} · {v.pan_mask}</span></p>
          <p className="muted">{tr("{bureau}, report of {date}", { bureau: s.bureau || "", date: s.report_date })}</p>
        </div>
      </div>
      <h3>{tr("What lenders will notice")}</h3>
      <ul className="cb-notices">
        {s.notices.map((n) => (
          <li key={n.text} className={`cb-n cb-${n.level}`}><Icon name={NOTICE_ICON[n.level]} size={14} /><span>{tr(n.text)}</span></li>))}
      </ul>
      <dl className="cb-figures">
        <div><dt>{tr("Active / closed accounts")}</dt><dd>{s.accounts_active} / {s.accounts_closed}</dd></div>
        <div><dt>{tr("Balance on active accounts")}</dt><dd>{inr(s.balance)}</dd></div>
        <div><dt>{tr("Overdue now")}</dt><dd>{inr(s.overdue_now)}</dd></div>
        <div><dt>{tr("Highest days past due (6 / 12 / 24 months)")}</dt><dd>{s.max_dpd_6m} / {s.max_dpd_12m} / {s.max_dpd_24m}</dd></div>
        <div><dt>{tr("Written off / settled")}</dt><dd>{s.written_off} / {s.settled}</dd></div>
        <div><dt>{tr("Credit card use")}</dt><dd>{s.card_utilisation == null ? tr("No card") : `${s.card_utilisation}%`}</dd></div>
        <div><dt>{tr("Enquiries (6 months)")}</dt><dd>{s.enquiries_6m}</dd></div>
      </dl>
      {s.accounts.length > 0 && (
        <div className="table-wrap">
          <table className="table cb-table">
            <thead><tr><th>{tr("Type")}</th><th>{tr("Lender")}</th><th>{tr("Status")}</th><th className="num">{tr("Balance")}</th>
              <th className="num">{tr("Overdue")}</th><th className="num">{tr("Worst DPD (12 m)")}</th></tr></thead>
            <tbody>
              {s.accounts.map((a, i) => (
                <tr key={i}>
                  <td data-label={tr("Type")}>{tr(a.type || "")}</td>
                  <td data-label={tr("Lender")}>{a.lender}</td>
                  <td data-label={tr("Status")}>{tr(a.written_off ? "Written off" : a.settled ? "Settled" : a.open ? "Active" : "Closed")}</td>
                  <td data-label={tr("Balance")} className="num">{inr(a.balance || 0)}</td>
                  <td data-label={tr("Overdue")} className="num">{inr(a.overdue || 0)}</td>
                  <td data-label={tr("Worst DPD (12 m)")} className="num">{a.max_dpd_12m}</td>
                </tr>))}
            </tbody>
          </table>
        </div>)}
      {err && <p className="err" role="alert">{err}</p>}
      <div className="tool-actions">
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={pdf}><Icon name="download" size={16} /> {tr("Download PDF")}</button>
        {canAsk && <button type="button" className="btn btn-primary btn-sm" onClick={useInChat}><Icon name="chat" size={16} /> {tr("Use in New Chat")}</button>}
      </div>
      <p className="tool-disclaimer">{tr("Indicative only: each lender reads the report with its own policy. The report is deleted from 9paisa on {date}.",
                                         { date: (v.expires || "").slice(0, 10) })}</p>
    </section>
  );
}

function CibilCheck({ tool, canAsk, go }) {
  const [info, setInfo] = useState(null);                 // price, history, test mode
  const [v, setV] = useState(null);                       // the open check
  const [form, setForm] = useState(CB_BLANK);
  const [agree, setAgree] = useState(false);
  const [code, setCode] = useState("");
  const [devCode, setDevCode] = useState("");
  const [note, setNote] = useState("");
  const [problems, setProblems] = useState([]);
  const [busy, setBusy] = useState(false);
  const loadInfo = () => api.cibil().then(setInfo).catch((e) => setProblems([e.message]));
  useEffect(() => {
    loadInfo();
    if (cbsaved.id) api.cibilGet(cbsaved.id).then(setV).catch(() => { cbsaved.id = null; });
  }, []);                                                 // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                       // paid: the pull takes a few seconds
    if (!v || !["paid", "pulling"].includes(v.status)) return undefined;
    const t = setTimeout(() => api.cibilGet(v.id).then(show).catch(() => {}), 2000);
    return () => clearTimeout(t);
  }, [v]);                                                // eslint-disable-line react-hooks/exhaustive-deps
  function show(next) {
    setV(next); cbsaved.id = next?.id || null;
    if (next && ["done", "no_hit", "failed"].includes(next.status)) loadInfo();
  }
  async function step(fn, after) {
    setBusy(true); setProblems([]); setNote("");
    try { const r = await fn(); show(r); after?.(r); }
    catch (e) { setProblems(e.data?.problems || [e.message]); }
    finally { setBusy(false); }
  }
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const startNew = () => { show(null); setForm(CB_BLANK); setAgree(false); setCode(""); setDevCode(""); setNote(""); setProblems([]); };
  const start = (e) => { e.preventDefault(); step(() => api.cibilStart(form), (r) => r.reused && setNote(tr("This PAN was checked in the last 24 hours: the same report is shown, with no new charge."))); };
  const sendOtp = () => step(() => api.cibilConsent(v.id, agree), (r) => { setDevCode(r.dev_code || ""); setCode(""); });
  const checkOtp = (e) => { e.preventDefault(); step(() => api.cibilOtp(v.id, code.trim()), (r) => { if (r.otp_error) setProblems([r.otp_error]); else cbsaved.checkout = r.checkout; }); };
  async function pay() {
    const ck = cbsaved.checkout;
    if (!ck || ck.provider === "mock") return;
    setBusy(true); setProblems([]);
    try {
      await loadScript("https://checkout.razorpay.com/v1/checkout.js");
      new window.Razorpay({
        key: ck.key, order_id: ck.order_id, amount: Math.round(ck.amount * 100), currency: ck.currency, name: ck.name,
        description: ck.description, prefill: ck.prefill, theme: { color: checkoutColor() },
        handler: (resp) => step(() => api.cibilPayVerify(v.id, resp)),
        modal: { ondismiss: () => setBusy(false) },
      }).open();
    } catch (e) { setProblems([e.message]); setBusy(false); }
  }
  const price = info?.price;
  const test = info?.test_mode;
  return (
    <div className="tool-layout cb-layout">
      <div className="panel tool-form">
        <PreviewNote tool={tool} text="Admin preview: partners and customers do not see the CIBIL Check yet." />
        {test && <p className="tool-warn" role="note"><Icon name="alert" size={16} /><span>{tr("Test mode: a made-up report from the test bureau; no real payment. Test PANs: NOHIT1234X (no record), FAILS1234X (bureau fails), NTCXX1234X (new to credit).")}</span></p>}
        {info && !info.can_store && <p className="err" role="alert">{tr("CIBIL Check is not set up on this server (no encryption key). Ask an admin.")}</p>}
        {!v && (
          <form onSubmit={start} noValidate>
            <p className="hint">{tr("The customer gets an OTP on their mobile to give consent. Price: {price} ({base} + GST), refunded in full if the bureau has no record or fails.",
                                     { price: price ? rupees(price.total_minor) : "", base: price ? rupees(price.base_minor) : "" })}</p>
            <div className="form-grid">
              <label htmlFor="cb-name">{tr("Full name (as on PAN)")}<input id="cb-name" autoComplete="off" maxLength={100} value={form.name} onChange={set("name")} /></label>
              <label htmlFor="cb-pan">{tr("PAN")}<input id="cb-pan" autoComplete="off" maxLength={10} placeholder="ABCDE1234F" value={form.pan}
                                                       onChange={(e) => setForm({ ...form, pan: e.target.value.toUpperCase() })} /></label>
              <label htmlFor="cb-dob">{tr("Date of birth")}<input id="cb-dob" type="date" value={form.dob} onChange={set("dob")} /></label>
              <label htmlFor="cb-mobile">{tr("Mobile (gets the OTP)")}<input id="cb-mobile" inputMode="numeric" autoComplete="off" maxLength={10} value={form.mobile} onChange={set("mobile")} /></label>
              <label htmlFor="cb-gender">{tr("Gender (optional)")}
                <select id="cb-gender" value={form.gender} onChange={set("gender")}>
                  <option value="">–</option><option value="M">{tr("Male")}</option><option value="F">{tr("Female")}</option><option value="T">{tr("Transgender")}</option>
                </select></label>
              <label htmlFor="cb-pin">{tr("PIN code (optional)")}<input id="cb-pin" inputMode="numeric" autoComplete="off" maxLength={6} value={form.pin} onChange={set("pin")} /></label>
            </div>
            <label className="check-line"><input type="checkbox" checked={form.for_self} onChange={set("for_self")} /> {tr("This is my own report")}</label>
            {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{tr(p)}</p>)}</div>}
            <div className="tool-actions">
              <button className="btn btn-primary btn-cta" disabled={busy || !info?.can_store || !form.name.trim() || !form.pan.trim() || !form.dob || !form.mobile.trim()}>
                {busy ? tr("Checking…") : tr("Continue")}</button>
            </div>
          </form>)}
        {v && (
          <div className="cb-step">
            <p className="tool-headline"><span>{v.name_mask} · {v.pan_mask}</span><b>{tr(v.status_text)}</b></p>
            {note && <p className="hint" role="status">{note}</p>}
            {["consent", "otp_sent"].includes(v.status) && (
              <>
                <blockquote className="cb-consent">{v.consent_text}</blockquote>
                <label className="check-line"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
                  {tr(v.for_self ? "I have read this and I agree." : "The customer has read this and agrees.")}</label>
                <div className="tool-actions">
                  <button type="button" className={`btn ${v.status === "consent" ? "btn-primary" : "btn-ghost"}`} disabled={busy || !agree} onClick={sendOtp}>
                    {tr(v.status === "consent" ? "Send OTP" : "Send the OTP again")}</button>
                </div>
              </>)}
            {v.status === "otp_sent" && (
              <form onSubmit={checkOtp} noValidate>
                {devCode && <p className="tool-warn" role="note"><Icon name="alert" size={16} /><span>{tr("Test OTP: {code}", { code: devCode })}</span></p>}
                <label htmlFor="cb-otp">{tr("OTP the customer received")}
                  <input id="cb-otp" inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={code} onChange={(e) => setCode(e.target.value)} /></label>
                <div className="tool-actions"><button className="btn btn-primary btn-cta" disabled={busy || code.trim().length < 4}>{tr("Verify OTP")}</button></div>
              </form>)}
            {v.status === "payment" && (
              <>
                <table className="cb-price"><tbody>
                  <tr><td>{tr("CIBIL Check")}</td><td className="num">{rupees(v.price.base_minor)}</td></tr>
                  <tr><td>{tr("GST @ {rate}%", { rate: v.price.gst_rate })}</td><td className="num">{rupees(v.price.gst_minor)}</td></tr>
                  <tr><th>{tr("Total")}</th><th className="num">{rupees(v.amount_minor)}</th></tr>
                </tbody></table>
                <div className="tool-actions">
                  {test ? (
                    <>
                      <button type="button" className="btn btn-primary" disabled={busy} onClick={() => step(() => api.cibilPayMock(v.id, "success"))}>{tr("Pay {amount} (test)", { amount: rupees(v.amount_minor) })}</button>
                      <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => step(() => api.cibilPayMock(v.id, "fail"), (r) => r.payment_error && setProblems([r.payment_error]))}>{tr("Fail the payment (test)")}</button>
                    </>
                  ) : <button type="button" className="btn btn-primary btn-cta" disabled={busy || !cbsaved.checkout} onClick={pay}>{tr("Pay {amount}", { amount: rupees(v.amount_minor) })}</button>}
                </div>
                {!test && !cbsaved.checkout && <p className="hint">{tr("Start a new check to pay: the payment window was closed.")}</p>}
                <p className="tool-disclaimer">{tr("A GST invoice is issued. The report is pulled only after the payment is confirmed.")}</p>
              </>)}
            {["paid", "pulling"].includes(v.status) && <p className="hint" role="status">{tr("Payment confirmed. Pulling the report…")}</p>}
            {["no_hit", "failed"].includes(v.status) && (
              <p className="tool-warn" role="alert"><Icon name="alert" size={16} /><span>{tr(v.status === "no_hit"
                ? "The bureau has no record for these details. Check the name, PAN and date of birth."
                : "The bureau did not answer. Try again later.")}{" "}
                {tr(v.refund_status === "refunded" ? "The full amount is refunded, with a credit note."
                  : v.refund_status === "refund_failed" ? "The refund did not go through yet: 9paisa will refund it." : "The full amount is being refunded.")}</span></p>)}
            {v.status === "done" && v.purged && <p className="hint">{tr("This report was deleted after its retention period.")}</p>}
            {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{tr(p)}</p>)}</div>}
            <div className="tool-actions"><button type="button" className="btn btn-ghost btn-sm" onClick={startNew}><Icon name="plus" size={16} /> {tr("New check")}</button></div>
          </div>)}
        {info?.history?.length > 0 && (
          <section className="tool-section cb-history">
            <h3>{tr("Your checks")}</h3>
            <ul>
              {info.history.slice(0, 10).map((h) => (
                <li key={h.id}><button type="button" className="link" onClick={() => api.cibilGet(h.id).then(show).catch((e) => setProblems([e.message]))}>
                  {h.name_mask} · {h.pan_mask}</button>
                  <small className="muted"> · {(h.created || "").slice(0, 10)} · {tr(h.status_text)}{h.purged ? ` · ${tr("deleted")}` : ""}</small></li>))}
            </ul>
            <p className="tool-disclaimer">{tr("Reports are kept for {days} days, then deleted.", { days: info.retention_days })}</p>
          </section>)}
      </div>
      {v?.status === "done" && v.summary ? <CibilReport v={v} canAsk={canAsk} go={go} /> : (
        <aside className="panel cb-steps" aria-label={tr("How it works")}>
          <h3>{tr("How it works")}</h3>
          <ol>
            <li><b>{tr("Enter the customer's details")}</b><span>{tr("Name and date of birth as on the PAN.")}</span></li>
            <li><b>{tr("Customer gives consent")}</b><span>{tr("An OTP goes to their mobile.")}</span></li>
            <li><b>{tr("Pay for the check")}</b><span>{tr("Refunded in full if the bureau has no record or fails.")}</span></li>
            <li><b>{tr("Read the report")}</b><span>{tr("Score, late payments and what lenders will notice.")}</span></li>
          </ol>
        </aside>)}
    </div>
  );
}

// ------------------------------------------------------------------ Bank-wise PIN Code List (Stage 4)
// Each lender's admin-approved PIN lists on one PIN (code only), and the reverse view: one lender's PINs for a city,
// district or PIN prefix. Never "approved" / "not serviceable" from a missing row: a PIN missing from a list is
// "Not in <lender>'s PIN list loaded in the app".
const PIN_ICON = { negative: "x", ogl: "alert", serviceable: "check" };
const psaved = { mode: "pin" };

function PinStatus({ r }) {
  return (
    <span className={`co-check pn-${r.status}`}>
      {PIN_ICON[r.status] && <Icon name={PIN_ICON[r.status]} size={14} />}
      {tr(r.text)}
    </span>
  );
}

function PinCheck({ tool }) {
  const [mode, setMode] = useState(psaved.mode);
  const [product, setProduct] = useState(psaved.product || "Personal Loan");
  const [options, setOptions] = useState(null);
  const [pin, setPin] = useState(psaved.pin || "");
  const [lender, setLender] = useState(psaved.lender || "");
  const [q, setQ] = useState(psaved.q || "");
  const [result, setResult] = useState(psaved.result || null);
  const [pins, setPins] = useState(psaved.pins || null);
  const [problems, setProblems] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.pincodeOptions(product).then((o) => {
      setOptions(o);
      if (!o.lenders.includes(lender)) setLender(o.lenders[0] || "");
    }).catch((e) => setProblems([e.message]));
  }, [product]);                                     // eslint-disable-line react-hooks/exhaustive-deps

  const switchMode = (m) => { setMode(m); psaved.mode = m; setProblems([]); };
  const run = async () => {
    setBusy(true); setProblems([]);
    try {
      if (mode === "pin") {
        const r = await api.pincodeCheck(pin.trim(), product);
        Object.assign(psaved, { pin, product, result: r });
        setResult(r);
      } else {
        const r = await api.pincodeLender(lender, product, q.trim());
        Object.assign(psaved, { lender, q, product, pins: r });
        setPins(r);
      }
    } catch (err) {
      if (mode === "pin") setResult(null); else setPins(null);
      setProblems(err.data?.problems || [err.message]);
    } finally { setBusy(false); }
  };
  const found = result?.results.filter((r) => ["negative", "ogl", "serviceable"].includes(r.status)) || [];
  const notIn = result?.results.filter((r) => !["negative", "ogl", "serviceable"].includes(r.status)) || [];
  const place = result?.place ? [result.place.city, result.place.district, result.place.state].filter(Boolean)
    .filter((x, i, a) => a.indexOf(x) === i).join(", ") : "";
  const canRun = mode === "pin" ? /^\s*\d[\d\s-]{4,8}\s*$/.test(pin) : lender && q.trim().length >= 2;
  return (
    <div className="tool-layout co-layout">
      <form className="panel tool-form" onSubmit={(e) => { e.preventDefault(); if (canRun) run(); }} noValidate>
        <PreviewNote tool={tool} text="Admin preview: partners do not see the PIN Code List yet." />
        <div className="seg pn-modes" role="tablist" aria-label={tr("Look up")}>
          <button type="button" role="tab" aria-selected={mode === "pin"} className={mode === "pin" ? "on" : ""}
                  onClick={() => switchMode("pin")}>{tr("By PIN code")}</button>
          <button type="button" role="tab" aria-selected={mode === "lender"} className={mode === "lender" ? "on" : ""}
                  onClick={() => switchMode("lender")}>{tr("By lender")}</button>
        </div>
        <div className="form-grid">
          {(options?.products.length || 0) > 1 && (
            <label htmlFor="pn-product">{tr("Loan type")}
              <select id="pn-product" value={product} onChange={(e) => { setProduct(e.target.value); setResult(null); setPins(null); }}>
                {options.products.map((p) => <option key={p} value={p}>{tr(p)}</option>)}
              </select></label>)}
          {mode === "pin" ? (
            <label htmlFor="pn-pin">{tr("PIN code")}
              <input id="pn-pin" inputMode="numeric" autoComplete="postal-code" maxLength={8} placeholder={tr("e.g. 411001")}
                     value={pin} onChange={(e) => setPin(e.target.value)} /></label>
          ) : (
            <>
              <label htmlFor="pn-lender">{tr("Lender")}
                <select id="pn-lender" value={lender} onChange={(e) => setLender(e.target.value)} disabled={!options?.lenders.length}>
                  {!options?.lenders.length && <option value="">{tr("No PIN list loaded yet")}</option>}
                  {options?.lenders.map((l) => <option key={l} value={l}>{l}</option>)}
                </select></label>
              <label htmlFor="pn-q">{tr("City, district or first digits of the PIN")}
                <input id="pn-q" autoComplete="off" maxLength={60} placeholder={tr("e.g. Pune or 4110")} value={q}
                       onChange={(e) => setQ(e.target.value)} /></label>
            </>
          )}
        </div>
        {problems.length > 0 && <div className="err" role="alert">{problems.map((p) => <p key={p}>{tr(p)}</p>)}</div>}
        <div className="tool-actions">
          <button className="btn btn-primary btn-cta" disabled={busy || !canRun}>{busy ? tr("Checking…") : mode === "pin" ? tr("Check") : tr("Show PIN codes")}</button>
        </div>
        <p className="tool-disclaimer">{tr("Only lenders' PIN lists checked and approved by 9paisa are used.")}</p>
      </form>
      {!(mode === "pin" && result) && !(mode === "lender" && pins) && (
        <div className="panel calc-empty tool-empty">
          <Icon name="place" size={24} />
          <p>{mode === "pin" ? tr("Type a PIN code and select Check to see how each lender lists it.")
                             : tr("Pick a lender and a city, district or PIN to see its PIN codes.")}</p>
        </div>)}
      {mode === "pin" && result && (
        <section className="panel tool-result" aria-live="polite">
          <p className="tool-headline"><span>{tr("PIN code")}</span><b>{result.pin}</b>{place && <small className="muted">{place}</small>}</p>
          {result.results.length === 0 && <p className="empty">{tr("No lender's PIN list is loaded yet.")}</p>}
          {found.length > 0 && (
            <div className="table-wrap">
              <table className="table co-table pn-table">
                <thead><tr><th>{tr("Lender")}</th><th>{tr("In the list as")}</th><th>{tr("Branch / area")}</th>
                  <th>{tr("Note")}</th><th>{tr("List date")}</th></tr></thead>
                <tbody>
                  {found.map((r) => (
                    <tr key={r.lender}>
                      <td data-label={tr("Lender")}><b>{r.lender}</b></td>
                      <td data-label={tr("In the list as")}><PinStatus r={r} /></td>
                      <td data-label={tr("Branch / area")}>{[r.branch, r.city].filter(Boolean).join(" · ") || "–"}</td>
                      <td data-label={tr("Note")}>{r.note || "–"}</td>
                      <td data-label={tr("List date")}>{r.list_date || "–"}</td>
                    </tr>))}
                </tbody>
              </table>
            </div>)}
          {notIn.length > 0 && (
            <section className="tool-section">
              <h3>{tr("Not in these lenders' lists")}</h3>
              <ul className="co-list">
                {notIn.map((r) => (
                  <li key={r.lender}>{r.status === "not_negative"
                    ? tr("Not in {lender}'s negative-area list loaded in the app (no serviceable list loaded)", { lender: r.lender })
                    : tr("Not in {lender}'s PIN list loaded in the app", { lender: r.lender })}
                    {r.list_date && <small className="muted"> · {tr("list of {date}", { date: r.list_date })}</small>}</li>))}
              </ul>
            </section>)}
          {result.not_loaded.length > 0 && (
            <section className="tool-section">
              <h3>{tr("List not loaded")}</h3>
              <p className="muted co-notloaded">{result.not_loaded.join(", ")}</p>
            </section>)}
          <p className="tool-disclaimer">{tr(result.indicative)}</p>
        </section>
      )}
      {mode === "lender" && pins && (
        <section className="panel tool-result" aria-live="polite">
          <p className="tool-headline"><span>{pins.lender}</span><b>{pins.query}</b>
            <small className="muted">{pins.pins.length === 1 && !pins.more ? tr("1 PIN code") : tr("{n} PIN codes", { n: pins.pins.length + (pins.more ? "+" : "") })}
              {pins.lists.map((l) => ` · ${tr(l.kind === "negative" ? "negative-area list of {date}" : "PIN list of {date}", { date: l.list_date || "–" })}`).join("")}</small></p>
          {pins.pins.length === 0 ? <p className="empty">{tr("No PIN code in {lender}'s list matches that.", { lender: pins.lender })}</p> : (
            <div className="table-wrap">
              <table className="table co-table pn-table">
                <thead><tr><th>{tr("PIN code")}</th><th>{tr("In the list as")}</th><th>{tr("City / district")}</th>
                  <th>{tr("State")}</th><th>{tr("Branch")}</th></tr></thead>
                <tbody>
                  {pins.pins.map((r) => (
                    <tr key={r.pin}>
                      <td data-label={tr("PIN code")}><b>{r.pin}</b></td>
                      <td data-label={tr("In the list as")}><PinStatus r={r} /></td>
                      <td data-label={tr("City / district")}>{[r.city, r.district].filter(Boolean).filter((x, i, a) => a.indexOf(x) === i).join(", ") || "–"}</td>
                      <td data-label={tr("State")}>{r.state || "–"}</td>
                      <td data-label={tr("Branch")}>{r.branch || "–"}</td>
                    </tr>))}
                </tbody>
              </table>
            </div>)}
          {pins.more && <p className="hint">{tr("Showing the first 500. Type more of the name or PIN to narrow it.")}</p>}
          <p className="tool-disclaimer">{tr(pins.indicative)}</p>
        </section>
      )}
    </div>
  );
}

// The home page groups (layout only: which tool sits in which group comes from the server)
const TOOL_GROUPS = [
  { id: "credit", title: "Credit report", icon: "gauge", text: "Pull a bureau report with the customer's consent and read it the way lenders do." },
  { id: "personal", title: "Personal loan", icon: "users", text: "Check an employer or a PIN code against each lender's approved lists." },
  { id: "learn", title: "Learn", icon: "book", text: "Short lessons on credit score, eligibility, loan types and documents." },
];
const TOOL_ICON = { cibil: "gauge", company: "users", pincode: "place", knowledge: "book" };

export default function ToolsPage({ toolId, lesson, tools, canAsk = false, sidebarOpen, onOpenSidebar, go }) {
  useLanguage();
  const tool = toolId ? tools.find((x) => x.id === toolId) : null;
  const calculators = tools.filter((x) => x.group === "calculators");
  const calculator = tool ? calculators.find((x) => x.id === tool.id) : calculators.find((x) => x.id === "emi") || calculators[0];
  const back = lesson ? `#/tools/${toolId}` : "#/tools";
  return (
    <div className="chat-main admin-main tools-page">
      <header className="topbar">
        {!sidebarOpen && <button className="icon-btn" aria-label={tr("Open sidebar")} onClick={onOpenSidebar}><Icon name="menu" size={20} /></button>}
        {tool && <button className="icon-btn" aria-label={tr(lesson ? "All lessons" : "All tools")} title={tr(lesson ? "All lessons" : "All tools")}
                         onClick={() => go(back)}><Icon name="back" size={20} /></button>}
        <h1 className="top-title">{tool ? tr(tool.title) : tr("Tools")}</h1>
      </header>
      <div className="admin-scroll">
        <div className="admin-wrap">
          {!tool && (
            <div className="tools-hero">
              <span className="tools-hero-mark" aria-hidden="true"><Icon name="spark" size={14} />{tr("9paisa Tools")}</span>
              <h2>{tr("Everything you need to check a loan case")}</h2>
              <p>{tr("Calculators, credit checks and lender lists in one place.")}</p>
            </div>
          )}
          {tool && !lesson && tool.group !== "calculators" && (
            <div className="calc-heading tool-heading">
              <div className="calc-icon" aria-hidden="true"><Icon name={TOOL_ICON[tool.id] || "spark"} size={24} /></div>
              <div>
                <h2>{tr(tool.title)}</h2>
                <p>{tr(tool.description)}</p>
              </div>
            </div>
          )}
          {calculator && (
            <section className="calc-area">
              <nav className="calc-nav" aria-label={tr("Calculators")}>
                {calculators.map((x) => (
                  <a key={x.id} href={`#/tools/${x.id}`} aria-current={x.id === calculator.id ? "page" : undefined}
                     onClick={(e) => {
                       if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
                       e.preventDefault();
                       go(`#/tools/${x.id}`);
                     }}>{tr(x.title)}</a>
                ))}
              </nav>
              <div className="calc-heading">
                <div className="calc-icon" aria-hidden="true"><Icon name="calc" size={24} /></div>
                <div>
                  <h2>{tr(calculator.title)}</h2>
                  <p>{tr(calculator.description)}</p>
                </div>
              </div>
              <Calculator key={calculator.id} tool={calculator} />
            </section>
          )}
          {tool?.id === "knowledge" ? (lesson ? <LessonPage key={lesson} slug={lesson} tool={tool} tools={tools} canAsk={canAsk} go={go} />
                                              : <KnowledgeHome tool={tool} go={go} />)
           : tool?.id === "company" ? <CompanyCheck tool={tool} />
           : tool?.id === "pincode" ? <PinCheck tool={tool} />
           : tool?.id === "cibil" ? <CibilCheck tool={tool} canAsk={canAsk} go={go} />
           : tool ? null : (
            <>
              {!tools.length && <p className="empty">{tr("No tools are available yet.")}</p>}
              {TOOL_GROUPS.filter((g) => tools.some((x) => x.group === g.id)).map((g) => (
                <section key={g.id} className="tools-section" aria-labelledby={`tg-${g.id}`}>
                  <div className="tools-section-head">
                    <h2 className="tools-group" id={`tg-${g.id}`}>{tr(g.title)}</h2>
                    <p>{tr(g.text)}</p>
                  </div>
                  <div className="tool-cards">
                    {tools.filter((x) => x.group === g.id).map((x) => (
                      <a key={x.id} className="tool-card" href={`#/tools/${x.id}`} onClick={(e) => { e.preventDefault(); go(`#/tools/${x.id}`); }}>
                        <span className="tool-card-mark" aria-hidden="true"><Icon name={TOOL_ICON[x.id] || g.icon} size={18} /></span>
                        <b>{tr(x.title)}</b>
                        <small>{tr(x.description)}</small>
                        {x.preview && <small className="kn-level">{tr("Admin preview")}</small>}
                        <span className="tool-card-go" aria-hidden="true">{tr("Open")}<Icon name="back" size={14} /></span>
                      </a>
                    ))}
                  </div>
                </section>
              ))}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
