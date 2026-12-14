import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { healthGroups, healthPages, healthPath } from "./loanHealthPages.js";
import { creditPath } from "./creditScorePages.js";
import { CoverCard, GuideAside, Notice, ReadingProgress, glyph } from "./blogParts.jsx";
import "./loanEligibility.css";
import "./planningCalculators.css";
import "./resources.css";
import "./loanHealth.css";
import { FaqItems, H1, Intro, sectionId } from "./seoContent.jsx";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);

// Each group: a line under its heading on the hub, and the symbol on its covers.
const GROUPS = {
  "Before you apply": ["Check what a lender will see before you add an enquiry to your report.", "✓"],
  "After a rejection": ["Find the reason, fix it and apply again from a stronger position.", "↺"],
  "Running loans": ["Keep EMIs under control and close every loan cleanly.", "≡"],
  "Business and employers": ["Company credit, filings and credit wellness at work.", "▤"],
};

function HealthNotice() {
  return <Notice title="A guide, not a credit check.">9paisa does not pull credit reports, monitor bureaus or ask for your PAN. The checks on these pages run in your browser only; lenders and bureaus make their own decisions.</Notice>;
}

function Choice({ label, value, options, onChange }) {
  return <fieldset className="lh-choice">
    <legend>{label}</legend>
    <div>{options.map(([key, text]) => <button key={key} type="button" aria-pressed={value === key} onClick={() => onChange(key)}>{text}</button>)}</div>
  </fieldset>;
}

const SCORES = [["750", "750+"], ["700", "700–749"], ["650", "650–699"], ["low", "Below 650"], ["none", "No history"]];

/** Apply now / Improve first / Fix issues first, with the reasons. General rules of thumb, not any lender's policy. */
export function readiness({ income, emis, newEmi, score, missed, enquiries, settled }) {
  const foir = income ? (emis + newEmi) / income * 100 : 100;
  const fix = [], improve = [];
  if (settled === "yes") fix.push("A settled or written-off account is usually read as a past loss. Close it properly before applying.");
  if (missed === "2") fix.push("Two or more missed payments in the last 12 months commonly lead to a rejection.");
  if (score === "low") fix.push("A score below 650 is outside most lenders' usual range.");
  if (foir > 70) fix.push(`EMIs would take about ${foir.toFixed(0)}% of your income, more than most lenders allow.`);
  if (missed === "1") improve.push("One missed payment in the last 12 months: a few months of clean repayment will help.");
  if (score === "650") improve.push("A score of 650–699 may get an approval, often at a higher rate or lower amount.");
  if (score === "none") improve.push("With no credit history, start with a small loan or a secured card, or apply with a co-applicant.");
  if (enquiries === "4") improve.push("Four or more applications in 6 months: wait before applying again.");
  if (foir > 55 && foir <= 70) improve.push(`EMIs would take about ${foir.toFixed(0)}% of your income: a longer tenure or closing a small loan would help.`);
  const verdict = fix.length ? "fix" : improve.length ? "improve" : "apply";
  return { foir, verdict, reasons: fix.length ? fix : improve };
}

const VERDICTS = {
  apply: ["Apply now", "Nothing in your answers usually stops an application. Shortlist lenders whose criteria fit and apply to one at a time.", 0],
  improve: ["Improve first", "You may be approved, but probably on weaker terms. Fixing these first can get you a better offer.", 2],
  fix: ["Fix issues first", "Something here commonly leads to a rejection. Applying now is likely to add an enquiry without a loan.", 3],
};

