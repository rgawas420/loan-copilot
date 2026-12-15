import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { emiSchedule } from "./calculators.js";
import { toolAppHref, toolGroups, toolPages, toolPath } from "./toolPages.js";
import { CoverCard, GuideAside, Notice, ReadingProgress, glyph } from "./blogParts.jsx";
import "./loanEligibility.css";
import "./planningCalculators.css";
import { Editable, FaqItems, H1, Intro } from "./seoContent.jsx";

// The Tools section: a hub and one page per tool (toolPages.js). Calculators run here in the browser; the checks
// (CIBIL, company category, PIN codes) open in the signed-in app, so their pages explain them and link there.
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);
const percent = (value) => `${value}%`;
const ratio = (value) => (Number.isFinite(value) ? value.toFixed(2) : "—");
const share = (value) => (Number.isFinite(value) ? `${value.toFixed(1)}%` : "—");

function ToolCard({ slug, name, icon, summary, group, calculator }) {
  return <CoverCard href={toolPath(slug)} topic="lr-cat-tools" symbol={icon} meta={group} title={name} summary={summary}
    action={calculator ? "Use the calculator" : "See how it works"} />;
}

function Result({ title, value, note, rows, assumptions }) {
  return <div className="hle-summary">
    <div className="hle-result">
      <div>
        <h2>{title}</h2>
        <output aria-live="polite">{value}</output>
        {note && <p>{note}</p>}
      </div>
    </div>
    <dl className="hle-breakdown">{rows.map(([label, text]) => <div key={label}><dt>{label}</dt><dd>{text}</dd></div>)}</dl>
    {assumptions && <p className="hle-assumptions"><strong>Estimate.</strong> {assumptions}</p>}
  </div>;
}

function EmiTool() {
  const [amount, setAmount] = useState(500000);
  const [rate, setRate] = useState(10.5);
  const [years, setYears] = useState(5);
  const schedule = emiSchedule({ amount, annualRate: rate, months: Math.round(years * 12) });
  const emi = schedule[0]?.payment ?? 0;
  const total = schedule.reduce((sum, row) => sum + row.payment, 0);
  return <div className="hle-panel">
    <div className="hle-controls">
      <CalculatorSlider label="Loan amount" value={amount} min={10000} max={10000000} step={10000} format={money} onChange={setAmount} />
      <CalculatorSlider label="Interest rate" value={rate} min={1} max={30} step={0.05} format={percent} onChange={setRate} />
      <CalculatorSlider label="Tenure" value={years} min={1} max={30} step={1} format={(v) => `${v} years`} onChange={setYears} />
    </div>
    <Result title="Monthly EMI" value={money(emi)} note={`For ${years} years at ${rate}% a year`}
      rows={[["Total interest", money(total - amount)], ["Total repayment", money(total)], ["Interest share of the total", share((total - amount) / total * 100)]]}
      assumptions="A fixed rate for the whole tenure and no fees, insurance or prepayments." />
  </div>;
}

function FoirTool() {
  const [income, setIncome] = useState(80000);
  const [existing, setExisting] = useState(10000);
  const [proposed, setProposed] = useState(15000);
  const [limit, setLimit] = useState(50);
  const before = existing / income * 100;
  const after = (existing + proposed) / income * 100;
  const room = income * limit / 100 - existing;
  return <div className="hle-panel">
    <div className="hle-controls">
      <CalculatorSlider label="Net monthly income" value={income} min={10000} max={1000000} step={1000} format={money} onChange={setIncome} />
      <CalculatorSlider label="Existing EMIs" value={existing} min={0} max={500000} step={500} format={money} onChange={setExisting} />
      <CalculatorSlider label="EMI of the new loan" value={proposed} min={0} max={500000} step={500} format={money} onChange={setProposed} />
      <CalculatorSlider label="Lender FOIR limit" value={limit} min={30} max={80} step={1} format={percent} onChange={setLimit} />
    </div>
    <Result title="FOIR after the new loan" value={share(after)}
      note={after <= limit ? `Within the ${limit}% limit` : `Above the ${limit}% limit`}
      rows={[["FOIR today", share(before)], [`EMI room at ${limit}%`, money(Math.max(0, room))], ["Room left after the new loan", money(room - proposed)]]}
      assumptions="Only the EMIs entered are counted. Lenders differ on which obligations and which income they include." />
  </div>;
}

