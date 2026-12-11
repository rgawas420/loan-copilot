import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { bureaus, creditGroups, creditPages, creditPath, scoreBands } from "./creditScorePages.js";
import { articlePath, articles } from "./articles.js";
import "./loanEligibility.css";
import "./planningCalculators.css";
import "./resources.css";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);

function Notice() {
  return <div className="bp-notice" role="note">
    <span aria-hidden="true">i</span>
    <p><strong>9paisa does not check your credit score.</strong> We do not pull bureau reports or ask for your PAN. Get your free report directly from a credit bureau's official website.</p>
  </div>;
}

function ScoreBands() {
  return <section className="rs-block" aria-labelledby="rs-bands">
    <h2 id="rs-bands">What the score ranges usually mean</h2>
    <p>Bureau scores in India run from 300 to 900. These bands are a general guide; each lender sets its own cut-offs.</p>
    <div className="rs-bands">
      {scoreBands.map(({ range, label, note }, index) => <div key={range} className={`rs-band rs-band-${index}`}>
        <strong>{range}</strong><span>{label}</span><p>{note}</p>
      </div>)}
    </div>
  </section>;
}

function UtilisationTool() {
  const [limit, setLimit] = useState(200000);
  const [balance, setBalance] = useState(70000);
  const used = limit ? Math.min(100, balance / limit * 100) : 0;
  const target = limit * 0.3;
  const level = used <= 30 ? "Comfortable" : used <= 50 ? "Getting high" : "High";
  return <section className="rs-block" aria-labelledby="rs-util">
    <h2 id="rs-util">Credit utilisation check</h2>
    <p>Utilisation is the share of your total card limit that you are using. Lenders read a high share as a sign of stretched finances.</p>
    <div className="hle-panel">
      <div className="hle-controls">
        <CalculatorSlider label="Total limit on all cards" value={limit} min={10000} max={2000000} step={10000} format={money} onChange={(value) => {
          setLimit(value);
          setBalance((current) => Math.min(current, value));
        }} />
        <CalculatorSlider label="Current balance on all cards" value={balance} min={0} max={limit} step={1000} format={money} onChange={setBalance} />
      </div>
      <div className="hle-summary">
        <div className="hle-result">
          <div className="hle-chart" style={{ "--hle-covered": `${used}%` }} aria-hidden="true" />
          <div>
            <h2>Your utilisation</h2>
            <output aria-live="polite">{used.toFixed(0)}%</output>
            <p>{level}</p>
          </div>
        </div>
        <dl className="hle-breakdown">
          <div><dt>Balance at about 30% of the limit</dt><dd>{money(target)}</dd></div>
          <div><dt>Pay down to reach that</dt><dd>{money(Math.max(0, balance - target))}</dd></div>
        </dl>
        <p className="hle-assumptions"><strong>A guide, not a rule.</strong> Around 30% is a common rule of thumb. Bureaus do not publish exact thresholds, and paying in full each month matters more.</p>
      </div>
    </div>
  </section>;
}

function BureauLinks() {
  return <section className="rs-block" aria-labelledby="rs-bureaus">
    <h2 id="rs-bureaus">Official credit bureau websites</h2>
    <ul className="rs-bureaus">
      {bureaus.map(([name, href]) => <li key={name}><a href={href} target="_blank" rel="noopener noreferrer">{name}<span aria-hidden="true"> ↗</span></a></li>)}
    </ul>
  </section>;
}

function PageCard({ slug, name, summary }) {
  return <a className="bp-card" href={creditPath(slug)}>
    <strong>{name}</strong><p>{summary}</p><em>Read more <span aria-hidden="true">→</span></em>
  </a>;
}

export function CreditScoreHub() {
  return <section className="mp-wrap bp">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <span>Credit Score</span></nav>
    <h1>Credit Score</h1>
    <p className="bp-lead">Your credit score is a three-digit summary of your credit report. Lenders use it with your income to decide whether to lend and at what rate. Learn how it works, how to get your free reports and how to improve it.</p>
    <Notice />
    <ScoreBands />
    {creditGroups.map((group) => <section key={group} className="rs-block">
      <h2>{group}</h2>
      <div className="bp-grid">{creditPages.filter((page) => page.group === group).map((page) => <PageCard key={page.slug} {...page} />)}</div>
    </section>)}
    <BureauLinks />
    <section className="rs-block"><h2>Related reading</h2>
      <div className="bp-grid">{articles.filter(({ category }) => category === "Credit" || category === "Safety").map(({ slug, title, summary }) =>
        <a key={slug} className="bp-card" href={articlePath(slug)}><strong>{title}</strong><p>{summary}</p><em>Read <span aria-hidden="true">→</span></em></a>)}</div>
    </section>
  </section>;
}

export default function CreditScorePage({ slug }) {
  const page = creditPages.find((item) => item.slug === slug);
  if (!page) return <CreditScoreHub />;
  const others = creditPages.filter((item) => item.slug !== slug && item.group === page.group);
  const more = [...others, ...creditPages.filter((item) => item.slug !== slug && item.group !== page.group)].slice(0, 3);
  return <section className="mp-wrap bp">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <a href={creditPath()}>Credit Score</a> / <span>{page.name}</span></nav>
    <h1>{page.name}</h1>
    <p className="bp-lead">{page.intro}</p>
    <Notice />
    <div className="bp-sections">
      {page.sections.map(([heading, items]) => <section key={heading}><h2>{heading}</h2><ul>{items.map((item) => <li key={item}>{item}</li>)}</ul></section>)}
    </div>
    {page.tool === "utilisation" && <UtilisationTool />}
    {page.tool === "bands" && <ScoreBands />}
    {page.bureau && <BureauLinks />}
    <section className="bp-faq"><h2>FAQs</h2>
      {page.faq.map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}
    </section>
    <section className="bp-related"><h2>Related pages</h2>
      <div className="bp-grid">
        {(page.related ?? []).map(([name, href]) => <a key={href} className="bp-card" href={href}><strong>{name}</strong><em>Open <span aria-hidden="true">→</span></em></a>)}
        {more.map((item) => <PageCard key={item.slug} {...item} />)}
      </div>
    </section>
  </section>;
}
