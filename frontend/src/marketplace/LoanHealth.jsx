import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { healthGroups, healthPages, healthPath } from "./loanHealthPages.js";
import { creditPath } from "./creditScorePages.js";
import { calculatorPath } from "./calculators.js";
import { capabilities, included, rights, stages, steps, tracks } from "./loanHealthHub.js";
import HIcon from "./healthIcons.jsx";
import { CoverCard, GuideAside, Notice, ReadingProgress, glyph } from "./blogParts.jsx";
import "./loanEligibility.css";
import "./planningCalculators.css";
import "./resources.css";
import "./loanHealth.css";
import { FaqItems, H1, Intro, sectionId } from "./seoContent.jsx";
import EnquiryModal, { ENQUIRY_HASH } from "./EnquiryModal.jsx";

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

/** The hero's "Talk to a loan expert" button (right side, under the art). */
function ExpertButton() {
  return <a className="mp-button lh-expert-btn" href={ENQUIRY_HASH}>
    <HIcon name="phone" size={18} /> Talk to a loan expert
  </a>;
}

/** The band that opens the "Talk to a loan expert" popup. */
function ExpertBand() {
  return <section className="lh-expert">
    <div>
      <h2>Need help with your loan?</h2>
      <p>Tell us the problem. A 9paisa expert will call or WhatsApp you with the next steps.</p>
    </div>
    <a className="mp-button" href={ENQUIRY_HASH}>Talk to a loan expert</a>
  </section>;
}

function PageCard({ slug, name, summary, group }) {
  return <CoverCard href={healthPath(slug)} topic="lr-cat-credit" symbol={GROUPS[group]?.[1]} meta={group} title={name} summary={summary} action="Read more" />;
}

// ------------------------------------------------------------------ the hub
/** The hero's right side: a sample readiness snapshot (labelled as a sample), then the expert button. */
function Snapshot() {
  return <div className="lhh-snap" aria-label="Sample loan readiness snapshot">
    <div className="lhh-snap-head"><span>Loan readiness snapshot</span><em>Sample</em></div>
    <div className="lhh-snap-verdicts" aria-hidden="true"><b className="on">Apply now</b><b>Improve first</b><b>Fix issues first</b></div>
    <div className="lhh-snap-tiles">
      <div><span>Credit score band</span><strong>750+</strong></div>
      <div><span>EMI burden (FOIR)</span><strong>32%</strong><small>Comfortable</small></div>
    </div>
    <p className="lhh-snap-label">Bureaus we explain</p>
    <ul className="lhh-snap-bureaus"><li>TransUnion CIBIL</li><li>Experian</li><li>CRIF High Mark</li><li>Equifax</li></ul>
  </div>;
}

function SectionHead({ eyebrow, title, text, id }) {
  return <div className="lhh-head">
    <p className="lhh-eyebrow">{eyebrow}</p>
    <h2 id={id}>{title}</h2>
    {text && <p>{text}</p>}
  </div>;
}

function Track({ track }) {
  return <article className={`lhh-track${track.popular ? " is-popular" : ""}`}>
    {track.popular && <span className="lhh-badge">Most asked</span>}
    <span className="lhh-track-ico"><HIcon name={track.icon} /></span>
    <h3>{track.name}</h3>
    <p className="lhh-who">{track.who}</p>
    <p className="lhh-free"><strong>{track.price ?? "Free"}</strong><span>{track.priceNote ?? "Guidance, checks and a callback"}</span></p>
    <ul>{track.points.map((point) => <li key={point}>{point}</li>)}</ul>
    <a className="mp-button" href={ENQUIRY_HASH} data-topic={track.topic}>Get started <span aria-hidden="true">→</span></a>
  </article>;
}