function LtvTool() {
  const [loan, setLoan] = useState(4000000);
  const [value, setValue] = useState(5000000);
  const ltv = loan / value * 100;
  return <div className="hle-panel">
    <div className="hle-controls">
      <CalculatorSlider label="Loan amount" value={loan} min={100000} max={50000000} step={50000} format={money} onChange={setLoan} />
      <CalculatorSlider label="Property value" value={value} min={100000} max={100000000} step={50000} format={money} onChange={setValue} />
    </div>
    <Result title="Loan to value (LTV)" value={share(ltv)}
      note={ltv > 100 ? "The loan is more than the property value" : `Own contribution ${money(Math.max(0, value - loan))}`}
      rows={[["Loan at 90% LTV", money(value * 0.9)], ["Loan at 80% LTV", money(value * 0.8)], ["Loan at 75% LTV", money(value * 0.75)]]}
      assumptions="The lender's limit depends on the loan size, the property and its own policy. Stamp duty and registration are usually not funded." />
  </div>;
}

function DscrTool() {
  const [pat, setPat] = useState(1200000);
  const [depreciation, setDepreciation] = useState(300000);
  const [interest, setInterest] = useState(400000);
  const [service, setService] = useState(1300000);
  const cash = pat + depreciation + interest;
  const dscr = cash / service;
  return <div className="hle-panel">
    <div className="hle-controls">
      <CalculatorSlider label="Profit after tax (yearly)" value={pat} min={0} max={50000000} step={10000} format={money} onChange={setPat} />
      <CalculatorSlider label="Depreciation (yearly)" value={depreciation} min={0} max={20000000} step={10000} format={money} onChange={setDepreciation} />
      <CalculatorSlider label="Interest (yearly)" value={interest} min={0} max={20000000} step={10000} format={money} onChange={setInterest} />
      <CalculatorSlider label="Principal and interest due (yearly)" value={service} min={10000} max={50000000} step={10000} format={money} onChange={setService} />
    </div>
    <Result title="DSCR" value={ratio(dscr)}
      note={dscr >= 1.25 ? "Comfortable for most term lenders" : dscr >= 1 ? "Covers the repayments, with little margin" : "Does not cover the repayments"}
      rows={[["Cash available for debt service", money(cash)], ["Debt service due", money(service)], ["Debt service at 1.25 DSCR", money(cash / 1.25)]]}
      assumptions="One year's figures. Lenders usually look at several years and project DSCR over the loan tenure." />
  </div>;
}

const CALCULATORS = { emi: EmiTool, foir: FoirTool, ltv: LtvTool, dscr: DscrTool };

export function ToolsHub({ signedIn }) {
  return <section className="mp-wrap lr lr-hub">
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <span>Tools</span></nav>
    <header className="lr-hero">
      <div className="lr-hero-text">
        <p className="lr-eyebrow">9paisa Tools</p>
        <H1>Tools for every loan case</H1>
        <Intro className="lr-lead">Loan calculators that work on the page, and checks that open in your 9paisa account: a credit report with the person's consent, an employer's category with each lender and which lenders serve a PIN code.</Intro>
        <ul className="lr-hero-points">
          <li>EMI, FOIR, LTV and DSCR</li>
          <li>CIBIL Check at ₹100 + GST</li>
          <li>Lender company and PIN lists</li>
        </ul>
      </div>
      <div className="lr-hero-art" aria-hidden="true">
        {toolPages.slice(0, 3).map(({ slug, icon }) => <span key={slug} className="lr-cover lr-cat-tools" style={glyph(icon)} />)}
      </div>
    </header>
    {toolGroups.map((group) => <section key={group} className="tl-group">
      <h2>{group}</h2>
      <div className="lr-grid">{toolPages.filter((tool) => tool.group === group).map((tool) => <ToolCard key={tool.slug} {...tool} />)}</div>
    </section>)}
    <div className="lr-panels">
      <Editable block="tl-free" label="Free on this site" className="lr-panel">
        <h2>Free on this site</h2>
        <ul>
          <li>The EMI, FOIR, LTV and DSCR calculators work on these pages without signing in.</li>
          <li>Nothing you type in a calculator leaves your browser.</li>
          <li>In your 9paisa account the same calculators add schedules, part-prepayments and PDF downloads.</li>
        </ul>
      </Editable>
      <Editable block="tl-account" label="In your 9paisa account" className="lr-panel">
        <h2>In your 9paisa account</h2>
        <ul>
          <li>CIBIL Check: a credit report with the person's OTP consent, ₹100 + GST, refunded if no report is found.</li>
          <li>Company Category Check: an employer's category and minimum salary with each lender.</li>
          <li>Bank-wise PIN Code List: which lenders serve a PIN code and which mark it a negative area.</li>
        </ul>
      </Editable>
    </div>
    <section className="lr-cta">
      <div>
        <h2>Checking a loan case?</h2>
        <p>Sign in to use every tool in one place, with the lender lists 9paisa keeps up to date.</p>
      </div>
      <div className="lr-cta-actions">
        <a className="mp-button" href={signedIn ? "/copilot#/tools" : "/sign-in"}>{signedIn ? "Open 9paisa Tools" : "Sign in to 9paisa"}</a>
        <a className="lr-cta-ghost" href={toolPath("emi-calculator")}>Try the EMI calculator</a>
      </div>
    </section>
  </section>;
}

