// Tools (PARTNER_TOOLS_PROMPT.md): #/tools lists the tools this account can open; #/tools/<id> opens one;
// #/tools/knowledge/<lesson> opens a Knowledge Series lesson (Stage 2).
// Stage 1: the EMI, FOIR, LTV and DSCR calculators. Every figure comes from the server's formula code
// (app/rag/tools_calc.py), the same code New Chat uses; this screen only collects the inputs and lays out the result.
// Amounts may be typed the Indian way: "10 lakh", "1.5 cr", "10,00,000".
import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";
import Markdown from "./Markdown.jsx";
import { setAsk } from "../askHandoff.js";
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
        <input id={id} inputMode="decimal" autoComplete="off" placeholder={tr(f.hint)} value={values[f.key] ?? ""}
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
        <span><i className="split-a" aria-hidden="true" />{tr("Principal")} <b>{inr(principal)}</b> · {pp.toFixed(0)}%</span>
        <span><i className="split-b" aria-hidden="true" />{tr("Interest")} <b>{inr(interest)}</b> · {(100 - pp).toFixed(0)}%</span>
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
      <p className="tool-headline"><span>{tr(r.headline.label)}</span><b>{r.headline.text}</b></p>
      {r.tool === "emi" && <PaymentSplit principal={r.extra.principal} interest={r.extra.interest} />}
      <table className="table tool-rows">
        <tbody>{r.rows.map(([k, v]) => <tr key={k}><th scope="row">{tr(k)}</th><td className="num">{tr(v)}</td></tr>)}</tbody>
      </table>
      {r.sections.map((s) => (
        <section className="tool-section" key={s.title}>
          <h3>{s.title}</h3>
          <table className="table tool-rows">
            <tbody>{s.rows.map(([k, v]) => <tr key={k}><th scope="row">{tr(k)}</th><td className="num">{v}</td></tr>)}</tbody>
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
        <p className="tool-formula">{r.formula}</p>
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
    try { await navigator.clipboard.writeText(result.share_text); setNote(tr("Copied.")); }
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
                  {g.fields.map((f) => <Field key={f.key} f={f} values={values} set={set} withSlider={tool.id === "emi" && i === 0} />)}
                </div>
              )}
            </fieldset>
          );
        })}
        {problems.length > 0 && (
          <div className="err" role="alert">{problems.map((p) => <p key={p}>{tr(p)}</p>)}</div>
        )}
        <div className="tool-actions">
          <button className="btn btn-primary" disabled={busy}>{busy ? tr("Calculating…") : tr("Calculate")}</button>
          <button type="button" className="btn btn-ghost" onClick={clear}>{tr("Clear")}</button>
        </div>
        </fieldset>
      </form>
      {result ? <Result r={result} busy={pdfBusy} note={note} onCopy={copy} onPdf={pdf}
                         onShare={() => window.open(`https://wa.me/?text=${encodeURIComponent(result.share_text)}`, "_blank", "noopener")} />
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
          <button className="btn btn-primary" disabled={busy || !company.trim()}>{busy ? tr("Checking…") : tr("Check")}</button>
        </div>
        <p className="tool-disclaimer">{tr("Only lenders' company lists checked and approved by 9paisa are used. The salary is compared here and not stored.")}</p>
      </form>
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
          <button className="btn btn-primary" disabled={busy || !canRun}>{busy ? tr("Checking…") : mode === "pin" ? tr("Check") : tr("Show PIN codes")}</button>
        </div>
        <p className="tool-disclaimer">{tr("Only lenders' PIN lists checked and approved by 9paisa are used.")}</p>
      </form>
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
           : tool ? null : (
            <>
              {!tools.length && <p className="empty">{tr("No tools are available yet.")}</p>}
              {tools.some((x) => x.group === "personal") && (
                <section>
                  <h2 className="tools-group">{tr("Personal loan")}</h2>
                  <div className="tool-cards">
                    {tools.filter((x) => x.group === "personal").map((x) => (
                      <a key={x.id} className="tool-card" href={`#/tools/${x.id}`} onClick={(e) => { e.preventDefault(); go(`#/tools/${x.id}`); }}>
                        <span className="tool-card-mark" aria-hidden="true"><Icon name={x.id === "pincode" ? "place" : "users"} size={18} /></span>
                        <b>{tr(x.title)}</b>
                        <small>{tr(x.description)}</small>
                        {x.preview && <small className="kn-level">{tr("Admin preview")}</small>}
                      </a>
                    ))}
                  </div>
                </section>
              )}
              {tools.some((x) => x.group === "learn") && (
                <section>
                  <h2 className="tools-group">{tr("Learn")}</h2>
                  <div className="tool-cards">
                    {tools.filter((x) => x.group === "learn").map((x) => (
                      <a key={x.id} className="tool-card" href={`#/tools/${x.id}`} onClick={(e) => { e.preventDefault(); go(`#/tools/${x.id}`); }}>
                        <span className="tool-card-mark" aria-hidden="true"><Icon name="book" size={18} /></span>
                        <b>{tr(x.title)}</b>
                        <small>{tr(x.description)}</small>
                        {x.preview && <small className="kn-level">{tr("Admin preview")}</small>}
                      </a>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