function Explorer() {
  const [active, setActive] = useState(tracks[0].key);
  const track = tracks.find(({ key }) => key === active);
  return <section className="lhh-section" aria-labelledby="lhh-explore">
    <SectionHead eyebrow="Explore the help" id="lhh-explore" title="Everything each help track covers" text="Pick a track to see what is included." />
    <div className="lhh-tabs" role="group" aria-label="Help track">
      {tracks.map(({ key, name }) => <button key={key} type="button" aria-pressed={active === key} onClick={() => setActive(key)}>{name}</button>)}
    </div>
    <p className="lhh-track-line"><strong>{track.price ? `${track.price} ${track.priceNote}` : "Free"}</strong> · {track.who}</p>
    <div className="lhh-caps">{capabilities[active].map(([icon, area, points]) => <div key={area} className="lhh-cap">
      <h3><span><HIcon name={icon} size={18} /></span>{area}</h3>
      <ul>{points.map((point) => Array.isArray(point)
        ? <li key={point[0]}><a href={point[1]}>{point[0]}</a></li>
        : <li key={point}>{point}</li>)}</ul>
    </div>)}</div>
  </section>;
}

function FoirMini() {
  const [income, setIncome] = useState(120000);
  const [emis, setEmis] = useState(24000);
  const foir = income ? emis / income * 100 : 0;
  const [label, tone] = foir <= 40 ? ["Comfortable", "ok"] : foir <= 55 ? ["Manageable", "warn"] : ["Stretched", "bad"];
  const room = Math.max(0, income * 0.5 - emis);
  return <div className="lhh-calc">
    <h3>FOIR calculator</h3>
    <p className="lhh-calc-sub">Monthly EMIs as a share of income</p>
    <CalculatorSlider label="Net monthly income" value={income} min={15000} max={1000000} step={5000} format={money} onChange={setIncome} />
    <CalculatorSlider label="Total monthly EMIs" value={emis} min={0} max={500000} step={1000} format={money} onChange={setEmis} />
    <div className="lhh-gauge" aria-hidden="true">
      <div className="lhh-gauge-arc" />
      <div className="lhh-gauge-needle" style={{ "--lhh-turn": `${Math.min(100, foir) * 1.8 - 90}deg` }} />
      <div className="lhh-gauge-scale"><span>0%</span><span>40%</span><span>55%</span><span>100%</span></div>
    </div>
    <div className="lhh-calc-out">
      <div><span>Your FOIR</span><output aria-live="polite">{foir.toFixed(0)}%</output></div>
      <div><span>Room for a new EMI (50% limit)</span><output>{money(room)}</output></div>
      <b className={`lhh-pill lhh-${tone}`}>{label}</b>
    </div>
    <a className="lhh-calc-link" href={healthPath("emi-burden-check")}>Full EMI burden check <span aria-hidden="true">→</span></a>
  </div>;
}

/** Remaining months for a balance at a monthly rate and EMI (Infinity when the EMI does not cover the interest). */
function monthsLeft(balance, monthly, emi) {
  if (balance <= 0) return 0;
  if (!monthly) return balance / emi;
  const x = 1 - (monthly * balance) / emi;
  return x > 0 ? -Math.log(x) / Math.log(1 + monthly) : Infinity;
}

function PrepayMini() {
  const [balance, setBalance] = useState(2500000);
  const [rate, setRate] = useState(8.5);
  const [years, setYears] = useState(15);
  const [lump, setLump] = useState(300000);
  const monthly = rate / 1200, n = years * 12;
  const emi = monthly ? balance * monthly / (1 - (1 + monthly) ** -n) : balance / n;
  const paid = Math.min(lump, balance);
  const after = monthsLeft(balance - paid, monthly, emi);
  const saved = Math.max(0, emi * n - paid - emi * after);
  const monthsSaved = Math.max(0, n - Math.ceil(after));
  return <div className="lhh-calc lhh-calc-dark">
    <h3>Prepayment impact</h3>
    <p className="lhh-calc-sub">Pay a lump sum now and keep the same EMI</p>
    <CalculatorSlider label="Outstanding principal" value={balance} min={100000} max={20000000} step={50000} format={money} onChange={setBalance} />
    <div className="lhh-calc-two">
      <CalculatorSlider label="Interest rate" value={rate} min={6} max={20} step={0.1} format={(v) => `${v.toFixed(1)}%`} onChange={setRate} />
      <CalculatorSlider label="Years left" value={years} min={1} max={30} step={1} format={(v) => `${v} yrs`} onChange={setYears} />
    </div>
    <CalculatorSlider label="Lump-sum prepayment" value={lump} min={0} max={Math.max(100000, balance)} step={10000} format={money} onChange={setLump} />
    <div className="lhh-calc-out">
      <div><span>Interest saved</span><output aria-live="polite">{money(saved)}</output></div>
      <div><span>Loan ends sooner by</span><output>{Math.floor(monthsSaved / 12)} yrs {monthsSaved % 12} mo</output></div>
    </div>
    <a className="lhh-calc-link" href={calculatorPath("home-loan-prepayment")}>Full prepayment calculator <span aria-hidden="true">→</span></a>
  </div>;
}