export default function ToolPage({ slug, signedIn }) {
  const tool = toolPages.find((item) => item.slug === slug);
  if (!tool) return <ToolsHub signedIn={signedIn} />;
  const Calculator = CALCULATORS[tool.calculator];
  const open = signedIn ? toolAppHref(tool.appId) : "/sign-in";
  const toc = [Calculator && ["tl-calc", "Calculator"], ["how-it-works", "How it works"], ["what-you-get", "What you get"],
    tool.formula && ["formula", "The formula"], ["faqs", "FAQs"]].filter(Boolean);
  return <section className="mp-wrap lr lr-page">
    <ReadingProgress />
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <a href={toolPath()}>Tools</a> / <span>{tool.name}</span></nav>
    <header className="lr-head lr-cat-tools" style={glyph(tool.icon)}>
      <div className="lr-head-text">
        <p className="lr-kicker"><span className="lr-pill">Tools</span><span>{tool.group}</span></p>
        <H1>{tool.name}</H1>
        <Intro className="lr-lead">{tool.intro}</Intro>
        <p className="tl-head-actions"><a className="mp-button" href={open}>{signedIn ? "Open in 9paisa Tools" : "Sign in to use it"}</a></p>
      </div>
      <span className="lr-cover lr-cover-lg" aria-hidden="true" />
    </header>
    {!Calculator && <Notice title="Needs a 9paisa account.">This check runs in the signed-in 9paisa app, with lender lists and bureau data that 9paisa has approved. Lenders make their own decisions.</Notice>}
    <div className="lr-layout">
      <GuideAside toc={toc} card={{ title: Calculator ? "More in the app" : "Use this tool",
        text: Calculator ? "Schedules, part-prepayments and PDF downloads in your 9paisa account." : tool.summary,
        href: open, action: signedIn ? "Open 9paisa Tools" : "Sign in" }} />
      <div className="lr-main">
        <article className="lr-body">
          {Calculator && <section className="bp-calc" aria-labelledby="tl-calc"><h2 id="tl-calc">{tool.name}</h2><Calculator /></section>}
          <section><h2 id="how-it-works">How it works</h2><ol className="lr-steps">{tool.steps.map((step) => <li key={step}>{step}</li>)}</ol></section>
          <section><h2 id="what-you-get">What you get</h2><ul className="lr-checks">{tool.gets.map((item) => <li key={item}>{item}</li>)}</ul></section>
          {tool.formula && <section><h2 id="formula">The formula</h2><p>{tool.formula}</p></section>}
          <section className="lr-faq"><h2 id="faqs">FAQs</h2><FaqItems items={tool.faq} /></section>
        </article>
      </div>
    </div>
    <section className="lr-more"><h2>More tools</h2>
      <div className="lr-grid">{toolPages.filter((item) => item.slug !== slug).slice(0, 3).map((item) => <ToolCard key={item.slug} {...item} />)}</div>
    </section>
  </section>;
}