function ReadinessTool() {
  const [income, setIncome] = useState(80000);
  const [emis, setEmis] = useState(12000);
  const [newEmi, setNewEmi] = useState(20000);
  const [score, setScore] = useState("750");
  const [missed, setMissed] = useState("0");
  const [enquiries, setEnquiries] = useState("1");
  const [settled, setSettled] = useState("no");
  const r = readiness({ income, emis, newEmi, score, missed, enquiries, settled });
  const [title, text, band] = VERDICTS[r.verdict];
  return <section className="lr-block" aria-labelledby="lh-ready">
    <h2 id="lh-ready">Check your loan readiness</h2>
    <p>Answer for your own situation. Nothing you enter leaves this page.</p>
    <div className="hle-panel lh-panel">
      <div className="hle-controls">
        <CalculatorSlider label="Monthly take-home income" value={income} min={15000} max={1000000} step={5000} format={money} onChange={setIncome} />
        <CalculatorSlider label="EMIs you pay now" value={emis} min={0} max={500000} step={1000} format={money} onChange={setEmis} />
        <CalculatorSlider label="EMI of the new loan" value={newEmi} min={0} max={500000} step={1000} format={money} onChange={setNewEmi} />
        <Choice label="Credit score band" value={score} options={SCORES} onChange={setScore} />
        <Choice label="Missed payments in the last 12 months" value={missed} options={[["0", "None"], ["1", "One"], ["2", "Two or more"]]} onChange={setMissed} />
        <Choice label="Loan or card applications in the last 6 months" value={enquiries} options={[["1", "0–1"], ["3", "2–3"], ["4", "4 or more"]]} onChange={setEnquiries} />
        <Choice label="Any account settled or written off?" value={settled} options={[["no", "No"], ["yes", "Yes"]]} onChange={setSettled} />
      </div>
      <div className="hle-summary">
        <div className={`lh-verdict rs-band-${band}`} aria-live="polite">
          <span>Result</span>
          <strong>{title}</strong>
          <p>{text}</p>
        </div>
        <dl className="hle-breakdown">
          <div><dt>EMI burden (FOIR) with the new loan</dt><dd>{r.foir.toFixed(0)}%</dd></div>
        </dl>
        {r.reasons.length > 0 && <ul className="lr-checks lh-reasons">{r.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
        <p className="hle-assumptions"><strong>Rules of thumb, not a lender's policy.</strong> Each lender sets its own limits for income, FOIR, score and age. Check your actual report on a bureau's website before you apply.</p>
      </div>
    </div>
  </section>;
}

function BurdenTool() {
  const [income, setIncome] = useState(75000);
  const [emis, setEmis] = useState(25000);
  const [card, setCard] = useState(40000);
  const counted = emis + card * 0.05;
  const foir = income ? counted / income * 100 : 0;
  const room = (limit) => Math.max(0, income * limit - counted);
  const level = foir <= 40 ? "Comfortable" : foir <= 55 ? "Manageable" : foir <= 70 ? "Stretched" : "Too high for most lenders";
  return <section className="lr-block" aria-labelledby="lh-burden">
    <h2 id="lh-burden">EMI burden (FOIR) check</h2>
    <p>Work out the share of your income that already goes to repayments, the way many lenders do.</p>
    <div className="hle-panel">
      <div className="hle-controls">
        <CalculatorSlider label="Monthly take-home income" value={income} min={15000} max={1000000} step={5000} format={money} onChange={setIncome} />
        <CalculatorSlider label="Total EMIs you pay now" value={emis} min={0} max={500000} step={1000} format={money} onChange={setEmis} />
        <CalculatorSlider label="Credit card outstanding" value={card} min={0} max={1000000} step={5000} format={money} onChange={setCard} />
      </div>
      <div className="hle-summary">
        <div className="hle-result">
          <div className="hle-chart" style={{ "--hle-covered": `${Math.min(100, foir)}%` }} aria-hidden="true" />
          <div>
            <h2>Your FOIR</h2>
            <output aria-live="polite">{foir.toFixed(0)}%</output>
            <p>{level}</p>
          </div>
        </div>
        <dl className="hle-breakdown">
          <div><dt>Obligations counted (EMIs + 5% of card outstanding)</dt><dd>{money(counted)}</dd></div>
          <div><dt>Room for a new EMI at a 50% limit</dt><dd>{money(room(0.5))}</dd></div>
          <div><dt>Room for a new EMI at a 60% limit</dt><dd>{money(room(0.6))}</dd></div>
        </dl>
        <p className="hle-assumptions"><strong>Limits differ by lender.</strong> Many keep FOIR within about 40% to 60% of take-home income, higher for higher incomes. Counting 5% of card outstanding is common, not universal.</p>
      </div>
    </div>
  </section>;
}

const TOOLS = { readiness: ["lh-ready", "Check your loan readiness"], burden: ["lh-burden", "EMI burden (FOIR) check"] };

function PageCard({ slug, name, summary, group }) {
  return <CoverCard href={healthPath(slug)} topic="lr-cat-credit" symbol={GROUPS[group]?.[1]} meta={group} title={name} summary={summary} action="Read more" />;
}

export function LoanHealthHub() {
  return <section className="mp-wrap lr lr-hub">
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <span>Loan Health</span></nav>
    <header className="lr-hero">
      <div className="lr-hero-text">
        <p className="lr-eyebrow">9paisa Loan Health</p>
        <H1>Loan Health</H1>
        <Intro className="lr-lead">Know whether you are ready for a loan before you apply, recover well from a rejection and keep every running loan healthy until it closes cleanly. Free checks and plain-language guides, with nothing to sign up for.</Intro>
        <ul className="lr-hero-points">
          <li>Loan readiness check</li>
          <li>EMI burden (FOIR) check</li>
          <li>Rejection recovery plan</li>
        </ul>
      </div>
      <div className="lr-hero-art lh-hero-art" aria-hidden="true"><span className="lh-pulse" /></div>
    </header>
    <HealthNotice />
    {healthGroups.map((group) => <section key={group} className="lr-group">
      <div className="lr-group-head"><h2>{group}</h2>{GROUPS[group] && <p>{GROUPS[group][0]}</p>}</div>
      <div className="lr-grid lr-grid-compact">{healthPages.filter((page) => page.group === group).map((page) => <PageCard key={page.slug} {...page} />)}</div>
    </section>)}
    <section className="lr-cta">
      <div>
        <h2>Check your credit report first</h2>
        <p>Every check starts with what the bureaus hold about you. Each bureau gives you one free full report a year on its own website.</p>
      </div>
      <div className="lr-cta-actions">
        <a className="mp-button" href={creditPath("free-cibil-score")}>Free CIBIL Score</a>
        <a className="lr-cta-ghost" href={healthPath("loan-readiness-check")}>Loan readiness check</a>
      </div>
    </section>
  </section>;
}

export default function LoanHealthPage({ slug }) {
  const page = healthPages.find((item) => item.slug === slug);
  if (!page) return <LoanHealthHub />;
  const others = healthPages.filter((item) => item.slug !== slug && item.group === page.group);
  const more = [...others, ...healthPages.filter((item) => item.slug !== slug && item.group !== page.group)].slice(0, 3);
  const toc = [TOOLS[page.tool], ...page.sections.map(([heading]) => [sectionId(null, heading), heading]), ["faqs", "FAQs"]].filter(Boolean);
  return <section className="mp-wrap lr lr-page">
    <ReadingProgress />
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <a href={healthPath()}>Loan Health</a> / <span>{page.name}</span></nav>
    <header className="lr-head lr-cat-credit" style={glyph(GROUPS[page.group]?.[1])}>
      <div className="lr-head-text">
        <p className="lr-kicker"><span className="lr-pill">{page.group}</span><span>Loan Health guide</span></p>
        <H1>{page.name}</H1>
        <Intro className="lr-lead">{page.intro}</Intro>
      </div>
      <span className="lr-cover lr-cover-lg" aria-hidden="true" />
    </header>
    <HealthNotice />
    <div className="lr-layout">
      <GuideAside toc={toc} card={page.slug === "loan-readiness-check"
        ? { title: "After a rejection?", text: "Find the reason and plan the next 6 months before applying again.", href: healthPath("loan-rejection-recovery-plan"), action: "Recovery plan" }
        : { title: "Ready to apply?", text: "Seven quick questions show whether to apply now or improve first.", href: healthPath("loan-readiness-check"), action: "Readiness check" }} />
      <div className="lr-main">
        <article className="lr-body">
          {page.tool === "readiness" && <ReadinessTool />}
          {page.tool === "burden" && <BurdenTool />}
          {page.sections.map(([heading, items]) => <section key={heading}>
            <h2 id={sectionId(null, heading)}>{heading}</h2>
            <ul className="lr-checks">{items.map((item) => <li key={item}>{item}</li>)}</ul>
          </section>)}
          <section className="lr-faq"><h2 id="faqs">FAQs</h2><FaqItems items={page.faq} /></section>
        </article>
        {page.related?.length > 0 && <section className="lr-tools"><h2>Tools for this topic</h2>
          <div className="lr-tool-grid">{page.related.map(([name, href]) => <a key={href} className="lr-tool" href={href}><strong>{name}</strong><em>Open <span aria-hidden="true">→</span></em></a>)}</div>
        </section>}
      </div>
    </div>
    <section className="lr-more"><h2>Related pages</h2><div className="lr-grid">{more.map((item) => <PageCard key={item.slug} {...item} />)}</div></section>
  </section>;
}