export function LoanHealthHub() {
  return <section className="mp-wrap lr lr-hub lhh">
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <span>Credit Health</span></nav>
    <header className="lr-hero lhh-hero">
      <div className="lr-hero-text">
        <p className="lr-eyebrow">9paisa Credit Health</p>
        <H1>Credit Health</H1>
        <Intro className="lr-lead">Check your credit health before you apply, fix what holds a loan back and keep every running loan on track. Free checks, plain-language guides and a callback from a 9paisa expert.</Intro>
        <div className="lhh-hero-actions">
          <a className="mp-button" href="#tracks">Explore help tracks</a>
          <a className="lhh-ghost" href={healthPath("loan-readiness-check")}>Check loan readiness</a>
        </div>
        <ul className="lhh-trust">
          <li><HIcon name="check" size={16} />Free, no sign-up</li>
          <li><HIcon name="lock" size={16} />Checks stay in your browser</li>
          <li><HIcon name="shield" size={16} />We never ask for an OTP</li>
        </ul>
      </div>
      <div className="lh-head-side">
        <Snapshot />
        <ExpertButton />
      </div>
    </header>
    <HealthNotice />

    <section className="lhh-section" aria-labelledby="lhh-how">
      <SectionHead eyebrow="How it works" id="lhh-how" title="Three steps to a healthier loan" />
      <ol className="lhh-steps">{steps.map(([icon, title, text], i) => <li key={title}>
        <span className="lhh-step-ico"><HIcon name={icon} size={24} /><b>{i + 1}</b></span>
        <h3>{title}</h3><p>{text}</p>
      </li>)}</ol>
    </section>

    <section className="lhh-section" aria-labelledby="lhh-included">
      <SectionHead eyebrow="Included in every track" id="lhh-included" title="What you get in every track" />
      <div className="lhh-included">
        <div className="lhh-feature-grid">{included.map(([icon, title, text]) => <div key={title} className="lhh-feature">
          <span><HIcon name={icon} /></span><div><h3>{title}</h3><p>{text}</p></div>
        </div>)}</div>
        <aside className="lhh-expert-card">
          <span className="lhh-expert-art"><HIcon name="phone" size={30} /></span>
          <p className="lhh-eyebrow">9paisa experts</p>
          <h3>Talk it through with a person</h3>
          <p>Share the problem once. We call or WhatsApp you, and the written answer stays on your private link.</p>
          <a className="mp-button" href={ENQUIRY_HASH}>Talk to a loan expert</a>
        </aside>
      </div>
    </section>

    <section className="lhh-section lhh-band" id="tracks" aria-labelledby="lhh-tracks">
      <SectionHead eyebrow="Help tracks" id="lhh-tracks" title="Choose the help that fits you" text="Pick one and a 9paisa expert starts with your situation. The checks and calculators on this page stay free." />
      <div className="lhh-tracks">{tracks.map((track) => <Track key={track.key} track={track} />)}</div>
    </section>

    <Explorer />

    <section className="lhh-section" aria-labelledby="lhh-calcs">
      <SectionHead eyebrow="Free tools" id="lhh-calcs" title="Loan readiness calculators" text="Two quick checks. Nothing you enter leaves this page." />
      <div className="lhh-calcs"><FoirMini /><PrepayMini /></div>
    </section>

    <section className="lhh-section" aria-labelledby="lhh-guides">
      <SectionHead eyebrow="Guides" id="lhh-guides" title="Guides for every stage of a loan" text="Plain-language guides, each with the steps to take and answers to common questions." />
      <div className="lhh-stages">{healthGroups.map((group) => <div key={group} className="lhh-stage">
        <div className="lhh-stage-head"><span><HIcon name={stages[group]?.[0]} /></span><div><h3>{group}</h3><p>{stages[group]?.[1]}</p></div></div>
        <ul>{healthPages.filter((page) => page.group === group).map((page) => <li key={page.slug}>
          <a href={healthPath(page.slug)}><strong>{page.name}</strong><span>{page.summary}</span></a>
        </li>)}</ul>
      </div>)}</div>
    </section>

    <section className="lhh-section" aria-labelledby="lhh-privacy">
      <SectionHead eyebrow="Privacy and consent" id="lhh-privacy" title="Your data, your consent, your rights" />
      <div className="lhh-privacy">
        <div className="lhh-pcard"><h3><span><HIcon name="lock" /></span>Privacy and consent</h3>
          <p>The checks on these pages run in your browser and nothing you enter in them is sent to us. When you ask for a callback, we use your name, email, mobile and problem only to contact you about it, with your consent. We do not pull your credit report, and we do not share your enquiry with lenders or anyone else without asking you first.</p></div>
        <div className="lhh-pcard"><h3><span><HIcon name="scale" /></span>Important to know</h3>
          <p>9paisa gives guidance. Loan approvals rest with lenders, and report corrections and scores with the credit bureaus. No particular result is guaranteed, and 9paisa never asks for an OTP, password or an advance fee.</p></div>
      </div>
      <div className="lhh-rights">
        <div className="lhh-rights-head">
          <span className="lhh-rights-ico"><HIcon name="user" /></span>
          <div className="lhh-grow"><h3>Your rights under the Digital Personal Data Protection Act, 2023</h3><p>Your details are used only for the purpose you gave them for</p></div>
          <a className="lhh-rights-ask" href={ENQUIRY_HASH} data-topic="other">Make a request</a>
        </div>
        <div className="lhh-rights-grid">{rights.map(([title, text]) => <div key={title}><h4><HIcon name="shield" size={18} />{title}</h4><p>{text}</p></div>)}</div>
        <p className="lhh-rights-how">To use any of these rights, send a request through <a href={ENQUIRY_HASH} data-topic="other">Talk to a loan expert</a> and choose "Something else". We reply on your private link.</p>
      </div>
    </section>

    <section className="lr-cta">
      <div>
        <h2>Check your credit report first</h2>
        <p>Every check starts with what the bureaus hold about you. Each bureau gives you one free full report a year on its own website.</p>
      </div>
      <div className="lr-cta-actions">
        <a className="mp-button" href={creditPath("free-cibil-score")}>Free CIBIL Score</a>
        <a className="lr-cta-ghost" href={ENQUIRY_HASH}>Talk to a loan expert</a>
      </div>
    </section>
    <EnquiryModal />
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
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <a href={healthPath()}>Credit Health</a> / <span>{page.name}</span></nav>
    <header className="lr-head lr-cat-credit" style={glyph(GROUPS[page.group]?.[1])}>
      <div className="lr-head-text">
        <p className="lr-kicker"><span className="lr-pill">{page.group}</span><span>Credit Health guide</span></p>
        <H1>{page.name}</H1>
        <Intro className="lr-lead">{page.intro}</Intro>
      </div>
      <div className="lh-head-side">
        <span className="lr-cover lr-cover-lg" aria-hidden="true" />
        <ExpertButton />
      </div>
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
          <ExpertBand />
        </article>
        {page.related?.length > 0 && <section className="lr-tools"><h2>Tools for this topic</h2>
          <div className="lr-tool-grid">{page.related.map(([name, href]) => <a key={href} className="lr-tool" href={href}><strong>{name}</strong><em>Open <span aria-hidden="true">→</span></em></a>)}</div>
        </section>}
      </div>
    </div>
    <section className="lr-more"><h2>Related pages</h2><div className="lr-grid">{more.map((item) => <PageCard key={item.slug} {...item} />)}</div></section>
    <EnquiryModal slug={page.slug} />
  </section>;
}
